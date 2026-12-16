#!/usr/bin/env python3
"""Merge local hourly usage into the ledger without publishing other local files."""

import argparse
from collections import defaultdict
from datetime import datetime
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from collectors import collect
from device import get_device, set_device, validate_device
from ledger import load_records, merge_records, write_records
from pricing import Totals, calc_cost

REPO_DIR = Path(__file__).resolve().parent
LEDGER = "data/usage.ndjson"
UPSTREAM = "refs/remotes/origin/main"
MAX_ATTEMPTS = 3


def _counts(before, after):
    def by_key(records):
        return {(r["source"], r["model"], r["hour_start"], r["device"]): r for r in records}

    old, new = by_key(before), by_key(after)
    return (
        len(new.keys() - old.keys()),
        sum(old[k] != new[k] for k in old.keys() & new.keys()),
        len(old.keys() - new.keys()),
    )


def _device_days(records):
    costs = defaultdict(float)
    for row in records:
        costs[(row["device"], row["hour_start"][:10])] += calc_cost(row)
    return costs


def _prepare(path, incoming, *, dry_run=False, allow_cost_spike=False):
    before = load_records(path)
    after = merge_records(before, incoming)
    added, changed, removed = _counts(before, after)
    print(f"合并后 {len(after):,} 条记录，新增 {added:,}，更新 {changed:,}，移除 {removed:,}。")
    # Show the size of each adjustment before asking someone to review a spike.
    for device, source in sorted({(r["device"], r["source"]) for r in incoming}):
        previous, current = Totals(), Totals()
        for rows, total in ((before, previous), (after, current)):
            for row in rows:
                if (row["device"], row["source"]) == (device, source):
                    total.add(row)
        unpriced = f"，其中 {current.unpriced:,} 未定价" if current.unpriced else ""
        print(f"  {source}  {current.tokens:,} tokens ({current.tokens - previous.tokens:+,})"
              f"{unpriced}")
    if not (added or changed or removed):
        return None

    # Count newly covered days per device: a laptop may have been offline while
    # another machine continued to publish usage for those same dates.
    old, new = _device_days(before), _device_days(after)
    delta = sum(new.values()) - sum(old.values())
    print(f"预计 API 等值费用变化 {delta:+,.2f} USD。")
    if old and sum(old.values()) > 0:
        days = max(1, len(new.keys() - old.keys()))
        limit = max(5, sum(old.values()) / len(old) * days + 1.5 * max(old.values()))
        if delta > limit:
            print(f"警告：增量超过历史用量估计的 {limit:,.2f} USD，请检查是否重复计数。", file=sys.stderr)
            if not allow_cost_spike and not dry_run:
                raise ValueError("未写入。请先运行 --dry-run，确认后可用 --allow-cost-spike。")

    if not dry_run:
        write_records(path, after)
    return f"sync: +{added} new, ~{changed} updated, -{removed} removed"


def _git(*args, index=None):
    env = os.environ.copy()
    env.update(GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="Never", GIT_OPTIONAL_LOCKS="0")
    env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
    if index is not None:
        env["GIT_INDEX_FILE"] = str(index)
    process = subprocess.run(
        ["git", *args], cwd=REPO_DIR, env=env, stdin=subprocess.DEVNULL,
        capture_output=True, timeout=120,
    )
    if process.returncode:
        error = process.stderr.decode("utf-8", errors="replace").strip()
        error = re.sub(r"(https?://)[^/\s]+@", r"\1", error)
        raise RuntimeError(f"git {args[0]} 失败 ({process.returncode})：{error}")
    return process.stdout.decode("utf-8")


def _snapshot():
    if (_git("branch", "--show-current").strip() != "main"
            or _git("for-each-ref", "--format=%(upstream)", "refs/heads/main").strip() != UPSTREAM):
        raise RuntimeError("自动同步需要 main 分支跟踪 origin/main。可用 --dry-run 本地预览。")
    if _git("remote", "get-url", "--push", "--all", "origin") != _git("remote", "get-url", "origin"):
        raise RuntimeError("origin 的拉取与推送地址不一致，请先检查远程仓库。")
    _git("fetch", "--no-tags", "--no-recurse-submodules", "origin", f"refs/heads/main:{UPSTREAM}")
    base = _git("rev-parse", UPSTREAM).strip()
    if _git("merge-base", "HEAD", base).strip() != _git("rev-parse", "HEAD").strip():
        raise RuntimeError("本地 main 有未推送的提交或与远端分叉，请先处理后再同步。")
    return base


