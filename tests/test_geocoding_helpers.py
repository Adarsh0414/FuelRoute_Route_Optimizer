"""Offline tests for Geoapify batch result normalization and quality checks."""
from fuel.geocoding import address_key, batch_result_items, first_geocode_result, validate_geocode_result


def _geoapify_result(**overrides):
    data = {
        "country_code": "us",
        "state": "Texas",
        "state_code": "TX",
        "lon": -97.7431,
        "lat": 30.2672,
        "result_type": "building",
        "rank": {"confidence": 1.0, "match_type": "full_match"},
    }
    data.update(overrides)
    return data


def test_address_key_normalizes_unicode_and_whitespace():
    assert address_key("  I-35 EXIT 4 ", "Austin", "tx") == address_key(
        "i-35 exit 4", " AUSTIN ", "TX"
    )


def test_geoapify_documented_top_level_array_is_supported():
    items = batch_result_items([_geoapify_result()])
    assert len(items) == 1
    assert first_geocode_result(items[0])["lon"] == -97.7431


def test_flat_batch_geocode_result_is_accepted_for_matching_us_state():
    assert validate_geocode_result(_geoapify_result(), "TX") == (
        30.2672, -97.7431, "accepted", 1.0, ""
    )


def test_wrong_state_is_not_accepted_or_used_as_coordinates():
    latitude, longitude, status, _, reason = validate_geocode_result(
        _geoapify_result(state="Oklahoma", state_code="OK"), "TX"
    )
    assert (latitude, longitude, status, reason) == (None, None, "review", "state_mismatch")


def test_city_level_match_requires_manual_review():
    _, _, status, _, reason = validate_geocode_result(
        _geoapify_result(result_type="city", rank={"confidence": 1.0}), "TX"
    )
    assert status == "review"
    assert reason == "low_precision_or_confidence"


def test_ambiguous_street_result_requires_manual_review():
    _, _, status, _, reason = validate_geocode_result(
        _geoapify_result(result_type="street", rank={"confidence": 0.82, "match_type": "inner_part"}),
        "TX",
    )
    assert status == "review"
    assert reason == "street_level_match_needs_review"


def test_country_filter_is_defensively_checked():
    _, _, status, _, reason = validate_geocode_result(
        _geoapify_result(country_code="ca", state="Ontario", state_code="ON"), "TX"
    )
    assert status == "review"
    assert reason == "not_us"


def test_locality_level_match_requires_manual_review():
    _, _, status, _, reason = validate_geocode_result(
        _geoapify_result(result_type="locality", rank={"confidence": 0.99}), "TX"
    )
    assert status == "review"
    assert reason == "low_precision_or_confidence"


def test_invalid_confidence_metadata_requires_manual_review():
    _, _, status, confidence, reason = validate_geocode_result(
        _geoapify_result(rank={"confidence": "not-a-number"}), "TX"
    )
    assert status == "review"
    assert confidence == 0.0
    assert reason == "invalid_rank_metadata"
