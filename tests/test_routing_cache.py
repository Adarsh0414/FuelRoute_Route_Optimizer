"""Cache keys are hashed and repeated calls are served locally."""
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase

from routing.services import geocode_cached, route_cached


class RoutingCacheTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    @patch("routing.services.geocode_us_address")
    def test_geocode_cache_avoids_second_provider_call(self, provider):
        provider.return_value = {"latitude": 30.0, "longitude": -97.0, "formatted": "Austin"}
        self.assertEqual(geocode_cached("Austin, TX"), geocode_cached("Austin, TX"))
        self.assertEqual(provider.call_count, 1)

    @patch("routing.services.get_driving_route")
    def test_route_cache_avoids_second_provider_call(self, provider):
        result = {"coordinates": [[-97, 30], [-96, 31]], "distance_meters": 1000,
                  "duration_seconds": 100}
        provider.return_value = result
        start = {"latitude": 30.0, "longitude": -97.0}
        finish = {"latitude": 31.0, "longitude": -96.0}
        self.assertEqual(route_cached(start, finish), route_cached(start, finish))
        self.assertEqual(provider.call_count, 1)
