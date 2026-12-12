"""Pure helpers for normalizing and validating Geoapify batch-geocoding results.

Kept independent of Django so the data-quality rules can be tested without API keys or a database.
"""
from __future__ import annotations

import math
import unicodedata

US_STATE_NAMES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR",
    "california": "CA", "colorado": "CO", "connecticut": "CT", "delaware": "DE",
    "district of columbia": "DC", "florida": "FL", "georgia": "GA", "hawaii": "HI",
    "idaho": "ID", "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS",
    "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
    "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS",
    "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
    "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK",
    "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC",
    "south dakota": "SD", "tennessee": "TN", "texas": "TX", "utah": "UT",
    "vermont": "VT", "virginia": "VA", "washington": "WA", "west virginia": "WV",
    "wisconsin": "WI", "wyoming": "WY",
}


def address_key(address: str, city: str, state: str) -> str:
    """Stable normalized key so stations at the same address share one geocode."""
    parts = [
        " ".join(unicodedata.normalize("NFKC", value).casefold().split())
        for value in (address, city, state)
    ]
    return "|".join(parts)


def first_geocode_result(result):
    """Normalize Geoapify's flat batch item and compatible GeoJSON wrappers."""
    if isinstance(result, dict):
        if result.get("type") == "FeatureCollection":
            features = result.get("features", [])
            return features[0] if features else None
        if result.get("type") == "Feature":
            return result
        if isinstance(result.get("result"), dict):
            return first_geocode_result(result["result"])
        if isinstance(result.get("features"), list):
            return result["features"][0] if result["features"] else None
        # The documented Batch Geocoding API returns a flat result object with lon/lat.
        if "lon" in result or "lat" in result:
            return result
    if isinstance(result, list) and result:
        return first_geocode_result(result[0])
    return None


def validate_geocode_result(result, expected_state: str):
    """Return (latitude, longitude, status, confidence, reason).

    Only country-verified, matching-state, reasonably precise results are accepted automatically.
    A street-level result is accepted only when Geoapify marks it as a full/exact match with
    high confidence. We intentionally preserve uncertain coordinates for manual review only.
    """
    item = first_geocode_result(result)
    if not item:
        return None, None, "review", 0.0, "no_result"

    if item.get("type") == "Feature":
        properties = item.get("properties", {}) or {}
        geometry = item.get("geometry", {}) or {}
        coordinates = geometry.get("coordinates", [])
        try:
            longitude, latitude = float(coordinates[0]), float(coordinates[1])
        except (TypeError, ValueError, IndexError):
            return None, None, "review", 0.0, "missing_coordinates"
    else:
        properties = item
        try:
            longitude, latitude = float(properties["lon"]), float(properties["lat"])
        except (KeyError, TypeError, ValueError):
            return None, None, "review", 0.0, "missing_coordinates"

    country_code = str(properties.get("country_code", "")).lower()
    returned_state = str(properties.get("state_code") or "").upper()
    state_from_name = US_STATE_NAMES.get(str(properties.get("state", "")).casefold(), "")
    resolved_state = returned_state or state_from_name
    if country_code != "us":
        return None, None, "review", 0.0, "not_us"
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return None, None, "review", 0.0, "invalid_coordinates"
    if resolved_state and resolved_state != expected_state.upper():
        return None, None, "review", 0.0, "state_mismatch"
    if not resolved_state:
        return latitude, longitude, "review", 0.0, "state_not_verified"

    rank = properties.get("rank", {}) or {}
    if not isinstance(rank, dict):
        return latitude, longitude, "review", 0.0, "invalid_rank_metadata"
    try:
        confidence = float(rank.get("confidence", 0.0) or 0.0)
    except (TypeError, ValueError, OverflowError):
        return latitude, longitude, "review", 0.0, "invalid_rank_metadata"
    if not math.isfinite(confidence) or not 0.0 <= confidence <= 1.0:
        return latitude, longitude, "review", 0.0, "invalid_rank_metadata"

    result_type = str(properties.get("result_type", "")).lower()
    match_type = str(rank.get("match_type", "")).lower()
    precise_types = {"building", "amenity", "street"}
    if result_type not in precise_types or confidence < 0.75:
        return latitude, longitude, "review", confidence, "low_precision_or_confidence"
    if result_type == "street" and (
        confidence < 0.90 or match_type not in {"full_match", "exact"}
    ):
        return latitude, longitude, "review", confidence, "street_level_match_needs_review"
    return latitude, longitude, "accepted", confidence, ""


def batch_result_items(response):
    """Geoapify's completed JSON batch response is a top-level array."""
    if isinstance(response, list):
        return response
    if isinstance(response, dict) and isinstance(response.get("results"), list):
        return response["results"]
    return []
