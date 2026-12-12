"""Cost-conscious route fuel planning under a full-tank, fixed-range model.

The ordered cheapest-reachable look-ahead is the classic gas-station greedy strategy for a
linear fuel-consumption model: buy only enough to reach the next lower-priced reachable station;
when none is reachable on a full tank, fill the current station's tank. Station detours are
approximated by the projected lateral distance to/from the route corridor.
"""
from __future__ import annotations

from decimal import Decimal, ROUND_CEILING

GALLON = Decimal("1")
MILES_PER_GALLON = Decimal("10")
TANK_GALLONS = Decimal("50")
MAX_RANGE_MILES = Decimal("500")
GALLON_QUANTUM = Decimal("0.001")


class FuelPlanError(Exception):
    """The supplied station set cannot produce a feasible refuelling plan."""


def _decimal(value) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _ceil_gallons(value: Decimal) -> Decimal:
    """Round fuel purchases upward to 0.001 gal so rounding cannot break the range limit."""
    if value <= 0:
        return Decimal("0.000")
    return value.quantize(GALLON_QUANTUM, rounding=ROUND_CEILING)


def _leg_miles(current: dict, target: dict) -> float:
    """Approximate drive via the route: route mileage plus each endpoint's lateral offset."""
    route_delta = max(0.0, float(target["along_route_miles"]) - float(current["along_route_miles"]))
    return route_delta + float(current.get("lateral_miles", 0.0)) + float(target.get("lateral_miles", 0.0))


