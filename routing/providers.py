"""Small, bounded HTTP clients for Geoapify and HeiGIT/OpenRouteService.

API keys are read only on the server. Addresses and coordinates are deliberately never logged.
"""
from __future__ import annotations

import json
import math
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings

GEOAPIFY_GEOCODE_URL = "https://api.geoapify.com/v1/geocode/search"
ORS_GEOJSON_URL = "https://api.heigit.org/openrouteservice/v2/directions/driving-car/geojson"
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class ProviderError(Exception):
    """A safe-to-display upstream provider failure."""

    def __init__(self, message: str, *, status_code: int = 502, code: str = "provider_error"):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


def _request_json(url: str, *, method: str = "GET", body: dict | list | None = None,
                  headers: dict | None = None, timeout: float = 12.0,
                  attempts: int = 3) -> dict | list:
    """Perform JSON HTTP with short timeouts and bounded retries for transient errors."""
    payload = None if body is None else json.dumps(body).encode("utf-8")
    request_headers = {"Accept": "application/json", **(headers or {})}
    if payload is not None:
        request_headers.setdefault("Content-Type", "application/json")
    for attempt in range(attempts):
        req = Request(url, data=payload, headers=request_headers, method=method)
        try:
            with urlopen(req, timeout=timeout) as response:
                raw = response.read(8 * 1024 * 1024)
                try:
                    return json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise ProviderError("The mapping provider returned an invalid response.") from exc
        except HTTPError as exc:
            if exc.code in RETRYABLE_STATUS and attempt + 1 < attempts:
                retry_after = exc.headers.get("Retry-After", "")
                try:
                    delay = min(3.0, max(0.25, float(retry_after)))
                except ValueError:
                    delay = 0.35 * (2**attempt)
                time.sleep(delay)
                continue
            if exc.code in {401, 403}:
                raise ProviderError("A mapping provider rejected its API key.", status_code=503,
                                    code="provider_authentication_failed") from exc
            if exc.code == 429:
                raise ProviderError("A mapping provider rate limit was reached. Try again later.",
                                    status_code=429, code="provider_rate_limited") from exc
            raise ProviderError("A mapping provider could not complete the request.",
                                status_code=502, code="provider_request_failed") from exc
        except (URLError, TimeoutError, OSError) as exc:
            if attempt + 1 < attempts:
                time.sleep(0.25 * (2**attempt))
                continue
            raise ProviderError("A mapping provider timed out or could not be reached.",
                                status_code=503, code="provider_unavailable") from exc
    raise ProviderError("A mapping provider could not complete the request.")


