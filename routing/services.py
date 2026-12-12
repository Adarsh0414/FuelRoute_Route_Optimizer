"""Cached provider service layer. Cache keys are hashes, never raw addresses."""
from __future__ import annotations

import hashlib
import json
import re

from django.core.cache import cache

from .providers import geocode_us_address, get_driving_route, find_fuel_places_along_route

GEOCODE_TTL = 60 * 60 * 24 * 7  # one week; in-memory only
ROUTE_TTL = 60 * 60 * 12
PLACES_TTL = 60 * 60 * 6


def _digest(value: object) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def normalize_address(address: str) -> str:
    """Normalize an address for stable caching without retaining the raw input."""
    return re.sub(r"\s+", " ", address).strip().casefold()


def geocode_cached(address: str) -> dict:
    key = "fuelroute:geocode:" + _digest(normalize_address(address))
    cached = cache.get(key)
    if cached is not None:
        return cached
    result = geocode_us_address(address)
    cache.set(key, result, GEOCODE_TTL)
    return result


def route_cached(start: dict, finish: dict) -> dict:
    key_material = {
        "start": [round(start["latitude"], 5), round(start["longitude"], 5)],
        "finish": [round(finish["latitude"], 5), round(finish["longitude"], 5)],
        "profile": "driving-car", "provider": "heigit-ors-geojson-v1",
    }
    key = "fuelroute:route:" + _digest(key_material)
    cached = cache.get(key)
    if cached is not None:
        return cached
    result = get_driving_route(start, finish)
    cache.set(key, result, ROUTE_TTL)
    return result


def route_fuel_places_cached(coordinates: list[list[float]], corridor_miles: float) -> dict:
    """Find and cache fuel POIs for one route geometry and search corridor."""
    key_material = {
        "coordinates": coordinates,
        "corridor_miles": round(float(corridor_miles), 2),
        "category": "service.vehicle.fuel",
        "provider": "geoapify-places-route-v2-offset-pagination",
    }
    key = "fuelroute:places:" + _digest(key_material)
    cached = cache.get(key)
    if cached is not None:
        return cached
    result = find_fuel_places_along_route(coordinates, corridor_miles)
    cache.set(key, result, PLACES_TTL)
    return result
