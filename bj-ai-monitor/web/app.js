"use strict";

const $ = selector => document.querySelector(selector);
const $$ = selector => Array.from(document.querySelectorAll(selector));
const node = (tag, name, value) => {
  const e = document.createElement(tag);
  if (name) e.className = name;
  if (value != null) e.textContent = value;
  return e;
};
const put = (selector, value) => { $(selector).textContent = value; };
const labels = {
  test:"补充测试", docs:"文档整理", implement:"功能开发", review:"代码审查", inspect:"阅读定位",
  diagnose:"问题排查", refactor:"重构优化", direct:"独立使用", batch:"批量处理", bounded:"边界明确",
  second_opinion:"独立复核", long_read:"大量阅读", skill:"Skill 委派", auto:"自动判断",
  accepted:"已通过", fixed:"修正后通过", takeover:"已接管", rejected:"已舍弃", unverified:"未验证",
  retried:"已重试", usage:"已记录", running:"运行中", done:"待验收", stalled:"无进展",
  interrupted:"已中断", worker_failed:"执行失败", invalid_output:"候选无效", timeout:"超时",
  bad_stream:"事件异常", step_limit:"步数上限", cost_limit:"费用上限", missing_usage:"费用待核",
  environment_error:"环境异常", eco:"节省额度", "codex-only":"仅 Codex", sufficient:"额度充足",
  five:"5 小时额度偏紧", week:"周额度偏紧", unknown:"暂无有效快照",
  estimate:"估算", adjusted:"已核对", pending:"待核", low:"低", high:"高",
  scope:"越界", requirements:"需求偏差", quality:"质量", environment:"环境", cost:"费用", other:"其他"
};
const label = s => Object.hasOwn(labels, s) ? labels[s] : s || "—";
const kind = r => r.cny == null ? "pending" : r.adjusted ? "adjusted" : "estimate";
const result = r => r.result || r.state;
const money = n => n == null ? "—" : (n > 0 && n < .01 ? "<¥0.01" : "¥" + n.toFixed(2));
const sum = rows => rows.reduce((a, r) => a + (r.cny || 0), 0);
const displaySum = rows => rows.length && rows.every(r => r.cny == null) ? "待核" : money(sum(rows));
const day = ts => Math.floor((ts + 28800) / 86400);
const iso = ts => new Date((ts + 28800) * 1000).toISOString();
const dateKey = ts => iso(ts).slice(0, 7);
const dateText = ts => iso(ts).slice(5, 16).replace("T", " ").replace("-", "/");
const timeText = ts => iso(ts).slice(11, 16);
const duration = val => val == null ? "—" : val < 60 ? val.toFixed(1).replace(/\.0$/, "") + " 秒"
  : Math.floor(val/60) + " 分 " + Math.floor(val%60) + " 秒";

let data, days = "7", page = 0, expanded = null, periodRows = [], busy = false;
const pageSize = 8;
const emptyData = () => !data.ledger && !data.records.length;
function theme(dark) {
  document.documentElement.classList.toggle("dark", dark);
  $("#theme use").setAttribute("href", dark ? "#sun" : "#moon");
}
theme(localStorage.theme ? localStorage.theme === "dark" : matchMedia("(prefers-color-scheme:dark)").matches);
$("#theme").onclick = () => {
  const dark = !document.documentElement.classList.contains("dark");
  theme(dark);
  localStorage.theme = dark ? "dark" : "light";
};
for (let n = 0; n < 18; n++) {
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", `M 0 ${180+n*4} C 105 ${155-n*2} 129 ${10+n*5} 252 ${31-n*4}`);
  $(".wave").append(path);
}

