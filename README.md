# FuelRoute - Spotter Backend Django Assessment

FuelRoute is a Django REST application that accepts two US locations, requests one driving route, discovers fuel-station POIs along that route, matches those POIs to the supplied assessment CSV, selects cost-conscious refuelling stops for a 500-mile vehicle range, and returns route geometry, fuel purchases, and a cost breakdown. A responsive Leaflet dashboard visualizes the result.

> **Data honesty:** The supplied CSV has no price timestamp or fuel-grade field. Its prices are assessment data, not live quotations. The optimizer minimizes cost over the fuel-station candidates that Geoapify discovers and that can be uniquely matched to the CSV; it cannot guarantee the globally cheapest station if POI coverage or matching is incomplete.

## Delivered features

- Django 6.1 + Django REST Framework API and a responsive single-page dashboard.
- Repeat-safe CSV import with validation, US-state allowlisting, exact duplicate removal, and station grouping.
- HeiGIT/OpenRouteService-compatible driving route retrieval using GeoJSON.
- Route-specific Geoapify Places discovery using the route polyline, with a hard cap of two 500-result pages and offset pagination when the first page is full.
- Conservative POI-to-CSV price matching by station name, city, and state; ambiguous and unmatched POIs are not assigned invented prices.
- Route, Places, and geocoding caching; an uncached request uses up to two start/end geocodes, one route call, and one or two Places pages. No API request is made per CSV station.
- Optional resumable Geoapify batch-geocoding and manual review commands are retained for dataset research, but are not required to run the route planner.
- Geospatial station-to-route projection and corridor filtering.
- Cost-conscious cheapest-reachable look-ahead fuel strategy using `Decimal` for money and fuel purchases.
- Interactive Leaflet map, responsive Bento-style dashboard, restrained glass surfaces, and skeuomorphic input/button details.
- API throttling, input validation, server-side secret handling, safe error responses, and no persisted trip-history table.
- Automated unit and Django API/provider/cache tests, Postman collection, environment template, and Loom walkthrough script.

## Dataset analysis

The included `data/fuel-prices-for-be-assessment.csv` is preserved unchanged. A local analysis of the attached file found:

| Metric | Count |
|---|---:|
| Source rows | 8,151 |
| Exact duplicate rows removed | 26 |
| Non-US rows excluded | 620 |
| Accepted source rows | 7,505 |
| Physical station groups | 6,626 |
| Unique address + city + state combinations | 6,230 |
| Missing values across the seven source columns | 0 |

The file contains these seven fields: `OPIS Truckstop ID`, `Truckstop Name`, `Address`, `City`, `State`, `Rack ID`, and `Retail Price`. It does not contain latitude/longitude, timestamps, fuel grade, or a freshness indicator. Addresses such as interstate exits can be ambiguous, which is why geocoding acceptance is conservative and the project provides a manual review workflow.

### Fuel price policy

One physical station may have multiple source prices. Because the CSV has no timestamp, the application supports two explicit policies:

- `min` (default): lowest listed value, suitable for a best-case cost estimate but potentially optimistic.
- `median`: median listed value, more conservative where repeated values differ.

All accepted source rows are retained in `StationRecord` for traceability. The `Station` table stores the selected aggregation and both min/median values.

## Requirements

- Python 3.12 or newer (Django 6.1 requires a supported modern Python runtime).
- Windows 10/11 PowerShell, macOS, or Linux.
- API key for Geoapify (station geocoding and typed start/end locations).
- API key for HeiGIT's ORS-compatible routing service.
- Postman or another REST client for the assessment demonstration.

External accounts are not needed to run mocked tests. Real route planning needs Geoapify and HeiGIT API keys; the application does not require the 6,626 CSV stations to be batch-geocoded in advance.

## Windows PowerShell setup

Open PowerShell in the extracted project directory:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

If PowerShell blocks venv activation for this window only:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

Generate a Django secret key:

```powershell
python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"
```

Edit `.env` and set at least:

```dotenv
DJANGO_SECRET_KEY='paste-a-new-random-value-here'
DJANGO_DEBUG=true
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
GEOAPIFY_API_KEY=your-geoapify-key
ORS_API_KEY=your-heigit-routing-key
FUEL_PRICE_POLICY=min
```

Do not put real keys in source files, Postman exports, screenshots, Loom recordings, or GitHub. `.env` is ignored by Git. `.env.example` contains placeholders only.

Initialize the database and import the supplied file:

```powershell
python manage.py migrate
python manage.py import_fuel_prices data\fuel-prices-for-be-assessment.csv --policy min
```

The import can be previewed first:

```powershell
python manage.py import_fuel_prices data\fuel-prices-for-be-assessment.csv --dry-run --json
```

Re-importing is safe. Existing geocode coordinates and review status are preserved for station keys that remain in the input.

## Route-specific fuel station discovery

The normal route-planning request does **not** batch-geocode the 6,626 CSV stations. It:

