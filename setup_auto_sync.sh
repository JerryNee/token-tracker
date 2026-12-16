#!/usr/bin/env bash
# Install a per-user macOS LaunchAgent. Run only from a trusted checkout.
set -euo pipefail
umask 077

usage() { echo 'Usage: bash setup_auto_sync.sh [--dry-run]'; }
fail() { echo "$*" >&2; exit 1; }
if [[ "$#" == 1 && "$1" == "--help" ]]; then usage; exit 0; fi
if [[ "$#" != 0 && ( "$#" != 1 || "$1" != "--dry-run" ) ]]; then usage >&2; exit 2; fi

label=com.token-tracker.sync
state="$HOME/.local/share/token-tracker"
repo="$state/repo"
logs="$state/logs"
agents="$HOME/Library/LaunchAgents"
plist="$agents/$label.plist"
agent_path="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$HOME/.local/bin:$HOME/bin"
python="$(PATH="$agent_path" command -v python3)" || fail 'Python 3.9+ is required.'

make_plist() {
    "$python" -B - "$label" "$repo" "$logs" "$python" "$agent_path" <<'PY'
import plistlib
import sys

if sys.version_info < (3, 9):
    sys.exit("Python 3.9+ is required.")
label, repo, logs, python, path = sys.argv[1:]
job = {
    "Label": label,
    "ProgramArguments": [python, "-B", repo + "/sync.py"],
    "WorkingDirectory": repo,
    "EnvironmentVariables": {"PATH": path, "PYTHONUNBUFFERED": "1"},
    "StartCalendarInterval": {"Hour": 12, "Minute": 0},
    "StandardOutPath": logs + "/sync.log",
    "StandardErrorPath": logs + "/sync.err",
    "RunAtLoad": False,
}
content = plistlib.dumps(job)
if plistlib.loads(content) != job:
    sys.exit("Unable to validate the LaunchAgent configuration.")
sys.stdout.buffer.write(content)
PY
}

if [[ "$#" == 1 ]]; then make_plist; exit 0; fi
[[ "$(uname -s)" == Darwin ]] || fail 'LaunchAgent installation requires macOS.'
cd "$(dirname "$0")"
export GIT_TERMINAL_PROMPT=0 GCM_INTERACTIVE=Never
origin="$(git remote get-url origin)" || fail 'Run from a checkout with origin configured.'
[[ "$(git remote get-url --push --all origin)" == "$origin" ]] || fail 'Check the Git push destination.'
mkdir -p "$state"
stage="$(mktemp -d "$state/setup.XXXXXXXX")"
trap 'rm -rf "$stage"' EXIT
make_plist > "$stage/agent.plist"
plutil -lint "$stage/agent.plist" >/dev/null

# launchd may not read a checkout on Desktop. Keep a dedicated clone away
# from protected folders and never move, edit or stash the developer's files.
if [[ -e "$repo" ]]; then
    [[ -d "$repo/.git" && "$(git -C "$repo" remote get-url origin)" == "$origin" ]] ||
        fail "Unexpected checkout at $repo. No changes made."
    [[ "$(git -C "$repo" remote get-url --push --all origin)" == "$origin" &&
       "$(git -C "$repo" rev-parse --abbrev-ref '@{upstream}')" == origin/main ]] ||
        fail "Check the remote settings in $repo."
    [[ "$(git -C "$repo" branch --show-current)" == main &&
       "$(git -C "$repo" status --porcelain)" == "" ]] ||
        fail "Please review local changes in $repo before updating."
    git -C "$repo" fetch --no-tags origin refs/heads/main:refs/remotes/origin/main
    git -C "$repo" merge-base --is-ancestor HEAD origin/main ||
        fail "Local commits found in $repo. Please review before updating."
    checkout="$repo"
else
    checkout="$stage/repo"
    git clone --quiet --single-branch --branch main -- "$origin" "$checkout"
fi

# The old sync.py ignores command-line flags and pushes by default. Never run
# it as a preview, or replace the active agent until the new code is available.
for file in collectors.py device.py ledger.py pricing.py sync.py; do
    git -C "$checkout" cat-file -e "origin/main:$file" 2>/dev/null ||
        fail 'Publish the updated tracker to origin/main before installing the agent.'
done
git -C "$checkout" grep -q -F -e '--dry-run' origin/main -- sync.py ||
    fail 'The remote sync command lacks preview support.'
git -C "$checkout" merge --ff-only --no-autostash origin/main
git -C "$checkout" var GIT_AUTHOR_IDENT >/dev/null
PATH="$agent_path" "$python" -B "$checkout/sync.py" --dry-run
if [[ "$checkout" != "$repo" ]]; then mv "$checkout" "$repo"; fi

mkdir -p "$agents" "$logs"
domain="gui/$(id -u)"
active=false
if [[ -f "$plist" ]]; then cp "$plist" "$stage/previous"; fi
if launchctl print "$domain/$label" >/dev/null 2>&1; then
    launchctl bootout "$domain/$label"
    active=true
fi
if ! mv "$stage/agent.plist" "$plist" || ! launchctl bootstrap "$domain" "$plist"; then
    if [[ -f "$stage/previous" ]]; then
        mv "$stage/previous" "$plist"
        if $active; then launchctl bootstrap "$domain" "$plist"; fi
    else
        rm -f "$plist"
    fi
    fail 'Unable to load the LaunchAgent. Check the current user login session.'
fi
echo "Daily sync scheduled at 12:00 local time. Logs are in $logs."
