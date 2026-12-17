// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "OutwallKit",
    platforms: [
        .macOS(.v14),
        .iOS(.v17),
    ],
    products: [
        .library(name: "OutwallAPI", targets: ["OutwallAPI"]),
        .library(name: "OutwallCore", targets: ["OutwallCore"]),
        .library(name: "OutwallUI", targets: ["OutwallUI"]),
        .library(name: "OutwallKit", targets: ["OutwallAPI", "OutwallCore", "OutwallUI"]),
    ],
    targets: [
        .target(
            name: "OutwallAPI",
            path: "Sources/OutwallAPI"
        ),
        .target(
            name: "OutwallCore",
            dependencies: ["OutwallAPI"],
            path: "Sources/OutwallCore"
        ),
        .target(
            name: "OutwallUI",
            dependencies: ["OutwallAPI", "OutwallCore"],
            path: "Sources/OutwallUI"
        ),
        .testTarget(
            name: "OutwallKitTests",
            dependencies: ["OutwallAPI", "OutwallCore", "OutwallUI"],
            path: "Tests/OutwallKitTests"
        ),
    ]
)
