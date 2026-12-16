# pwa-shell-and-install Specification

## Purpose

Package the Outwall Web application as an installable Progressive Web App (PWA) with a dark Slate Scout Regiment manifest, multi-resolution vector/raster wing icons, Apple Home Screen and macOS Dock metadata, and a safe offline app shell that never caches private API responses.

## Requirements

### Requirement: Web App Manifest and Multi-Platform Installability
The built Web application SHALL serve a valid `manifest.webmanifest` and declare standard, maskable, and Apple-specific icons and metadata in `index.html` so Safari and Chrome on macOS and iOS install Outwall cleanly as a standalone Dock or Home Screen app.

#### Scenario: Production bundle serves valid manifest and referenced icon assets
- **WHEN** the production bundle is built and inspected
- **THEN** `manifest.webmanifest` MUST be linked from `index.html` with `name: "Outwall"`, `short_name: "Outwall"`, `display: "standalone"`, `start_url: "/"`, dark Slate `theme_color` and `background_color`, and valid icon entries (`192x192` PNG, `512x512` PNG, and `512x512` `maskable` PNG) whose files exist in the build output

#### Scenario: HTML head includes Apple macOS Dock and iOS Home Screen metadata
- **WHEN** `index.html` is loaded in Safari on macOS or iOS
- **THEN** the document head MUST include `<link rel="apple-touch-icon" sizes="180x180">`, `<meta name="apple-mobile-web-app-capable" content="yes">`, `<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">`, `<meta name="apple-mobile-web-app-title" content="Outwall">`, and `<meta name="theme-color">`

### Requirement: Offline App Shell and Network-Only API Boundary
The PWA Service Worker SHALL precache compiled static app-shell assets for offline launch while strictly excluding `/api/*` and `/health` traffic from static precache and runtime response caching, surfacing an explicit offline indicator when disconnected.

#### Scenario: Launching the installed app while offline renders the app shell and offline banner
- **WHEN** static assets have been precached by the Service Worker and the browser/PWA loses network connectivity
- **THEN** navigating to the app root or client routes (`/`, `/expeditions`, `/territories`, `/dossier`) MUST render the Slate Scout HQ shell and display a clear offline/API-unreachable banner with a retry action

#### Scenario: API requests bypass Service Worker caching
- **WHEN** the browser makes requests to `/api/v1/*` or `/health` while the Service Worker is active
- **THEN** the Service Worker MUST handle them as network-only (never serving stale cached Dossier, Territory, or Job data or queuing failed mutations silently) and let `navigateFallback` bypass `/api/` and `/health` paths