function quotaCard(key) {
  const {sample, valid} = data.quota;
  const w = sample?.windows[key];
  const visible = w && w.reset > data.now && sample.time <= data.now;
  const card = $("#" + key);
  card.classList.toggle("stale", !valid);
  card.classList.toggle("low", !!(visible && valid && w.left < 20));
  card.querySelector("strong").textContent = visible ? w.left + "%" : "—";
  card.querySelector(".ring").style.setProperty("--left", (visible ? w.left : 0) + "%");
  let text = "尚无额度快照";
  if (!data.codex) text = "未配置个人日志";
  else if (visible) {
    const diff = Math.ceil((w.reset - data.now) / 60);
    const reset = diff >= 1440 ? dateText(w.reset) :
      (diff >= 60 ? Math.floor(diff/60) + " 小时 " : "") + diff%60 + " 分后";
    text = valid ? reset + "重置" : "旧快照 · 未用于分配";
  } else if (w) text = "等待更新快照";
  card.querySelector("p").textContent = text;
  card.title = visible ? "重置时间 " + dateText(w.reset) : text;
}
function summary() {
  const {records, now, quota:q, demo, enabled, budget} = data;
  const month = records.filter(r => dateKey(r.ts) === dateKey(now));
  const today = month.filter(r => day(r.ts) === day(now));
  const missing = month.filter(r => r.cny == null).length;
  $("#demo").hidden = !demo;
  $("#mode").hidden = false;
  const inactive = !demo && !enabled;
  put("#mode", inactive ? "委派已关闭" : q.allow ? "可按需委派" : "Codex 优先");
  $("#mode").className = "indicator" + (inactive ? " neutral" : q.allow ? " warn" : "");
  put("#monthly", emptyData() ? "—" : displaySum(month));
  put("#today", emptyData() ? "—" : displaySum(today));
  const skillSpend = sum(month.filter(r => r.source === "skill"));
  put("#budget", "委派预算 " + money(budget));
  $("#progress").style.width = Math.min(100, 100*skillSpend/budget) + "%";
  $(".track").title = "本月 Skill 已知费用 " + money(skillSpend);
  quotaCard("five");
  quotaCard("week");
  put("#snapshot", q.sample ? "额度快照 " + dateText(q.sample.time) : "无额度快照");
  const alerts = [...data.warnings];
  if (missing) alerts.push(`本月有 ${missing} 笔费用待核，合计只含已知金额`);
  if (skillSpend >= budget) alerts.push("委派支出已达到月预算");
  if (!demo && !data.ledger) alerts.push("尚未读到本机委派账本。可在「数据源与配置」查看接入方式。");
  if (!demo && !data.independent && data.ledger) alerts.push("当前仅统计 Skill 委派，未接入独立 dsh 会话。");
  $("#notice").hidden = !alerts.length;
  put("#notice", alerts.join("　"));
}

function chart() {
  const n = days === "month" ? Number(iso(data.now).slice(8,10)) : Number(days);
  const first = day(data.now) - n + 1;
  periodRows = data.records.filter(r => day(r.ts) >= first && day(r.ts) < first+n);
  const bars = Array.from({length:n}, () => ({skill:0, direct:0, pending:0}));
  for (const r of periodRows) {
    const b = bars[day(r.ts)-first];
    if (r.cny == null) b.pending++;
    else b[r.source] += r.cny;
  }
  const max = Math.max(...bars.map(b => b.skill + b.direct), .01);
  const unit = 10 ** Math.floor(Math.log10(max / 4));
  const step = Math.ceil(max/(4*unit)) * unit;
  const plot = $("#plot");
  plot.replaceChildren();
  for (let i = 0; i <= 4; i++) {
    const tick = node("div", "tick");
    tick.style.bottom = 25*i + "%";
    tick.append(node("span", "", "¥" + Number((step*i).toFixed(4))));
    plot.append(tick);
  }
  bars.forEach((b, i) => {
    const label = i === n-1 ? "今天" : dateText((first+i)*86400).slice(0,5);
    const btn = node("button", "col");
    btn.classList.toggle("right", i >= n/2);
    btn.classList.toggle("pending", b.pending > 0);
    const stack = node("span", "stack");
    const amount = b.skill + b.direct;
    stack.style.height = amount / (4*step)*100 + "%";
    if (amount) stack.style.minHeight = "2px";
    for (const k of ["skill","direct"]) {
      const segment = node("i");
      segment.style.height = (amount ? 100*b[k]/amount : 0) + "%";
      stack.append(segment);
    }
    const info = [label + "  ·  " + (amount === 0 && b.pending ? "待核" : money(amount)),
      "Skill 委派  " + money(b.skill), "独立使用  " + (data.independent ? money(b.direct) : "未接入")];
    if (b.pending) info.push("待核 " + b.pending + " 笔");
    btn.setAttribute("aria-label", info.join("，"));
    btn.append(stack, node("span", "tip", info.join("\n")));
    btn.onclick = () => btn.focus();
    const spacing = Math.ceil(n/(innerWidth < 620 ? 6 : 9));
    if (i === n-1 || (i%spacing===0 && i <= n-1-spacing)) btn.append(node("time", "", label));
    plot.append(btn);
  });
  put("#period-label", (days==="month" ? "本月" : "近 " + n + " 天") + "已知支出");
  put("#total", emptyData() ? "—" : displaySum(periodRows));
  put("#delegated", data.ledger ? displaySum(periodRows.filter(r=>r.source==="skill")) : "未接入");
  put("#direct", data.independent ? displaySum(periodRows.filter(r=>r.source==="direct")) : "未接入");
  put("#times", "共 " + periodRows.length + " 笔");
  put("#pending", "待核 " + periodRows.filter(r=>r.cny==null).length + " 笔");
  options("project", "全部项目");
  options("purpose", "全部用途");
  table();
}

