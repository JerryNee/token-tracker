"""End-to-end sync tests. All Git operations target disposable local repositories."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ledger import load_records, write_records
import sync


def row(device, tokens):
    return dict(source="claude-code", model="claude-sonnet-4-6",
                hour_start="2026-11-03T07:00:00.000Z", device=device,
                input_tokens=tokens, cached_input_tokens=0, cache_creation_input_tokens=0,
                output_tokens=0, total_tokens=tokens, conversations=1)


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True,
                          encoding="utf-8", timeout=15).stdout.strip()


class SyncTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / "alice"
        self.repo.mkdir()
        self.path = self.repo / sync.LEDGER
        self.output = StringIO()
        for ctx in (redirect_stdout(self.output), redirect_stderr(self.output)):
            ctx.__enter__()
            self.addCleanup(ctx.__exit__, None, None, None)
        self.collect = self.start(patch.object(sync, "collect", return_value=[row("alice", 100)]))
        self.save = self.start(patch.object(sync, "set_device"))
        self.start(patch.object(sync, "get_device", return_value="alice"))
        self.start(patch.object(sync, "REPO_DIR", self.repo))

    def start(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_dry_run_offline_and_read_only(self):
        self.start(patch.object(sync, "_git", side_effect=AssertionError("used Git")))
        self.collect.return_value = [row("studio", 100)]
        self.assertEqual(sync.main(["--dry-run", "--device", "studio"]), 0)
        self.collect.assert_called_once_with("studio", refresh=False)
        self.save.assert_not_called()
        self.assertFalse(self.path.parent.exists())

    def test_offline_modes_cannot_trigger_refresh(self):
        for mode in ("--local", "--dry-run"):
            with self.assertRaises(SystemExit):
                sync.main([mode, "--refresh"])
        self.collect.assert_not_called()

    def test_local_only_no_git_and_accurate_counts(self):
        self.start(patch.object(sync, "_git", side_effect=AssertionError("used Git")))
        self.assertEqual(sync.main(["--local", "--device", "alice"]), 0)
        self.save.assert_called_once_with("alice")
        self.assertEqual(load_records(self.path), [row("alice", 100)])
        self.assertIsNone(sync._prepare(self.path, [row("alice", 100)]))
        self.assertEqual(sync._counts([row("alice", 100), row("bob", 1)],
                                     [row("alice", 100), row("bob", 2), row("mac", 3)]),
                         (1, 1, 0))

    def test_cost_spike_needs_explicit_override(self):
        write_records(self.path, [row("alice", 1)])
        self.collect.return_value = [row("alice", 10_000_000)]
        self.assertEqual(sync.main(["--dry-run"]), 0)
        self.assertEqual(sync.main(["--local"]), 1)
        self.save.assert_not_called()
        self.assertEqual(load_records(self.path), [row("alice", 1)])
        self.assertEqual(sync.main(["--local", "--allow-cost-spike"]), 0)
        self.assertEqual(load_records(self.path), self.collect.return_value)

    def create_remote(self):
        # Do not inherit global hooks, URL rewriting or signing preferences.
        self.start(patch.dict(os.environ, {
            "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_ALLOW_PROTOCOL": "file", "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.org", "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.org",
        }))
        self.remote = self.root / "remote.git"
        git(self.root, "init", "--bare", "-b", "main", str(self.remote))
        git(self.repo, "init", "-b", "main")
        (self.repo / "README.md").write_text("published")
        write_records(self.path, [row("bob", 50)])
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", "base")
        git(self.repo, "remote", "add", "origin", str(self.remote))
        git(self.repo, "push", "-u", "origin", "main")
        self.base = git(self.remote, "rev-parse", "HEAD")

    def test_publication_is_idempotent_and_ff_clean_checkout(self):
        self.create_remote()
        self.assertEqual(sync.main(["--refresh"]), 0, self.output.getvalue())
        self.collect.assert_called_once_with("alice", refresh=True)
        self.save.assert_called_once_with("alice")
        self.assertEqual(load_records(self.path), [row("alice", 100), row("bob", 50)])
        self.assertEqual(sync.main([]), 0, self.output.getvalue())
        self.assertEqual(git(self.remote, "rev-list", "--count", "HEAD"), "2")
        self.assertEqual(git(self.remote, "rev-parse", "HEAD"), git(self.repo, "rev-parse", "HEAD"))
        self.assertFalse(git(self.repo, "status", "--porcelain"))

    def test_never_publishes_staged_or_local_data(self):
        self.create_remote()
        readme = self.repo / "README.md"
        readme.write_text("private draft")
        git(self.repo, "add", "README.md")
        readme.write_text("more edits")
        self.path.write_text("local experiments")
        status = git(self.repo, "status", "--porcelain")
        self.assertEqual(sync.main([]), 0, self.output.getvalue())
        self.assertEqual(git(self.repo, "status", "--porcelain"), status)
        self.assertEqual(git(self.repo, "show", ":README.md"), "private draft")
        self.assertEqual(readme.read_text(), "more edits")
        self.assertEqual(self.path.read_text(), "local experiments")
        self.assertFalse(git(self.repo, "stash", "list"))
        self.assertEqual(git(self.remote, "diff", "--name-only", self.base, "HEAD"), sync.LEDGER)
        self.assertEqual(git(self.remote, "show", "HEAD:README.md"), "published")
        self.assertNotIn("local experiments", git(self.remote, "show", "HEAD:" + sync.LEDGER))

    def test_private_fields_and_mismatched_push_destination_refused(self):
        self.create_remote()
        self.collect.return_value = [dict(row("alice", 100), project="private")]
        self.assertEqual(sync.main([]), 1)
        self.assertEqual(git(self.remote, "rev-parse", "HEAD"), self.base)
        self.collect.return_value = [row("alice", 100)]
        fork = self.root / "fork.git"
        git(self.root, "clone", "--bare", str(self.remote), str(fork))
        git(self.repo, "remote", "set-url", "--push", "origin", str(fork))
        self.assertEqual(sync.main([]), 1)
        self.assertEqual(git(fork, "rev-parse", "HEAD"), self.base)
        self.save.assert_not_called()

    def test_concurrent_device_push_recomputes_latest_snapshot(self):
        self.create_remote()
        bob = self.root / "bob"
        git(self.root, "clone", str(self.remote), str(bob))
        original = sync._git
        pushes = []

        def race(*args, **kwargs):
            if args[0] == "push":
                pushes.append(args)
                if len(pushes) == 1:
                    write_records(bob / sync.LEDGER, [row("bob", 70)])
                    git(bob, "commit", "-am", "bob synced")
                    git(bob, "push")
            return original(*args, **kwargs)

        with patch.object(sync, "_git", side_effect=race):
            self.assertEqual(sync.main([]), 0, self.output.getvalue())
        self.assertEqual(len(pushes), 2)
        self.assertEqual(load_records(self.path), [row("alice", 100), row("bob", 70)])
        self.assertEqual(git(self.remote, "log", "-1", "--format=%s", "HEAD^"), "bob synced")
        self.assertEqual(git(self.remote, "rev-list", "--count", "HEAD"), "3")

    def test_failed_push_does_not_leave_a_local_commit(self):
        self.create_remote()
        original = sync._git

        def reject(*args, **kwargs):
            if args[0] == "push":
                raise RuntimeError("push rejected")
            return original(*args, **kwargs)

        with patch.object(sync, "_git", side_effect=reject):
            self.assertEqual(sync.main([]), 1)
        self.assertIn("push rejected", self.output.getvalue())
        self.save.assert_not_called()
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), self.base)
        self.assertEqual(git(self.remote, "rev-parse", "HEAD"), self.base)
        self.assertFalse(git(self.repo, "status", "--porcelain"))

    def test_unrelated_history_and_non_main_refused(self):
        self.create_remote()
        git(self.repo, "checkout", "-b", "feature")
        self.assertEqual(sync.main([]), 1)
        git(self.repo, "checkout", "main")
        git(self.repo, "commit", "--allow-empty", "-m", "private changes")
        self.assertEqual(sync.main([]), 1)
        self.assertEqual(git(self.remote, "rev-parse", "HEAD"), self.base)
        self.save.assert_not_called()


if __name__ == "__main__":
    unittest.main()
