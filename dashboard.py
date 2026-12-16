"""An offline report. Only daily usage aggregates are embedded in the page."""

import json

from activity import THEMES, TOOLS
from device import display_names


def _aggregate(records):
    devices = display_names(r["device"] for r in records)
    for key, label in devices.items():
        if "/" in label or "\\" in label:
            devices[key] = f"设备 {list(devices).index(key) + 1}"

    tools = list(TOOLS)
    days = {}
    for r in records:
        stamp = r["hour_start"][:16].replace("T", " ")
        device = devices[r["device"]]
        tool = tools.index(r["source"]) if r["source"] in tools else len(tools)
        model = r["model"]
        if "/" in model or "\\" in model:
            model = "其他模型"
        key = stamp[:10], device, tool, model
        if key not in days:
            days[key] = dict(device=device, tool=tool, model=model, last="", total=0,
                             events=0, reads=0, writes=0, input=0, output=0)
        item = days[key]
        item["last"] = max(item["last"], stamp)
        item["total"] += r["total_tokens"]
        item["events"] += r["conversations"]
        item["input"] += r["input_tokens"]
        item["output"] += r["output_tokens"]
        item["reads"] += r["cached_input_tokens"]
        item["writes"] += r["cache_creation_input_tokens"]
    return [days[k] for k in sorted(days)]


def _palette(theme):
    t = THEMES[theme]
    values = dict(label=t["ink"], secondary=t["sub"], surface=t["bg"], line=t["line"])
    values.update({f"tool{i}": color for i, color in enumerate(t["bars"])})
    return "".join(f"--{name}:{color};" for name, color in values.items())


def render(records: list[dict]) -> str:
    """Generate a portable UTF-8 HTML file without session identifiers or paths."""
    data = dict(rows=_aggregate(records), tools=[*TOOLS.values(), "其他工具"])
    # HTML parsers still recognize closing script tags inside JSON strings.
    payload = json.dumps(data, separators=(",", ":")).replace("<", r"\u003c")
    return (_PAGE.replace("@light@", _palette("light"))
            .replace("@dark@", _palette("dark")).replace("@usage@", payload))