def geocode_us_address(address: str) -> dict:
    """Geocode one US address and return a normalized result."""
    api_key = settings.GEOAPIFY_API_KEY
    if not api_key:
        raise ProviderError("GEOAPIFY_API_KEY is not configured on the server.",
                            status_code=503, code="geocoding_not_configured")
    params = urlencode({"text": address, "filter": "countrycode:us", "format": "json",
                        "limit": 1, "apiKey": api_key})
    data = _request_json(f"{GEOAPIFY_GEOCODE_URL}?{params}")
    results = data.get("results", []) if isinstance(data, dict) else []
    if not isinstance(results, list) or not results or not isinstance(results[0], dict):
        raise ProviderError("The address could not be found in the United States.",
                            status_code=422, code="address_not_found")
    item = results[0]
    if str(item.get("country_code", "")).lower() != "us":
        raise ProviderError("Both locations must resolve to addresses in the United States.",
                            status_code=422, code="location_outside_us")
    try:
        lat, lon = float(item["lat"]), float(item["lon"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ProviderError("The geocoder returned incomplete coordinates.") from exc
    if not (math.isfinite(lat) and math.isfinite(lon)
            and -90 <= lat <= 90 and -180 <= lon <= 180):
        raise ProviderError("The geocoder returned invalid coordinates.")
    return {
        "latitude": lat,
        "longitude": lon,
        "formatted": str(item.get("formatted") or address)[:300],
        "country_code": "us",
        "state_code": str(item.get("state_code") or "").lower(),
    }


def get_driving_route(start: dict, finish: dict) -> dict:
    """Get a single GeoJSON driving route from HeiGIT's ORS-compatible endpoint."""
    api_key = settings.ORS_API_KEY
    if not api_key:
        raise ProviderError("ORS_API_KEY is not configured on the server.", status_code=503,
                            code="routing_not_configured")
    payload = {"coordinates": [
        [float(start["longitude"]), float(start["latitude"])],
        [float(finish["longitude"]), float(finish["latitude"])],
    ], "instructions": False}
    data = _request_json(ORS_GEOJSON_URL, method="POST", body=payload,
                         headers={"Authorization": api_key,
                                  "Accept": "application/geo+json, application/json",
                                  "User-Agent": "SpotterFuelPlanner/1.0"},
                         timeout=35.0, attempts=2)
    features = data.get("features", []) if isinstance(data, dict) else []
    if not isinstance(features, list) or not features or not isinstance(features[0], dict):
        raise ProviderError("The routing provider returned no driving route.")
    feature = features[0]
    geometry = feature.get("geometry", {})
    coordinates = geometry.get("coordinates", []) if isinstance(geometry, dict) else []
    properties = feature.get("properties", {})
    summary = properties.get("summary", {}) if isinstance(properties, dict) else {}
    if geometry.get("type") != "LineString" or not isinstance(coordinates, list) or len(coordinates) < 2:
        raise ProviderError("The routing provider returned invalid route geometry.")
    try:
        distance_m = float(summary["distance"])
        duration_s = float(summary.get("duration", 0))
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as exc:
        raise ProviderError("The routing provider returned incomplete route totals.") from exc
    if not math.isfinite(distance_m) or distance_m <= 0:
        raise ProviderError("The routing provider returned an invalid route distance.")
    if not math.isfinite(duration_s) or duration_s < 0:
        raise ProviderError("The routing provider returned an invalid route duration.")

    normalized_coordinates = []
    for point in coordinates:
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            raise ProviderError("The routing provider returned invalid route coordinates.")
        try:
            lon, lat = float(point[0]), float(point[1])
        except (TypeError, ValueError, OverflowError) as exc:
            raise ProviderError("The routing provider returned invalid route coordinates.") from exc
        if not (math.isfinite(lon) and math.isfinite(lat)
                and -180 <= lon <= 180 and -90 <= lat <= 90):
            raise ProviderError("The routing provider returned out-of-range route coordinates.")
        normalized_coordinates.append([lon, lat])
    return {"coordinates": normalized_coordinates, "distance_meters": distance_m,
            "duration_seconds": duration_s}


def find_fuel_places_along_route(coordinates: list[list[float]], corridor_miles: float,
                                  *, limit: int = 500, max_pages: int = 2) -> dict:
    """Find fuel POIs along a route with bounded, offset-based pagination.

    Geoapify permits up to 500 places per page and supports ``offset`` for POST requests.
    We fetch at most two pages (1,000 raw features) to improve coverage without allowing
    an unexpectedly dense route to trigger an unbounded number of provider calls.
    """
    api_key = settings.GEOAPIFY_API_KEY
    if not api_key:
        raise ProviderError("GEOAPIFY_API_KEY is not configured on the server.",
                            status_code=503, code="places_not_configured")
    if not isinstance(coordinates, list) or len(coordinates) < 2:
        raise ProviderError("The route has insufficient geometry for fuel-station search.",
                            code="invalid_route_geometry")
    try:
        buffer_m = float(corridor_miles) * 1609.344
        page_limit = max(1, min(500, int(limit)))
        page_count_limit = max(1, min(2, int(max_pages)))
    except (TypeError, ValueError, OverflowError) as exc:
        raise ProviderError("The fuel-station search settings are invalid.",
                            code="invalid_places_request") from exc
    if not math.isfinite(buffer_m) or not (1 < buffer_m <= 100_000):
        raise ProviderError("The fuel-station search corridor is outside provider limits.",
                            code="invalid_places_corridor")

    # Geoapify accepts up to 10,000 source positions and 102,400 bytes of geometry.
    # Keep requests bounded for long cross-country routes while retaining endpoints.
    max_positions = 2_000
    stride = max(1, math.ceil(len(coordinates) / max_positions))
    selected = coordinates[::stride]
    if selected[-1] != coordinates[-1]:
        selected.append(coordinates[-1])
    if len(selected) < 2:
        raise ProviderError("The route has insufficient geometry for fuel-station search.",
                            code="invalid_route_geometry")

    normalized = []
    for point in selected:
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            raise ProviderError("The route contains invalid coordinates.", code="invalid_route_geometry")
        try:
            lon, lat = float(point[0]), float(point[1])
        except (TypeError, ValueError, OverflowError) as exc:
            raise ProviderError("The route contains invalid coordinates.",
                                code="invalid_route_geometry") from exc
        if not (math.isfinite(lon) and math.isfinite(lat)
                and -180 <= lon <= 180 and -90 <= lat <= 90):
            raise ProviderError("The route contains out-of-range coordinates.",
                                code="invalid_route_geometry")
        normalized.append([lon, lat])

    geometry = {"type": "LineString", "coordinates": normalized}
    if len(json.dumps(geometry, separators=(",", ":")).encode("utf-8")) > 95_000:
        # A second conservative reduction protects the documented 102,400-byte limit.
        step = max(2, math.ceil(len(normalized) / 1_200))
        normalized = normalized[::step]
        if normalized[-1] != geometry["coordinates"][-1]:
            normalized.append(geometry["coordinates"][-1])
        geometry = {"type": "LineString", "coordinates": normalized}

    url = "https://api.geoapify.com/v2/places"
    base_body = {
        "categories": ["service.vehicle.fuel"],
        "filter": {
            "type": "polyline",
            "geometry": geometry,
            "buffer": round(buffer_m),
        },
        "limit": page_limit,
        "lang": "en",
    }

    raw_features: list[dict] = []
    pages_fetched = 0
    pagination_incomplete = False
    search_truncated = False
    for page_index in range(page_count_limit):
        body = {**base_body, "offset": page_index * page_limit}
        try:
            data = _request_json(
                url,
                method="POST",
                body=body,
                headers={"Accept": "application/geo+json, application/json",
                         "x-api-key": api_key,
                         "User-Agent": "SpotterFuelPlanner/1.0"},
                timeout=20.0,
                attempts=2,
            )
        except ProviderError:
            # Once page one is available, a failure on page two should not discard the
            # usable partial result. Surface the incomplete search in the API response.
            if pages_fetched:
                pagination_incomplete = True
                search_truncated = True
                break
            raise

        features = data.get("features", []) if isinstance(data, dict) else []
        if not isinstance(features, list):
            if pages_fetched:
                pagination_incomplete = True
                search_truncated = True
                break
            raise ProviderError("Geoapify returned an invalid Places response.",
                                code="invalid_places_response")

        raw_features.extend(feature for feature in features if isinstance(feature, dict))
        pages_fetched += 1
        if len(features) < page_limit:
            break
        if page_index + 1 >= page_count_limit:
            search_truncated = True

    places = []
    seen_places = set()
    for feature in raw_features:
        properties = feature.get("properties") or {}
        geometry_item = feature.get("geometry") or {}
        point = geometry_item.get("coordinates") if isinstance(geometry_item, dict) else None
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            continue
        try:
            lon, lat = float(point[0]), float(point[1])
        except (TypeError, ValueError, OverflowError):
            continue
        if not (math.isfinite(lon) and math.isfinite(lat)
                and -180 <= lon <= 180 and -90 <= lat <= 90):
            continue
        country_code = str(properties.get("country_code") or "").lower()
        if country_code and country_code != "us":
            continue
        place_id = str(properties.get("place_id") or "")[:160]
        name = str(properties.get("name") or "")[:255]
        city = str(properties.get("city") or properties.get("town") or
                    properties.get("village") or properties.get("municipality") or "")[:128]
        state = str(properties.get("state") or "")[:128]
        dedupe_key = place_id or (name.casefold(), city.casefold(), state.casefold(),
                                  round(lat, 6), round(lon, 6))
        if dedupe_key in seen_places:
            continue
        seen_places.add(dedupe_key)
        places.append({
            "place_id": place_id,
            "name": name,
            "formatted": str(properties.get("formatted") or "")[:500],
            "address": str(properties.get("address_line1") or properties.get("formatted") or "")[:255],
            "city": city,
            "state": state,
            "state_code": str(properties.get("state_code") or "")[:16],
            "country_code": country_code,
            "latitude": lat,
            "longitude": lon,
            "categories": properties.get("categories") if isinstance(properties.get("categories"), list) else [],
        })

    return {
        "places": places,
        "raw_count": len(raw_features),
        "truncated": search_truncated,
        "pages_fetched": pages_fetched,
        "pagination_incomplete": pagination_incomplete,
    }
