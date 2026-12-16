"""Exercise setup in an isolated home using local Git and a fake launchctl."""

import os
from pathlib import Path
import plistlib
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]

# Define shell functions before sourcing the script. No system scheduler is used.
HARNESS = r'''
uname() { echo Darwin; }
plutil() { return 0; }
launchctl() {
    echo "$1" >> "$HOME/calls"
    case "$1" in
        print) [[ -f "$HOME/active" ]] ;;
        bootout) rm -f "$HOME/active" ;;
        bootstrap)
            if [[ -f "$HOME/reject" ]] && grep -q ProgramArguments "$3"; then
                return 1
            fi
            touch "$HOME/active" ;;
        *) return 99 ;;
    esac
}
source "$0" "$@"
'''


@unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "requires bash")
class SetupTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.home = root / "User & Work"
        self.home.mkdir()
        self.state = self.home / ".local/share/token-tracker"
        self.plist = self.home / "Library/LaunchAgents/com.token-tracker.sync.plist"
        self.repo = self.home / "Desktop" / "token_tracker"
        self.repo.mkdir(parents=True)
        self.env = dict(
            os.environ, HOME=str(self.home), CODEX_HOME=str(self.home / ".codex"),
            CLAUDE_CONFIG_DIR=str(self.home / ".claude"), GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", GIT_AUTHOR_NAME="Test",
            GIT_AUTHOR_EMAIL="test@example.org", GIT_COMMITTER_NAME="Test",
            GIT_COMMITTER_EMAIL="test@example.org",
        )
        for script in ("setup.sh", "setup_auto_sync.sh"):
            shutil.copy(ROOT / script, self.repo)

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.repo, env=self.env,
                       check=True, capture_output=True, timeout=15)

    def prepare(self, *, legacy=False):
        remote = str(self.home / "remote.git")
        self.git("init", "--bare", "-b", "main", remote)
        self.git("init", "-b", "main")
        self.git("remote", "add", "origin", remote)
        if legacy:
            (self.repo / "sync.py").write_text("raise RuntimeError('must not execute')")
        else:
            for file in ("collectors.py", "device.py", "ledger.py", "pricing.py", "sync.py"):
                shutil.copy(ROOT / file, self.repo)
        self.git("add", ".")
        self.git("commit", "-m", "fixture")
        self.git("push", "-u", "origin", "main")

    def setup(self, *args, script="setup_auto_sync.sh", check=True):
        return subprocess.run(["bash", "-c", HARNESS, str(self.repo / script), *args],
                              cwd=self.repo, env=self.env, capture_output=True, timeout=30,
                              check=check)

    def test_preview_valid_xml_no_git_or_installation(self):
        result = self.setup("--dry-run")
        job = plistlib.loads(result.stdout)
        self.assertEqual(job["StartCalendarInterval"], {"Hour": 12, "Minute": 0})
        self.assertFalse(job["RunAtLoad"])
        self.assertEqual(job["ProgramArguments"][-1], str(self.state / "repo/sync.py"))
        self.assertIn("/opt/homebrew/bin", job["EnvironmentVariables"]["PATH"])
        self.assertFalse(self.state.exists())
        self.assertFalse((self.home / "calls").exists())
        self.assertFalse(self.plist.exists())

    def test_offline_setup_leaves_checkout_and_home_unchanged(self):
        self.prepare()
        result = self.setup("--device", "Laptop", script="setup.sh")
        self.assertIn(b"Preview complete", result.stdout)
        self.assertFalse((self.repo / "data").exists())
        self.assertFalse((self.home / ".config").exists())
        self.assertFalse((self.home / "calls").exists())

    def test_legacy_remote_does_not_replace_agent(self):
        self.prepare(legacy=True)
        result = self.setup(check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"Publish the updated tracker", result.stderr)
        self.assertFalse((self.home / "calls").exists())
        self.assertFalse((self.state / "repo").exists())

    def test_install_reinstall_and_rollback(self):
        self.prepare()
        self.setup()
        self.assertTrue((self.state / "repo/sync.py").exists())
        self.assertTrue((self.state / "logs").is_dir())
        self.assertEqual(self.plist.read_bytes(), self.setup("--dry-run").stdout)
        self.setup()
        calls = (self.home / "calls").read_text().splitlines()
        self.assertEqual(calls, ["print", "bootstrap", "print", "bootout", "bootstrap"])
        self.plist.write_text("previous")
        (self.home / "reject").touch()
        self.assertNotEqual(self.setup(check=False).returncode, 0)
        self.assertEqual(self.plist.read_text(), "previous")
        self.assertTrue((self.home / "active").exists())


if __name__ == "__main__":
    unittest.main()
