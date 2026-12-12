"""Geospatial tests for miles, projection and corridor filtering."""
from routing.geospatial import build_segments, haversine_miles, project_point_to_route


def test_haversine_distance_is_in_miles():
    miles = haversine_miles(0, 0, 0, 1)
    assert 68.5 < miles < 69.8


def test_point_on_route_projects_near_zero_lateral_distance():
    coords = [[-97.0, 30.0], [-96.0, 30.0]]
    segments = build_segments(coords)
    along, lateral = project_point_to_route(30.0, -96.5, segments)
    assert lateral < 0.05
    assert 29 < along < 31


def test_point_off_route_has_positive_lateral_distance():
    coords = [[-97.0, 30.0], [-96.0, 30.0]]
    segments = build_segments(coords)
    _, lateral = project_point_to_route(30.1, -96.5, segments)
    assert lateral > 5
