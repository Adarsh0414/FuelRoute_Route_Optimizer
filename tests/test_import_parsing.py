from decimal import Decimal

from django.test import SimpleTestCase

from fuel.importer import (
    CsvFormatError,
    group_into_stations,
    make_station_key,
    normalize_text,
    parse_fuel_csv,
)

from .helpers import HEADER, row, write_csv


class HeaderTests(SimpleTestCase):
    def test_valid_file_parses(self):
        rows, report = parse_fuel_csv(write_csv([row(), row(opis_id="2", address="I-10")]))
        self.assertEqual(report.rows_read, 2)
        self.assertEqual(report.rows_kept, 2)
        self.assertEqual(rows[0].price, Decimal("3.50000000"))
        self.assertEqual(rows[0].line_number, 2)

    def test_missing_column_rejected(self):
        path = write_csv([["1", "A", "B", "C", "TX", "1"]], header=HEADER[:-1])
        with self.assertRaisesMessage(CsvFormatError, "missing columns"):
            parse_fuel_csv(path)

    def test_unexpected_column_rejected(self):
        path = write_csv([row() + ["x"]], header=[*HEADER, "Extra"])
        with self.assertRaisesMessage(CsvFormatError, "unexpected columns"):
            parse_fuel_csv(path)

    def test_empty_file_rejected(self):
        path = write_csv([], header=[])
        path.write_text("")
        with self.assertRaises(CsvFormatError):
            parse_fuel_csv(path)

    def test_header_only_gives_warning(self):
        rows, report = parse_fuel_csv(write_csv([]))
        self.assertEqual(rows, [])
        self.assertTrue(report.warnings)

    def test_bom_is_handled(self):
        path = write_csv([row()])
        path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
        rows, _ = parse_fuel_csv(path)
        self.assertEqual(len(rows), 1)


class PriceValidationTests(SimpleTestCase):
    def check_invalid(self, price, reason):
        rows, report = parse_fuel_csv(write_csv([row(price=price)]))
        self.assertEqual(rows, [])
        self.assertEqual(report.rows_invalid, 1)
        self.assertIn(reason, report.invalid_reasons)

    def test_not_a_number(self):
        self.check_invalid("abc", "price_not_a_number")

    def test_zero(self):
        self.check_invalid("0", "price_not_positive")

    def test_negative(self):
        self.check_invalid("-2.5", "price_not_positive")

    def test_nan_and_infinity(self):
        self.check_invalid("NaN", "price_not_finite")
        self.check_invalid("Infinity", "price_not_finite")

    def test_blank_price(self):
        _, report = parse_fuel_csv(write_csv([row(price="")]))
        self.assertEqual(report.rows_invalid, 1)
        self.assertTrue(any(k.startswith("missing_value") for k in report.invalid_reasons))

    def test_blank_city_rejected(self):
        _, report = parse_fuel_csv(write_csv([row(city="")]))
        self.assertEqual(report.rows_invalid, 1)

    def test_odd_price_kept_with_warning(self):
        rows, report = parse_fuel_csv(write_csv([row(price="45")]))
        self.assertEqual(len(rows), 1)
        self.assertTrue(report.warnings)

    def test_bad_rows_do_not_block_good_rows(self):
        rows, report = parse_fuel_csv(write_csv([row(price="x"), row(opis_id="2")]))
        self.assertEqual(len(rows), 1)
        self.assertEqual(report.rows_invalid, 1)


class FilteringTests(SimpleTestCase):
    def test_exact_duplicates_removed(self):
        rows, report = parse_fuel_csv(write_csv([row(), row(), row(name="OTHER NAME")]))
        self.assertEqual(report.rows_exact_duplicates, 1)
        self.assertEqual(len(rows), 2)

    def test_canadian_rows_excluded_with_reason(self):
        rows, report = parse_fuel_csv(write_csv([row(state="ON"), row(state="BC"), row()]))
        self.assertEqual(len(rows), 1)
        self.assertEqual(report.rows_non_us, 2)
        self.assertEqual(report.excluded_reasons["canadian_province"], 2)

    def test_unknown_two_letter_code_is_not_assumed_us(self):
        rows, report = parse_fuel_csv(write_csv([row(state="ZZ")]))
        self.assertEqual(rows, [])
        self.assertEqual(report.excluded_reasons["not_a_us_state"], 1)

    def test_lowercase_state_normalized(self):
        rows, _ = parse_fuel_csv(write_csv([row(state="tx")]))
        self.assertEqual(rows[0].state, "TX")

    def test_every_row_lands_in_exactly_one_bucket(self):
        rows, r = parse_fuel_csv(
            write_csv([row(), row(), row(state="ON"), row(price="-1"), row(opis_id="9")])
        )
        self.assertEqual(
            r.rows_read, r.rows_invalid + r.rows_exact_duplicates + r.rows_non_us + r.rows_kept
        )
        self.assertEqual(r.rows_kept, len(rows))


class GroupingTests(SimpleTestCase):
    def stations(self, rows, policy="min"):
        parsed, _ = parse_fuel_csv(write_csv(rows))
        return group_into_stations(parsed, policy)

    def test_same_id_different_location_is_not_merged(self):
        result = self.stations(
            [row(address="I-40, EXIT 1"), row(address="I-10, EXIT 9", city="Phoenix", state="AZ")]
        )
        self.assertEqual(len(result), 2)

    def test_same_station_different_names_and_prices_merged(self):
        result = self.stations(
            [row(name="PILOT TRAVEL CENTER #1", price="3.9"), row(name="PILOT #1", price="3.5")]
        )
        self.assertEqual(len(result), 1)
        station = result[0]
        self.assertEqual(station.record_count, 2)
        self.assertEqual(station.distinct_price_count, 2)
        self.assertEqual(station.selected_price, Decimal("3.50000000"))

    def test_min_vs_median_policy(self):
        rows = [row(price="3.0"), row(name="B", price="3.4"), row(name="C", price="4.0")]
        self.assertEqual(self.stations(rows, "min")[0].selected_price, Decimal("3.00000000"))
        self.assertEqual(self.stations(rows, "median")[0].selected_price, Decimal("3.40000000"))
        self.assertEqual(self.stations(rows, "min")[0].price_median, Decimal("3.40000000"))

    def test_matching_ignores_case_and_spacing(self):
        result = self.stations(
            [row(address="I-40,  Exit 1"), row(name="X", address="i-40, exit 1", city="AMARILLO")]
        )
        self.assertEqual(len(result), 1)

    def test_output_is_deterministic(self):
        rows = [row(opis_id="5"), row(opis_id="2", address="Z"), row(opis_id="9", address="A")]
        a = [s.station_key for s in self.stations(rows)]
        b = [s.station_key for s in self.stations(list(reversed(rows)))]
        self.assertEqual(a, b)

    def test_display_name_tie_break_is_deterministic(self):
        a = self.stations([row(name="AAA"), row(name="BBBB")])[0].name
        b = self.stations([row(name="BBBB"), row(name="AAA")])[0].name
        self.assertEqual(a, b)
        self.assertEqual(a, "BBBB")  # tie on count -> longer name wins

    def test_key_helpers(self):
        self.assertEqual(normalize_text("  I-40,   EXIT 1 "), "i-40, exit 1")
        self.assertIn("|tx", make_station_key("1", "2", "Addr", "City", "tx").lower())
