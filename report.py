#!/usr/bin/env python3
"""
从 data/usage.ndjson 生成 README.md 报告。
在 GitHub Actions 里自动运行，也可本地执行。
"""

import json
from pathlib import Path
from datetime import datetime
from collections import defaultdict

REPO_DIR  = Path(__file__).parent
DATA_FILE = REPO_DIR / "data" / "usage.ndjson"

# ── 定价（USD / 1M tokens）──────────────────────────────────────────────────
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

# 工具来源的中文名
SOURCE_NAMES = {
    "claude-code":  "Claude Code",
    "cursor":       "Cursor",
    "copilot":      "GitHub Copilot",
    "gemini":       "Gemini CLI",
    "antigravity":  "Antigravity CLI",
    "codex":        "Codex",
    "every-code":   "Every Code",
    "opencode":     "OpenCode",
    "kiro":         "Kiro",
    "kimi":         "Kimi Code",
    "hermes":       "Hermes",
}


import re as _re

def _normalize_model(model: str) -> str:
    """Normalize trailing version dots to dashes: claude-opus-4.6 → claude-opus-4-6.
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
    model = rec["model"]
    when = rec.get("hour_start")
    return (
        rec.get("input_tokens", 0)                * get_price(model, "input",       when) / m +
        rec.get("output_tokens", 0)               * get_price(model, "output",      when) / m +
        rec.get("cache_creation_input_tokens", 0) * get_price(model, "cache_write", when) / m +
        rec.get("cached_input_tokens", 0)         * get_price(model, "cache_read",  when) / m
    )


def fmt_tokens(n: int) -> str:
    if n >= 1_000_000: return f"{n/1_000_000:.2f}M"
    if n >= 1_000:     return f"{n/1_000:.1f}K"
    return str(n)


def fmt_cost(c: float) -> str:
    return f"${c:.2f}" if c >= 0.01 else f"${c:.4f}"


def source_display(source: str) -> str:
    return SOURCE_NAMES.get(source, source)


def load_records() -> list:
    if not DATA_FILE.exists():
        return []
    records = []
    with open(DATA_FILE, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return records


def make_table(headers: list, rows: list) -> str:
    widths = [max(len(str(r[i])) for r in ([headers] + rows)) for i in range(len(headers))]
    sep    = "| " + " | ".join("-" * w for w in widths) + " |"
    header = "| " + " | ".join(h.ljust(widths[i]) for i, h in enumerate(headers)) + " |"
    lines  = [header, sep]
    for row in rows:
        cells = []
        for i, v in enumerate(row):
            s = str(v)
            # 数字右对齐，文字左对齐
            if i == 0:
                cells.append(s.ljust(widths[i]))
            else:
                cells.append(s.rjust(widths[i]))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def generate_readme(records: list) -> str:
    if not records:
        return "# Token Tracker\n\n暂无数据。\n"

    # ── 全量汇总 ──
    total_input = total_output = total_cw = total_cr = total_cost = total_conv = 0
    for r in records:
        total_input  += r.get("input_tokens", 0)
        total_output += r.get("output_tokens", 0)
        total_cw     += r.get("cache_creation_input_tokens", 0)
        total_cr     += r.get("cached_input_tokens", 0)
        total_cost   += calc_cost(r)
        total_conv   += r.get("conversations", 0)
    total_tokens = total_input + total_output + total_cw + total_cr

    # ── 按月汇总 ──
    monthly = defaultdict(lambda: defaultdict(int))
    for r in records:
        m = r["hour_start"][:7]
        monthly[m]["input"]  += r.get("input_tokens", 0)
        monthly[m]["output"] += r.get("output_tokens", 0)
        monthly[m]["cw"]     += r.get("cache_creation_input_tokens", 0)
        monthly[m]["cr"]     += r.get("cached_input_tokens", 0)
        monthly[m]["conv"]   += r.get("conversations", 0)
        monthly[m]["cost_x1000"] += int(calc_cost(r) * 1000)  # 避免浮点累加误差

    monthly_rows = []
    for month in sorted(monthly.keys(), reverse=True):
        a = monthly[month]
        t = a["input"] + a["output"] + a["cw"] + a["cr"]
        cost = a["cost_x1000"] / 1000
        monthly_rows.append([month, fmt_tokens(a["input"]), fmt_tokens(a["output"]),
                              fmt_tokens(a["cw"]), fmt_tokens(a["cr"]),
                              fmt_tokens(t), a["conv"], fmt_cost(cost)])

    # ── 按工具来源汇总 ──
    by_source = defaultdict(lambda: defaultdict(int))
    for r in records:
        s = by_source[source_display(r["source"])]
        s["input"]  += r.get("input_tokens", 0)
        s["output"] += r.get("output_tokens", 0)
        s["cw"]     += r.get("cache_creation_input_tokens", 0)
        s["cr"]     += r.get("cached_input_tokens", 0)
        s["conv"]   += r.get("conversations", 0)
        s["cost_x1000"] += int(calc_cost(r) * 1000)

    source_rows = sorted(by_source.items(), key=lambda x: x[1]["cost_x1000"], reverse=True)
    source_table = [
        [name, fmt_tokens(a["input"]), fmt_tokens(a["output"]),
         fmt_tokens(a["cw"]), fmt_tokens(a["cr"]),
         fmt_tokens(a["input"]+a["output"]+a["cw"]+a["cr"]),
         a["conv"], fmt_cost(a["cost_x1000"]/1000)]
        for name, a in source_rows
    ]

    # ── 按模型汇总 ──
    by_model = defaultdict(lambda: defaultdict(int))
    for r in records:
        m = by_model[r["model"]]
        m["input"]  += r.get("input_tokens", 0)
        m["output"] += r.get("output_tokens", 0)
        m["cw"]     += r.get("cache_creation_input_tokens", 0)
        m["cr"]     += r.get("cached_input_tokens", 0)
        m["conv"]   += r.get("conversations", 0)
        m["cost_x1000"] += int(calc_cost(r) * 1000)

    model_rows = sorted(by_model.items(), key=lambda x: x[1]["cost_x1000"], reverse=True)
    model_table = [
        [m, fmt_tokens(a["input"]), fmt_tokens(a["output"]),
         fmt_tokens(a["cw"]), fmt_tokens(a["cr"]),
         fmt_tokens(a["input"]+a["output"]+a["cw"]+a["cr"]),
         a["conv"], fmt_cost(a["cost_x1000"]/1000)]
        for m, a in model_rows
    ]

    # ── 按设备汇总 ──
    by_device = defaultdict(lambda: defaultdict(int))
    for r in records:
        dev = r.get("device", "unknown")
        d = by_device[dev]
        d["input"]  += r.get("input_tokens", 0)
        d["output"] += r.get("output_tokens", 0)
        d["cw"]     += r.get("cache_creation_input_tokens", 0)
        d["cr"]     += r.get("cached_input_tokens", 0)
        d["conv"]   += r.get("conversations", 0)
        d["cost_x1000"] += int(calc_cost(r) * 1000)

    device_rows = sorted(by_device.items(), key=lambda x: x[1]["cost_x1000"], reverse=True)
    device_table = [
        [dev, fmt_tokens(a["input"]), fmt_tokens(a["output"]),
         fmt_tokens(a["cw"]), fmt_tokens(a["cr"]),
         fmt_tokens(a["input"]+a["output"]+a["cw"]+a["cr"]),
         a["conv"], fmt_cost(a["cost_x1000"]/1000)]
        for dev, a in device_rows
    ]

    headers = ["Input", "Output", "CacheW", "CacheR", "Total", "对话数", "费用"]
    date_range  = f"{records[0]['hour_start'][:10]} ~ {records[-1]['hour_start'][:10]}"
    updated_at  = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    sources_str = "、".join(sorted({source_display(r["source"]) for r in records}))

    return f"""# Token Tracker

