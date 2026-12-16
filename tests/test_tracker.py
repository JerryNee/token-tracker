import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import tracker
from ledger import write_records
from pricing import Totals, calc_cost, fmt_cost, fmt_tokens, get_price, has_price


def bucket(device="laptop", hour="2026-12-16T00:00:00.000Z", model="gpt-5.5"):
    return dict(source="codex", device=device, model=model, hour_start=hour,
                input_tokens=100, output_tokens=20, cached_input_tokens=300,
                cache_creation_input_tokens=0, total_tokens=420, conversations=5)


class PricingTests(unittest.TestCase):
    def test_alias_and_specific_variant(self):
        self.assertEqual(get_price("claude-opus-4.6", "cache_write"), 6.25)
        self.assertEqual(get_price("gpt-5.4-mini-20260101", "input"), 0.75)
        self.assertAlmostEqual(calc_cost(bucket()), 0.00125)

    def test_effective_date(self):
        model = "gemini-3.8-flash"
        self.assertEqual(get_price(model, "input", "2026-12-31T23:00:00.000Z"), 0.75)
        self.assertEqual(get_price(model, "input", datetime(2027, 1, 1)), 1.50)

    def test_unknown_prices_are_excluded_but_usage_counts(self):
        totals = Totals()
        for model in ("", "gpt", "new-model"):
            self.assertFalse(has_price(model))
            self.assertEqual(calc_cost(bucket(model=model)), 0.0)
        totals.add(bucket(model="new-model"))
        self.assertEqual(totals.estimate, "n/a")
        totals.add(bucket())
        self.assertEqual(totals.unpriced, 420)
        self.assertEqual(totals.tokens, 840)
        self.assertEqual(totals.requests, 10)
        self.assertTrue(totals.estimate.endswith("*"))

    def test_unitemized_usage(self):
        record = dict(bucket(), source="antigravity", total_tokens=456)
        totals = Totals()
        totals.add(record)
        self.assertEqual(totals.tokens, 456)
        self.assertEqual(totals.cost, calc_cost(bucket()))

    def test_display_units(self):
        self.assertEqual(fmt_tokens(999), "999")
        self.assertEqual(fmt_tokens(999_999), "1.00M")
        self.assertEqual(fmt_tokens(15_951_829_191), "15.95B")
        self.assertEqual(fmt_cost(10016.548), "$10,016.55")


class FixedTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 16, 16, tzinfo=tz)


class TrackerTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "usage.ndjson"
        write_records(path, [bucket(), bucket("desktop", "2026-12-15T23:00:00.000Z")])
        for stub in (patch.object(tracker, "DATA_FILE", path),
                     patch.object(tracker, "datetime", FixedTime)):
            stub.start()
            self.addCleanup(stub.stop)

    def run_cli(self, *args):
        with redirect_stdout(io.StringIO()) as output:
            tracker.main(list(args))
        return output.getvalue()

    def test_synced_does_not_read_local_sessions(self):
        with patch.object(tracker, "collect_local") as collect:
            output = self.run_cli("--synced", "--days", "2", "--devices", "--tools")
        collect.assert_not_called()
        self.assertIn("840 tokens", output)
        self.assertIn("10 events", output)
        self.assertIn("codex", output)
        self.assertIn("laptop", output)
        self.assertIn("desktop", output)

    def test_utc_boundary_preserves_inactive_machine_recency(self):
        output = self.run_cli("--synced", "--today")
        self.assertIn("420 tokens", output)
        self.assertIn("5 events", output)
        self.assertRegex(output, r"desktop\s+2026-12-15 23:00\s+0")
        self.assertRegex(output, r"laptop\s+2026-12-16 00:00\s+100")

    def test_device_filter(self):
        output = self.run_cli("--device", "desktop", "--all", "--devices")
        self.assertIn("420 tokens", output)
        self.assertNotIn("laptop", output)
        quiet = self.run_cli("--device", "desktop", "--today")
        self.assertIn("No usage recorded", quiet)
        self.assertIn("2026-12-15 23:00", quiet)

    def test_friendly_device_label(self):
        with patch.object(tracker, "load_records", return_value=[bucket("Jerry-de-ROG")]):
            self.assertIn("420 tokens", self.run_cli("--device", "ROG", "--all"))

    def test_local_projects_do_not_read_synced_data(self):
        local_noon = datetime(2026, 12, 16, 12).astimezone(timezone.utc)
        data = [dict(bucket(hour=local_noon.isoformat()), project="example[1]")]
        with patch.object(tracker, "get_device", return_value="laptop"), \
                patch.object(tracker, "collect_local", return_value=data) as collect, \
                patch.object(tracker, "load_records") as load:
            output = self.run_cli("--projects", "--models", "--today")
        local_midnight = datetime(2026, 12, 16).astimezone(timezone.utc)
        collect.assert_called_once_with("laptop", since=local_midnight)
        load.assert_not_called()
        self.assertIn("example[1]", output)
        self.assertIn("gpt-5.5", output)

    def test_invalid_arguments(self):
        for args in (("--days", "0"), ("--synced", "--projects"), ("--device", "missing")):
            with self.subTest(args=args), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
                self.run_cli(*args)
            self.assertEqual(exc.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