function options(key, title) {
  const select = $("#"+key);
  const current = select.value;
  const values = [...new Set(periodRows.map(r=>r[key]))].sort();
  select.replaceChildren(new Option(title, ""));
  for (const value of values) select.add(new Option(key === "purpose" ? label(value) : value, value));
  if (values.includes(current)) select.value=current;
}
function definitions(pairs) {
  const list = node("dl");
  for (const [k, v] of pairs) {
    const box = node("div");
    box.append(node("dt","",k), node("dd","",v ?? "—"));
    list.append(box);
  }
  return list;
}
function details(r) {
  const fields = [
    ["来源", label(r.source)], ["用途", label(r.purpose)], ["模型", r.model],
    ["耗时", duration(r.seconds)], ["费用状态", label(kind(r)) + (r.cny == null ? "" : " · ¥" + Number(r.cny.toFixed(7)))],
    ["未缓存输入",r.tokens?.input], ["缓存输入",r.tokens?.cache], ["输出",r.tokens?.output]
  ];
  if (r.source === "skill") {
    fields.push(["分工原因", label(r.reason)],["额度判断",label(r.allocation)],
      ["执行序号", r.attempt + (r.resumed ? " · 续做" : "")],["推理步骤",r.steps],
      ["工具调用 / 错误", (r.tools ?? "—") + " / " + (r.errors ?? "—")],
      ["执行状态",label(r.state)],["验收问题",label(r.issue)],["任务 / 尝试",r.id]);
  }
  const tr = node("tr", "detail");
  const td = node("td");
  td.colSpan=8;
  td.append(definitions(fields));
  tr.append(td);
  return tr;
}
function table() {
  const body = $("#rows");
  const filtered = periodRows.filter(r => ["project","purpose","kind"].every(k=>{
    const val=$("#"+k).value;
    return !val || (k === "kind" ? kind(r) : r[k]) === val;
  }));
  const pages = Math.ceil(filtered.length/pageSize);
  page = Math.max(0, Math.min(page,pages-1));
  body.replaceChildren();
  put("#count", filtered.length);
  $("#empty").hidden = !!filtered.length;
  put("#empty", emptyData() ? "还没有账本记录" : "当前范围没有匹配记录");
  $(".pager").hidden = pages < 2;
  $("#prev").disabled = !page;
  $("#next").disabled = page >= pages-1;
  put("#pages", (page+1) + " / " + pages);
  for (const r of filtered.slice(page*pageSize,(page+1)*pageSize)) {
    const open = expanded === r.id;
    const tr = node("tr", open ? "open" : "");
    const project = node("td");
    const avatar = r.project.slice(0,1).toUpperCase();
    project.append(node("span","avatar c" + (avatar.charCodeAt(0)%3),avatar), r.project);
    project.title = r.project;
    const outcome = result(r);
    const status = node("td");
    const tone = ["fixed","accepted"].includes(outcome) ? "" : ["usage","done","retried","running"].includes(outcome) ? " neutral" : " warn";
    status.append(node("span", "tag"+tone, label(outcome)));
    const toggle = node("button","icon");
    toggle.innerHTML = '<svg aria-hidden="true"><use href="#down"/></svg>';
    toggle.setAttribute("aria-expanded",String(open));
    toggle.setAttribute("aria-label", (open ? "收起" : "展开")+"记录 "+dateText(r.ts)+" "+r.project);
    const last=node("td");
    last.append(toggle);
    const cost=node("td","",r.cny==null?"待核":money(r.cny));
    cost.title=label(kind(r));
    tr.append(node("td","",dateText(r.ts)),project,node("td","",label(r.purpose)),
      node("td","",r.model),node("td","",duration(r.seconds)),cost,status,last);
    tr.onclick = () => {
      const focus = document.activeElement === toggle;
      const index = [...body.querySelectorAll("button")].indexOf(toggle);
      expanded = open ? null : r.id;
      table();
      if (focus) body.querySelectorAll("button")[index]?.focus({preventScroll:true});
    };
    body.append(tr);
    if (open) body.append(details(r));
  }
}

