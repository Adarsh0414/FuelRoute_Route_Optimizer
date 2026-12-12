from unittest.mock import patch

from django.test import TestCase, override_settings

from fuel.models import Station
from fuel.price_matching import match_places_to_csv_prices
from routing.providers import ProviderError, find_fuel_places_along_route


class GeoapifyRoutePlacesTests(TestCase):
    @override_settings(GEOAPIFY_API_KEY="test-geoapify-key")
    @patch("routing.providers._request_json")
    def test_requests_fuel_category_around_geojson_route(self, request_json):
        request_json.return_value = {
            "type": "FeatureCollection",
            "features": [{
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [-97.1, 30.2]},
                "properties": {
                    "name": "Pilot Travel Center #65",
                    "formatted": "Pilot Travel Center #65, Austin, TX, USA",
                    "city": "Austin",
                    "state": "Texas",
                    "state_code": "US-TX",
                    "country_code": "us",
                    "place_id": "place-123",
                    "categories": ["service", "service.vehicle.fuel"],
                },
            }],
        }
        result = find_fuel_places_along_route([[-97.2, 30.1], [-97.1, 30.2]], 8)
        self.assertEqual(result["raw_count"], 1)
        self.assertEqual(result["places"][0]["name"], "Pilot Travel Center #65")
        self.assertEqual(result["places"][0]["latitude"], 30.2)
        args, kwargs = request_json.call_args
        self.assertEqual(args[0], "https://api.geoapify.com/v2/places")
        self.assertEqual(kwargs["method"], "POST")
        self.assertEqual(kwargs["headers"]["x-api-key"], "test-geoapify-key")
        self.assertEqual(kwargs["body"]["categories"], ["service.vehicle.fuel"])
        self.assertEqual(kwargs["body"]["filter"]["type"], "polyline")
        self.assertEqual(kwargs["body"]["filter"]["geometry"]["type"], "LineString")

    @override_settings(GEOAPIFY_API_KEY="")
    def test_requires_geoapify_key(self):
        with self.assertRaises(ProviderError) as raised:
            find_fuel_places_along_route([[-97.2, 30.1], [-97.1, 30.2]], 8)
        self.assertEqual(raised.exception.code, "places_not_configured")

    @override_settings(GEOAPIFY_API_KEY="test-key")
    def test_rejects_invalid_route_geometry(self):
        with self.assertRaises(ProviderError) as raised:
            find_fuel_places_along_route([[-97.2, 30.1]], 8)
        self.assertEqual(raised.exception.code, "invalid_route_geometry")


    @override_settings(GEOAPIFY_API_KEY="test-geoapify-key")
    @patch("routing.providers._request_json")
    def test_fetches_second_page_when_first_page_is_full(self, request_json):
        def feature(place_id, name, lon):
            return {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [lon, 30.2]},
                "properties": {
                    "place_id": place_id,
                    "name": name,
                    "city": "Austin",
                    "state": "Texas",
                    "state_code": "US-TX",
                    "country_code": "us",
                },
            }

        request_json.side_effect = [
            {"features": [feature("p1", "Pilot #1", -97.1),
                          feature("p2", "Shell #2", -97.2)]},
            {"features": [feature("p3", "Love's #3", -97.3)]},
        ]
        result = find_fuel_places_along_route(
            [[-97.2, 30.1], [-97.1, 30.2]], 8, limit=2
        )
        self.assertEqual(request_json.call_count, 2)
        self.assertEqual(request_json.call_args_list[0].kwargs["body"]["offset"], 0)
        self.assertEqual(request_json.call_args_list[1].kwargs["body"]["offset"], 2)
        self.assertEqual(result["raw_count"], 3)
        self.assertEqual(result["pages_fetched"], 2)
        self.assertFalse(result["truncated"])
        self.assertEqual(len(result["places"]), 3)

    @override_settings(GEOAPIFY_API_KEY="test-geoapify-key")
    @patch("routing.providers._request_json")
    def test_marks_search_truncated_when_bounded_second_page_is_full(self, request_json):
        def feature(place_id, lon):
            return {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [lon, 30.2]},
                "properties": {
                    "place_id": place_id,
                    "name": f"Fuel {place_id}",
                    "city": "Austin",
                    "state": "Texas",
                    "state_code": "US-TX",
                    "country_code": "us",
                },
            }

        request_json.side_effect = [
            {"features": [feature("p1", -97.1), feature("p2", -97.2)]},
            {"features": [feature("p3", -97.3), feature("p4", -97.4)]},
        ]
        result = find_fuel_places_along_route(
            [[-97.2, 30.1], [-97.1, 30.2]], 8, limit=2
        )
        self.assertEqual(request_json.call_count, 2)
        self.assertEqual(result["raw_count"], 4)
        self.assertTrue(result["truncated"])
        self.assertFalse(result["pagination_incomplete"])

    @override_settings(GEOAPIFY_API_KEY="test-geoapify-key")
    @patch("routing.providers._request_json")
    def test_second_page_failure_returns_first_page_as_explicit_partial_result(self, request_json):
        request_json.side_effect = [
            {"features": [{
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [-97.1, 30.2]},
                "properties": {"place_id": "p1", "name": "Pilot", "city": "Austin",
                              "state": "Texas", "state_code": "US-TX", "country_code": "us"},
            }, {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [-97.2, 30.2]},
                "properties": {"place_id": "p2", "name": "Shell", "city": "Austin",
                              "state": "Texas", "state_code": "US-TX", "country_code": "us"},
            }]},
            ProviderError("temporary provider failure"),
        ]
        result = find_fuel_places_along_route(
            [[-97.2, 30.1], [-97.1, 30.2]], 8, limit=2
        )
        self.assertEqual(request_json.call_count, 2)
        self.assertEqual(result["pages_fetched"], 1)
        self.assertTrue(result["truncated"])
        self.assertTrue(result["pagination_incomplete"])
        self.assertEqual(len(result["places"]), 2)


