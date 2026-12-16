#!/usr/bin/env python3
"""Explore the current machine's sessions or the shared usage ledger."""

import argparse
import shutil
import sys
from collections import defaultdict
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

from collectors import collect_local
from device import display_names, get_device
from ledger import load_records
from pricing import Totals, fmt_tokens

DATA_FILE = Path(__file__).resolve().parent / "data" / "usage.ndjson"


def _table(title: str, headers: list, rows: list):
    """Keep piped output complete and readable without terminal dependencies."""
    # Project names can contain control characters or Rich markup.
    rows = [["".join(c if c.isprintable() else "?" for c in v) for v in row] for row in rows]
    widths = [max(map(len, column)) for column in zip(headers, *rows)]
    if sys.stdout.isatty():
        if sum(widths) + 2 * len(headers) > shutil.get_terminal_size().columns:
            keep = [i for i, h in enumerate(headers) if h not in ("Input", "Output", "Cache W", "Cache R")]
            headers = [headers[i] for i in keep]
            widths = [widths[i] for i in keep]
            rows = [[row[i] for i in keep] for row in rows]
        try:
            from rich import box
            from rich.console import Console
            from rich.table import Table
            from rich.text import Text
        except ImportError:
            pass
        else:
            print()
            table = Table(title=title, title_justify="left", box=box.SIMPLE_HEAD,
                          show_edge=False, collapse_padding=True)
            for i, h in enumerate(headers):
                table.add_column(h, justify="right" if i else "left", overflow="fold",
                                 style="bold cyan" if h == "Total" else None)
            for row in rows:
                table.add_row(*(Text(value) for value in row))
            Console().print(table)
            return

    print(f"\n  {title}")
    for row in [headers, ["-" * w for w in widths], *rows]:
        print("  " + "  ".join(v.rjust(w) if i else v.ljust(w)
                               for i, (v, w) in enumerate(zip(row, widths))))


def _timestamp(record: dict) -> datetime:
    return datetime.fromisoformat(record["hour_start"].replace("Z", "+00:00"))


def breakdown(records: list, field: str, *, synced: bool, last_usage: dict):
    groups = defaultdict(Totals)
    for rec in records:
        if field == "date":
            ts = _timestamp(rec)
            label = (ts if synced else ts.astimezone()).date().isoformat()
        else:
            label = rec[field]
        groups[label].add(rec)

    title = {"source": "Tool", "date": "Date", "project": "Project",
             "model": "Model", "device": "Device"}[field]
    headers = [title]
    if field == "device":
        # Keep quiet machines visible, even if all their usage predates the window.
        for device in last_usage:
            groups.setdefault(device, Totals())
        headers.append("Last use (UTC)")
    headers.extend(["Input", "Output", "Cache W", "Cache R", "Total", "Events", "Est. USD"])
    labels = sorted(groups, reverse=True) if field == "date" else sorted(
        groups, key=lambda label: (-groups[label].tokens, label))
    rows = []
    for label in labels:
        t = groups[label]
        row = [label]
        if field == "device":
            row.append(last_usage[label].strftime("%Y-%m-%d %H:%M"))
        row.extend([fmt_tokens(t.inputs), fmt_tokens(t.outputs), fmt_tokens(t.writes),
                    fmt_tokens(t.reads), fmt_tokens(t.tokens), f"{t.requests:,}", t.estimate])
        rows.append(row)
    _table("Daily usage" if field == "date" else f"By {title.lower()}", headers, rows)


