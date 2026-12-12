"""Route projection helpers using geodesic segment lengths and local segment projection."""
from __future__ import annotations

from dataclasses import dataclass
from math import atan2, cos, radians, sin, sqrt

MILES_PER_KM = 0.621371192237334
EARTH_RADIUS_KM = 6371.0088


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in miles."""
    p1, p2 = radians(lat1), radians(lat2)
    dp, dl = radians(lat2 - lat1), radians(lon2 - lon1)
    a = sin(dp / 2) ** 2 + cos(p1) * cos(p2) * sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * atan2(sqrt(a), sqrt(max(0.0, 1 - a))) * MILES_PER_KM


@dataclass(frozen=True)
class RouteSegment:
    lon1: float
    lat1: float
    lon2: float
    lat2: float
    start_miles: float
    length_miles: float


def build_segments(coordinates: list[list[float]], authoritative_distance_miles: float | None = None):
    """Build route segments and cumulative distances; optionally scale to provider distance."""
    if len(coordinates) < 2:
        raise ValueError("A route needs at least two coordinates.")
    raw = []
    total = 0.0
    for a, b in zip(coordinates, coordinates[1:]):
        length = haversine_miles(float(a[1]), float(a[0]), float(b[1]), float(b[0]))
        raw.append((float(a[0]), float(a[1]), float(b[0]), float(b[1]), total, length))
        total += length
    scale = (authoritative_distance_miles / total) if (total and authoritative_distance_miles) else 1.0
    return [RouteSegment(x1, y1, x2, y2, start * scale, length * scale)
            for x1, y1, x2, y2, start, length in raw]


def project_point_to_route(latitude: float, longitude: float, segments: list[RouteSegment]):
    """Return (along-route miles, lateral miles) for the closest point on a route polyline."""
    best_distance = float("inf")
    best_along = 0.0
    for segment in segments:
        mean_lat = radians((segment.lat1 + segment.lat2 + latitude) / 3)
        sx = 111.320 * cos(mean_lat)
        sy = 110.574
        ax, ay = segment.lon1 * sx, segment.lat1 * sy
        bx, by = segment.lon2 * sx, segment.lat2 * sy
        px, py = longitude * sx, latitude * sy
        vx, vy = bx - ax, by - ay
        denom = vx * vx + vy * vy
        t = 0.0 if denom == 0 else max(0.0, min(1.0, ((px-ax)*vx+(py-ay)*vy)/denom))
        qx, qy = ax + t * vx, ay + t * vy
        lateral_km = sqrt((px-qx)**2 + (py-qy)**2)
        lateral_miles = lateral_km * MILES_PER_KM
        along = segment.start_miles + t * segment.length_miles
        if lateral_miles < best_distance:
            best_distance, best_along = lateral_miles, along
    return best_along, best_distance


def project_stations(stations, coordinates, route_distance_miles: float, corridor_miles: float):
    """Project already-geocoded station objects/dicts onto a route corridor."""
    segments = build_segments(coordinates, route_distance_miles)
    projected = []
    route_lats = [float(point[1]) for point in coordinates]
    route_lons = [float(point[0]) for point in coordinates]
    min_lat, max_lat = min(route_lats), max(route_lats)
    min_lon, max_lon = min(route_lons), max(route_lons)
    lat_margin = corridor_miles / 68.7
    import math
    worst_cos = max(0.2, math.cos(math.radians(max(abs(min_lat), abs(max_lat)))))
    lon_margin = corridor_miles / (68.7 * worst_cos)
    for station in stations:
        lat = float(station.latitude if hasattr(station, "latitude") else station["latitude"])
        lon = float(station.longitude if hasattr(station, "longitude") else station["longitude"])
        # Cheap bounding-box rejection keeps the precise projection limited to nearby stations.
        if (lat < min_lat - lat_margin or lat > max_lat + lat_margin or
                lon < min_lon - lon_margin or lon > max_lon + lon_margin):
            continue
        along, lateral = project_point_to_route(lat, lon, segments)
        if lateral <= corridor_miles and -0.05 <= along <= route_distance_miles + 0.05:
            if hasattr(station, "selected_price"):
                item = {"id": station.id, "opis_id": station.opis_id, "name": station.name,
                        "address": station.address, "city": station.city, "state": station.state,
                        "price": station.selected_price, "latitude": lat, "longitude": lon}
            else:
                item = dict(station)
            item.update({"along_route_miles": max(0.0, min(route_distance_miles, along)),
                         "lateral_miles": lateral})
            projected.append(item)
    projected.sort(key=lambda x: (x["along_route_miles"], x["price"], x.get("id", 0)))
    return projected
