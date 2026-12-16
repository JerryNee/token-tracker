import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import device
from ledger import load_records, merge_records, write_records


def row(tokens=20, model="codex-openai", name="laptop", **kwargs):
    return {**dict(source="codex", model=model, hour_start="2026-07-01T09:00:00.000Z",
                   device=name, input_tokens=tokens, cached_input_tokens=0,
                   cache_creation_input_tokens=0, output_tokens=0, total_tokens=tokens,
                   conversations=1), **kwargs}


class LedgerTest(unittest.TestCase):
    def test_relabel_and_new_turns_across_two_models(self):
        split = [row(10, "alpha"), row(10, "beta")]
        self.assertEqual(merge_records([row()], split), split)
        self.assertEqual(merge_records(split, split), split)
        self.assertEqual(merge_records(split, [row(10, "alpha"), row(18, "beta")]),
                         [row(10, "alpha"), row(18, "beta")])

    def test_preserve_partial_and_expired_history(self):
        old = [row(), row(name="pc", tokens=21)]
        with self.assertWarns(UserWarning):
            self.assertEqual(merge_records(old, [row(8, "other")]), old)
        self.assertEqual(merge_records(old, []), old)
        with self.assertWarns(UserWarning):
            self.assertEqual(merge_records([row(source="claude-code")],
                                           [row(9, source="claude-code")]), [row(source="claude-code")])

    def test_concurrent_devices_and_drift(self):
        a, b = row(), row(15, name="pc")
        self.assertEqual(merge_records([a], [b]), [a, b])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            merge_records([a], [row(name="renamed")])

    def test_legacy_half_hours(self):
        ts = "2026-07-01T09:30:00.000Z"
        ag = row(source="antigravity", hour_start=ts)
        self.assertEqual(merge_records([ag, row(source="claude-code", hour_start=ts)], []), [ag])

    def test_schema_and_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "subdir" / "usage.ndjson"
            self.assertEqual(load_records(path), [])
            write_records(path, [row(10), row(10)])
            for bad in [dict(project="Keep local"), dict(input_tokens=-1), dict(total_tokens=2),
                        dict(conversations=True), dict(hour_start="yesterday")]:
                with self.assertRaises(ValueError):
                    write_records(path, [row(**bad)])
            with self.assertRaisesRegex(ValueError, "Conflicting"):
                write_records(path, [row(10), row(11)])
            self.assertEqual(load_records(path), [row(10)])
            path.write_text("{")
            with self.assertRaises(ValueError):
                load_records(path)


class DeviceTest(unittest.TestCase):
    @patch("device.platform.system", return_value="Darwin")
    def test_persist_only_after_selection(self, _):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test" / "label"
            with patch.object(device, "DEVICE_FILE", path):
                with patch("device.socket.gethostname", return_value="First-MacBook"):
                    first = device.get_device()
                    self.assertFalse(path.exists())
                with patch("device.socket.gethostname", return_value="Another-MacBook"):
                    self.assertNotEqual(first, device.get_device())
                    device.set_device(first)
                    self.assertEqual(device.get_device(), first)
                    self.assertEqual(device.set_device("Studio 2"), "Studio 2")
                    self.assertEqual(device.get_device(), "Studio 2")
                    with self.assertRaises(ValueError):
                        device.set_device("../private")