def _usage_commit(base, incoming, allow_cost_spike):
    # Never stage against the user's index. Only one path can differ from the
    # fetched tree; even an interrupted push leaves the checkout unchanged.
    with TemporaryDirectory(prefix="token-tracker-") as tmp:
        path, index = Path(tmp) / "usage.ndjson", Path(tmp) / "index"
        if _git("ls-tree", base, "--", LEDGER):
            path.write_text(_git("show", f"{base}:{LEDGER}"), encoding="utf-8")
        message = _prepare(path, incoming, allow_cost_spike=allow_cost_spike)
        if not message:
            return None
        blob = _git("hash-object", "-w", "--no-filters", str(path)).strip()
        _git("read-tree", base, index=index)
        _git("update-index", "--add", "--cacheinfo", f"100644,{blob},{LEDGER}", index=index)
        tree = _git("write-tree", index=index).strip()
        return _git("commit-tree", tree, "-p", base, "-m", message).strip()


def _fast_forward(commit):
    if _git("rev-parse", "HEAD").strip() == commit:
        return
    if (_git("branch", "--show-current").strip() != "main"
            or _git("status", "--porcelain", "--untracked-files=no")):
        print("工作区有改动或已切换分支，保留本地状态。请在处理后运行 git pull --ff-only。")
        return
    try:
        _git("merge", "--ff-only", "--no-autostash", "--no-overwrite-ignore", commit)
    except RuntimeError as exc:
        # An untracked file may obstruct checkout after a successful push.
        print(f"远端已同步，本地未能快进：{exc}", file=sys.stderr)


def _publish(incoming, allow_cost_spike):
    base = _snapshot()
    for attempt in range(MAX_ATTEMPTS):
        commit = _usage_commit(base, incoming, allow_cost_spike)
        if not commit:
            print("远端已是最新，无需推送。")
            _fast_forward(base)
            return
        try:
            _git("push", "--no-follow-tags", "--recurse-submodules=no",
                 "origin", f"{commit}:refs/heads/main")
        except RuntimeError:
            if attempt + 1 == MAX_ATTEMPTS:
                raise
            newer = _snapshot()
            if newer == base or _git("merge-base", base, newer).strip() != base:
                raise
            print("其他设备或报告已更新，正在基于最新记录重新合并。")
            base = newer
        else:
            print(f"已推送用量记录到 origin/main ({commit[:8]})。")
            _fast_forward(commit)
            return


def main(argv=None):
    parser = argparse.ArgumentParser(description="同步此设备的 AI 用量。默认只推送汇总记录到 origin/main。")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="离线预览，不修改数据、设备设置或 Git")
    mode.add_argument("--local", action="store_true", help="仅更新本地 data/usage.ndjson，不使用 Git")
    parser.add_argument("--device", metavar="NAME", help="指定稳定的设备名，成功后保存供后续使用")
    parser.add_argument("--refresh", action="store_true", help="先用本机已安装的 TokenTracker 刷新队列")
    parser.add_argument("--allow-cost-spike", action="store_true", help="复核后允许异常大的估算费用增量")
    args = parser.parse_args(argv)
    if args.refresh and (args.dry_run or args.local):
        parser.error("--dry-run 和 --local 为离线模式，不能与 --refresh 同用")

    try:
        device = validate_device(args.device) if args.device is not None else get_device()
        print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] 设备 {device}，正在读取本地会话…", flush=True)
        incoming = collect(device, refresh=args.refresh)
        print(f"本机共 {len(incoming):,} 条汇总记录。")
        if args.local or args.dry_run:
            _prepare(REPO_DIR / LEDGER, incoming, dry_run=args.dry_run,
                     allow_cost_spike=args.allow_cost_spike)
        else:
            _publish(incoming, args.allow_cost_spike)
        if not args.dry_run:
            set_device(device)
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"同步失败：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