function showInfo() {
  const content = $("#info");
  content.replaceChildren();
  if (data) {
    const q = data.quota;
    const sources = Object.values(data.lifetime);
    const historical = key => sources.reduce((v,s) => v+s[key], 0);
    const total = historical("estimated")+historical("settled");
    content.append(definitions([
      ["累计已知支出", emptyData() ? "—" : money(total)],["累计待核",historical("pending")+" 笔"],
      ["其中估算",money(historical("estimated"))],["其中已核对",money(historical("settled"))],
      ["来源",data.demo?"模拟数据":"本机只读"],["Skill", data.enabled?"已开启配置":"未启用"],
      ["分工模式",label(q.mode)],["额度判断",label(q.reason)],
      ["Codex 额度日志",data.codex?"已指定":"未配置"],["委派账本",data.ledger?"已读取":"尚无记录"],
      ["独立 dsh 会话",data.independent?"已指定":"未接入"],["最近刷新",dateText(data.now)]
    ]));
    content.append(node("p","",data.demo?"演示模式仅展示生成的样例，不读取个人文件。":
      "面板只读，每分钟刷新。用 --policy 指定个人配置，codex_roots 只填写个人日志目录。--dsh-dir 可选接入独立会话。"));
  }
  content.append(node("p","","顶部总额含已接入的独立消费，预算条只计算 Skill 委派。委派按执行次数计，独立会话按去重后的用量记录计。"));
  $("#settings").showModal();
}
$("#mode").onclick = $("#config").onclick = showInfo;
$("#close").onclick=()=>$("#settings").close();
$$(".periods button").forEach(btn => btn.onclick=()=>{
  days = btn.dataset.days;
  page=0;
  expanded=null;
  $$(".periods button").forEach(b=>b.setAttribute("aria-pressed",String(b===btn)));
  chart();
});
$$("select").forEach(e=>e.onchange=()=>{page=0; expanded=null; table();});
$("#prev").onclick=()=>{page--; expanded=null; table();};
$("#next").onclick=()=>{page++; expanded=null; table();};

async function update() {
  if (busy) return;
  busy=true;
  $("#reload").disabled=true;
  put("#sync","正在读取");
  try {
    const res=await fetch("/api/usage",{cache:"no-store"});
    if (!res.ok) throw new Error("load");
    data = await res.json();
    data.records.sort((a,b)=>b.ts-a.ts);
    summary();
    chart();
    $("#content").hidden=false;
    put("#sync","更新于 "+timeText(data.now));
  } catch {
    put("#sync","刷新失败");
    $("#notice").hidden=false;
    put("#notice","无法刷新，请检查本地服务和配置文件。" + (data ? "下方为上次显示的数据。" : ""));
  } finally {
    busy=false;
    $("#reload").disabled=false;
  }
}
$("#reload").onclick=update;
setInterval(()=>{ if (!document.hidden) update(); },60000);
update();
