import io
import json
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import collectors


def turn(total, timestamp="2026-07-02T01:35:00-05:00", **parts):
    return {
        "timestamp": timestamp,
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "last_token_usage": parts or {"total_tokens": 30},
                "total_token_usage": {"total_tokens": total},
            },
        },
    }


def meta(session_id, **extra):
    return {"type": "session_meta", "payload": {"id": session_id, **extra}}


def label(model):
    return {"type": "turn_context", "payload": {"model": model}}


def write(path, *events):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(item) + "\n" for item in events), encoding="utf-8")


class CollectorTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.claude = root / "projects"
        self.live = root / "sessions"
        self.archive = root / "archived_sessions"
        self.queue = root / "queue.jsonl"
        patches = patch.multiple(collectors, CLAUDE_DIR=self.claude, CODEX_DIR=self.live,
                                 TT_QUEUE=self.queue)
        patches.start()
        self.addCleanup(patches.stop)

    def test_turn_models_and_exclusive_counts(self):
        write(self.live / "one.jsonl", meta("one", cwd="/private/file"),
              turn(120, input_tokens=100, cached_input_tokens=40, cache_write_input_tokens=20,
                   output_tokens=20, reasoning_output_tokens=5, total_tokens=120),
              label("first"), turn(150),
              {"type": "event_msg", "payload": {"type": "thread_settings_applied",
                                                "thread_settings": {"model": "second"}}},
              turn(180))
        first, second = collectors.collect("desktop")
        self.assertEqual(first, {
            "source": "codex", "model": "first", "hour_start": "2026-07-02T06:00:00.000Z",
            "device": "desktop", "input_tokens": 70, "cached_input_tokens": 40,
            "cache_creation_input_tokens": 20, "output_tokens": 20, "total_tokens": 150,
            "conversations": 2,
        })
        self.assertEqual(second["model"], "second")
        self.assertEqual(second["total_tokens"], 30)
        self.assertEqual(collectors.collect_local("desktop")[0]["project"], "private/file")

    def test_fork_and_resume_replays_do_not_resurface_after_since(self):
        write(self.live / "2026" / "rollout-01.jsonl", meta("one"), label("first"), turn(30))
        copy = turn(30, "2026-07-03T13:00:00Z")
        write(self.archive / "rollout-02.jsonl", meta("one"), label("first"), copy)
        write(self.archive / "rollout-03.jsonl", meta("fork", forked_from_id="one"),
              label("second"), copy, turn(60, "2026-07-03T13:01:00Z"))
        write(self.archive / "rollout-04.jsonl", meta("unrelated"), label("second"), copy)
        rows = collectors.collect("laptop")
        self.assertEqual([r["conversations"] for r in rows], [1, 2])
        cutoff = datetime(2026, 7, 3, tzinfo=timezone.utc)
        self.assertEqual(collectors.collect("laptop", since=cutoff), rows[1:])
        local = collectors.collect_local("laptop", since=cutoff)
        self.assertEqual(sum(r["total_tokens"] for r in local), 60)

    def test_archive_only_missing_cumulative_and_malformed_lines(self):
        write(self.archive / "one.jsonl", None, {"payload": []}, meta("one"),
              {"type": "event_msg", "payload": {"type": "token_count", "info": None}},
              turn(None, input_tokens=8), turn(None, "2026-07-02T06:45:00Z", input_tokens=8),
              turn(50, "invalid"), turn(60, input_tokens=None, output_tokens=-2))
        with (self.archive / "one.jsonl").open("ab") as stream:
            stream.write(b'{"type":"token_count"')
        row, = collectors.collect("laptop")
        self.assertEqual(row["model"], "codex-openai")
        self.assertEqual(row["conversations"], 2)
        self.assertEqual(row["total_tokens"], 16)

    @unittest.skipUnless(collectors._zstd or shutil.which("zstd"), "needs local zstd support")
    def test_archived_compressed_rollout(self):
        self.archive.mkdir()
        path = self.archive / "rollout.jsonl.zst"
        data = (json.dumps(turn(30)) + "\n").encode()
        if collectors._zstd:
            with collectors._zstd.open(path, "wb") as stream:
                stream.write(data)
        else:
            path.write_bytes(subprocess.check_output(["zstd", "-qc"], input=data))
        row, = collectors.collect("desktop")
        self.assertEqual(row["total_tokens"], 30)

    def test_missing_zstd_issues_private_warning_and_keeps_plain_rollouts(self):
        write(self.live / "private.jsonl.zst", turn(30))
        write(self.archive / "rollout.jsonl", turn(60))
        err = io.StringIO()
        with patch.object(collectors, "_zstd", None), patch("shutil.which", return_value=None), \
                redirect_stderr(err):
            row, = collectors.collect("desktop")
        self.assertEqual(row["total_tokens"], 30)
        self.assertIn("skipped 1", err.getvalue())
        self.assertNotIn("private", err.getvalue())

    def test_nested_claude_streaming_duplicates_and_project_privacy(self):
        def event(msg_id, output, project, timestamp="2026-08-01T00:10:00+02:00"):
            return {"timestamp": timestamp, "cwd": project,
                    "message": {"role": "assistant", "model": "example", "id": msg_id,
                                "content": "private", "usage": {"input_tokens": 2,
                                "cache_read_input_tokens": 3, "cache_creation_input_tokens": 5,
                                "output_tokens": output}}}

        write(self.claude / "one" / "a.jsonl", event("m1", 4, "repo/private"),
              event("m1", 8, "repo/private", "2026-08-01T01:10:00+02:00"),
              event("m2", 2, "repo/private", "invalid"), {"message": None})
        write(self.claude / "two" / "subagents" / "worker.jsonl",
              event("m2", 6, "repo/another"), event("m1", 1, "repo/another"))
        row, = collectors.collect("desktop")
        self.assertEqual(row["total_tokens"], 34)
        self.assertEqual(row["conversations"], 2)
        self.assertEqual(row["hour_start"], "2026-07-31T22:00:00.000Z")
        self.assertNotIn("private", json.dumps(row))
        local = collectors.collect_local("desktop")
        self.assertEqual({r["project"] for r in local}, {"repo/private", "repo/another"})
        self.assertEqual(sum(r["total_tokens"] for r in local), row["total_tokens"])

    def test_queue_uses_latest_snapshot_and_preserves_half_hour_and_provider_total(self):
        item = {"source": "antigravity", "model": "g", "hour_start": "2026-06-01T10:30:00Z",
                "input_tokens": 12, "device": "ignored", "conversation_count": 1}
        write(self.queue, item, {**item, "total_tokens": 47, "conversation_count": 2},
              {**item, "hour_start": "2026-06-01T10:00:00Z"},
              {**item, "hour_start": "invalid"}, {**item, "hour_start": "2026-06-01T10:42:00Z"},
              {**item, "source": "codex"})
        with patch("subprocess.run") as run:
            rows = collectors.collect("desktop")
            self.assertEqual(collectors.collect_local("desktop")[0]["conversations"], 2)
            run.assert_not_called()
        self.assertEqual([r["total_tokens"] for r in rows], [47, 12])
        self.assertEqual(rows[0]["device"], "desktop")
        self.assertEqual(rows[0]["hour_start"], "2026-06-01T10:30:00.000Z")

    def test_explicit_refresh_only_uses_installed_cli(self):
        with patch("shutil.which", return_value="/installed/tokentracker-cli"), \
                patch("subprocess.run") as run:
            self.assertEqual(collectors.collect("desktop", refresh=True), [])
            self.assertEqual(run.call_args.args[0], ["/installed/tokentracker-cli", "sync", "--auto"])


if __name__ == "__main__":
    unittest.main()
