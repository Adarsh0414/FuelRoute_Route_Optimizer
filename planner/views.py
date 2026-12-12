"""REST API and dashboard views for FuelRoute."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from django.conf import settings
from django.shortcuts import render
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView
from rest_framework.decorators import api_view, permission_classes, throttle_classes

from fuel.models import Station
from fuel.price_matching import match_places_to_csv_prices
from optimization.engine import FuelPlanError, optimize_fuel_plan
from routing.geospatial import haversine_miles, project_stations
from routing.providers import ProviderError
from routing.services import (geocode_cached, normalize_address, route_cached,
                               route_fuel_places_cached)

from .serializers import RoutePlanRequestSerializer


def dashboard(request):
    """Serve the single-page planner UI from the same origin as its API."""
    return render(request, "planner/dashboard.html")


def _error(code: str, message: str, http_status: int):
    return Response({"error": {"code": code, "message": message}}, status=http_status)


def _public_station(station: Station, price: Decimal, distance: float | None = None):
    result = {"station_id": station.id, "opis_id": station.opis_id, "name": station.name,
              "address": station.address, "city": station.city, "state": station.state,
              "latitude": station.latitude, "longitude": station.longitude,
              "price_per_gallon": str(price)}
    if distance is not None:
        result["distance_from_start_miles"] = round(distance, 2)
    return result


def _stations_queryset():
    return Station.objects.filter(
        is_active=True,
        geocode_status__in=[Station.GeocodeStatus.ACCEPTED, Station.GeocodeStatus.MANUAL],
        latitude__isnull=False,
        longitude__isnull=False,
    ).only("id", "opis_id", "name", "address", "city", "state", "latitude", "longitude",
            "price_min", "price_median", "selected_price", "geocode_status")


def _find_initial_station(start, radius_miles: float, policy: str, stations):
    """Choose the lowest-priced verified station close to the origin for the initial full tank."""
    candidates = []
    for station in stations:
        distance = haversine_miles(start["latitude"], start["longitude"],
                                   station.latitude, station.longitude)
        if distance <= radius_miles:
            price = station.price_min if policy == "min" else station.price_median
            candidates.append((price, distance, station.id, station))
    if not candidates:
        return None
    price, distance, _, station = min(candidates, key=lambda item: (item[0], item[1], item[2]))
    return station, price, distance


def _find_initial_route_place(start, radius_miles: float, stations):
    """Choose the cheapest CSV-price-matched POI near the trip origin."""
    candidates = []
    for station in stations:
        distance = haversine_miles(start["latitude"], start["longitude"],
                                   station["latitude"], station["longitude"])
        if distance <= radius_miles:
            candidates.append((station["price"], distance, station["id"], station))
    if not candidates:
        return None
    price, distance, _, station = min(candidates, key=lambda item: (item[0], item[1], item[2]))
    return station, price, distance


class HealthView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [AnonRateThrottle]

    def get(self, request):
        geocoded = _stations_queryset().count()
        return Response({"status": "ok", "service": "FuelRoute API", "database": "ok",
                         "geocoded_stations": geocoded,
                         "providers_configured": {
                             "geocoding": bool(settings.GEOAPIFY_API_KEY),
                             "routing": bool(settings.ORS_API_KEY),
                         }})


class RoutePlanView(APIView):
    """Create a fuel plan using two geocodes, one route, and up to two POI pages."""
    permission_classes = [AllowAny]
    throttle_classes = [AnonRateThrottle]

    def post(self, request):
        serializer = RoutePlanRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({"error": {"code": "validation_error",
                                         "message": "Check the supplied route details.",
                                         "fields": serializer.errors}},
                            status=status.HTTP_400_BAD_REQUEST)
        values = serializer.validated_data
        policy = values.get("price_policy") or settings.FUEL_PRICE_POLICY
        if normalize_address(values["start"]) == normalize_address(values["finish"]):
            return _error("same_location", "Start and destination must be different US locations.", 400)
        try:
            # Independent address lookups overlap, reducing uncached request latency.
            with ThreadPoolExecutor(max_workers=2) as pool:
                start_future = pool.submit(geocode_cached, values["start"])
                finish_future = pool.submit(geocode_cached, values["finish"])
                start = start_future.result()
                finish = finish_future.result()
            if haversine_miles(start["latitude"], start["longitude"],
                               finish["latitude"], finish["longitude"]) < 0.01:
                return _error("same_location", "Start and destination resolve to the same location.", 400)
            route = route_cached(start, finish)
        except ProviderError as exc:
            return _error(exc.code, str(exc), exc.status_code)

        route_miles = route["distance_meters"] / 1609.344
        if route_miles <= 0:
            return _error("invalid_route", "The routing provider returned a zero-length route.", 502)

        try:
            # Search fuel POIs only in a corridor around this route. This removes the need
            # to geocode thousands of unrelated US CSV stations in advance.
            place_result = route_fuel_places_cached(
                route["coordinates"], values["corridor_miles"]
            )
            match_result = match_places_to_csv_prices(place_result["places"],
                                                       price_policy=policy)
            station_items = match_result["stations"]

            initial_price = values.get("initial_fuel_price_per_gallon")
            initial_location = None
            initial_station_id = None
            if initial_price is None:
                initial = _find_initial_route_place(
                    start, values["initial_station_radius_miles"], station_items
                )
                if initial:
                    initial_station, initial_price, found_distance = initial
                    initial_station_id = initial_station["id"]
                    initial_location = {
                        "station_id": initial_station["id"],
                        "opis_id": initial_station["opis_id"],
                        "name": initial_station["name"],
                        "address": initial_station["address"],
                        "city": initial_station["city"],
                        "state": initial_station["state"],
                        "latitude": initial_station["latitude"],
                        "longitude": initial_station["longitude"],
                        "price_per_gallon": str(initial_price),
                        "distance_from_start_miles": round(found_distance, 2),
                        "price_source": "matched supplied assessment CSV",
                    }

            enroute_items = [item for item in station_items if item["id"] != initial_station_id]
            projected = project_stations(enroute_items, route["coordinates"], route_miles,
                                         values["corridor_miles"])
            plan = optimize_fuel_plan(route_distance_miles=route_miles, stations=projected,
                                      initial_fuel_price=initial_price)
        except ProviderError as exc:
            return _error(exc.code, str(exc), exc.status_code)
        except FuelPlanError as exc:
            return _error("no_feasible_fuel_plan", str(exc), 422)

        def money(value):
            return None if value is None else f"{value.quantize(Decimal('0.01')):.2f}"

        def gallons(value):
            return f"{value.quantize(Decimal('0.001')):.3f}"

        def unit_price(value):
            return None if value is None else f"{value.quantize(Decimal('0.001')):.3f}"

        formatted_stops = []
        for stop in plan["fuel_stops"]:
            formatted_stops.append({
                **stop,
                "price_per_gallon": unit_price(stop["unit_price"]),
                "gallons": gallons(stop["gallons"]),
                "cost": money(stop["cost"]),
                "unit_price": unit_price(stop["unit_price"]),
            })
        formatted_waypoints = [{**waypoint, "price_per_gallon": unit_price(waypoint["price_per_gallon"])}
                               for waypoint in plan["waypoints"]]
        initial_cost = money(plan["initial_fuel_cost"])
        total_cost = money(plan["total_fuel_cost"])
        known_cost = money(plan["known_fuel_cost"])
        response = {
            "route": {
                "distance_miles": round(route_miles, 2),
                "duration_minutes": round(route["duration_seconds"] / 60, 1),
                "geometry": route["coordinates"],
                "start": {"label": start["formatted"], "latitude": start["latitude"],
                          "longitude": start["longitude"]},
                "finish": {"label": finish["formatted"], "latitude": finish["latitude"],
                           "longitude": finish["longitude"]},
            },
            "fuel": {
                "mpg": 10, "tank_capacity_gallons": 50, "maximum_range_miles": 500,
                "initial_fuel_gallons": "50.000",
                "initial_fuel_price_per_gallon": unit_price(initial_price),
                "initial_fuel_cost": initial_cost,
                "initial_fuel_cost_included": plan["initial_fuel_cost_included"],
                "enroute_fuel_cost": money(plan["enroute_fuel_cost"]),
                "total_fuel_cost": total_cost,
                "known_fuel_cost": known_cost,
                "cost_complete": plan["cost_complete"],
                "fuel_consumed_gallons": gallons(plan["fuel_consumed_gallons"]),
                "fuel_purchased_enroute_gallons": gallons(plan["fuel_purchased_enroute_gallons"]),
                "fuel_left_on_arrival_gallons": gallons(plan["fuel_left_on_arrival_gallons"]),
            },
            "initial_fill_location": initial_location,
            "fuel_stops": formatted_stops,
            "waypoints": formatted_waypoints,
            "summary": {
                "station_candidates_in_corridor": len(projected),
                "fuel_places_returned": place_result["raw_count"],
                "fuel_places_price_matched": match_result["matched_prices"],
                "fuel_places_unmatched": match_result["unmatched_places"],
                "fuel_places_ambiguous": match_result["ambiguous_places"],
                "fuel_places_search_truncated": place_result["truncated"],
                "fuel_places_pages_fetched": place_result.get("pages_fetched", 1),
                "fuel_places_pagination_incomplete": place_result.get("pagination_incomplete", False),
                "fuel_stops_count": len(formatted_stops),
                "route_distance_miles": round(route_miles, 2),
                "distance_with_estimated_detours_miles": round(
                    plan["distance_with_estimated_detours_miles"], 2),
                "estimated_detour_miles": round(plan["estimated_detour_miles"], 2),
                "price_policy": policy,
                "fuel_price_source": "Supplied assessment CSV; no price timestamp provided",
            },
            "assumptions": [
                "The vehicle starts with a full 50-gallon tank.",
                "Fuel economy is fixed at 10 miles per gallon.",
                "Fuel prices are from the supplied assessment CSV and have no timestamp; they are not live prices.",
                "Fuel station coordinates are discovered for this route using Geoapify Places; the full CSV is not bulk-geocoded.",
                "A discovered place receives a fuel price only when its name, city, and state uniquely match a station in the supplied assessment CSV; unmatched or ambiguous places are excluded from price optimization.",
                "The plan is optimized over discovered, uniquely price-matched candidates; external POI coverage and name matching are not guaranteed to include every fuel station or prove a global lowest price.",
                "Geoapify Places is queried with a maximum of two pages of up to 500 results each; a full second page is marked as a truncated search.",
                "The Places API search buffer measures geographic proximity, not driving time. Station access detours are estimated from lateral distance, not separately road-routed.",
                "The displayed route is the base driving route; stop access roads are approximate.",
                "The initial 50-gallon fill is costed only when a route-discovered, uniquely CSV-matched station near the origin or a user-supplied price is available; pre-departure access to that station is not added to route mileage.",
                "If the initial fuel price is unavailable, known_fuel_cost is partial and total_fuel_cost is null.",
            ],
            "provider_calls": {"geocoding": "up to 2 (cached by address)",
                               "routing": "1 (cached by coordinates)",
                               "route_fuel_places": f"{place_result.get('pages_fetched', 1)} (up to 2 pages; cached by route geometry and corridor)"},
        }
        return Response(response, status=status.HTTP_200_OK)


@api_view(["GET"])
@permission_classes([AllowAny])
@throttle_classes([AnonRateThrottle])
def fuel_stations(request):
    """List a small, paginated set of stations for diagnostics; no user journey is stored."""
    state = str(request.query_params.get("state", "")).upper()
    try:
        page = max(1, int(request.query_params.get("page", "1")))
        page_size = min(100, max(1, int(request.query_params.get("page_size", "25"))))
    except ValueError:
        return _error("invalid_pagination", "page and page_size must be integers.", 400)
    queryset = _stations_queryset()
    if state:
        queryset = queryset.filter(state=state)
    total = queryset.count()
    rows = queryset.order_by("state", "city", "name")[((page - 1) * page_size):page * page_size]
    return Response({"count": total, "page": page, "page_size": page_size,
                     "results": [_public_station(s, s.selected_price) for s in rows]})
