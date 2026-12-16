#!/usr/bin/env python3
"""
同步 Claude Code / Codex / Antigravity token 使用数据到 data/usage.ndjson，并推送到 GitHub。
直接读取本地会话文件，按小时聚合后备份。
"""

import io
import json
import subprocess
import sys
import socket
import platform
import os
from pathlib import Path
from datetime import datetime, timezone
import re as _re

# Codex 把 rollout 会话压成 .jsonl.zst。zstandard 非标准库，缺了也不该让整次 sync 崩掉：
# 取不到就跳过压缩文件并在结尾提示（装法：pip install zstandard）。
try:
    import zstandard as _zstd
except ImportError:
    _zstd = None

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

# 这台 MacBook 的历史桶都记在这个固定名下；所有 MacBook 变体都归一到它。
CANONICAL_MAC = "Jerrys-MacBook-Pro-403.local"


def _canonical_device() -> str:
    """Hostname 在不同网络下会变 (Mac.mshome.net, wirelessprv-…illinois.edu, …)，
    导致同小时桶按 device 拆成两条 → 双重计数。
    优先用 macOS 的 LocalHostName（与网络无关），兜底再用 hostname 关键词匹配。

    注意 LocalHostName 本身也会漂移：macOS 检测到网络重名时会追加/递增数字后缀
    (Jerrys-MacBook-Pro-403 → -408)，直接用会让同一台机器的历史桶被当成新 device
    重新计数。因此任何含 MacBook 的名字都收敛到 CANONICAL_MAC。"""
    if platform.system() == "Darwin":
        try:
            name = subprocess.check_output(
                ["scutil", "--get", "LocalHostName"],
                stderr=subprocess.DEVNULL, timeout=2,
            ).decode().strip()
            if name:
                return CANONICAL_MAC if "MacBook" in name else name + ".local"
        except (subprocess.SubprocessError, FileNotFoundError, OSError):
            pass
    h = socket.gethostname()
    if "MacBook" in h or h.startswith("Mac.") or h == "Mac":
        return CANONICAL_MAC
    if platform.system() == "Darwin":
        return CANONICAL_MAC
    return h


DEVICE = _canonical_device()

