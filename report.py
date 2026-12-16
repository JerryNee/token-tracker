#!/usr/bin/env python3
"""Build a deterministic GitHub report and optional offline dashboard."""
import argparse
from collections import defaultdict
from datetime import date
from html import escape
from pathlib import Path

import activity
from ledger import load_records
from pricing import Totals, fmt_tokens

ROOT = Path(__file__).resolve().parent
START = "<!-- usage:start -->"
END = "<!-- usage:end -->"
ASSETS = ("usage.svg", "usage-dark.svg", "usage-compact.svg", "usage-compact-dark.svg")
DEVICE_ASSETS = tuple(name.replace("usage", "usage-devices") for name in ASSETS)


def picture(prefix: str, alt: str, files=ASSETS) -> str:
    """Use static source variants so GitHub can scale the artwork without scripts."""
    light, dark, small, small_dark = (prefix + name for name in files)
    return f"""<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="{small_dark}">
  <source media="(max-width: 600px)" srcset="{small}">
  <source media="(prefers-color-scheme: dark)" srcset="{dark}">
  <img width="100%" src="{light}" alt="{escape(alt)}">
</picture>"""


def _cell(value):
    return escape(str(value)).replace("|", "&#124;").replace("*", "\\*").replace("`", "&#96;")


def _table(headers, rows):
    def line(cells):
        return "| " + " | ".join(cells) + " |"

    return "\n".join([line(headers), line(["---"] + ["---:"] * (len(headers)-1))]
                     + [line(map(_cell, row)) for row in rows])


def _breakdown(records, field, title):
    totals = defaultdict(Totals)
    for row in records:
        if field == "month":
            key = row["hour_start"][:7]
        elif field == "source":
            key = activity.TOOLS.get(row[field], row[field])
        else:
            key = row[field]
        totals[key].add(row)
    keys = sorted(totals, reverse=True) if field == "month" else sorted(
        totals, key=lambda key: (-totals[key].tokens, key))
    rows = []
    for key in keys:
        t = totals[key]
        rows.append([key, fmt_tokens(t.tokens), f"{t.requests:,}", fmt_tokens(t.inputs),
                     fmt_tokens(t.outputs), fmt_tokens(t.writes), fmt_tokens(t.reads), t.estimate])
    return _table([title, "Tokens", "Events", "Input", "Output", "Writes", "Reads", "Est. USD"], rows)


def _devices(records):
    description = " ".join(
        f'{row["name"]} used {row["tokens"]:,} tokens, {row["recent"]:,} in the last 30 days. '
        f'{len(row["days"])} active days. Last use {max(row["days"])}.'
        for row in activity.device_stats(records))
    return picture("assets/", description, DEVICE_ASSETS)


def usage_section(records: list) -> str:
    if not records:
        return "No usage recorded yet. Run `python3 sync.py --local` on the first computer."

    total = Totals()
    for row in records:
        total.add(row)
    latest = max(row["hour_start"] for row in records)
    end = date.fromisoformat(latest[:10])
    days = len({row["hour_start"][:10] for row in records})
    alt = (f"AI coding activity over {days} active days. {total.tokens:,} tokens including "
           f"{total.reads:,} cache reads. Weekly totals by tool through {end}.")
    extra = total.tokens - total.reads - total.inputs - total.writes - total.outputs
    notes = []
    if extra:
        notes.append(f"Provider totals include {extra:,} tokens without a category.")
    if total.unpriced:
        notes.append(f"An asterisk marks estimates that exclude unpriced models "
                     f"({total.unpriced:,} tokens in total).")

    lines = [picture("assets/", alt), "## Computers", _devices(records),
             f"<sub>Daily usage on a shared scale · Last recorded interval "
             f"{end} at {latest[11:16]} UTC</sub>",
             "## Usage details",
             f"**{total.tokens:,} tokens** across **{total.requests:,} usage events**. "
             "A single conversation can produce many events."]
    for field, label, heading in (("source", "By tool", "Tool"),
                                  ("month", "By month", "Month"),
                                  ("model", "By model", "Model"),
                                  ("device", "By device ID", "Device ID")):
        lines.append(f"<details>\n<summary>{label}</summary>\n\n"
                     + _breakdown(records, field, heading) + "\n\n</details>")
    lines.append("<details>\n<summary>Counting and cost estimates</summary>\n\n"
                 "Input excludes cached reads. The tracker counts cache reads and writes once each. "
                 + " ".join(notes) + "\n\n"
                 + f"The itemized usage would cost about **{_cell(total.estimate)}** at the "
                 "[reference API rates](pricing.py). Subscription charges can differ. "
                 "Weeks start on Monday UTC. The first and last weeks can be partial.\n\n</details>")
    return "\n\n".join(lines)


def generate_readme(records: list, template: str) -> str:
    if template.count(START) != 1 or template.count(END) != 1 or template.index(START) > template.index(END):
        raise ValueError("README needs one ordered pair of usage markers.")
    return (template.split(START)[0] + START + "\n\n" + usage_section(records)
            + "\n\n" + END + template.split(END)[1])


def generate(root=ROOT, dashboard=False):
    records = load_records(root / "data" / "usage.ndjson")
    readme = root / "README.md"
    outputs = {readme: generate_readme(records, readme.read_text(encoding="utf-8"))}
    devices = activity.device_stats(records)
    for name in ASSETS + DEVICE_ASSETS:
        theme = "dark" if "dark" in name else "light"
        compact = "compact" in name
        outputs[root / "assets" / name] = (
            activity.render(records, theme, compact) if name in ASSETS
            else activity.render_devices(devices, theme, compact))
    if dashboard:
        from dashboard import render
        outputs[root / ".preview" / "dashboard.html"] = render(records)
    for path, text in outputs.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8")
    print(f"Rendered {len(records):,} usage snapshots. {readme}")
    if dashboard:
        print(root / ".preview" / "dashboard.html")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dashboard", action="store_true", help="Also write a local interactive HTML report.")
    generate(dashboard=parser.parse_args().dashboard)
