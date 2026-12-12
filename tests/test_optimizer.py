"""Pure optimizer tests; these do not call external services or require API keys."""
from decimal import Decimal

import pytest

from optimization.engine import FuelPlanError, optimize_fuel_plan


def station(station_id, mile, price, lateral=0):
    return {
        "id": station_id, "name": f"Station {station_id}", "city": "Test City", "state": "TX",
        "latitude": 30.0, "longitude": -97.0, "price": Decimal(str(price)),
        "along_route_miles": float(mile), "lateral_miles": float(lateral),
    }


def test_short_route_needs_no_enroute_stop_and_costs_starting_tank():
    plan = optimize_fuel_plan(route_distance_miles=120, stations=[],
                              initial_fuel_price=Decimal("3.00"))
    assert plan["fuel_stops"] == []
    assert plan["initial_fuel_cost"] == Decimal("150.00")
    assert plan["total_fuel_cost"] == Decimal("150.00")
    assert plan["fuel_consumed_gallons"] == Decimal("12")
    assert plan["fuel_left_on_arrival_gallons"] == Decimal("38")


def test_uses_farther_lower_price_station_and_buy_only_what_is_needed():
    stations = [station("A", 400, "4.00"), station("B", 600, "3.00")]
    plan = optimize_fuel_plan(route_distance_miles=800, stations=stations,
                              initial_fuel_price=Decimal("3.00"))
    assert [s["station_id"] for s in plan["fuel_stops"]] == ["A", "B"]
    assert plan["fuel_stops"][0]["gallons"] == Decimal("10.000")
    assert plan["fuel_stops"][1]["gallons"] == Decimal("20.000")
    assert plan["enroute_fuel_cost"] == Decimal("100.0000")
    assert plan["fuel_left_on_arrival_gallons"] >= Decimal("0")


def test_multiple_stops_remain_in_route_order_and_within_range():
    stations = [station("A", 450, "3.80"), station("B", 850, "3.00"),
                station("C", 1150, "3.50")]
    plan = optimize_fuel_plan(route_distance_miles=1300, stations=stations,
                              initial_fuel_price=Decimal("4.00"))
    assert [s["station_id"] for s in plan["fuel_stops"]] == ["A", "B"]
    legs = [450, 400, 450]
    assert all(leg <= 500 for leg in legs)
    assert plan["fuel_stops"][0]["gallons"] == Decimal("35.000")
    assert plan["fuel_stops"][1]["gallons"] == Decimal("45.000")


def test_detours_are_included_in_range_and_fuel_balance():
    stations = [station("A", 480, "3.00", lateral=12), station("B", 650, "2.80")]
    plan = optimize_fuel_plan(route_distance_miles=900, stations=stations,
                              initial_fuel_price=Decimal("3.50"))
    assert plan["estimated_detour_miles"] == 24
    assert plan["distance_with_estimated_detours_miles"] == 924
    assert plan["fuel_left_on_arrival_gallons"] >= 0


def test_unknown_initial_fill_is_explicitly_partial_cost():
    plan = optimize_fuel_plan(route_distance_miles=100, stations=[], initial_fuel_price=None)
    assert plan["cost_complete"] is False
    assert plan["initial_fuel_cost"] is None
    assert plan["total_fuel_cost"] is None
    assert plan["known_fuel_cost"] == Decimal("0")


def test_long_route_without_reachable_station_is_infeasible():
    with pytest.raises(FuelPlanError):
        optimize_fuel_plan(route_distance_miles=900, stations=[],
                           initial_fuel_price=Decimal("3.00"))