# ── Pricing (USD per 1M tokens) ─────────────────────────────────────────────
# 价格核对日期：2026-12-15。来源见各分组注释。cache_write 为 5 分钟 TTL 档，
# cache_read 为缓存命中价。三个脚本的这张表必须保持一致。
# ── Pricing (USD per 1M tokens) ─────────────────────────────────────────────
# 价格核对日期：2026-12-15。来源见各分组注释。cache_write 为 5 分钟 TTL 档，
# cache_read 为缓存命中价。三个脚本的这张表必须保持一致。
PRICING = {
    # ── Anthropic（platform.claude.com/docs/en/about-claude/pricing，2026-12-15 查）
    "claude-fable-5-2":          {"input": 8.00, "output": 40.00, "cache_write": 10.00, "cache_read": 0.2},
    "claude-fable-5-1":          {"input": 10.00, "output": 50.00, "cache_write": 12.5, "cache_read": 0.25},
    "claude-fable-5":            {"input": 10.00, "output": 50.00, "cache_write": 12.5, "cache_read": 1.00},
    "claude-opus-5-5":           {"input": 4.00, "output": 20.00, "cache_write": 5.00, "cache_read": 0.2},
    "claude-opus-5":             {"input": 5.00, "output": 25.00, "cache_write": 6.25, "cache_read": 0.5},
    "claude-opus-4-8":           {"input": 5.00, "output": 25.00, "cache_write": 6.25, "cache_read": 0.5},
    "claude-opus-4-7":           {"input": 5.00, "output": 25.00, "cache_write": 6.25, "cache_read": 0.5},
    "claude-opus-4-6":           {"input": 5.00, "output": 25.00, "cache_write": 6.25, "cache_read": 0.5},
    "claude-opus-4-5":           {"input": 5.00, "output": 25.00, "cache_write": 6.25, "cache_read": 0.5},
    "claude-sonnet-5-5":         {"input": 2.00, "output": 10.00, "cache_write": 2.5, "cache_read": 0.1},
    "claude-sonnet-5":           {"input": 2.00, "output": 10.00, "cache_write": 2.5, "cache_read": 0.2},
    "claude-sonnet-4-6":         {"input": 3.00, "output": 15.00, "cache_write": 3.75, "cache_read": 0.3},
    "claude-sonnet-4-5":         {"input": 3.00, "output": 15.00, "cache_write": 3.75, "cache_read": 0.3},
    "claude-haiku-5-5":          {"input": 0.5, "output": 2.5, "cache_write": 0.625, "cache_read": 0.05},
    "claude-haiku-4-5-20251001": {"input": 1.00, "output": 5.00, "cache_write": 1.25, "cache_read": 0.1},
    "claude-haiku-4-5":          {"input": 1.00, "output": 5.00, "cache_write": 1.25, "cache_read": 0.1},
    # ── OpenAI（developers.openai.com/api/docs/pricing，Standard 短上下文）
    "gpt-6.3-astra":             {"input": 8.00, "output": 40.00, "cache_write": 10.00, "cache_read": 0.4},
    "gpt-6.2-astra":             {"input": 8.00, "output": 40.00, "cache_write": 10.00, "cache_read": 0.4},
    "gpt-6.2-sol":               {"input": 2.00, "output": 10.00, "cache_write": 2.5, "cache_read": 0.1},
    "gpt-6.1-sol":               {"input": 2.00, "output": 10.00, "cache_write": 2.5, "cache_read": 0.1},
    "gpt-6.1-terra":             {"input": 1.00, "output": 5.00, "cache_write": 1.25, "cache_read": 0.05},
    "gpt-6-astra":               {"input": 10.00, "output": 50.00, "cache_write": 12.5, "cache_read": 1.00},
    "gpt-6-sol":                 {"input": 2.00, "output": 10.00, "cache_write": 2.5, "cache_read": 0.2},
    "gpt-6-luna":                {"input": 0.1, "output": 0.5, "cache_write": 0.125, "cache_read": 0.01},
    "gpt-5.6-sol":               {"input": 5.00, "output": 30.00, "cache_write": 6.25, "cache_read": 0.5},
    "gpt-5.6-terra":             {"input": 2.00, "output": 12.00, "cache_write": 2.5, "cache_read": 0.2},
    "gpt-5.6-luna":              {"input": 0.2, "output": 1.2, "cache_write": 0.25, "cache_read": 0.02},
    "gpt-5.5":                   {"input": 5.00, "output": 30.00, "cache_write": 0.00, "cache_read": 0.5},
    "gpt-5.4":                   {"input": 2.5, "output": 15.00, "cache_write": 0.00, "cache_read": 0.25},
    "gpt-5.4-mini":              {"input": 0.75, "output": 4.5, "cache_write": 0.00, "cache_read": 0.075},
    "gpt-5.4-nano":              {"input": 0.2, "output": 1.25, "cache_write": 0.00, "cache_read": 0.02},
    "gpt-5.2":                   {"input": 1.75, "output": 14.00, "cache_write": 0.00, "cache_read": 0.175},
    "gpt-5.1":                   {"input": 1.25, "output": 10.00, "cache_write": 0.00, "cache_read": 0.125},
    "codex-auto-review":         {"input": 2.00, "output": 10.00, "cache_write": 2.5, "cache_read": 0.1},
    "gpt-4.1":                   {"input": 2.00, "output": 8.00, "cache_write": 0.00, "cache_read": 0.5},
    "gpt-4.1-mini":              {"input": 0.4, "output": 1.6, "cache_write": 0.00, "cache_read": 0.1},
    "gpt-4o":                    {"input": 2.5, "output": 10.00, "cache_write": 0.00, "cache_read": 1.25},
    "gpt-4o-mini":               {"input": 0.15, "output": 0.6, "cache_write": 0.00, "cache_read": 0.075},
    "o3":                        {"input": 10.00, "output": 40.00, "cache_write": 0.00, "cache_read": 2.5},
    "o4-mini":                   {"input": 1.1, "output": 4.4, "cache_write": 0.00, "cache_read": 0.275},
    # ── Gemini（aistudio.google.com/docs/pricing，Paid/Standard）
    "gemini-4-carbon":           {"input": 4.00, "output": 20.00, "cache_write": 0.00, "cache_read": 0.2},
    "gemini-4-neon":             {"input": 3.00, "output": 15.00, "cache_write": 0.00, "cache_read": 0.15},
    "gemini-4-hydrogen":         {"input": 1.5, "output": 7.5, "cache_write": 0.00, "cache_read": 0.075},
    "gemini-4-argon":            {"input": 4.00, "output": 20.00, "cache_write": 0.00, "cache_read": 0.2},
    "gemini-3.8-flash":          [
        {"from": "2026-01-01", "input": 0.75, "output": 3.75, "cache_write": 0.00, "cache_read": 0.075},
        {"from": "2027-01-01", "input": 1.5, "output": 7.5, "cache_write": 0.00, "cache_read": 0.15},
    ],
    "gemini-3.6-flash":          [
        {"from": "2026-01-01", "input": 0.75, "output": 3.75, "cache_write": 0.00, "cache_read": 0.075},
        {"from": "2027-01-01", "input": 1.5, "output": 7.5, "cache_write": 0.00, "cache_read": 0.15},
    ],
    "gemini-3.5-flash":          {"input": 1.5, "output": 9.00, "cache_write": 0.375, "cache_read": 0.15},
    "gemini-3.1-pro":            {"input": 2.00, "output": 12.00, "cache_write": 0.5, "cache_read": 0.2},
    "gemini-2.5-pro":            {"input": 1.25, "output": 10.00, "cache_write": 0.3125, "cache_read": 0.125},
    "gemini-2.5-flash":          {"input": 0.3, "output": 2.5, "cache_write": 0.075, "cache_read": 0.03},
    "gemini-2.0-pro":            {"input": 1.25, "output": 5.00, "cache_write": 0.3125, "cache_read": 0.125},
    "gemini-2.0-flash":          {"input": 0.075, "output": 0.3, "cache_write": 0.01875, "cache_read": 0.01875},
}

