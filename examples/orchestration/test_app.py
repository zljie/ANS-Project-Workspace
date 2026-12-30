"""Unit checks deliberately separate from cross-process persistence and actual artifact checks."""
import unittest

from app import date_of_payment, handle, matches, summarize


class UnitTests(unittest.TestCase):
    def test_confirmed(self):
        self.assertEqual(summarize(["confirmed", "confirmed"]), "confirmed")
        self.assertEqual(date_of_payment({"paid_on": "2030-03-02"}), "2030-03-02")

    def test_incomplete(self):
        self.assertEqual(summarize(["confirmed", "unknown"]), "unknown")
        self.assertEqual(date_of_payment({"reminder": "2030-01-01"}), "unknown")

    def test_shape(self):
        self.assertFalse(matches({"items": {"type": "string"}}, [{"rule": "x"}]))

    def test_invalid_operation(self):
        self.assertRaises(ValueError, handle, {"op": "delete"})
