# Changelog

## 2026-12-13 - Route discovery, dashboard state and submission audit

- Fixed the persistent error banner: global `[hidden]` styling now respects HTML hidden state; static asset URLs are versioned to avoid stale browser CSS/JS caches.
- Cleared stale map layers at the start of each new request and clear old errors on a successful response.
- Added bounded Geoapify Places offset pagination: at most two 500-result pages, only requesting page two when page one is full; partial second-page failure is explicitly surfaced.
- Versioned the Places cache key so older single-page results are not reused after pagination changes.
- Added clear dashboard coverage warnings for incomplete/truncated Places results and low CSV price-match counts.
- Display per-gallon prices to three decimal places to match the precision of the supplied CSV; currency totals remain two decimals.
- Updated route discovery, request-budget, limitations, testing and handoff documentation. Nationwide station geocoding remains optional and is not required for the route planner.
- Verification in this packaging environment: 65 Django tests passed; Python source parsing, Node JS syntax and Postman JSON validation passed. Live external requests were not repeated here.

## 2026-12-12 - Complete assessment implementation

- Completed the Django REST API, health endpoint, fuel-station diagnostic endpoint, and responsive Leaflet dashboard.
- Added server-side Geoapify and HeiGIT/ORS clients with validation, timeouts, bounded retries, safe errors and hashed in-memory caching.
- Added resumable Geoapify batch geocoding, state/confidence validation, geocode review export and manual coordinate-import commands.
- Corrected batch parsing to handle Geoapify's documented top-level JSON array of flat geocoding result objects.
- Added route polyline projection, local corridor filtering and an ordered cheapest-reachable fuel-stop strategy.
- Added API, provider, cache, geospatial, optimizer, import and geocoding helper tests.
- Added dashboard with Spatial-style canvas, Bento metric cards, glass surfaces and a responsive interaction model.
- Added Postman collection/environment, security notes, third-party notices, Loom script and handoff documentation.
- Tightened production secret validation; adjusted geocode cache TTL and explained transient cache retention.
- Local verification: pure tests and compile checks run; full Django suite/provider live tests require local dependency installation and API credentials.

## 2026-12-12 - Foundation and CSV import (starter archive)

- Added the Django project foundation, station data model, and repeat-safe CSV import workflow.
- Added source data validation, US-state allowlisting, exact duplicate removal, physical-station grouping and `min`/`median` price aggregation.