def summary(records: list):
    total = Totals()
    for rec in records:
        total.add(rec)
    print(f"  {total.tokens:,} tokens    {total.requests:,} events    "
          f"{total.estimate} estimated API cost")
    print(f"  {fmt_tokens(total.inputs)} input    {fmt_tokens(total.outputs)} output    "
          f"{fmt_tokens(total.writes)} cache write    {fmt_tokens(total.reads)} cache read")
    other = total.tokens - total.inputs - total.outputs - total.writes - total.reads
    if other > 0:
        print(f"  {other:,} unitemized tokens are included in usage only.")
    if total.unpriced:
        print(f"  * Estimates exclude {total.unpriced:,} tokens from unpriced models.")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Inspect token usage on this computer or across synced computers.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples
  python3 tracker.py --today --projects
  python3 tracker.py --synced --all --devices
  python3 tracker.py --device laptop --days 30 --daily --models""",
    )
    window = parser.add_mutually_exclusive_group()
    window.add_argument("--days", type=int, default=7, help="Last N calendar days including today (default 7)")
    window.add_argument("--today", action="store_true", help="Today only")
    window.add_argument("--all", action="store_true", help="All recorded days")
    parser.add_argument("--synced", action="store_true",
                        help="Read data/usage.ndjson in this checkout using UTC calendar days")
    parser.add_argument("--device", metavar="NAME", help="Select a device by its ID or display name (implies --synced)")
    parser.add_argument("--devices", action="store_true", help="Show device totals and latest usage buckets")
    parser.add_argument("--daily", action="store_true", help="Show daily totals")
    parser.add_argument("--models", action="store_true", help="Show model totals")
    parser.add_argument("--tools", action="store_true", help="Show tool totals")
    parser.add_argument("--projects", action="store_true", help="Show projects (local sessions only)")
    return parser


def main(argv=None):
    parser = _parser()
    args = parser.parse_args(argv)
    synced = args.synced or args.device is not None
    if synced and args.projects:
        parser.error("Project names stay on this machine. Run --projects without --synced or --device.")

    # Count whole calendar days, including today, even across daylight saving changes.
    zone = timezone.utc if synced else None
    today = datetime.now(zone).date()
    days = 1 if args.today else args.days
    if not 1 <= days <= today.toordinal():
        parser.error("--days must be a positive count within the calendar range")
    since = None
    period = "all time"
    if not args.all:
        start = today - timedelta(days=days - 1)
        since = datetime.combine(start, time.min, tzinfo=zone).astimezone(timezone.utc)
        period = str(today) if days == 1 else f"{start} to {today}"

    try:
        if synced:
            records = load_records(DATA_FILE)
            if args.device is not None:
                devices = display_names(r["device"] for r in records)
                if args.device not in devices:
                    aliases = {name.casefold(): key for key, name in devices.items()}
                    args.device = aliases.get(args.device.casefold(), args.device)
                if args.device not in devices:
                    parser.error(f"Unknown device. Choose from {', '.join(devices) or '(empty ledger)'}.")
                records = [r for r in records if r["device"] == args.device]
            source = f"Synced ledger / {args.device or 'all devices'} / UTC"
        else:
            device = get_device()
            source = f"Local sessions / {device} / local time"
        print(f"\n  Token Tracker    {source}    {period}\n", flush=True)
        if not synced:
            records = collect_local(device, since=since)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    last_usage = {}
    for rec in records:
        device = rec["device"]
        ts = _timestamp(rec)
        last_usage[device] = max(ts, last_usage.get(device, ts))
    if since:
        end = datetime.combine(today + timedelta(days=1), time.min, tzinfo=zone).astimezone(timezone.utc)
        records = [r for r in records if since <= _timestamp(r) < end]

    fields = [key for selected, key in (
        (args.devices, "device"), (args.daily, "date"), (args.tools, "source"),
        (args.models, "model"), (args.projects, "project"),
    ) if selected]
    if not fields:
        fields = ["device", "date"] if synced else ["date", "model"]
    if records:
        summary(records)
    else:
        print("  No usage recorded for this period.")
        fields = ["device"] if "device" in fields and last_usage else []
    for field in fields:
        breakdown(records, field, synced=synced, last_usage=last_usage)
    print()


if __name__ == "__main__":
    main()