def optimize_fuel_plan(
    *,
    route_distance_miles: float,
    stations: list[dict],
    initial_fuel_price: Decimal | None,
    mpg: Decimal = MILES_PER_GALLON,
    tank_gallons: Decimal = TANK_GALLONS,
) -> dict:
    """Return a deterministic fuel plan.

    The vehicle leaves the route origin with a full 50-gallon tank. If the starting fill price
    is unknown, the initial tank cost is explicitly excluded and the returned cost is partial.
    ``stations`` must be projected and include ``along_route_miles``, ``lateral_miles`` and
    ``price``. No external services are called by this function.
    """
    distance_total = float(route_distance_miles)
    if distance_total <= 0:
        raise FuelPlanError("The route distance must be positive.")
    mpg = _decimal(mpg)
    tank_gallons = _decimal(tank_gallons)
    if mpg <= 0 or tank_gallons <= 0:
        raise FuelPlanError("Fuel capacity and mileage must be positive.")

    ordered = []
    for item in stations:
        station = dict(item)
        station["price"] = _decimal(station["price"])
        station["along_route_miles"] = float(station["along_route_miles"])
        station["lateral_miles"] = float(station.get("lateral_miles", 0.0))
        if station["price"] > 0 and 0 <= station["along_route_miles"] <= distance_total:
            ordered.append(station)
    ordered.sort(key=lambda x: (x["along_route_miles"], x["price"], str(x.get("id", ""))))

    if not ordered and distance_total > float(tank_gallons * mpg):
        raise FuelPlanError("No geocoded fuel stations are available along this route.")

    origin = {"name": "Route origin", "along_route_miles": 0.0, "lateral_miles": 0.0}
    current = origin
    current_station = None
    current_price = _decimal(initial_fuel_price) if initial_fuel_price is not None else None
    fuel = tank_gallons
    cursor = 0
    purchases: list[dict] = []
    waypoints: list[dict] = []
    enroute_cost = Decimal("0")
    traveled_miles = 0.0
    iterations = 0

    while True:
        iterations += 1
        if iterations > len(ordered) + 5:
            raise FuelPlanError("The optimizer could not converge to a valid stop sequence.")

        direct_to_destination = max(
            0.0, distance_total - float(current["along_route_miles"])
        ) + float(current.get("lateral_miles", 0.0))
        if direct_to_destination <= float(fuel * mpg) + 1e-7:
            traveled_miles += direct_to_destination
            fuel -= _decimal(direct_to_destination) / mpg
            break

        # Stations reachable after filling at the current node (range constraint).
        reachable_full = []
        for idx in range(cursor, len(ordered)):
            candidate = ordered[idx]
            if candidate["along_route_miles"] <= float(current["along_route_miles"]) + 1e-5:
                continue
            leg = _leg_miles(current, candidate)
            if leg <= float(tank_gallons * mpg) + 1e-7:
                reachable_full.append((idx, candidate, leg))

        target_entry = None
        if current_price is None:
            # With no source price for the pre-trip tank, choose the lowest-priced station
            # reachable on the fuel already onboard. Its initial fill remains unpriced.
            reachable_now = [entry for entry in reachable_full
                             if entry[2] <= float(fuel * mpg) + 1e-7]
            if reachable_now:
                target_entry = min(reachable_now,
                                   key=lambda e: (e[1]["price"], e[2], e[1].get("id", 0)))
            elif reachable_full:
                target_entry = max(reachable_full,
                                  key=lambda e: (e[1]["along_route_miles"], -float(e[1]["price"])))
        else:
            # First lower-priced station within a full tank, in route order.
            target_entry = next((entry for entry in reachable_full
                                 if entry[1]["price"] < current_price), None)

        if target_entry is not None:
            idx, target, leg_miles = target_entry
            required = _ceil_gallons(_decimal(leg_miles) / mpg)
            buy = max(Decimal("0"), required - fuel)
            if buy > 0:
                if current_station is None:
                    # At origin the vehicle is already modelled as full; no second purchase is
                    # invented. If a full tank cannot reach this target, it is infeasible.
                    raise FuelPlanError("The next cost-effective station is beyond the starting tank range.")
                if buy > tank_gallons - fuel + Decimal("0.000001"):
                    raise FuelPlanError("The next station cannot be reached within tank capacity.")
                buy = min(buy, tank_gallons - fuel)
                unit_price = _decimal(current_station["price"])
                cost = buy * unit_price
                fuel += buy
                enroute_cost += cost
                purchase = _purchase_payload(current_station, buy, unit_price, cost,
                                             reason="Reach the next lower-priced station")
                purchases.append(purchase)
            actual_leg = leg_miles
            fuel -= _decimal(actual_leg) / mpg
            if fuel < Decimal("-0.000001"):
                raise FuelPlanError("The calculated route exceeds the vehicle's available range.")
            traveled_miles += actual_leg
            waypoint = _station_payload(target, purchased=False)
            waypoints.append(waypoint)
            current = target
            current_station = target
            current_price = _decimal(target["price"])
            cursor = idx + 1
            continue

        # If the destination is within one full tank from this station, buy only the amount
        # needed to finish rather than filling the tank unnecessarily.
        destination_after_current = max(
            0.0, distance_total - float(current["along_route_miles"])
        ) + float(current.get("lateral_miles", 0.0))
        if destination_after_current <= float(tank_gallons * mpg) + 1e-7 and current_station is not None:
            required_to_finish = _ceil_gallons(_decimal(destination_after_current) / mpg)
            buy = max(Decimal("0"), required_to_finish - fuel)
            if buy > 0:
                unit_price = _decimal(current_station["price"])
                cost = buy * unit_price
                fuel += buy
                enroute_cost += cost
                purchases.append(_purchase_payload(current_station, buy, unit_price, cost,
                                                   reason="Fuel needed to reach the destination"))
            traveled_miles += destination_after_current
            fuel -= _decimal(destination_after_current) / mpg
            break

        # No lower-priced station is reachable even after filling. Fill here, then move to the
        # furthest available station within 500 miles to avoid an unnecessary extra stop.
        if current_station is not None and fuel < tank_gallons:
            buy = tank_gallons - fuel
            unit_price = _decimal(current_station["price"])
            cost = buy * unit_price
            fuel = tank_gallons
            enroute_cost += cost
            purchases.append(_purchase_payload(current_station, buy, unit_price, cost,
                                               reason="No lower-priced station within 500 miles"))

        reachable_after_fill = [entry for entry in reachable_full
                                if entry[2] <= float(tank_gallons * mpg) + 1e-7]
        if not reachable_after_fill:
            raise FuelPlanError(
                "No fuel station can be reached within 500 miles, and the destination is farther away."
            )
        idx, target, leg_miles = max(
            reachable_after_fill,
            key=lambda e: (e[1]["along_route_miles"], -float(e[1]["price"]), -e[2]),
        )
        required = _ceil_gallons(_decimal(leg_miles) / mpg)
        if required > fuel:
            raise FuelPlanError("The selected station cannot be reached with the available fuel.")
        fuel -= _decimal(leg_miles) / mpg
        traveled_miles += leg_miles
        waypoints.append(_station_payload(target, purchased=False))
        current = target
        current_station = target
        current_price = _decimal(target["price"])
        cursor = idx + 1

    if fuel < Decimal("-0.000001") or fuel > tank_gallons + Decimal("0.000001"):
        raise FuelPlanError("Fuel balance invariant failed.")

    consumed = _decimal(traveled_miles) / mpg
    initial_cost = None
    if initial_fuel_price is not None:
        initial_cost = tank_gallons * _decimal(initial_fuel_price)
    total_cost = (initial_cost or Decimal("0")) + enroute_cost
    return {
        "initial_fuel_gallons": tank_gallons,
        "initial_fuel_price_per_gallon": _decimal(initial_fuel_price) if initial_fuel_price is not None else None,
        "initial_fuel_cost": initial_cost,
        "initial_fuel_cost_included": initial_cost is not None,
        "fuel_stops": purchases,
        "waypoints": waypoints,
        "enroute_fuel_cost": enroute_cost,
        "total_fuel_cost": total_cost if initial_cost is not None else None,
        "known_fuel_cost": total_cost,
        "cost_complete": initial_cost is not None,
        "distance_with_estimated_detours_miles": traveled_miles,
        "route_distance_miles": distance_total,
        "estimated_detour_miles": max(0.0, traveled_miles - distance_total),
        "fuel_consumed_gallons": consumed,
        "fuel_purchased_enroute_gallons": sum((p["gallons"] for p in purchases), Decimal("0")),
        "fuel_left_on_arrival_gallons": max(Decimal("0"), fuel),
        "mpg": mpg,
        "tank_capacity_gallons": tank_gallons,
        "max_range_miles": tank_gallons * mpg,
    }


def _station_payload(station: dict, *, purchased: bool) -> dict:
    """Copy only public station fields into a plan response."""
    return {"station_id": station.get("id"), "opis_id": station.get("opis_id"),
            "name": station.get("name", "Fuel station"), "address": station.get("address", ""),
            "city": station.get("city", ""), "state": station.get("state", ""),
            "latitude": float(station["latitude"]), "longitude": float(station["longitude"]),
            "price_per_gallon": _decimal(station["price"]),
            "along_route_miles": float(station["along_route_miles"]),
            "lateral_miles": float(station.get("lateral_miles", 0.0)),
            "purchased_fuel": purchased}


def _purchase_payload(station: dict, gallons: Decimal, unit_price: Decimal,
                      cost: Decimal, *, reason: str) -> dict:
    """Build one refuelling receipt."""
    result = _station_payload(station, purchased=True)
    result.update({"gallons": gallons, "unit_price": unit_price, "cost": cost, "reason": reason})
    return result