自动追踪 AI 编程工具的 token 用量与费用估算。

> 数据来源：{sources_str}
> 最后更新：{updated_at} | 数据范围：{date_range}

## 全量汇总

| 指标 | 数值 |
|------|------|
| 总对话数 | {total_conv:,} |
| Input tokens | {fmt_tokens(total_input)} |
| Output tokens | {fmt_tokens(total_output)} |
| Cache 写入 | {fmt_tokens(total_cw)} |
| Cache 读取 | {fmt_tokens(total_cr)} |
| 总 tokens | {fmt_tokens(total_tokens)} |
| **估算总费用** | **{fmt_cost(total_cost)}** |

## 按月统计

{make_table(["月份"] + headers, monthly_rows)}

## 按工具统计

{make_table(["工具"] + headers, source_table)}

## 按模型统计

{make_table(["模型"] + headers, model_table)}

## 按设备统计

{make_table(["设备"] + headers, device_table)}

> 费用为估算值，基于 [Anthropic](https://www.anthropic.com/pricing) / [OpenAI](https://openai.com/api/pricing/) / [Google Gemini](https://ai.google.dev/pricing) 官方定价。
> 数据来源：`~/.claude/projects/`、`~/.codex/sessions/` 会话文件及 `~/.tokentracker/tracker/`，由 sync.py 自动备份。
"""


def main():
    print("读取数据...")
    records = load_records()
    print(f"  共 {len(records)} 条小时记录")

    print("生成 README.md...")
    readme = generate_readme(records)

    readme_path = REPO_DIR / "README.md"
    with open(readme_path, "w", encoding="utf-8") as f:
        f.write(readme)
    print(f"  已写入 {readme_path}")


if __name__ == "__main__":
    main()
