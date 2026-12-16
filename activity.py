"""Static, self-contained GitHub artwork. No client JavaScript, web fonts or tracking."""
import math
from collections import Counter, defaultdict
from datetime import date, timedelta
from html import escape

from device import display_names
from pricing import fmt_tokens

# Stable category order keeps the same color on each tool as its share changes.
TOOLS = {"codex": "Codex", "claude-code": "Claude Code", "antigravity": "Antigravity"}
THEMES = {
    "light": dict(bg="#ffffff", ink="#15191f", sub="#515e6d", line="#dce3eb",
                  bars=("#0876e1", "#e36532", "#008779", "#7654bd")),
    "dark": dict(bg="#111820", ink="#f2f6fa", sub="#b1bdcb", line="#303c4b",
                 bars=("#459fff", "#ff915f", "#42d0b7", "#b596ff")),
}
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def _date_label(day, year=True):
    return f"{MONTHS[day.month - 1]} {day.day}" + (f", {day.year}" if year else "")


def date_range(start, end):
    if start == end:
        return _date_label(end)
    return f"{_date_label(start, start.year != end.year)} – {_date_label(end)}"


def _week(day):
    return day - timedelta(days=day.weekday())


def _tick(value):
    label = fmt_tokens(value)
    if "." in label:
        return label[:-1].rstrip("0").rstrip(".") + label[-1]
    return label


def _scale(peak):
    unit = 10 ** int(math.log10(max(1, peak)))
    return next(round(unit * n) for n in (1, 1.2, 1.5, 1.6, 2, 2.4, 3, 4, 5, 6, 8, 10)
                if unit * n >= peak)


