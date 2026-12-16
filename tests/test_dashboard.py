import json
import unittest
from collections import Counter

from dashboard import render


def bucket(device, hour, **fields):
    row = dict(source="codex", device=device, model="gpt-5.5", hour_start=hour,
               input_tokens=4, output_tokens=3, cached_input_tokens=5,
               cache_creation_input_tokens=2, total_tokens=16, conversations=7)
    return {**row, **fields}


def rows(html):
    return json.loads(html.split('id="usage">', 1)[1].split("</script>", 1)[0])["rows"]


class DashboardTests(unittest.TestCase):
    def test_device_totals_and_last_activity(self):
        desktop = bucket("Jerry-de-ROG", "2026-05-13T10:00:00.000Z")
        laptop = bucket("Jerrys-MacBook-Pro-403.local", "2026-05-14T01:00:00.000Z")
        data = [desktop, laptop, dict(laptop, hour_start="2026-05-14T01:30:00.000Z"),
                dict(laptop, source="claude-code"), dict(laptop, model="unknown")]
        html = render(data)
        records = rows(html)
        self.assertEqual(len(records), 4)
        self.assertNotIn("Jerrys-MacBook", html)
        totals = Counter()
        for r in records:
            totals[r["device"]] += r["total"]
        self.assertEqual(totals, {"ROG": 16, "MacBook Pro": 64})
        combined = next(r for r in records if r["total"] == 32)
        self.assertEqual(combined["last"], "2026-05-14 01:30")
        for field, value in dict(input=8, output=6, reads=10, writes=4, events=14).items():
            self.assertEqual(combined[field], value)
        self.assertEqual(html, render(data[::-1]))

    def test_no_external_assets_or_private_context(self):
        record = bucket("XR4Empathy", "2026-12-01T00:00:00.000Z",
                        project="/Users/secret", session_id="private-session", model="<script>")
        html = render([record])
        self.assertEqual(rows(html)[0]["model"], "<script>")
        self.assertEqual(html.count("<script>"), 1)
        for text in ("/Users/secret", "private-session", "http://", "https://", "innerHTML"):
            self.assertNotIn(text, html)
        self.assertIn("default-src 'none'", html)
        self.assertIn('role="slider"', html)

    def test_duplicate_labels_and_empty_ledger(self):
        records = rows(render([bucket(name, "2026-12-01T00:00:00.000Z")
                               for name in ("ROG", "Jerry-de-ROG")]))
        self.assertEqual(len({r["device"] for r in records}), 2)
        self.assertEqual(rows(render([])), [])
