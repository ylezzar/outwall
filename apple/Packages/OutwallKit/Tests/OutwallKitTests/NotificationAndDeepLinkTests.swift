import Foundation
import OutwallAPI
import OutwallCore
import Testing

@Suite("Green Flare Notifications, Deep Links, and ntfy Stream Tests")
struct NotificationAndDeepLinkTests {
    @Test("First sync seeds baseline with 0 alerts; subsequent new flares notify once and coalesce > 3")
    func baselineSeedingDeduplicationAndCoalescing() async throws {
        let transport = MockHTTPTransport()
        let client = OutwallAPIClient(baseURL: URL(string: "http://localhost:8000")!, transport: transport)
        let notifications = MockNotificationCenterClient()
        let kv = InMemoryKeyValueStore()
        let coordinator = GreenFlareNotificationCoordinator(
            client: client,
            notificationCenter: notifications,
            keyValueStore: kv
        )
        let partition = "serverA:local-default"

        // 1. First sync seeds 2 existing jobs without alerting.
        let initialItems = [
            TestFixtures.jobSummaryJSON(id: "job-1"),
            TestFixtures.jobSummaryJSON(id: "job-2"),
        ]
        transport.enqueue(jsonString: TestFixtures.jobListJSON(items: initialItems))
        let first = try await coordinator.syncOnce(partitionKey: partition)
        #expect(first == .seededBaseline(count: 2))
        #expect(notifications.scheduledPayloads.isEmpty)

        // 2. Subsequent sync with 2 new jobs (one unlisted salary) schedules 2 individual alerts.
        let secondItems = initialItems + [
            TestFixtures.jobSummaryJSON(id: "job-3", title: "Staff Kernel Engineer"),
            TestFixtures.jobSummaryJSON(
                id: "job-4",
                title: "Principal Reliability Engineer",
                salaryStatus: "unlisted",
                salaryMin: nil,
                salaryMax: nil,
                salaryCurrency: nil
            ),
        ]
        transport.enqueue(jsonString: TestFixtures.jobListJSON(items: secondItems))
        let second = try await coordinator.syncOnce(partitionKey: partition)
        #expect(second == .notified(count: 2, coalesced: false))
        #expect(notifications.scheduledPayloads.count == 2)
        #expect(notifications.scheduledPayloads[0].userInfo["job_id"] == "job-3")
        #expect(notifications.scheduledPayloads[1].body.contains("Salary unlisted"))

        // 3. Re-syncing identical set sends 0 duplicates.
        transport.enqueue(jsonString: TestFixtures.jobListJSON(items: secondItems))
        let third = try await coordinator.syncOnce(partitionKey: partition)
        #expect(third == .noNewFlares)
        #expect(notifications.scheduledPayloads.count == 2)

        // 4. Batch > 3 coalesces into 1 digest notification.
        let largeBatch = secondItems + (5...10).map { idx in
            TestFixtures.jobSummaryJSON(id: "job-\(idx)", title: "Engineer \(idx)")
        }
        transport.enqueue(jsonString: TestFixtures.jobListJSON(items: largeBatch))
        let fourth = try await coordinator.syncOnce(partitionKey: partition)
        #expect(fourth == .notified(count: 6, coalesced: true))
        #expect(notifications.scheduledPayloads.count == 3)
        #expect(notifications.scheduledPayloads[2].title == "6 New Green Flares")
    }