_PAGE = r"""<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'">
<title>Token Tracker · 用量分析</title>
<style>
:root { color-scheme:light dark; @light@ --bg:#f5f7fa; --track:#e6ebf1; --focus:#0060c9 }
@media (prefers-color-scheme:dark) {
  :root { @dark@ --bg:#090f16; --track:#26313f; --focus:#75b5ff }
}
* { box-sizing:border-box }
body { margin:0; background:var(--bg); color:var(--label);
  font:1rem/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
  font-variant-numeric:tabular-nums; -webkit-font-smoothing:antialiased }
main { max-width:67rem; padding:0 1.5rem 2.5rem; margin:auto }
h1,h2,p,dl,dd { margin:0 }
h1,h2 { letter-spacing:-.025em; font-weight:650; line-height:1.3 }
h1 { display:flex; align-items:center; gap:.65rem; font-size:1.55rem }
h1 svg { fill:var(--tool0) }
h2 { font-size:1.25rem }
header,.row,.filters,.segments,.stats,.legend,.scale { display:flex; align-items:center }
header,.row,.scale { justify-content:space-between }
header,.row,.filters { flex-wrap:wrap; gap:.9rem }
header { padding:1.65rem 0 1.35rem }
.segments { padding:3px; gap:2px; border-radius:12px; background:var(--track) }
button,select { cursor:pointer; border:none; color:var(--label); line-height:1.25;
  font-family:inherit; font-size:.9rem; font-weight:500; min-height:36px; border-radius:9px;
  padding:0 .95rem; white-space:nowrap; background:transparent }
button { min-width:4.25rem; color:var(--secondary) }
button[aria-pressed=true] { background:var(--surface); color:var(--label);
  box-shadow:0 1px 3px #0002; font-weight:650 }
button:hover,select:hover { color:var(--focus) }
button:active { background:var(--bg) }
select { min-height:42px; background:var(--surface); border:1px solid var(--line);
  max-width:16rem; text-overflow:ellipsis }
:focus-visible { outline:3px solid var(--focus); outline-offset:3px }
section { background:var(--surface); border:1px solid var(--line); border-radius:22px;
  padding:1.8rem 2rem; margin-bottom:1.25rem }
#number { font-size:clamp(2.65rem,6vw,3.6rem); line-height:1.05; font-weight:680;
  letter-spacing:-.055em; margin-right:.48rem }
#total { font-size:1.35rem; font-weight:500; letter-spacing:-.025em }
#dates,dt,footer,#other,.scale,.gridline span,.last { color:var(--secondary) }
#dates { font-size:.93rem; margin-top:.5rem }
.stats { gap:clamp(1.4rem,5vw,3.6rem) }
dt { font-size:.87rem }
dd { font-size:1.5rem; margin-top:.2rem; font-weight:600; letter-spacing:-.025em }
#caption { margin-top:2.25rem; margin-bottom:1.4rem; font-size:.92rem }
#inspect { font-weight:600 }
.legend { flex-wrap:wrap; gap:.35rem 1.3rem }
.legend span { white-space:nowrap }
.legend b { margin-left:.4rem; font-weight:600 }
.dot { display:inline-block; border-radius:50%; width:.62rem; height:.62rem; margin-right:.42rem }
#chart { padding-right:3.8rem }
#plot { position:relative; height:14rem; display:flex; cursor:crosshair; touch-action:pan-y; user-select:none }
.gridline { position:absolute; width:100%; border-bottom:1px dashed var(--line); pointer-events:none }
.gridline:first-child { border-bottom-style:solid }
.gridline span { position:absolute; left:100%; width:3.8rem; text-align:right;
  transform:translateY(-50%); font-size:.81rem }
.bar { display:flex; align-items:end; justify-content:center; flex:1; position:relative }
.bar.selected { background:var(--track); border-radius:6px 6px 0 0 }
.bar.selected .stack { outline:2px solid var(--label); outline-offset:1px }
.stack { overflow:hidden; border-radius:5px 5px 0 0; display:flex; flex-direction:column-reverse;
  width:min(72%,2.4rem) }
.scale { margin-top:.62rem; font-size:.84rem }
.split { display:grid; grid-template-columns:repeat(4,1fr); border-top:1px solid var(--line);
  margin-top:1.75rem; padding-top:1.25rem; gap:1rem }
.split dd { font-size:1.25rem }
#other,footer { font-size:.85rem }
#other { margin-top:1rem }
#empty { padding:2.2rem 0; text-align:center }
#list { padding-bottom:.8rem }
table { border-collapse:collapse; width:100%; margin-top:.85rem; font-size:.95rem }
th,td { text-align:right; padding:.95rem 0; border-bottom:1px solid var(--line) }
th:first-child { text-align:left; overflow-wrap:anywhere; max-width:14rem }
thead th { color:var(--secondary); font-size:.86rem; font-weight:500; padding:.7rem 0 }
tbody th,td:last-child { font-weight:600 }
tr:last-child td,tbody tr:last-child th { border-bottom:0 }
td.share { width:25% }
.track { display:inline-block; height:.42rem; width:55%; background:var(--track);
  border-radius:1rem; margin-right:.9rem; vertical-align:middle; overflow:hidden }
.track i { display:block; height:100%; background:var(--tool0); border-radius:inherit }
.share span { display:inline-block; width:4.2rem }
.small { display:none }
footer { padding:0 .4rem }
[hidden] { display:none!important }
@media (max-width:48rem) {
  main { padding:0 .85rem 1.5rem }
  header { padding:1.25rem .15rem .9rem }
  h1 { font-size:1.4rem }
  section { padding:1.25rem; border-radius:18px }
  .filters { width:100%; gap:.65rem; flex-wrap:nowrap }
  select { min-width:0; flex:1; min-height:50px; padding:0 .5rem; max-width:none }
  button { min-height:44px; min-width:3.45rem; padding:0 .5rem }
  .stats { width:100%; justify-content:space-between; gap:.5rem }
  dd { font-size:1.25rem }
  #caption { margin-top:1.6rem; gap:.6rem; margin-bottom:1rem }
  .legend { width:100%; font-size:.81rem; justify-content:space-between; gap:.5rem .25rem }
  .legend b { display:block; margin:.14rem 0 0 1rem; font-size:.9rem }
  #plot { height:10rem }
  .split { grid-template-columns:repeat(2,1fr); margin-top:1rem; padding-top:1rem }
  .wide,.track { display:none }
  .small { display:block; font-size:.8rem; color:var(--secondary); font-weight:400; margin-top:.24rem }
  td.share { width:22%; padding-right:.7rem }
  .share span { width:auto }
  th:first-child { width:47% }
  table { font-size:.9rem }
  #list { padding-bottom:.4rem }
}
@media (max-width:23rem) {
  .filters { flex-wrap:wrap }
  select,.segments { width:100%; flex:auto }
  button { flex:1 }
  section { padding:1rem }
  .legend { font-size:.75rem }
  .scale span:nth-child(even):not(:last-child) { display:none }
}
@media (forced-colors:active) {
  button[aria-pressed=true] { outline:1px solid ButtonText }
  .stack { background:CanvasText }
  .bar.selected { outline:1px solid Highlight }
}
</style>
<main>
<header>
  <h1><svg width="26" height="26" viewBox="0 0 26 26" aria-hidden="true">
    <rect x="1" y="8" width="3.5" height="10" rx="1.75"/><rect x="6" y="3" width="3.5" height="20" rx="1.75"/>
    <rect x="11" y="6" width="3.5" height="14" rx="1.75"/><rect x="16" y=".5" width="3.5" height="25" rx="1.75"/>
    <rect x="21" y="8" width="3.5" height="10" rx="1.75"/></svg>Token Tracker</h1>
  <div class="filters">
    <select id="device" aria-label="选择设备"><option value="">全部设备</option></select>
    <div class="segments" id="period" role="group" aria-label="时间范围">
      <button value="30">30 天</button><button value="90">90 天</button><button value="0">全部</button>
    </div>
  </div>
</header>
<noscript>请启用 JavaScript 查看本地用量明细。</noscript>
<section aria-label="Token 用量">
  <div class="row" aria-live="polite" aria-atomic="true">
    <div>
      <p id="total"><span id="number"></span>tokens</p>
      <p id="dates"></p>
    </div>
    <dl class="stats">
      <div><dt>活跃天数</dt><dd id="days"></dd></div>
      <div><dt>用量事件</dt><dd id="events"></dd></div>
      <div><dt>活跃设备</dt><dd id="machines"></dd></div>
    </dl>
  </div>
  <p id="empty" role="status" hidden></p>
  <div id="graph">
    <div class="row" id="caption"><span id="inspect"></span><div class="legend" id="legend"></div></div>
    <div id="chart">
      <div id="plot" role="slider" tabindex="0" aria-valuemin="0" aria-label="查看分时用量，按左右方向键切换，按 Esc 返回总计"></div>
      <div class="scale" aria-hidden="true" id="scale"></div>
    </div>
    <dl class="split">
      <div><dt>非缓存输入</dt><dd id="input"></dd></div>
      <div><dt>输出</dt><dd id="output"></dd></div>
      <div><dt>缓存写入</dt><dd id="writes"></dd></div>
      <div><dt>缓存读取</dt><dd id="reads"></dd></div>
    </dl>
    <p id="other" hidden></p>
  </div>
</section>
<section id="list" aria-label="用量明细">
  <div class="row">
    <h2>用量明细</h2>
    <div class="segments" id="group" role="group" aria-label="统计维度">
      <button value="device">设备</button><button value="tool">工具</button><button value="model">模型</button>
    </div>
  </div>
  <table aria-label="按用量排名，含最近活动时间和事件次数">
    <thead><tr><th id="category"></th><th class="wide">最近活动 (UTC)</th>
      <th class="wide">事件</th><th>占比</th><th>Tokens</th></tr></thead>
    <tbody id="ranks"></tbody>
  </table>
</section>
<footer>时间均为 UTC，30 天和 90 天从最新记录向前计算。总量包含缓存读取与写入。</footer>
</main>
<script type="application/json" id="usage">@usage@</script>
<script>
"use strict";
const $ = id => document.getElementById(id);
const {rows, tools} = JSON.parse($("usage").textContent);
const day = stamp => Date.parse(stamp.slice(0,10) + "T00:00:00Z") / 86400000;
const date = d => new Date(d * 86400000).toISOString().slice(0,10);
const short = d => date(d).slice(5).replace("-", "/");
const compact = new Intl.NumberFormat("en-US", {notation:"compact", maximumFractionDigits:2});
const number = n => compact.format(n);
const exact = n => n.toLocaleString("en-US");
const color = i => "var(--tool" + i + ")";
const plot = $("plot");
const devices = [...new Set(rows.map(r => r.device))].sort();
for (const name of devices) $("device").add(new Option(name,name));
const activeTools = tools.map((_,i) => i).filter(i => rows.some(r => r.tool === i));
let period = "0", group = "device", points = [], position = 0, current, baseLabel;
function add(parent, tag, text = "", style = "") {
  const node = document.createElement(tag);
  node.className = style;
  node.textContent = text;
  parent.append(node);
  return node;
}
function totals() {
  return {total:0, events:0, reads:0, writes:0, input:0, output:0, last:"", byTool:tools.map(() => 0)};
}
function count(t, r) {
  for (const key of ["total","events","input","output","reads","writes"]) t[key] += r[key];
  if (t.last < r.last) t.last = r.last;
  t.byTool[r.tool] += r.total;
}
function detail(index) {
  position = index;
  const p = index ? points[index-1] : current;
  plot.querySelector(".selected")?.classList.remove("selected");
  if (index) p.bar.classList.add("selected");
  const title = index ? p.label + " · " + number(p.total) + " tokens" : baseLabel;
  $("inspect").textContent = title;
  const legend = $("legend");
  legend.replaceChildren();
  const spoken = [index ? p.label : "总计", exact(p.total) + " tokens"];
  for (const i of activeTools) {
    const item = add(legend,"span");
    add(item,"i","","dot").style.background = color(i);
    item.append(tools[i]);
    add(item,"b",number(p.byTool[i]));
    spoken.push(tools[i] + " " + exact(p.byTool[i]));
  }
  for (const key of ["input","output","reads","writes"]) {
    $(key).textContent = number(p[key]);
    $(key).title = exact(p[key]);
  }
  const other = p.total - p.input - p.output - p.reads - p.writes;
  $("other").hidden = !other;
  $("other").textContent = "总量还包含 " + exact(other) + " 个未分类 tokens。";
  plot.setAttribute("aria-valuenow", index);
  plot.setAttribute("aria-valuetext", spoken.join("，"));
}
function chart(records, first, last) {
  // Weeks begin on Monday. Keep the first and last partial intervals in range.
  const length = last - first + 1;
  const step = length <= 35 ? 1 : Math.ceil(length / 364) * 7;
  const anchor = step === 1 ? first : first - (first+3)%7;
  baseLabel = step === 1 ? "每日用量" : step === 7 ? "每周用量" : "每 " + step/7 + " 周用量";
  points = Array.from({length:Math.floor((last-anchor)/step)+1}, (_,i) => {
    const start = Math.max(first, anchor + step*i), end = Math.min(last, anchor + step*(i+1)-1);
    const label = start === end ? short(start) : short(start) + " – " + short(end);
    return {...totals(),start,label};
  });
  for (const r of records) count(points[Math.floor((day(r.last)-anchor)/step)],r);
  const peak = Math.max(...points.map(p => p.total),1);
  const unit = 10 ** Math.floor(Math.log10(peak));
  const top = [1,1.2,1.6,2,2.4,3,4,5,6,8,10].find(n => n*unit >= peak)*unit;
  plot.replaceChildren();
  plot.setAttribute("aria-valuemax",points.length);
  for (const n of [0,1,2,3,4]) {
    const line = add(plot,"div","","gridline");
    line.style.bottom = n*25+"%";
    add(line,"span",number(top*n/4));
  }
  for (const p of points) {
    p.bar = add(plot,"div","","bar");
    if (!p.total) continue;
    const stack = add(p.bar,"div","","stack");
    stack.style.height = 100*p.total/top+"%";
    for (const i of activeTools) {
      const fill = add(stack,"div");
      fill.style.background = color(i);
      fill.style.height = 100*p.byTool[i]/p.total+"%";
    }
  }
  $("scale").replaceChildren();
  const ticks = Math.min(5,points.length);
  for (let i=0;i<ticks;i++) {
    const p = points[Math.round(i*(points.length-1)/Math.max(ticks-1,1))];
    add($("scale"),"span",short(p.start));
  }
  detail(0);
}
function rank(records, history) {
  const entries = new Map();
  for (const r of records) {
    if (!entries.has(r[group])) entries.set(r[group],totals());
    count(entries.get(r[group]),r);
  }
  if (group === "device") {
    for (const r of history) {
      if (!entries.has(r.device)) entries.set(r.device,totals());
      const t = entries.get(r.device);
      if (t.last < r.last) t.last = r.last;
    }
  }
  $("category").textContent = {device:"设备",tool:"工具",model:"模型"}[group];
  $("ranks").replaceChildren();
  for (const [key,t] of [...entries].sort((a,b) => b[1].total - a[1].total)) {
    const row = add($("ranks"),"tr");
    const name = add(row,"th",group === "tool" ? tools[key] : key);
    name.scope = "row";
    add(name,"span",t.last,"small");
    add(row,"td",t.last,"last wide");
    add(row,"td",exact(t.events),"wide");
    const share = current.total ? 100*t.total/current.total : 0;
    const cell = add(row,"td","","share");
    const fill = add(add(cell,"i","","track"),"i");
    fill.style.width = share + "%";
    if (group === "tool") fill.style.background = color(key);
    add(cell,"span",share > 0 && share < .1 ? "<0.1%" : share.toFixed(1) + "%");
    const amount = add(row,"td",number(t.total));
    amount.title = exact(t.total);
    add(amount,"span",exact(t.events) + " 次","small");
  }
  if (!entries.size) {
    const empty = add(add($("ranks"),"tr"),"td","所选时段没有记录");
    empty.colSpan = 5;
  }
}
function update() {
  const chosen = $("device").value;
  const history = rows.filter(r => !chosen || r.device === chosen);
  const last = day(rows[rows.length-1].last);
  const first = +period ? last - period + 1 : day(rows[0].last);
  const records = history.filter(r => day(r.last) >= first);
  current = totals();
  for (const r of records) count(current,r);
  const active = new Set(records.map(r => day(r.last))).size;
  $("number").textContent = number(current.total);
  $("number").title = exact(current.total);
  $("number").setAttribute("aria-label",exact(current.total));
  $("dates").textContent = (first === last ? date(first) : date(first) + " – " + date(last)) + " · UTC";
  $("days").textContent = exact(active);
  $("events").textContent = exact(current.events);
  $("machines").textContent = new Set(records.map(r => r.device)).size;
  $("empty").hidden = !!current.total;
  $("graph").hidden = !current.total;
  $("empty").textContent = "此时段没有记录。选择「全部」可查看历史用量。";
  if (current.total) chart(records,first,last);
  rank(records,history);
  for (const button of document.querySelectorAll(".segments button")) {
    button.setAttribute("aria-pressed",button.value === group || button.value === period);
  }
}
function point(event) {
  const rect = plot.getBoundingClientRect();
  const index = Math.floor((event.clientX-rect.left)/rect.width*points.length)+1;
  const next = Math.min(points.length,Math.max(1,index));
  if (position !== next) detail(next);
}
plot.onpointerdown = point;
plot.onpointermove = point;
plot.onpointerleave = e => { if (e.pointerType === "mouse") detail(0) };
plot.onblur = () => detail(0);
plot.onkeydown = e => {
  const next = {ArrowLeft:position-1, ArrowRight:position+1, ArrowUp:position+1,
    ArrowDown:position-1, Home:0, End:points.length, Escape:0}[e.key];
  if (next !== undefined) {
    e.preventDefault();
    detail(Math.min(points.length, Math.max(0,next)));
  }
};
$("device").onchange = update;
for (const button of document.querySelectorAll(".segments button")) {
  button.onclick = () => {
    if (button.parentNode.id === "period") period = button.value;
    else group = button.value;
    update();
  };
}
if (rows.length) update();
else {
  document.querySelector(".filters").hidden = $("list").hidden = $("graph").hidden = true;
  $("empty").hidden = false;
  document.querySelector("section .row").hidden = true;
  $("empty").textContent = "暂无用量记录。请先同步设备，再生成看板。";
}
</script>
</html>
"""
