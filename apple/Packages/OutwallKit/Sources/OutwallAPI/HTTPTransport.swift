import Foundation
import os

/// Outgoing HTTP request value type for transport abstraction.
public struct HTTPRequest: Sendable, Equatable {
    public var method: String
    public var url: URL
    public var headers: [String: String]
    public var body: Data?

    public init(
        method: String,
        url: URL,
        headers: [String: String] = [:],
        body: Data? = nil
    ) {
        self.method = method
        self.url = url
        self.headers = headers
        self.body = body
    }
}

/// Incoming HTTP response value type for transport abstraction.
public struct HTTPResponse: Sendable, Equatable {
    public var statusCode: Int
    public var headers: [String: String]
    public var body: Data

    public init(
        statusCode: Int,
        headers: [String: String] = [:],
        body: Data
    ) {
        self.statusCode = statusCode
        self.headers = headers
        self.body = body
    }
}

/// Injectable HTTP transport enabling 100% offline mocked tests alongside URLSession runtime.
public protocol HTTPTransport: Sendable {
    func send(_ request: HTTPRequest) async throws -> HTTPResponse
}

/// Live `URLSession`-backed transport for macOS and iOS runtime execution.
public struct URLSessionTransport: HTTPTransport {
    private let session: URLSession

    public init(session: URLSession = .shared) {
        self.session = session
    }

    public init(configuration: URLSessionConfiguration) {
        self.session = URLSession(configuration: configuration)
    }

    public func send(_ request: HTTPRequest) async throws -> HTTPResponse {
        var urlRequest = URLRequest(url: request.url)
        urlRequest.httpMethod = request.method
        urlRequest.httpBody = request.body
        urlRequest.timeoutInterval = 30
        for (key, value) in request.headers {
            urlRequest.setValue(value, forHTTPHeaderField: key)
        }

        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await session.data(for: urlRequest)
        } catch {
            throw OutwallAPIError.transportError(error.localizedDescription)
        }

        guard let httpResponse = response as? HTTPURLResponse else {
            throw OutwallAPIError.transportError("Received non-HTTP response.")
        }

        var responseHeaders: [String: String] = [:]
        for (key, value) in httpResponse.allHeaderFields {
            responseHeaders[String(describing: key)] = String(describing: value)
        }

        return HTTPResponse(
            statusCode: httpResponse.statusCode,
            headers: responseHeaders,
            body: data
        )
    }
}

/// Thread-safe in-memory mock transport recording requests and serving scripted responses offline.
public final class MockHTTPTransport: HTTPTransport, @unchecked Sendable {
    public typealias Handler = @Sendable (HTTPRequest) async throws -> HTTPResponse

    private struct State {
        var requests: [HTTPRequest] = []
        var responses: [Result<HTTPResponse, Error>] = []
        var handler: Handler?
    }

    private let state = OSAllocatedUnfairLock(initialState: State())

    public init(handler: Handler? = nil) {
        if let handler {
            state.withLock { $0.handler = handler }
        }
    }

    public var recordedRequests: [HTTPRequest] {
        state.withLock { $0.requests }
    }

    public func setHandler(_ handler: @escaping Handler) {
        state.withLock { $0.handler = handler }
    }

    public func enqueue(statusCode: Int = 200, jsonString: String, headers: [String: String] = [:]) {
        enqueue(statusCode: statusCode, data: Data(jsonString.utf8), headers: headers)
    }

    public func enqueue(statusCode: Int = 200, data: Data, headers: [String: String] = [:]) {
        let response = HTTPResponse(statusCode: statusCode, headers: headers, body: data)
        state.withLock { $0.responses.append(.success(response)) }
    }

    public func enqueueError(_ error: Error) {
        state.withLock { $0.responses.append(.failure(error)) }
    }

    public func reset() {
        state.withLock {
            $0.requests.removeAll()
            $0.responses.removeAll()
        }
    }

    public func send(_ request: HTTPRequest) async throws -> HTTPResponse {
        let nextAction: (Result<HTTPResponse, Error>?, Handler?) = state.withLock { state in
            state.requests.append(request)
            let queued = state.responses.isEmpty ? nil : state.responses.removeFirst()
            return (queued, state.handler)
        }

        if let queued = nextAction.0 {
            return try queued.get()
        }
        if let handler = nextAction.1 {
            return try await handler(request)
        }
        throw OutwallAPIError.transportError("MockHTTPTransport has no queued response or handler for \(request.method) \(request.url.path)")
    }
}