class PlacePriceMatchingTests(TestCase):
    def make_station(self, **overrides):
        values = {
            "station_key": "pilot-austin-65",
            "opis_id": "10001",
            "rack_id": "R1",
            "name": "PILOT TRAVEL CENTERS #65",
            "address": "I-35 EXIT 230",
            "city": "Austin",
            "state": "TX",
            "price_min": "3.19900000",
            "price_median": "3.29900000",
            "selected_price": "3.19900000",
            "price_policy": "min",
        }
        values.update(overrides)
        return Station.objects.create(**values)

    def test_matches_unique_station_by_name_city_and_state(self):
        station = self.make_station()
        result = match_places_to_csv_prices([{
            "name": "Pilot Travel Center #65",
            "city": "Austin",
            "state": "Texas",
            "state_code": "US-TX",
            "latitude": 30.2,
            "longitude": -97.1,
        }], price_policy="min")
        self.assertEqual(result["matched_prices"], 1)
        self.assertEqual(result["stations"][0]["id"], station.id)
        self.assertEqual(str(result["stations"][0]["price"]), "3.19900000")

    def test_does_not_match_wrong_city_or_ambiguous_station(self):
        self.make_station()
        result = match_places_to_csv_prices([{
            "name": "Pilot Travel Center #65",
            "city": "Dallas",
            "state": "Texas",
            "state_code": "US-TX",
            "latitude": 32.7,
            "longitude": -96.8,
        }], price_policy="min")
        self.assertEqual(result["matched_prices"], 0)
        self.assertEqual(result["unmatched_places"], 1)

    def test_ambiguous_same_brand_matches_are_excluded(self):
        self.make_station(station_key="pilot-austin-65a", opis_id="10002")
        self.make_station(station_key="pilot-austin-65b", opis_id="10003")
        result = match_places_to_csv_prices([{
            "name": "Pilot",
            "city": "Austin",
            "state": "Texas",
            "state_code": "US-TX",
            "latitude": 30.2,
            "longitude": -97.1,
        }], price_policy="min")
        self.assertEqual(result["matched_prices"], 0)
        self.assertEqual(result["ambiguous_places"], 1)
