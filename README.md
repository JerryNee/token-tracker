# Token Tracker

I use Codex, Claude Code and Antigravity CLI across several computers. Token Tracker combines their local usage logs into one timeline.

[Open the interactive dashboard](https://jerrynee.github.io/token-tracker/) · [使用指南](docs/guide.zh-CN.md)

<!-- usage:start -->

<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="assets/usage-compact-dark.svg">
  <source media="(max-width: 600px)" srcset="assets/usage-compact.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/usage-dark.svg">
  <img width="100%" src="assets/usage.svg" alt="AI coding activity over 190 active days. 19,355,871,027 tokens including 18,612,585,386 cache reads. Weekly totals by tool through 2026-12-16.">
</picture>

## Computers

<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="assets/usage-devices-compact-dark.svg">
  <source media="(max-width: 600px)" srcset="assets/usage-devices-compact.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/usage-devices-dark.svg">
  <img width="100%" src="assets/usage-devices.svg" alt="MacBook Pro used 12,369,776,199 tokens, 772,850,590 in the last 30 days. 137 active days. Last use 2026-12-16. ROG used 6,585,163,326 tokens, 2,719,335,315 in the last 30 days. 83 active days. Last use 2026-12-16. XR4Empathy used 400,931,502 tokens, 0 in the last 30 days. 14 active days. Last use 2026-08-09.">
</picture>

<sub>Daily usage on a shared scale · Last recorded interval 2026-12-16 at 07:00 UTC</sub>

## Usage details

**19,355,871,027 tokens** across **103,074 usage events**. A single conversation can produce many events.

<details>
<summary>By tool</summary>

| Tool | Tokens | Events | Input | Output | Writes | Reads | Est. USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Codex | 9.88B | 71,793 | 456.63M | 33.31M | 0 | 9.39B | $8,023.16\* |
| Claude Code | 9.47B | 29,980 | 427.4K | 28.23M | 223.48M | 9.22B | $5,275.76 |
| Antigravity | 1.22M | 1,301 | 861.2K | 253.2K | 0 | 0 | $4.25 |

</details>

<details>
<summary>By month</summary>

| Month | Tokens | Events | Input | Output | Writes | Reads | Est. USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2026-12 | 2.35B | 10,239 | 10.44M | 6.08M | 22.51M | 2.31B | $858.76 |
| 2026-11 | 2.53B | 9,323 | 22.81M | 5.97M | 20.08M | 2.48B | $623.79 |
| 2026-10 | 3.17B | 15,599 | 53.92M | 9.79M | 33.48M | 3.08B | $1,971.09 |
| 2026-09 | 2.59B | 12,823 | 31.55M | 9.03M | 54.78M | 2.50B | $2,441.44 |
| 2026-08 | 1.79B | 9,286 | 28.29M | 5.22M | 34.23M | 1.72B | $1,357.91 |
| 2026-07 | 4.88B | 32,102 | 225.53M | 15.92M | 26.91M | 4.61B | $4,241.89 |
| 2026-06 | 1.56B | 10,043 | 84.25M | 7.62M | 18.72M | 1.45B | $1,463.25\* |
| 2026-05 | 481.63M | 3,659 | 1.14M | 2.16M | 12.76M | 465.51M | $345.03\* |

</details>

<details>
<summary>By model</summary>

| Model | Tokens | Events | Input | Output | Writes | Reads | Est. USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| claude-opus-5-5 | 4.91B | 15,301 | 33.0K | 12.36M | 88.84M | 4.81B | $1,653.94 |
| gpt-5.6-sol | 3.78B | 30,322 | 180.99M | 12.52M | 0 | 3.59B | $3,073.64 |
| claude-opus-5 | 2.63B | 7,756 | 42.8K | 7.78M | 77.76M | 2.55B | $1,954.34 |
| gpt-6.1-sol | 2.09B | 9,193 | 40.72M | 6.36M | 0 | 2.04B | $348.99 |
| gpt-5.5 | 1.81B | 13,662 | 158.46M | 7.20M | 0 | 1.64B | $1,828.04 |
| gpt-6-astra | 1.70B | 14,472 | 53.21M | 6.06M | 0 | 1.65B | $2,480.27 |
| claude-opus-4-8 | 1.15B | 3,418 | 255.1K | 5.00M | 33.02M | 1.12B | $890.70 |
| claude-opus-4-7 | 447.26M | 1,908 | 12.2K | 1.66M | 9.13M | 436.45M | $316.93 |
| gpt-6.3-astra | 417.96M | 3,067 | 5.97M | 981.3K | 0 | 411.01M | $251.43 |
| claude-fable-5 | 241.07M | 893 | 79.7K | 899.2K | 6.53M | 233.56M | $360.92 |
| codex-auto-review | 60.02M | 782 | 7.33M | 88.3K | 0 | 52.60M | $20.80 |
| claude-fable-5-1 | 45.16M | 81 | 2.4K | 214.0K | 3.83M | 41.12M | $68.86 |
| claude-sonnet-4-6 | 34.41M | 599 | 2.1K | 299.1K | 4.23M | 29.89M | $29.31 |
| gpt-6.2-sol | 14.29M | 78 | 6.20M | 15.2K | 0 | 8.08M | $13.35 |
| gpt-6-sol | 4.40M | 51 | 489.0K | 30.7K | 0 | 3.88M | $2.06 |
| gpt-6-luna | 4.13M | 29 | 179.4K | 32.2K | 0 | 3.92M | $0.07 |
| gpt-6.2-astra | 3.34M | 32 | 216.4K | 6.0K | 0 | 3.12M | $3.22 |
| codex-openai | 2.50M | 77 | 2.50M | 0 | 0 | 0 | n/a |
| gpt-5.6-terra | 2.01M | 28 | 372.8K | 18.0K | 0 | 1.62M | $1.29 |
| claude-sonnet-5 | 1.56M | 24 | 48 | 12.8K | 140.5K | 1.41M | $0.76 |
| gemini-3.5-flash | 674.3K | 757 | 462.4K | 174.5K | 0 | 0 | $2.26 |
| gemini-3.1-pro | 462.4K | 420 | 342.0K | 57.8K | 0 | 0 | $1.38 |
| claude-sonnet-4.6 | 52.1K | 72 | 34.7K | 12.9K | 0 | 0 | $0.30 |
| claude-opus-4.6 | 30.7K | 52 | 22.1K | 8.0K | 0 | 0 | $0.31 |

</details>

<details>
<summary>By device ID</summary>

| Device ID | Tokens | Events | Input | Output | Writes | Reads | Est. USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Jerrys-MacBook-Pro-403.local | 12.37B | 77,871 | 416.88M | 43.24M | 97.89M | 11.81B | $10,454.10\* |
| Jerry-de-ROG | 6.59B | 22,854 | 40.18M | 17.37M | 115.82M | 6.41B | $2,564.46 |
| XR4Empathy | 400.93M | 2,349 | 863.5K | 1.17M | 9.76M | 389.03M | $284.60 |

</details>

<details>
<summary>Counting and cost estimates</summary>

Input excludes cached reads. The tracker counts cache reads and writes once each. Provider totals include 105,153 tokens without a category. An asterisk marks estimates that exclude unpriced models (2,497,156 tokens in total).

The itemized usage would cost about **$13,303.17\*** at the [reference API rates](pricing.py). Subscription charges can differ. Weeks start on Monday UTC. The first and last weeks can be partial.

</details>

<!-- usage:end -->

## Run locally

Use Python 3.9 or newer. Python 3.14 can read compressed Codex sessions directly. On earlier versions, install `zstandard` or put `zstd` on your PATH.

```sh
python3 tracker.py --synced --all --devices
python3 sync.py --dry-run
python3 report.py --dashboard
```

Open `.preview/dashboard.html` to filter the report by computer and date. It works offline. To include a new computer, run `python3 sync.py --local --device studio` on that machine with a unique label, then regenerate the report.

**Publishing is separate.** Running `python3 sync.py` without a mode publishes usage to `origin/main`. The sync writes aggregate counts by device, tool, model and UTC interval. Project names, prompts and session IDs stay out of new snapshots.

[Setup and counting rules · 中文](docs/guide.zh-CN.md) · [Hourly data](data/usage.ndjson) · [Report generator](report.py)