def _weekly(records):
    weeks = defaultdict(Counter)
    for row in records:
        week = _week(date.fromisoformat(row["hour_start"][:10]))
        tool = row["source"] if row["source"] in TOOLS else "other"
        weeks[week][tool] += row["total_tokens"]
    last = max(weeks)
    first = max(min(weeks), last - timedelta(weeks=51))
    return [(day, weeks[day]) for day in
            (first + timedelta(weeks=i) for i in range((last - first).days // 7 + 1))]


def render(records, theme="light", compact=False):
    colors = THEMES[theme]
    tools = dict(TOOLS, other="Other")
    totals = Counter()
    for row in records:
        name = row["source"] if row["source"] in TOOLS else "other"
        totals[name] += row["total_tokens"]
    items = [(i, tools[k], totals[k]) for i, k in enumerate(tools) if totals[k]]
    days = {date.fromisoformat(r["hour_start"][:10]) for r in records}
    devices = len({r["device"] for r in records})
    total = sum(totals.values())
    reads = sum(r["cached_input_tokens"] for r in records)
    width = 390 if compact else 840
    height = (346 if compact else 270) + max(0, len(items) - 3) * (46 if compact else 29)
    left = 20 if compact else 28
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">',
        '<title id="title">AI coding activity</title>',
        f'<desc id="desc">{total:,} tokens including {reads:,} cache reads across '
        f'{devices} devices. Weekly totals by tool, UTC.</desc>',
        f'<rect x=".5" y=".5" width="{width-1}" height="{height-1}" rx="18" '
        f'fill="{colors["bg"]}" stroke="{colors["line"]}"/>',
        '<g font-family="-apple-system,BlinkMacSystemFont,Segoe UI,Arial,sans-serif" '
        'style="font-variant-numeric:tabular-nums">',
    ]

    def text(x, y, content, size=15, weight=500, color="sub", anchor="start"):
        parts.append(f'<text x="{x:g}" y="{y:g}" fill="{colors[color]}" font-size="{size}" '
                     f'font-weight="{weight}" text-anchor="{anchor}">{escape(content)}</text>')

    # A small equalizer built from the same rounded marks as the chart.
    center = 29 if compact else 35
    for j, h in enumerate((10, 20, 14, 25, 9)):
        parts.append(f'<rect x="{left+5*j}" y="{center-h/2}" width="3.5" height="{h}" '
                     f'rx="1.75" fill="{colors["bars"][0]}"/>')
    text(left+34, center+6, "AI coding activity", 18 if compact else 20, 650, "ink")
    if not total:
        text(left, 94, "No usage recorded yet.", 19)
        return "\n".join(parts + ["</g>", "</svg>", ""])

    start, end = min(days), max(days)
    interval = date_range(start, end)
    count = f'{len(days)} active day{"s" if len(days) != 1 else ""}'
    machines = f'{devices} device{"s" if devices != 1 else ""}'
    if compact:
        text(left, 61, interval, 14)
        text(width-left, 35, machines, 14, anchor="end")
    else:
        text(width-left, 41, f"{count}   ·   {machines}   ·   {interval}", 15, anchor="end")

    y = 108 if compact else 112
    size = 35 if compact else 43
    parts.append(f'<text x="{left}" y="{y}" font-size="{size}" font-weight="680" '
                 f'fill="{colors["ink"]}" letter-spacing="-1">'
                 f'{fmt_tokens(total)}<tspan dx="8" font-size="{18 if compact else 22}" '
                 f'font-weight="500" letter-spacing="0">tokens</tspan></text>')
    text(left, y+23, f"Including {fmt_tokens(reads)} cache reads", 14 if compact else 15)
    if compact:
        text(width-left, y, count, 14, anchor="end")

    # The legend is an all-time breakdown. The plot is limited to the latest 52 weeks.
    for pos, (i, name, value) in enumerate(items):
        if compact:
            x = left + pos * 119 if pos < 3 else left
            right, base = x+16, 294 + (46 if pos == 3 else 0)
        else:
            x, right, base = left, 258, 174 + pos*29
        parts.append(f'<circle cx="{x+5}" cy="{base-5}" r="5" fill="{colors["bars"][i]}"/>')
        text(x+16, base, name, 14 if compact else 16, 500, "ink")
        text(right, base+22 if compact else base, fmt_tokens(value), 15 if compact else 16,
             620, "ink", "start" if compact else "end")

    series = _weekly(records)
    full = _week(start) == series[0][0]
    peak = max(sum(values.values()) for _, values in series)
    top = _scale(peak)
    x0, x1 = (left, width-61) if compact else (307, width-79)
    y0, bottom = (155, 239) if compact else (90, 209)
    if not compact:
        text(x0, 74, "Weekly tokens" if full else "Weekly tokens · last 52 weeks", 14)
    else:
        text(width-left, 61, "Weekly" if full else "Last 52 weeks", 14, anchor="end")
    for step in range(3):
        line = bottom - step*(bottom-y0)/2
        dash = ' stroke-dasharray="3 4"' if step else ""
        parts.append(f'<path d="M{x0} {line}H{x1}" stroke="{colors["line"]}"{dash}/>')
        text(width-left, line+4, _tick(round(top*step/2)), 12 if compact else 13, anchor="end")
    step = (x1-x0)/len(series)
    bar = min(26, step * (0.72 if len(series) < 40 else 0.79))
    # Position month labels by the first week starting in each month.
    last_label = -100
    for index, (day, amounts) in enumerate(series):
        x = x0 + step*(index+0.5)
        if (not index or day.day <= 7) and x-last_label >= (26 if compact else 40):
            text(max(x0+7, x), bottom+21, MONTHS[(day if index else max(day, start)).month-1],
                 12 if compact else 14, anchor="middle")
            last_label = max(x0+7, x)
        base = bottom
        active = [(i, amounts[key]) for i, key in enumerate(tools) if amounts[key]]
        for idx, (i, value) in enumerate(active):
            h = value/top * (bottom-y0)
            radius = min(bar/2, h, 3.5) if idx == len(active)-1 else 0
            # Round only the two outer corners. The internal segments meet exactly.
            a, b = x-bar/2, x+bar/2
            cap = base-h
            path = (f"M{a:.2f} {base:.2f}V{cap+radius:.2f}Q{a:.2f} {cap:.2f} {a+radius:.2f} {cap:.2f}"
                    f"H{b-radius:.2f}Q{b:.2f} {cap:.2f} {b:.2f} {cap+radius:.2f}V{base:.2f}Z")
            parts.append(f'<path fill="{colors["bars"][i]}" d="{path}"/>')
            base = cap
    return "\n".join(parts + ["</g>", "</svg>", ""])


def device_stats(records):
    """Daily stacks use the same end date and scale for every machine."""
    if not records:
        return []
    names = display_names(r["device"] for r in records)
    end = max(date.fromisoformat(r["hour_start"][:10]) for r in records)
    stats = {}
    for row in records:
        key = row["device"]
        if key not in stats:
            stats[key] = dict(name=names[key], tokens=0, days=set(), recent=0,
                              daily=[Counter() for _ in range(30)])
        item = stats[key]
        day = date.fromisoformat(row["hour_start"][:10])
        item["days"].add(day)
        item["tokens"] += row["total_tokens"]
        offset = (end-day).days
        if offset < 30:
            item["recent"] += row["total_tokens"]
            tool = row["source"] if row["source"] in TOOLS else "other"
            item["daily"][29-offset][tool] += row["total_tokens"]
    return sorted(stats.values(), key=lambda item: (-item["tokens"], item["name"]))


def render_devices(stats, theme="light", compact=False):
    c = THEMES[theme]
    width = 390 if compact else 840
    step = 95 if compact else 65
    height = 38 + step * max(1, len(stats))
    peak = max((sum(day.values()) for row in stats for day in row["daily"]), default=0)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="Usage by computer">',
        f'<rect width="{width}" height="{height}" rx="14" fill="{c["bg"]}"/>',
        '<g font-family="-apple-system,BlinkMacSystemFont,Segoe UI,Arial,sans-serif" '
        'style="font-variant-numeric:tabular-nums">',
    ]

    def label(x, y, content, size=14, bold=False, anchor="end"):
        color = c["ink" if bold else "sub"]
        parts.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" '
                     f'font-weight="{600 if bold else 500}" text-anchor="{anchor}">'
                     f'{escape(str(content))}</text>')

    left, right = (16, 374) if compact else (20, 820)
    x0, x1 = (left, 220) if compact else (382, 580)
    label(left, 23, "Computer", anchor="start")
    label(right if compact else 236, 23, "All time")
    if not compact:
        label(343, 23, "Active days")
        label(x0, 23, "Daily tokens", anchor="start")
        label(676, 23, "Last 30 days")
        label(right, 23, "Last use (UTC)")
    if not stats:
        label(left, 77, "No usage recorded yet.", 16, anchor="start")
    for i, row in enumerate(stats):
        line = 36+i*step
        parts.append(f'<path d="M{left} {line}H{right}" stroke="{c["line"]}"/>')
        t = line + (24 if compact else 37)
        name = row["name"]
        limit = (22 if compact else 15) if name.isascii() else (14 if compact else 8)
        label(left, t, name if len(name) <= limit else name[:limit-1]+"…", 16, True, "start")
        label(right if compact else 236, t, fmt_tokens(row["tokens"]), 17, True)
        last = max(row["days"])
        days = len(row["days"])
        if compact:
            label(left, t+20, f'{days} active day{"s" if days != 1 else ""} · Last use {_date_label(last)}',
                  14, anchor="start")
            label(right, t+52, f'30 days · {fmt_tokens(row["recent"])}', 14, True)
        else:
            label(343, t, days, 16)
            label(676, t, fmt_tokens(row["recent"]), 16, True)
            label(right, t, _date_label(last), 15)
        baseline = line + (79 if compact else 47)
        for j, daily in enumerate(row["daily"]):
            x = x0 + j * (x1-x0)/30
            y = baseline
            if not daily:
                parts.append(f'<rect x="{x:.1f}" y="{y-2}" width="5" height="2" rx="1" fill="{c["line"]}"/>')
            for k, tool in enumerate((*TOOLS, "other")):
                if not daily[tool]:
                    continue
                h = daily[tool] / peak * (25 if compact else 32)
                y -= h
                parts.append(f'<rect x="{x:.1f}" y="{y:.2f}" width="5" height="{h:.2f}" '
                             f'fill="{c["bars"][k]}"/>')
    return "\n".join(parts + ["</g>", "</svg>", ""])
