import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path

import activity
from ledger import write_records
import report


def entry(day, source="codex", device="Notebook", n=10):
    return dict(source=source, model="gpt-5.5", device=device,
                hour_start=f"{day}T08:00:00.000Z", input_tokens=n, output_tokens=2,
                cached_input_tokens=0, cache_creation_input_tokens=0,
                total_tokens=n+2, conversations=1)


class ReportTest(unittest.TestCase):
    def test_only_generated_section_changes(self):
        template = "Intro\n<!-- usage:start -->old<!-- usage:end -->\nCredits"
        rows = [entry("2026-01-01"), entry("2026-01-31", n=20)]
        text = report.generate_readme(rows, template)
        self.assertEqual(text, report.generate_readme(rows[::-1], text))
        self.assertTrue(text.startswith("Intro\n"))
        self.assertTrue(text.endswith("\nCredits"))
        self.assertIn("Notebook used 34 tokens, 22 in the last 30 days. 2 active days.", text)
        with self.assertRaises(ValueError):
            report.generate_readme(rows, "Missing markers")

    def test_escapes_labels_and_counts_provider_total(self):
        row = entry("2026-12-01", source="antigravity", device="A|<x>")
        row.update(model="<invalid>", total_tokens=100)
        text = report.usage_section([row])
        self.assertIn("A|&lt;x&gt;", text)
        self.assertNotIn("<invalid>", text)
        self.assertIn("88 tokens without a category", text)
        self.assertIn("100 tokens in total", text)
        self.assertIn("n/a", text)

    def test_week_boundaries_and_empty_buckets(self):
        rows = [entry("2025-12-28"), entry("2026-01-05")]
        series = activity._weekly(rows)
        self.assertEqual([sum(amounts.values()) for day, amounts in series], [12, 0, 12])
        self.assertEqual(series[0][0].weekday(), 0)
        rows.append(entry("2027-01-01"))
        self.assertEqual(len(activity._weekly(rows)), 52)

    def test_variants_are_deterministic_self_contained_and_aggregate_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text(report.START + report.END, encoding="utf-8")
            path = root / "data" / "usage.ndjson"
            for count in [0, 1, 75]:
                rows = [entry(date(2025, 1, 10) + timedelta(weeks=i),
                              ("codex", "claude-code", "antigravity", "unknown")[i % 4])
                        for i in range(count)]
                write_records(path, rows)
                report.generate(root)
                for name in report.DEVICE_ASSETS:
                    ET.fromstring((root / "assets" / name).read_text(encoding="utf-8"))
                for name in report.ASSETS:
                    svg = (root / "assets" / name).read_text(encoding="utf-8")
                    ET.fromstring(svg)
                    self.assertNotIn("Notebook", svg)
                    self.assertNotIn("<script", svg)
                    self.assertNotIn("href=", svg)
                    self.assertIn(f"{12*count:,} tokens", svg)
                    self.assertEqual(svg, activity.render(
                        rows, "dark" if "dark" in name else "light", "compact" in name))
