"""Django REST API tests with external providers patched at the service boundary."""
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from rest_framework.test import APIClient
from django.test import TestCase


class RoutePlanApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    @patch("planner.views.route_fuel_places_cached")
    @patch("planner.views.route_cached")
    @patch("planner.views.geocode_cached")
    def test_short_us_route_returns_map_and_cost_assumptions(self, geocode, route, places):
        geocode.side_effect = [
            {"latitude": 30.0, "longitude": -97.0, "formatted": "Austin, Texas", "country_code": "us"},
            {"latitude": 31.0, "longitude": -97.0, "formatted": "Waco, Texas", "country_code": "us"},
        ]
        route.return_value = {
            "coordinates": [[-97.0, 30.0], [-97.0, 31.0]],
            "distance_meters": 111000,
            "duration_seconds": 3600,
        }
        places.return_value = {"places": [], "raw_count": 0, "truncated": False}
        response = self.client.post("/api/v1/route-plan/",
                                    {"start": "Austin, TX", "finish": "Waco, TX"},
                                    format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["fuel"]["mpg"], 10)
        self.assertEqual(response.data["fuel"]["tank_capacity_gallons"], 50)
        self.assertEqual(len(response.data["route"]["geometry"]), 2)
        self.assertFalse(response.data["fuel"]["cost_complete"])
        self.assertIsNone(response.data["fuel"]["total_fuel_cost"])
        self.assertEqual(geocode.call_count, 2)
        self.assertEqual(route.call_count, 1)
        self.assertEqual(places.call_count, 1)

    @patch("planner.views.geocode_cached")
    def test_invalid_request_is_rejected_before_provider_calls(self, geocode):
        response = self.client.post("/api/v1/route-plan/", {"start": "A"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["error"]["code"], "validation_error")
        geocode.assert_not_called()

    def test_identical_start_and_destination_is_rejected_without_provider_calls(self):
        with patch("planner.views.geocode_cached") as geocode:
            response = self.client.post(
                "/api/v1/route-plan/",
                {"start": "Austin, TX", "finish": "  AUSTIN, TX "},
                format="json",
            )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["error"]["code"], "same_location")
        geocode.assert_not_called()

    def test_dashboard_hides_results_and_error_panel_on_initial_load(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="results" class="results-section" hidden')
        self.assertContains(response, 'id="error-panel" class="error-panel" role="alert" hidden')
        self.assertContains(response, "dashboard.css?v=20261213-1")
        css = (Path(settings.BASE_DIR) / "planner/static/planner/dashboard.css").read_text(
            encoding="utf-8"
        )
        self.assertIn("[hidden] { display: none !important; }", css)

    def test_health_endpoint_is_available(self):
        response = self.client.get("/api/v1/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "ok")