def _normalize_model(model: str) -> str:
    """Normalize model name: replace dots between digits only when they appear
    at the end of the string (version suffix), e.g. claude-opus-4.6 → claude-opus-4-6.
    Leaves OpenAI/Gemini dots like gpt-5.5 and gemini-3.5-flash untouched.
    """
    if not model.startswith("claude-"):
        return model
    return _re.sub(r'(?<=\d)\.(?=\d+$)', '-', model)


def _price_row(model: str, when=None) -> dict:
    """Resolve the price dict for `model` effective at `when`.

    PRICING[model] is either a flat dict (one price for all time) or a list of
    effective-dated tiers [{"from": "YYYY-MM-DD", ...}, ...]. For a list we pick
    the tier whose `from` is the latest date <= `when`. `when` accepts an ISO
    string (e.g. hour_start), a datetime, or None (→ latest/current price).
    """
    model = _normalize_model(model)
    entry = PRICING.get(model)
    if entry is None:
        for key, val in PRICING.items():
            if model.startswith(key) or key.startswith(model.split("-20")[0]):
                entry = val
                break
    if entry is None:
        return {}
    if isinstance(entry, dict):
        return entry
    if when is None:
        day = "9999-12-31"
    elif isinstance(when, str):
        day = when[:10]
    else:
        day = when.strftime("%Y-%m-%d")
    tiers = sorted(entry, key=lambda t: t.get("from", ""))
    chosen = tiers[0]
    for t in tiers:
        if t.get("from", "") <= day:
            chosen = t
        else:
            break
    return chosen


def get_price(model: str, kind: str, when=None) -> float:
    return _price_row(model, when).get(kind, 0.0)


def calc_cost(rec: dict) -> float:
    m = 1_000_000
    model = rec.get("model", "")
    when = rec.get("hour_start")
    return (
        rec.get("input_tokens", 0)                * get_price(model, "input",       when) / m +
        rec.get("output_tokens", 0)               * get_price(model, "output",      when) / m +
        rec.get("cache_creation_input_tokens", 0) * get_price(model, "cache_write", when) / m +
        rec.get("cached_input_tokens", 0)         * get_price(model, "cache_read",  when) / m
    )

def total_cost(records: dict) -> float:
    return sum(calc_cost(r) for r in records.values())

REPO_DIR   = Path(__file__).parent
DATA_FILE  = REPO_DIR / "data" / "usage.ndjson"
CLAUDE_DIR = Path.home() / ".claude" / "projects"
CODEX_DIR  = Path.home() / ".codex" / "sessions"
CODEX_CONFIG = Path.home() / ".codex" / "config.toml"
TT_QUEUE   = Path.home() / ".tokentracker" / "tracker" / "queue.jsonl"