1. Geocodes the user-entered start and destination with Geoapify (up to two requests; cached by normalized address).
2. Requests one driving route from HeiGIT and caches its GeoJSON geometry.
3. Sends the route polyline to Geoapify Places with the `service.vehicle.fuel` category and the selected corridor buffer.
4. Retrieves up to two pages of up to 500 POIs each. The second page is requested only when the first page is full. The provider's `offset` parameter is used for the second page.
5. Matches discovered POIs to the supplied CSV by distinctive station name, city, and state. Unmatched or ambiguous locations are excluded from fuel-cost optimization.

This keeps the normal workflow to one route request and one or two route-POI searches, plus the start/end geocoding requests. A full second Places page is surfaced as a truncated search; the application does not claim a globally optimal price when further candidates may exist.

The optional `geocode_fuel_stations` batch command and review export/import commands remain available for offline dataset research. They are **not required** for the dashboard or route-plan API. Do not geocode the entire national dataset merely to run the assessment application.

## Verify live provider credentials (real network calls)

After adding your own keys to `.env`, run a small provider smoke test. This performs two real Geoapify geocoding requests and one real HeiGIT routing request; it does not use mocks and never prints the keys:

```powershell
python scripts\live_provider_smoke.py --start "Austin, TX" --finish "Dallas, TX"
```

A successful result verifies that both keys, the current provider endpoints, and the basic response formats work from your laptop. It does not geocode the full fuel dataset, which is not required for route-specific Places discovery.

## Run the application

```powershell
python manage.py check
python manage.py runserver
```

Open `http://127.0.0.1:8000/`. The dashboard calls the same-origin API at `/api/v1/route-plan/`.

If the map tiles do not appear, check browser internet access and the OpenStreetMap tile policy. The default public OSM tile service is suitable for modest interactive use, not bulk downloads, offline packs, or high-traffic production. Visible attribution is included in the map.

## REST API

### `GET /api/v1/health/`

Returns service status, count of verified geocoded stations, and whether provider keys are configured. It never returns the key values.

### `POST /api/v1/route-plan/`

Request example:

```json
{
  "start": "Austin, TX",
  "finish": "Dallas, TX",
  "corridor_miles": 8,
  "initial_station_radius_miles": 15,
  "price_policy": "min"
}
```

Optional `initial_fuel_price_per_gallon` accepts a user-supplied USD/gallon starting-tank price. When omitted, the service looks among route-discovered POIs for a uniquely CSV-matched station within the configured radius of the start location. Since discovery is route-corridor based, this is a nearby candidate found by the route Places search, not an exhaustive search of all stations around the origin. If no starting price is available, `total_fuel_cost` is `null` and `known_fuel_cost` is clearly marked as partial.

Request fields:

| Field | Type | Default / limits | Meaning |
|---|---|---|---|
| `start` | string | required, max 300 chars | US start location |
| `finish` | string | required, max 300 chars | US destination |
| `initial_fuel_price_per_gallon` | decimal | optional, 0.01-10.00 | Price used to cost the initial full tank |
| `corridor_miles` | number | 8; 1-20 | Half-width of route station search corridor |
| `initial_station_radius_miles` | number | 15; 1-50 | Search radius for the starting tank price |
| `price_policy` | string | configured default; `min` or `median` | Price aggregation selected from the CSV |

A successful response includes:

- `route.geometry`: GeoJSON LineString coordinates in `[longitude, latitude]` order.
- `route.distance_miles` and estimated `duration_minutes`.
- `fuel_stops`: recommended stations where fuel is purchased, with gallons, per-gallon price, cost, and reason.
- `waypoints`: visited fuel stations that may be used to continue the trip even when no purchase is made there.
- `initial_fill_location`: route-discovered, uniquely CSV-matched fuel POI near the origin used to price the initial full tank, when found and no manual price was supplied. This uses the route Places candidate set, not a nationwide search.
- `fuel`: starting tank, fuel consumed, fuel remaining, en-route spend, total spend, and whether the total is complete.
- `summary` and `assumptions`: number of discovered/matched candidates, how many Places pages were fetched, whether the 1,000-result cap was reached or pagination was incomplete, detour estimate, data-age limitation and calculation assumptions.

Error responses use a stable shape, for example:

```json
{
  "error": {
    "code": "no_feasible_fuel_plan",
    "message": "No fuel station can be reached within 500 miles..."
  }
}
```

HTTP status codes include `400` (invalid input), `422` (location or feasible-plan issue), `429` (rate limited), and `502/503` (provider failure or missing configuration).

### `GET /api/v1/fuel-stations/?state=TX&page=1&page_size=25`

A paginated diagnostic endpoint listing verified stations only. It does not trigger geocoding.

## Optimization model and assumptions

The assignment states a 500-mile maximum range and 10 miles per gallon. The application infers a 50-gallon usable tank (`500 / 10`) and assumes the vehicle departs with that tank full.

The optimizer processes candidate stations in route order. Under a linear fuel-consumption model, its cheapest-reachable look-ahead strategy is:

