"""Conservative matching of route-discovered fuel POIs to supplied CSV prices."""
from __future__ import annotations

import re
import unicodedata
from collections import defaultdict

from .models import Station

_STATE_NAMES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR",
    "california": "CA", "colorado": "CO", "connecticut": "CT", "delaware": "DE",
    "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID",
    "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS",
    "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
    "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS",
    "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
    "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK",
    "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC",
    "south dakota": "SD", "tennessee": "TN", "texas": "TX", "utah": "UT",
    "vermont": "VT", "virginia": "VA", "washington": "WA", "west virginia": "WV",
    "wisconsin": "WI", "wyoming": "WY", "district of columbia": "DC",
}
_GENERIC_NAME_TOKENS = {
    "a", "an", "the", "and", "at", "of", "gas", "gasoline", "fuel", "station",
    "truck", "travel", "center", "centers", "centre", "stop", "stops", "plaza",
    "service", "petrol", "convenience", "store", "stores", "mart", "market", "shop",
    "inc", "llc", "corp", "corporation", "company", "co",
}


def _fold(value: str) -> str:
    value = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode()
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def _city_key(value: str) -> str:
    return _fold(value)


def _state_abbreviation(state_code: str, state_name: str) -> str:
    code = str(state_code or "").strip().upper()
    if code:
        # Geoapify commonly returns either "MO" or "US-MO".
        candidate = code.split("-")[-1]
        if len(candidate) == 2 and candidate.isalpha():
            return candidate
    return _STATE_NAMES.get(_fold(state_name), "")


def _brand_tokens(value: str) -> set[str]:
    return {token for token in _fold(value).split()
            if token not in _GENERIC_NAME_TOKENS and len(token) > 1}


def _name_match_score(place_name: str, station_name: str) -> float:
    place_tokens = _brand_tokens(place_name)
    station_tokens = _brand_tokens(station_name)
    if not place_tokens or not station_tokens:
        return 0.0
    if _fold(place_name) == _fold(station_name):
        return 1.0
    common = place_tokens & station_tokens
    # All distinctive POI tokens must occur in the CSV name. This is deliberately
    # conservative: an uncertain match must not inherit an unrelated fuel price.
    return len(common) / len(place_tokens)


def match_places_to_csv_prices(places: list[dict], *, price_policy: str = "min") -> dict:
    """Attach CSV prices only to unique, same-city/state, distinctive-name matches.

    Geoapify supplies POI coordinates; the assessment CSV remains the sole price source.
    Ambiguous and weak matches are intentionally excluded from optimization.
    """
    if price_policy not in {"min", "median"}:
        raise ValueError("price_policy must be 'min' or 'median'")

    field = "price_min" if price_policy == "min" else "price_median"
    stations = Station.objects.filter(is_active=True).only(
        "id", "opis_id", "name", "address", "city", "state", field
    )
    by_city_state: dict[tuple[str, str], list[Station]] = defaultdict(list)
    for station in stations.iterator(chunk_size=1000):
        by_city_state[(_city_key(station.city), station.state.upper())].append(station)

    matched = []
    seen_station_ids = set()
    unmatched = 0
    ambiguous = 0
    for place in places:
        city = _city_key(place.get("city", ""))
        state = _state_abbreviation(place.get("state_code", ""), place.get("state", ""))
        if not city or not state:
            unmatched += 1
            continue
        place_name = str(place.get("name") or "").strip()
        candidates = by_city_state.get((city, state), [])
        if not place_name or not candidates:
            unmatched += 1
            continue

        scored = [( _name_match_score(place_name, station.name), station)
                  for station in candidates]
        scored = [(score, station) for score, station in scored if score >= 0.80]
        if not scored:
            unmatched += 1
            continue
        scored.sort(key=lambda item: (-item[0], item[1].id))
        best_score = scored[0][0]
        best = [station for score, station in scored if abs(score - best_score) < 0.0001]
        if len(best) != 1:
            ambiguous += 1
            continue

        station = best[0]
        if station.id in seen_station_ids:
            continue
        seen_station_ids.add(station.id)
        matched.append({
            "id": station.id,
            "opis_id": station.opis_id,
            "name": station.name,
            "poi_name": place_name,
            "address": station.address or place.get("address", ""),
            "city": station.city,
            "state": station.state,
            "latitude": float(place["latitude"]),
            "longitude": float(place["longitude"]),
            "price": getattr(station, field),
            "price_match_score": round(best_score, 3),
            "price_match_method": "station-name + city + state",
        })

    return {
        "stations": matched,
        "raw_places": len(places),
        "matched_prices": len(matched),
        "unmatched_places": unmatched,
        "ambiguous_places": ambiguous,
    }