    @Test("Notification scheduling failure leaves seen IDs unstamped for retry and server switches isolate baselines")
    func atomicFailureRetryAndServerIsolation() async throws {
        let transport = MockHTTPTransport()
        let client = OutwallAPIClient(baseURL: URL(string: "http://localhost:8000")!, transport: transport)
        let notifications = MockNotificationCenterClient()
        let kv = InMemoryKeyValueStore()
        let coordinator = GreenFlareNotificationCoordinator(
            client: client,
            notificationCenter: notifications,
            keyValueStore: kv
        )
        let partitionA = "serverA:local-default"

        transport.enqueue(jsonString: TestFixtures.jobListJSON(items: [TestFixtures.jobSummaryJSON(id: "job-1")]))
        _ = try await coordinator.syncOnce(partitionKey: partitionA)

        // Simulate scheduling failure on job-2.
        notifications.setScheduleError(OutwallAPIError.transportError("UNUserNotificationCenter error"))
        transport.enqueue(jsonString: TestFixtures.jobListJSON(items: [
            TestFixtures.jobSummaryJSON(id: "job-1"),
            TestFixtures.jobSummaryJSON(id: "job-2"),
        ]))
        do {
            _ = try await coordinator.syncOnce(partitionKey: partitionA)
            Issue.record("Expected notification scheduling failure")
        } catch {
            // expected
        }
        #expect(notifications.scheduledPayloads.isEmpty)

        // Clear error: job-2 MUST retry and succeed now.
        notifications.setScheduleError(nil)
        transport.enqueue(jsonString: TestFixtures.jobListJSON(items: [
            TestFixtures.jobSummaryJSON(id: "job-1"),
            TestFixtures.jobSummaryJSON(id: "job-2"),
        ]))
        let retried = try await coordinator.syncOnce(partitionKey: partitionA)
        #expect(retried == .notified(count: 1, coalesced: false))
        #expect(notifications.scheduledPayloads.count == 1)

        // Switching to serverB seeds a fresh baseline without firing stale alerts.
        transport.enqueue(jsonString: TestFixtures.jobListJSON(items: [
            TestFixtures.jobSummaryJSON(id: "job-1"),
            TestFixtures.jobSummaryJSON(id: "job-2"),
        ]))
        let serverBSeed = try await coordinator.syncOnce(partitionKey: "serverB:local-default")
        #expect(serverBSeed == .seededBaseline(count: 2))
        #expect(notifications.scheduledPayloads.count == 1)
    }

    @Test("DeepLinkRouter parses outwall:// URLs and APNs userInfo payloads")
    @MainActor
    func deepLinkRouting() throws {
        let router = DeepLinkRouter()

        let jobURL = try #require(URL(string: "outwall://job/job-123"))
        #expect(router.handle(url: jobURL) == true)
        #expect(router.consumePendingRoute() == .job(id: "job-123"))

        let bucketURL = try #require(URL(string: "outwall://bucket/amber"))
        #expect(router.handle(url: bucketURL) == true)
        #expect(router.consumePendingRoute() == .bucket(.amber))

        #expect(router.handle(userInfo: ["job_id": "job-999"]) == true)
        #expect(router.consumePendingRoute() == .job(id: "job-999"))
    }

    @Test("NtfyRemoteNotificationSubscriber parses JSON/SSE events offline and schedules alerts")
    func ntfyStreamParsingAndDelivery() async throws {
        let lines = [
            #"{"id":"k1","event":"open","topic":"outwall"}"#,
            #"{"id":"k2","event":"keepalive","topic":"outwall"}"#,
            #"{"id":"m1","event":"message","title":"Green Flare: Staff Platform","message":"Apple • CAD 240,000","click":"outwall://job/job-42"}"#,
            #"data: {"id":"m2","event":"message","title":"Green Flare: Systems","message":"NVIDIA • Salary unlisted","click":"https://outwall.tailnet.ts.net/jobs/job-77"}"#,
        ]
        let streamTransport = MockLineStreamTransport(lines: lines)
        let notifications = MockNotificationCenterClient()
        let subscriber = NtfyRemoteNotificationSubscriber(
            streamTransport: streamTransport,
            notificationCenter: notifications
        )

        let topicURL = try #require(URL(string: "https://ntfy.example.com/outwall-alerts"))
        let delivered = try await subscriber.consumeStream(topicURL: topicURL, bearerToken: "ntfy-token")
        #expect(delivered == 2)
        #expect(streamTransport.requestedURLs.first?.absoluteString == "https://ntfy.example.com/outwall-alerts/json")

        let payloads = notifications.scheduledPayloads
        #expect(payloads.count == 2)
        #expect(payloads[0].userInfo["job_id"] == "job-42")
        #expect(payloads[1].userInfo["job_id"] == "job-77")
        #expect(payloads[1].body.contains("Salary unlisted"))
    }
}
