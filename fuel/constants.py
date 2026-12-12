"""Shared constants for fuel data handling."""

from decimal import Decimal

# Honest wording for the UI/API. The CSV has no price timestamp, so prices are never "live".
DATA_SOURCE_NAME = "supplied assessment CSV"
DATA_SOURCE_LABEL = "Fuel prices from the supplied assessment dataset - timestamp not provided"

# The exact header expected in the supplied file.
EXPECTED_COLUMNS = (
    "OPIS Truckstop ID",
    "Truckstop Name",
    "Address",
    "City",
    "State",
    "Rack ID",
    "Retail Price",
)

# Explicit allowlist of US state codes (50 states + DC). We never guess that "any two letters"
# is a US state: the source also contains Canadian provinces.
US_STATE_CODES = frozenset(
    "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ "
    "NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split()
)

# Canadian province/territory codes seen in the data. Used only to give a clearer exclusion
# reason; any state code not in US_STATE_CODES is excluded either way.
CANADIAN_PROVINCE_CODES = frozenset("AB BC MB NB NL NS NT NU ON PE QC SK YT".split())

# Price storage: 8 decimal places keeps the source values (e.g. 3.00733333) exactly.
PRICE_QUANTUM = Decimal("0.00000001")

# Prices outside this range are kept but produce a warning in the import report.
PRICE_SANITY_RANGE = (Decimal("1"), Decimal("10"))

PRICE_POLICY_MIN = "min"
PRICE_POLICY_MEDIAN = "median"
PRICE_POLICIES = (PRICE_POLICY_MIN, PRICE_POLICY_MEDIAN)