# ── 读取已有备份 ──────────────────────────────────────────────────────────────
def load_existing() -> dict:
    existing = {}
    if not DATA_FILE.exists():
        return existing
    with open(DATA_FILE, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                # 早期 TokenTracker 集成阶段，claude-code 数据曾按 :30 分桶写入；
                # 当前 sync 始终用 :00，两者并存会双重计数 — 仅对 claude-code 丢弃 :30。
                # antigravity 的 :30 来自 TT_QUEUE 原文，是独立桶，必须保留。
                if rec.get("source") == "claude-code" and rec.get("hour_start", "")[14:16] != "00":
                    continue
                key = (rec["source"], rec["model"], rec["hour_start"], rec.get("device", "unknown"))
                existing[key] = rec
            except (json.JSONDecodeError, KeyError):
                continue
    return existing


# ── 解析 Antigravity 会话文件 (通过 TokenTracker) ─────────────────────────────
def parse_antigravity_sessions() -> list:
    if not TT_QUEUE.exists():
        print(f"  找不到 TokenTracker 队列数据: {TT_QUEUE}")
        return []

    print("  运行 TokenTracker sync...")
    try:
        if platform.system() == "Windows":
            # Windows 下 shell=True 会派生 cmd.exe，Python 的 timeout 只能杀死 cmd 而残留 node 子进程
            # 使用 taskkill /T 可以强制结束整个进程树，避免挂起和文件锁占用
            p = subprocess.Popen("npx tokentracker-cli sync --auto", shell=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                p.wait(timeout=30)
            except subprocess.TimeoutExpired:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                print("  TokenTracker sync 超时，已强制终止进程树。")
        else:
            subprocess.run(["npx", "-y", "tokentracker-cli", "sync", "--auto"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
    except Exception as e:
        print(f"  TokenTracker sync 失败: {e}")

    records = []
    try:
        with open(TT_QUEUE, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                
                # 过滤出 source 为 antigravity 的记录
                if rec.get("source") != "antigravity":
                    continue
                
                # 跳过无 tokens 的记录
                if (rec.get("input_tokens", 0) == 0
                        and rec.get("cached_input_tokens", 0) == 0
                        and rec.get("cache_creation_input_tokens", 0) == 0
                        and rec.get("output_tokens", 0) == 0):
                    continue
                
                mapped = {
                    "source":                      "antigravity",
                    "model":                       rec.get("model", "unknown"),
                    "hour_start":                  rec.get("hour_start"),
                    "device":                      DEVICE,
                    "input_tokens":                rec.get("input_tokens", 0),
                    "cached_input_tokens":         rec.get("cached_input_tokens", 0),
                    "cache_creation_input_tokens": rec.get("cache_creation_input_tokens", 0),
                    "output_tokens":               rec.get("output_tokens", 0),
                    "total_tokens":                rec.get("total_tokens", 0),
                    "conversations":               rec.get("conversation_count", 0),
                }
                records.append(mapped)
    except Exception as e:
        print(f"  解析 TokenTracker 队列时出错: {e}")

    return records


# ── 解析 Claude Code 会话文件 ─────────────────────────────────────────────────
def parse_claude_sessions() -> list:
    if not CLAUDE_DIR.exists():
        print(f"  找不到 Claude 数据目录: {CLAUDE_DIR}")
        return []

    buckets: dict = {}
    seen_msg_ids: set = set()  # 按 message.id 去重，避免重复计数

    for project_dir in CLAUDE_DIR.iterdir():
        if not project_dir.is_dir():
            continue
        for jsonl_file in project_dir.glob("*.jsonl"):
            try:
                with open(jsonl_file, encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            entry = json.loads(line)
                        except json.JSONDecodeError:
                            continue

                        msg = entry.get("message", {})
                        if msg.get("role") != "assistant":
                            continue
                        usage = msg.get("usage")
                        if not usage:
                            continue
                        model = msg.get("model", "unknown")
                        if not model or model.startswith("<"):
                            continue

                        # 同一条消息在 JSONL 里可能出现多次，只取第一次
                        msg_id = msg.get("id")
                        if msg_id and msg_id in seen_msg_ids:
                            continue
                        if msg_id:
                            seen_msg_ids.add(msg_id)

                        ts_str = entry.get("timestamp", "")
                        try:
                            ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                            hour_start = ts.replace(minute=0, second=0, microsecond=0).strftime(
                                "%Y-%m-%dT%H:00:00.000Z"
                            )
                        except (ValueError, AttributeError):
                            continue

                        key = (model, hour_start)
                        b = buckets.setdefault(key, {
                            "source":                      "claude-code",
                            "model":                       model,
                            "hour_start":                  hour_start,
                            "device":                      DEVICE,
                            "input_tokens":                0,
                            "cached_input_tokens":         0,
                            "cache_creation_input_tokens": 0,
                            "output_tokens":               0,
                            "total_tokens":                0,
                            "conversations":               0,
                        })
                        b["input_tokens"]                += usage.get("input_tokens", 0)
                        b["cached_input_tokens"]         += usage.get("cache_read_input_tokens", 0)
                        b["cache_creation_input_tokens"] += usage.get("cache_creation_input_tokens", 0)
                        b["output_tokens"]               += usage.get("output_tokens", 0)
                        b["conversations"]               += 1
                        b["total_tokens"] = (
                            b["input_tokens"] + b["cached_input_tokens"]
                            + b["cache_creation_input_tokens"] + b["output_tokens"]
                        )
            except (OSError, PermissionError):
                continue

    return list(buckets.values())


# ── 解析 Codex 会话文件 ───────────────────────────────────────────────────────
def _int_token(value) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _codex_default_model() -> str:
    if not CODEX_CONFIG.exists():
        return "codex-openai"
    try:
        with open(CODEX_CONFIG, encoding="utf-8") as f:
            for line in f:
                m = _re.match(r'^\s*model\s*=\s*["\']([^"\']+)["\']', line)
                if m:
                    return m.group(1)
    except OSError:
        pass
    return "codex-openai"


def _codex_usage_parts(usage: dict):
    input_total = _int_token(usage.get("input_tokens"))
    cached = _int_token(usage.get("cached_input_tokens"))
    output = _int_token(usage.get("output_tokens"))
    total = _int_token(usage.get("total_tokens"))

    if input_total or cached or output:
        # OpenAI reports cached_input_tokens as a subset of input_tokens.
        # Store only the uncached part in input_tokens to keep totals exact.
        uncached_input = max(input_total - cached, 0)
        return uncached_input, cached, 0, output

    # Older/imported Codex records can expose only total_tokens. Preserve that
    # usage in the schema even though input/output split is unavailable.
    if total:
        return total, 0, 0, 0

    return None


def _codex_session_files() -> list:
    """收集所有 Codex 会话文件（未压缩 + zstd 压缩）。

    Codex 会把 rollout 压成 .jsonl.zst；本机 255 个会话文件里 250 个是压缩的。旧实现
    只 glob("*.jsonl")，于是 98% 的会话被静默跳过（9~11 月整段用量从未进过统计）。
    archived_sessions/（TUI 里归档的会话）同样纳入：去重键是全局的
    (session_id, 累计 total, last total)，即便归档目录存的是副本也不会重复计数。

    排序键必须剥掉 .zst 后缀。下游去重依赖"原始会话文件排在 resume 回放文件之前"
    这一顺序（文件名内嵌 ISO 时间）；若压缩文件因扩展名多出 4 个字符而排到同名
    .jsonl 之后，同一批事件就会被归进 resume 时刻的小时桶。
    """
    files: list = []
    for d in (CODEX_DIR, CODEX_DIR.parent / "archived_sessions"):
        if d.exists():
            files.extend(d.rglob("*.jsonl"))
            files.extend(d.rglob("*.jsonl.zst"))
    return sorted(files, key=lambda f: str(f)[:-4] if str(f).endswith(".zst") else str(f))


def _codex_open(path: Path):
    """按文本行打开会话文件，.zst 透明解压；缺 zstandard 时返回 None。"""
    if path.name.endswith(".zst"):
        if _zstd is None:
            return None
        fh = open(path, "rb")
        try:
            return io.TextIOWrapper(
                _zstd.ZstdDecompressor().stream_reader(fh),
                encoding="utf-8", errors="replace",
            )
        except Exception:
            fh.close()
            raise
    return open(path, encoding="utf-8", errors="replace")


def _codex_entry_model(entry: dict):
    """从单条事件里取模型名，取不到返回 None。

    Codex 并不把模型记在 session_meta 里——本机 255 个文件的 session_meta.payload.model
    全是 null，所以旧实现永远落到 config.toml 的兜底值上，而 TUI 里 /model 切换不会
    改写 config.toml，导致所有会话被贴上同一个过期标签。真实模型写在两类事件上，
    且切换后会再写一条：同一会话里模型是会变的，故按事件流跟踪"当前模型"。
    """
    payload = entry.get("payload") or {}
    if entry.get("type") == "turn_context":
        m = payload.get("model")
        if isinstance(m, str) and m:
            return m
    if payload.get("type") == "thread_settings_applied":
        m = (payload.get("thread_settings") or {}).get("model")
        if isinstance(m, str) and m:
            return m
    return None


def parse_codex_sessions() -> list:
    if not CODEX_DIR.exists():
        print(f"  找不到 Codex 数据目录: {CODEX_DIR}")
        return []

    buckets: dict = {}
    fallback_model = _codex_default_model()
    # 去重键不含时间戳：Codex resume/fork 会话会把整段历史回放进一个新 rollout 文件，
    # 每个 token_count 事件盖上 resume 时刻的新时间戳，但 last_token_usage / total_token_usage
    # 序列与原会话逐条相同。旧实现把 ts 放进去重键 → 回放副本 ts 不同 → 同一批用量被 resume
    # 次数倍计（实测虚增约 46%）。改用 (session_id, 累计 total, last total)：同一会话 cumulative
    # 单调递增，(cum,last) 逐轮唯一；last=0 的空事件贡献 0，重复丢弃无害。文件按名（内嵌 ISO
    # 时间）排序处理，令原始会话先于 resume 文件，事件归到最早出现的小时。
    seen_events: set[tuple[str, int, int]] = set()
    skipped_compressed = 0
    unlabeled_files = 0

    def add(model: str, hour_start: str, parts) -> None:
        input_tokens, cached_input_tokens, cache_creation_input_tokens, output_tokens = parts
        b = buckets.setdefault((model, hour_start), {
            "source":                      "codex",
            "model":                       model,
            "hour_start":                  hour_start,
            "device":                      DEVICE,
            "input_tokens":                0,
            "cached_input_tokens":         0,
            "cache_creation_input_tokens": 0,
            "output_tokens":               0,
            "total_tokens":                0,
            "conversations":               0,
        })
        b["input_tokens"]                += input_tokens
        b["cached_input_tokens"]         += cached_input_tokens
        b["cache_creation_input_tokens"] += cache_creation_input_tokens
        b["output_tokens"]               += output_tokens
        b["conversations"]               += 1
        b["total_tokens"] = (
            b["input_tokens"] + b["cached_input_tokens"]
            + b["cache_creation_input_tokens"] + b["output_tokens"]
        )

    for session_file in _codex_session_files():
        name = session_file.name
        if name.endswith(".jsonl.zst"):
            session_id = name[:-len(".jsonl.zst")]
        elif name.endswith(".jsonl"):
            session_id = name[:-len(".jsonl")]
        else:
            session_id = session_file.stem

        model = None
        # 本机 57/255 个文件的首个 token_count 早于首个 model 事件。这些用量先挂起，
        # 等文件里出现模型名后回填；整个文件都没有模型事件时才退回 config.toml 的值。
        pending: list = []

        try:
            stream = _codex_open(session_file)
        except (OSError, PermissionError):
            continue
        if stream is None:
            skipped_compressed += 1
            continue

        try:
            with stream as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entry = json.loads(line)
                    except json.JSONDecodeError:
                        continue

                    if entry.get("type") == "session_meta":
                        session_id = (entry.get("payload") or {}).get("id") or session_id
                        continue

                    found = _codex_entry_model(entry)
                    if found:
                        model = found
                        for hour_start, parts in pending:
                            add(model, hour_start, parts)
                        pending = []
                        continue

                    payload = entry.get("payload") or {}
                    if entry.get("type") != "event_msg" or payload.get("type") != "token_count":
                        continue

                    # Codex 有时会写 "info": null（只带 rate_limits 的事件）。
                    # payload.get("info", {}) 的默认值仅在键缺失时生效，值为 null 仍会拿到 None，
                    # 故用 `or {}` 兜底，避免下一行 None.get(...) 崩溃。
                    info = payload.get("info") or {}
                    usage = info.get("last_token_usage") or {}
                    parts = _codex_usage_parts(usage)
                    if not parts:
                        continue

                    ts_str = entry.get("timestamp", "")
                    try:
                        ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00")).astimezone(timezone.utc)
                        hour_start = ts.replace(minute=0, second=0, microsecond=0).strftime(
                            "%Y-%m-%dT%H:00:00.000Z"
                        )
                    except (ValueError, AttributeError):
                        continue

                    event_key = (
                        session_id,
                        _int_token((info.get("total_token_usage") or {}).get("total_tokens")),
                        _int_token(usage.get("total_tokens")),
                    )
                    if event_key in seen_events:
                        continue
                    seen_events.add(event_key)

                    if model is None:
                        pending.append((hour_start, parts))
                    else:
                        add(model, hour_start, parts)
        except (OSError, PermissionError):
            continue
        except Exception as exc:                      # zstd 解压失败等
            print(f"  跳过无法读取的会话文件 {name}: {exc}")
            continue

        if pending:
            unlabeled_files += 1
            for hour_start, parts in pending:
                add(fallback_model, hour_start, parts)

    if skipped_compressed:
        print(f"  ⚠️  跳过 {skipped_compressed} 个压缩会话文件（缺 zstandard，装法: pip install zstandard）")
    if unlabeled_files:
        print(f"  ℹ️  {unlabeled_files} 个会话文件未记录模型名，按 config.toml 的 {fallback_model} 计")

    return list(buckets.values())


# ── git commit + push（不含 pull）────────────────────────────────────────────
def git_commit_push(new_count: int, updated_count: int):
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    msg = f"sync: +{new_count} new, ~{updated_count} updated ({now})"

    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_SSH_COMMAND"] = "ssh -o BatchMode=yes"

    add = subprocess.run(["git", "add", "data/usage.ndjson"], cwd=REPO_DIR, capture_output=True)
    if add.returncode != 0:
        print("  命令失败: git add data/usage.ndjson")
        print("  " + add.stderr.decode("utf-8", errors="ignore").strip())
        return False

    # 数据无变化时没有任何暂存内容，git commit 会以非零退出（nothing to commit）——这不是错误。
    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=REPO_DIR).returncode == 0:
        print("  数据无变化，无需提交。")
        # 仍尝试 push，把历史上未推送的提交同步到远程（已最新则为空操作）。
        subprocess.run(["git", "push"], cwd=REPO_DIR, capture_output=True, env=env)
        return True

    for cmd in (["git", "commit", "-m", msg], ["git", "push"]):
        result = subprocess.run(cmd, cwd=REPO_DIR, capture_output=True, env=env)
        if result.returncode != 0:
            print(f"  命令失败: {' '.join(cmd)}")
            print("  " + result.stderr.decode("utf-8", errors="ignore").strip())
            return False
    return True


# ── 处理未提交改动（commit / stash 二选一）──────────────────────────────────
def has_uncommitted_changes() -> bool:
    """git pull --rebase 会被已跟踪文件的未提交改动（staged/unstaged）阻塞。
    未跟踪文件不阻塞，所以用 `git diff --quiet HEAD` 只检测已跟踪改动。"""
    return subprocess.run(["git", "diff", "--quiet", "HEAD"], cwd=REPO_DIR).returncode != 0


def handle_dirty_worktree() -> str:
    """让用户选择如何处理未提交改动；返回 'committed' / 'stashed'，取消则退出。"""
    status = subprocess.run(
        ["git", "status", "--short"], cwd=REPO_DIR, capture_output=True, text=True,
    ).stdout.rstrip()
    print("\n  ⚠️  检测到未提交改动，git pull --rebase 无法进行：")
    for line in status.splitlines():
        print(f"     {line}")
    print("\n  要怎么处理？")
    print("     [1] commit  — 提交这些改动（进入历史，随本次 sync 一起 push）")
    print("     [2] stash   — 先暂存，sync 跑完自动恢复（改动仍保持未提交）")
    print("     [其他] 取消")
    choice = input("  请选择 [1/2]: ").strip()

    if choice == "1":
        default_msg = f"chore: 本地改动（sync 前提交 {datetime.now().strftime('%Y-%m-%d %H:%M')}）"
        msg = input("  提交信息（直接回车用默认）: ").strip() or default_msg
        subprocess.run(["git", "add", "-u"], cwd=REPO_DIR)
        r = subprocess.run(["git", "commit", "-m", msg], cwd=REPO_DIR, capture_output=True)
        if r.returncode != 0:
            print("  commit 失败：")
            print("  " + r.stderr.decode("utf-8", errors="ignore").strip())
            sys.exit(1)
        print("  已提交，稍后随 sync 一起推送。")
        return "committed"

    if choice == "2":
        r = subprocess.run(
            ["git", "stash", "push", "-m", "sync.py auto-stash"],
            cwd=REPO_DIR, capture_output=True,
        )
        if r.returncode != 0:
            print("  stash 失败：")
            print("  " + r.stderr.decode("utf-8", errors="ignore").strip())
            sys.exit(1)
        print("  已暂存，sync 结束后会自动 git stash pop 恢复。")
        return "stashed"

    print("  已取消。")
    sys.exit(0)


# ── main ──────────────────────────────────────────────────────────────────────
def main():
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] 开始同步...")
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)

    # 0. 工作区若有未提交改动，先让用户选 commit 还是 stash（否则 pull --rebase 会中止）
    stashed = False
    if has_uncommitted_changes():
        stashed = handle_dirty_worktree() == "stashed"

    try:
        _do_sync()
    finally:
        if stashed:
            print("  恢复暂存改动 (git stash pop)...")
            r = subprocess.run(["git", "stash", "pop"], cwd=REPO_DIR, capture_output=True)
            if r.returncode != 0:
                print("  ⚠️  stash pop 失败或有冲突，请手动 `git stash list` 检查：")
                print("  " + r.stderr.decode("utf-8", errors="ignore").strip())
            else:
                print("  暂存改动已恢复。")


def _do_sync():
    # 1. 先 pull（此时工作区已干净，不会有 unstaged changes 阻塞 rebase）
    print("  拉取远程最新...")
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_SSH_COMMAND"] = "ssh -o BatchMode=yes"
    pull = subprocess.run(["git", "pull", "--rebase"], cwd=REPO_DIR, capture_output=True, env=env)
    if pull.returncode != 0:
        stderr = pull.stderr.decode("utf-8", errors="ignore").strip()
        print(f"  pull 失败: {stderr}")
        sys.exit(1)

    # 2. 读取备份（pull 后的最新状态）
    print("  读取已有备份...")
    existing = load_existing()
    print(f"  已有 {len(existing)} 条小时记录")

    # 3. 扫描本地会话
    print("  扫描 Claude Code 会话...")
    new_records = parse_claude_sessions()
    print(f"  解析到 {len(new_records)} 条 Claude Code 小时记录")

    print("  扫描 Codex 会话...")
    codex_records = parse_codex_sessions()
    print(f"  解析到 {len(codex_records)} 条 Codex 小时记录")
    new_records.extend(codex_records)

    print("  扫描 Antigravity 会话...")
    antigravity_records = parse_antigravity_sessions()
    print(f"  解析到 {len(antigravity_records)} 条 Antigravity 小时记录")
    new_records.extend(antigravity_records)

    if not new_records:
        print("  没有数据，退出。")
        return

    # 4. 合并 + 检测同时段同 (source, model) 下出现新 device（hostname 漂移）
    cost_before = sum(calc_cost(r) for r in existing.values())
    # 合并前快照：历史日均 + 最忙一天的花费 + 最新日期，供费用护栏按“时间”归一。
    _prev_day_cost = {}
    for r in existing.values():
        _prev_day_cost[r["hour_start"][:10]] = _prev_day_cost.get(r["hour_start"][:10], 0.0) + calc_cost(r)
    prev_latest_day = max(_prev_day_cost) if _prev_day_cost else ""
    prev_daily_avg = cost_before / len(_prev_day_cost) if _prev_day_cost else 0.0
    prev_peak_day = max(_prev_day_cost.values()) if _prev_day_cost else 0.0
    def _toks(r):
        return (r.get("input_tokens", 0), r.get("output_tokens", 0),
                r.get("cache_creation_input_tokens", 0), r.get("cached_input_tokens", 0))
    # (source, model, hour) -> [(device, token_sig), ...]（同一 smh 可能有多台机器）
    existing_by_smh = {}
    for k, r in existing.items():
        existing_by_smh.setdefault((k[0], k[1], k[2]), []).append((k[3], _toks(r)))
    # (source, device, hour_start) -> model，用于检测 codex 模型重标导致的重复计数
    existing_by_sdh = {(k[0], r.get("device", "unknown"), k[2]): k[1]
                       for k, r in existing.items()}
    new_count = updated_count = 0
    device_drift = []      # 危险：同一份数据被换名重记（token 完全相同）→ 双重计数
    multi_machine = []     # 良性：两台机器同小时各跑各的（token 不同）→ 分桶保留
    model_relabel = []  # (source, hour_start, device, old_model, new_model)
    for rec in new_records:
        # Codex 会话文件不记录 model，模型名取自 ~/.codex/config.toml 的当前默认值。
        # 用户切换默认模型后，重新解析会把同一批旧会话按新模型重标（token 完全相同），
        # 而合并键含 model → 旧记录留存、又多出新模型副本 → 历史小时翻倍。
        # 若某 (source, device, hour) 已按别的模型记过，保留历史归属、丢弃重标副本。
        if rec["source"] == "codex":
            sdh = (rec["source"], rec.get("device", "unknown"), rec["hour_start"])
            prev_model = existing_by_sdh.get(sdh)
            if prev_model is not None and prev_model != rec["model"]:
                model_relabel.append((rec["source"], rec["hour_start"],
                                      rec.get("device", "unknown"), prev_model, rec["model"]))
                continue
        key = (rec["source"], rec["model"], rec["hour_start"], rec.get("device", "unknown"))
        smh = (rec["source"], rec["model"], rec["hour_start"])
        # 同 smh 下若存在“别的 device”，区分两种情况：
        #   token 完全相同 → 同一份数据被换名重记（hostname 漂移/共享会话），会双计数 → 危险
        #   token 不同     → 两台机器同小时各自的真实用量，分桶保留 → 良性
        for old_dev, old_sig in existing_by_smh.get(smh, ()):
            if old_dev == key[3]:
                continue
            if old_sig == _toks(rec):
                device_drift.append((*smh, old_dev, key[3]))
            else:
                multi_machine.append((*smh, old_dev, key[3]))
        if key in existing:
            updated_count += 1
        else:
            new_count += 1
        existing[key] = rec

    print(f"  合并后共 {len(existing)} 条（新增 {new_count}，更新 {updated_count}）")

    # 提示：codex 历史小时被 config 新默认模型重标，已保留原归属避免重复计数
    if model_relabel:
        print(f"\n  ℹ️  codex 模型重标：{len(model_relabel)} 个历史小时按 config 新默认被重新归属，"
              f"已保留原模型避免翻倍：")
        for s, h, dev, old_m, new_m in model_relabel[:5]:
            print(f"     {s}@{h} [{dev}]  保留 {old_m}（忽略 {new_m}）")
        if len(model_relabel) > 5:
            print(f"     ... 还有 {len(model_relabel) - 5} 条")

    # 提示：两台机器同小时各跑各的，token 不同 → 各自分桶保留，不是双计数
    if multi_machine:
        seen = {(o, n) for *_, o, n in multi_machine}
        print(f"\n  ℹ️  多机同时段：{len(multi_machine)} 个小时在两台 device 上各有独立用量"
              f"（token 不同，分桶保留）：")
        for o, n in list(seen)[:5]:
            print(f"     {o!r} 与 {n!r} 同小时并存")

    # 异常检测：device 漂移 — 同 (source, model, hour) 下同一份数据被换名重记（token 相同）
    if device_drift:
        print(f"\n  ⚠️  device 漂移检测到 {len(device_drift)} 条同时段桶被分配到新 device：")
        for s, m, h, old_dev, new_dev in device_drift[:5]:
            print(f"     {s}/{m}@{h}  {old_dev!r} → {new_dev!r}")
        if len(device_drift) > 5:
            print(f"     ... 还有 {len(device_drift)-5} 条")
        print(f"  本机 _canonical_device() = {DEVICE!r}")
        print(f"  这会让历史桶被双计数。检查 _canonical_device() 是否识别当前 hostname。中止。")
        sys.exit(2)

    # 异常检测：费用护栏（按“新覆盖的天数”归一，而非看累计涨幅）。
    # 旧版比的是累计涨幅 > 20%：断更越久基数相对越小，正常补录必然超阈值——惩罚的是
    # 断更而非双计数。真正的结构性双计数已由上面 device 漂移 / codex 重标+回放护栏拦截；
    # 这里只做粗兜底：净增额是否显著超过“这段天数按历史日均能解释的量 + 一个最忙日的余量”。
    cost_after = sum(calc_cost(r) for r in existing.values())
    delta = cost_after - cost_before
    now_days = {r["hour_start"][:10] for r in existing.values()}
    covered = len([d for d in now_days if d > prev_latest_day]) or 1  # 上次最新日期之后的新日历天
    expected = prev_daily_avg * covered
    allowed = expected + prev_peak_day * 1.5   # 允许比线性预期多出约一个最忙日，容纳用量突发
    if prev_daily_avg > 0 and delta > 5 and delta > allowed:
        print(f"\n  ⚠️  费用异常：+${delta:.2f}（${cost_before:.2f} → ${cost_after:.2f}）")
        print(f"     新覆盖 {covered} 天 × 历史日均 ${prev_daily_avg:.2f} ≈ 预期 +${expected:.2f}"
              f"（含突发余量上限 ${allowed:.2f}），实际远超 → 可能重复计数。")
        interactive = bool(getattr(sys.stdin, "isatty", lambda: False)())
        if interactive:
            print("  复核后继续推送？[y/N] ", end="", flush=True)
            if input().strip().lower() != "y":
                print("  已取消。")
                sys.exit(0)
        else:
            print("  非交互运行（如 launchd），已中止且未写入，请在终端手动跑 sync.py 复核。")
            sys.exit(3)

    # 5. 写文件
    sorted_records = sorted(existing.values(), key=lambda r: (r["hour_start"], r["source"], r["model"], r.get("device", "unknown")))
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        for rec in sorted_records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    # 6. commit + push
    print("  推送到 GitHub...")
    if git_commit_push(new_count, updated_count):
        print("  推送成功！")
    else:
        print("  推送失败，请检查 git 配置。")
        sys.exit(1)


if __name__ == "__main__":
    main()
