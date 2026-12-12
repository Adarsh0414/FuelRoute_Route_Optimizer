"""Verify the configured Geoapify and HeiGIT APIs with one real US route.

Run after setting GEOAPIFY_API_KEY and ORS_API_KEY in .env:
    python scripts/live_provider_smoke.py --start "Austin, TX" --finish "Dallas, TX"

This intentionally prints route metadata only; it never prints API keys.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from routing.providers import ProviderError, geocode_us_address, get_driving_route  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="Austin, TX", help="Starting US location")
    parser.add_argument("--finish", default="Dallas, TX", help="Destination US location")
    args = parser.parse_args()

    missing = [name for name, value in (
        ("GEOAPIFY_API_KEY", settings.GEOAPIFY_API_KEY),
        ("ORS_API_KEY", settings.ORS_API_KEY),
    ) if not value]
    if missing:
        print("Missing .env settings: " + ", ".join(missing), file=sys.stderr)
        return 2

    try:
        start = geocode_us_address(args.start)
        finish = geocode_us_address(args.finish)
        route = get_driving_route(start, finish)
    except ProviderError as exc:
        print(f"Live provider check failed [{exc.code}]: {exc}", file=sys.stderr)
        return 1

    miles = route["distance_meters"] / 1609.344
    minutes = route["duration_seconds"] / 60
    print("LIVE PROVIDER CHECK PASSED")
    print(f"Start: {start['formatted']} (US)")
    print(f"Finish: {finish['formatted']} (US)")
    print(f"Driving distance: {miles:,.1f} miles")
    print(f"Estimated duration: {minutes:,.1f} minutes")
    print(f"Route geometry points: {len(route['coordinates']):,}")
    print("Provider requests: 2 geocoding + 1 route; API keys were not displayed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
