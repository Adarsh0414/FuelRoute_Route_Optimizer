from decimal import Decimal

from django.test import SimpleTestCase

from fuel.price_policy import select_price, validate_policy

D = Decimal


class PricePolicyTests(SimpleTestCase):
    def test_min_policy(self):
        self.assertEqual(select_price([D("3.5"), D("3.2"), D("4")], "min"), D("3.20000000"))

    def test_median_odd(self):
        self.assertEqual(select_price([D("3.5"), D("3.2"), D("4")], "median"), D("3.50000000"))

    def test_median_even_is_exact_decimal(self):
        self.assertEqual(select_price([D("3.0"), D("3.5")], "median"), D("3.25000000"))

    def test_single_price(self):
        self.assertEqual(select_price([D("3.999")], "min"), D("3.99900000"))
        self.assertEqual(select_price([D("3.999")], "median"), D("3.99900000"))

    def test_result_is_decimal_never_float(self):
        self.assertIsInstance(select_price([D("3.1"), D("3.2")], "median"), Decimal)

    def test_unknown_policy_rejected(self):
        with self.assertRaises(ValueError):
            validate_policy("average")

    def test_empty_prices_rejected(self):
        with self.assertRaises(ValueError):
            select_price([], "min")