1. From the current location, find the first lower-priced station that can be reached within a full tank. Buy only enough at the current station to reach it.
2. If no lower-priced station is reachable within a full tank, fill at the current station and advance to the furthest candidate that can be reached.
3. If the destination is reachable from the current station, buy only the remaining amount needed to finish.
4. Reject the plan if no candidate station is reachable and the destination is beyond the remaining range.

The initial full-tank purchase is included in `total_fuel_cost` only when its price is known. The fuel remaining on arrival is reported and is not discarded from the model. `Decimal` is used for prices, gallons purchased, and costs; required fuel is rounded upward to 0.001 gallon to avoid range violations from rounding. The greedy strategy is optimal under the model's assumptions for the candidate set supplied to it, not necessarily over every real-world station.

**Detour limitation:** Candidate stations are projected onto the route polyline. The distance estimate adds the route distance between stops plus the stations' lateral offsets to and from the route. This is a straight-line approximation, not a separate road-routing calculation for every station. It avoids hundreds of extra mapping API calls, as required by the assignment, but the actual road detour may differ. The map displays the base route and marks the recommended station coordinates.

**Candidate coverage limitation:** Fuel discovery uses Geoapify/OSM POIs, which may omit stations, and price matching intentionally excludes ambiguous candidates. If the second page is also full, the response marks `fuel_places_search_truncated=true`. The returned plan is the lowest-cost feasible plan found among the discovered, uniquely matched candidates; it is not a guaranteed global minimum.

**Not a live price service:** The CSV has no timestamp, so the application cannot establish when a price was observed. `min` is optimistic where multiple values exist. Users should interpret results as an assessment-data estimate, not a guaranteed purchase quotation.

## External API usage and request budget

| Provider | Role | Typical uncached route-plan use |
|---|---|---:|
| Geoapify Geocoding | Resolve user-entered start and finish | Up to 2 calls per uncached route request |
| HeiGIT / ORS-compatible endpoint | Driving directions and GeoJSON geometry | 1 route request |
| Geoapify Places | Fuel POIs along the route polyline | 1 page normally; at most 2 pages of 500 results |
| OpenStreetMap tile service | Map tiles loaded by the user's browser | Tile requests required by the visible map viewport |

The backend caches geocoding responses in process memory for up to 7 days, route geometry for up to 12 hours, and Places results for up to 6 hours. Cache keys are SHA-256 digests rather than raw addresses. This improves repeat-request performance but is not a durable or shared cache; restart clears it. Do not add Redis or persistent trip logging without a separate privacy review.

## Privacy and security

- API keys are read only from environment variables on the server. They are never sent to browser JavaScript.
- Raw start/end inputs and coordinates are not written to application logs by project code.
- No trip-history or user-location table is created. Provider results remain temporarily in the in-memory cache described above.
- Address text is sent to Geoapify for geocoding; route coordinates are sent to HeiGIT for routing and to Geoapify Places for POI discovery; the browser requests OpenStreetMap tiles for its viewport. These providers process those requests under their own policies.
- JSON request bodies are size-limited; API calls are validated and anonymous requests are throttled at 30/hour by default.
- Production mode requires a real Django secret key, HTTPS redirect, secure cookies, HSTS and host configuration. `DEBUG=true` is for local development only.
- No permissive CORS policy is enabled. The dashboard and API are same-origin.
- The frontend renders provider/user text with DOM `textContent` rather than interpolating it into HTML.

Before public deployment, configure a proper HTTPS host, restrict `ALLOWED_HOSTS`, set an appropriate trusted-origin list, use a shared cache only after review, and consider authentication/API gateway limits.

## Tests and code quality

```powershell
python manage.py check
python manage.py test
pytest -q
ruff check .
```

The pure optimizer, geospatial projection, and Geoapify-result validation tests do not need Django database setup or provider keys. Django API/provider/cache/import tests use Django's test runner or pytest-django and mock external requests. Live provider smoke tests must be run separately using your own keys; a mocked test is not evidence that a provider account or live endpoint works.

## Postman

Import these files from `postman/`:

- `Spotter-Fuel-Planner.postman_collection.json`
- `Spotter-Local.postman_environment.json`

Select the local environment, keep `base_url` as `http://127.0.0.1:8000`, then run the health check and route-plan request. Do not add API keys to Postman; they remain in Django's `.env`.

## GitHub and Loom handoff

Before publishing:

```powershell
git init
git add .
git status
git commit -m "Complete Spotter fuel route planner assessment"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/spotter-fuel-planner.git
git push -u origin main
```

Inspect `git status` and the staged file list before committing. Confirm that `.env`, database files, logs, and exports are not staged. The project includes `LOOM_DEMO_SCRIPT.md` with a suggested five-minute sequence.

## Project layout

```text
config/        Django settings, security middleware, root URLs
fuel/          CSV import, station models, geocoding helpers and management commands
routing/       Geoapify/HeiGIT clients, caching and route geometry projection
optimization/  fuel strategy and cost model
planner/       REST serializers/views, Leaflet dashboard and styles/scripts
data/          original assessment CSV
postman/       Postman collection and local environment
 tests/        pure unit tests and Django API/provider/cache/import tests
docs/          assessment brief, implementation notes and part guides
```
