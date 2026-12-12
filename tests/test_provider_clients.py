"""Provider request/response validation tests; no live keys or external requests."""
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from routing import providers


class ProviderClientTests(SimpleTestCase):
    @override_settings(GEOAPIFY_API_KEY="test-geo-key")
    @patch("routing.providers._request_json")
    def test_geocode_accepts_only_us_results(self, request_json):
        request_json.return_value = {"results": [{"lat": 30.2, "lon": -97.7,
                                                   "country_code": "us", "formatted": "Austin, TX"}]}
        result = providers.geocode_us_address("Austin, TX")
        self.assertEqual(result["country_code"], "us")
        self.assertAlmostEqual(result["latitude"], 30.2)

    @override_settings(GEOAPIFY_API_KEY="test-geo-key")
    @patch("routing.providers._request_json")
    def test_geocode_rejects_non_us_result(self, request_json):
        request_json.return_value = {"results": [{"lat": 43.6, "lon": -79.3,
                                                   "country_code": "ca"}]}
        with self.assertRaises(providers.ProviderError) as caught:
            providers.geocode_us_address("Toronto, Canada")
        self.assertEqual(caught.exception.code, "location_outside_us")

    @override_settings(ORS_API_KEY="test-route-key")
    @patch("routing.providers._request_json")
    def test_route_sends_lon_lat_and_uses_geojson(self, request_json):
        request_json.return_value = {"features": [{
            "geometry": {"type": "LineString", "coordinates": [[-97, 30], [-96, 31]]},
            "properties": {"summary": {"distance": 100000, "duration": 4000}},
        }]}
        result = providers.get_driving_route({"latitude": 30, "longitude": -97},
                                             {"latitude": 31, "longitude": -96})
        args, kwargs = request_json.call_args
        self.assertIn("/directions/driving-car/geojson", args[0])
        self.assertEqual(kwargs["headers"]["Authorization"], "test-route-key")
        self.assertEqual(kwargs["body"]["coordinates"], [[-97.0, 30.0], [-96.0, 31.0]])
        self.assertEqual(len(result["coordinates"]), 2)
