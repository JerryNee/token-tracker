"""Shared API-equivalent estimates for the CLI, sync checks and public report.

Rates in USD per million tokens, from the project's 2026-12-15 snapshot.
Cache writes assume a five-minute lifetime. Subscription bills can differ.
"""

import re
from dataclasses import dataclass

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


def _price_row(model: str, when=None) -> dict:
    """Resolve a known model and its effective rate on an ISO date or datetime."""
    if not model:
        return {}
    # Normalize Claude version suffixes without damaging OpenAI or Gemini IDs.
    if model.startswith("claude-"):
        model = re.sub(r"(?<=\d)\.(?=\d+$)", "-", model)
    entry = PRICING.get(model)
    if entry is None:
        # A dated gpt-5.4-mini variant must match mini before the base gpt-5.4.
        families = (name for name in PRICING if model.startswith(name + "-"))
        family = max(families, key=len, default=None)
        if family is None:
            return {}
        entry = PRICING[family]
    if isinstance(entry, dict):
        return entry

    # Preserve latest-tier lookup for callers without a timestamp.
    day = "9999-12-31" if when is None else str(when)[:10]
    return max(
        (tier for tier in entry if tier["from"] <= day),
        key=lambda tier: tier["from"],
        default=min(entry, key=lambda tier: tier["from"]),
    )


def has_price(model: str, when=None) -> bool:
    """Unknown models count toward usage but are excluded from cost estimates."""
    return bool(_price_row(model, when))


def get_price(model: str, kind: str, when=None) -> float:
    """Return USD per million tokens, or zero for an unpriced model or category."""
    return _price_row(model, when).get(kind, 0.0)


def calc_cost(rec: dict) -> float:
    """Estimate itemized usage only. Call has_price to distinguish unknowns."""
    rates = _price_row(rec.get("model", ""), rec.get("hour_start"))
    if not rates:
        return 0.0
    return (
        rec.get("input_tokens", 0) * rates["input"]
        + rec.get("output_tokens", 0) * rates["output"]
        + rec.get("cache_creation_input_tokens", 0) * rates["cache_write"]
        + rec.get("cached_input_tokens", 0) * rates["cache_read"]
    ) / 1_000_000


def fmt_tokens(n: int) -> str:
    """Compact decimal token count, promoting units at rounding boundaries."""
    if n < 1_000:
        return str(n)
    for scale, suffix, digits in (
        (1_000, "K", 1), (1_000_000, "M", 2),
        (1_000_000_000, "B", 2), (1_000_000_000_000, "T", 2),
    ):
        amount = n / scale
        if round(amount, digits) < 1_000 or suffix == "T":
            return f"{amount:.{digits}f}{suffix}"


def fmt_cost(c: float) -> str:
    return f"${c:,.4f}" if 0 < c < 0.01 else f"${c:,.2f}"


@dataclass
class Totals:
    inputs: int = 0
    outputs: int = 0
    writes: int = 0
    reads: int = 0
    tokens: int = 0
    requests: int = 0
    cost: float = 0.0
    unpriced: int = 0

    def add(self, rec: dict):
        self.inputs += rec["input_tokens"]
        self.outputs += rec["output_tokens"]
        self.writes += rec["cache_creation_input_tokens"]
        self.reads += rec["cached_input_tokens"]
        self.tokens += rec["total_tokens"]
        self.requests += rec["conversations"]
        if has_price(rec["model"], rec["hour_start"]):
            self.cost += calc_cost(rec)
        else:
            self.unpriced += rec["total_tokens"]

    @property
    def estimate(self) -> str:
        if self.tokens and self.unpriced == self.tokens:
            return "n/a"
        return fmt_cost(self.cost) + ("*" if self.unpriced else "")
