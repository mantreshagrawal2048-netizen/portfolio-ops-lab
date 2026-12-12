/* Portfolio Operations & Risk Lab: one script for every page.
   Each page's <body data-page="..."> says which module to draw. The script loads that
   module's JSON file from /data (written every business day by pipeline.py), then builds
   the tables and charts. No libraries: plain JavaScript and SVG. */

const PAGES = [
  ["index.html", "Overview", "overview"],
  ["prices.html", "Market data", "prices", "01"],
  ["trades.html", "Trades", "trades", "02"],
  ["confirmations.html", "Confirmations", "confirmations", "03"],
  ["positions.html", "Positions", "positions", "04"],
  ["reconciliation.html", "Reconciliation", "reconciliation", "05"],
  ["pnl.html", "P&L / NAV", "pnl", "06"],
  ["risk.html", "Risk", "risk", "07"],
  ["performance.html", "Performance", "performance", "08"],
  ["report.html", "Daily report", "report", "09"],
];
const REPO = "https://github.com/mantreshagrawal2048-netizen/portfolio-ops-lab";
const PAGE = document.body.dataset.page;

/* ---------------- formatting ---------------- */
const nf = (d) => new Intl.NumberFormat("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
const num = (x, d = 0) => (x == null ? "–" : nf(d).format(x));
const usd = (x, d = 0) => (x == null ? "–" : (x < 0 ? "−$" : "$") + nf(d).format(Math.abs(x)));
const usdS = (x) => (x == null ? "–" : (x > 0 ? "+" : x < 0 ? "−" : "") + "$" + nf(0).format(Math.abs(x)));
const pct = (x, d = 2) => (x == null ? "–" : (x > 0 ? "+" : x < 0 ? "−" : "") + nf(d).format(Math.abs(x)) + "%");
const pctU = (x, d = 2) => (x == null ? "–" : nf(d).format(x) + "%");
const big = (x) => {
  if (x == null) return "–";
  const a = Math.abs(x), s = x < 0 ? "−" : "";
  if (a >= 1e9) return s + "$" + nf(2).format(a / 1e9) + "bn";
  if (a >= 1e6) return s + "$" + nf(2).format(a / 1e6) + "m";
  if (a >= 1e3) return s + "$" + nf(1).format(a / 1e3) + "k";
  return s + "$" + nf(0).format(a);
};
const sign = (x) => (x > 0 ? "pos" : x < 0 ? "neg" : "");
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fdate = (s) => {
  if (!s) return "–";
  const [y, m, d] = String(s).slice(0, 10).split("-").map(Number);
  return `${d} ${["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][m - 1]} ${y}`;
};
const $ = (sel) => document.querySelector(sel);
const load = (name) => fetch(`data/${name}.json?v=${Date.now()}`).then((r) => {
  if (!r.ok) throw new Error(name);
  return r.json();
});

/* ---------------- page frame: top bar + footer ---------------- */
function frame() {
  const links = PAGES.map(([href, label, key]) =>
    `<a href="${href}" class="${key === PAGE ? "on" : ""}">${label}</a>`).join("");
  document.body.insertAdjacentHTML("afterbegin", `
  <header class="nav"><div class="wrap">
    <a class="brand" href="index.html"><span class="mark">OR</span>Portfolio Ops Lab</a>
    <span class="spacer"></span>
    <span class="status" id="asof"></span>
  </div>
  <nav class="subnav"><div class="wrap">${links}</div></nav></header>`);
  document.body.insertAdjacentHTML("beforeend", `
  <footer><div class="wrap">
    <span>Built by Mantresh Agrawal &middot; MS Finance, Simon Business School, University of Rochester</span>
    <span><a href="https://mantreshagrawal2048-netizen.github.io/Portfolio-1/">Portfolio</a> &nbsp;&middot;&nbsp;
    <a href="https://www.linkedin.com/in/mantresh-agrawal/">LinkedIn</a> &nbsp;&middot;&nbsp;
    <a href="${REPO}">Code</a></span>
  </div><div class="wrap fine">Prices are real daily closes from Yahoo Finance. The fund, its investors, trades, broker
  confirmations and custodian statement are simulated with fixed rules so every module has realistic data to work on.
  Not investment advice.</div></footer>`);
  load("meta").then((m) => {
    $("#asof").innerHTML = `DATA AS OF <b>${fdate(m.as_of).toUpperCase()}</b>`;
  }).catch(() => {});
}

function head(num_, title, lead, tag = "Simulated") {
  return `<section class="page-head"><div class="wrap">
    <span class="eyebrow"><span class="dot"></span>Module ${num_}</span>
    <h1>${title}</h1><p class="lead">${lead}</p>
    <div class="pills"><span class="pill">${tag}</span><span class="pill" id="pill-asof"></span></div>
  </div></section>`;
}
const kpis = (items) => `<div class="kpis">${items.map(([k, v, cls = "", sub = ""]) =>
  `<div class="kpi"><div class="k">${k}</div><div class="v ${cls}">${v}</div>${sub ? `<div class="s">${sub}</div>` : ""}</div>`).join("")}</div>`;
const panel = (title, body, note = "") =>
  `<div class="panel"><div class="panel-h"><h3>${title}</h3>${note ? `<span class="note">${note}</span>` : ""}</div>${body}</div>`;
const how = (items) => `<div class="how"><div class="eyebrow"><span class="dot"></span>How this works on a real desk</div>
  <ul>${items.map((i) => `<li>${i}</li>`).join("")}</ul></div>`;
function table(cols, rows, opts = {}) {
  const th = cols.map((c) => `<th class="${c.r ? "r" : ""}">${c.h}</th>`).join("");
  const tr = rows.map((r) => `<tr class="${opts.rowClass ? opts.rowClass(r) : ""}">${cols.map((c) =>
    `<td class="${c.r ? "r" : ""} ${c.cls ? c.cls(r) : ""}">${c.f(r)}</td>`).join("")}</tr>`).join("");
  return `<div class="tbl"><table><thead><tr>${th}</tr></thead><tbody>${tr ||
    `<tr><td colspan="${cols.length}" class="empty">Nothing to show</td></tr>`}</tbody></table></div>`;
}
const badge = (t, kind) => `<span class="badge ${kind}">${esc(t)}</span>`;
const prBadge = (p) => badge(p, p === "P1" ? "red" : p === "P2" ? "amber" : "grey");

/* ---------------- charts (SVG) ---------------- */
function spark(vals, w = 110, h = 30) {
  const v = vals.filter((x) => x != null);
  if (v.length < 2) return "";
  const lo = Math.min(...v), hi = Math.max(...v), sx = w / (v.length - 1), sy = (h - 4) / ((hi - lo) || 1);
  const pts = v.map((y, i) => `${(i * sx).toFixed(1)},${(h - 2 - (y - lo) * sy).toFixed(1)}`).join(" ");
  const up = v[v.length - 1] >= v[0];
  return `<svg class="spark" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}"><polyline points="${pts}" fill="none"
    stroke="${up ? "var(--green)" : "var(--red)"}" stroke-width="1.4"/></svg>`;
}

function lineChart(series, opts = {}) {
  const W = 1000, H = opts.h || 300, L = 64, R = 16, T = 14, B = 30;
  const all = series.flatMap((s) => s.values.map((p) => p[1])).filter((v) => v != null);
  let lo = Math.min(...all), hi = Math.max(...all);
  if (opts.zero) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
  const pad = (hi - lo) * 0.08 || 1; lo -= pad; hi += pad;
  const n = series[0].values.length;
  const X = (i) => L + (i / Math.max(n - 1, 1)) * (W - L - R);
  const Y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const ticks = 5, step = (hi - lo) / ticks;
  let grid = "";
  for (let k = 0; k <= ticks; k++) {
    const v = lo + k * step;
    grid += `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" class="g"/><text x="${L - 8}" y="${Y(v) + 4}" class="ax" text-anchor="end">${(opts.fmt || ((x) => num(x, 1)))(v)}</text>`;
  }
  const dates = series[0].values.map((p) => p[0]);
  const xt = [0, Math.floor(n / 4), Math.floor(n / 2), Math.floor((3 * n) / 4), n - 1];
  xt.forEach((i) => { grid += `<text x="${X(i)}" y="${H - 8}" class="ax" text-anchor="middle">${fdate(dates[i]).slice(0, -5)}</text>`; });
  if (opts.zero) grid += `<line x1="${L}" x2="${W - R}" y1="${Y(0)}" y2="${Y(0)}" class="z"/>`;
  const paths = series.map((s) => {
    const d = s.values.map((p, i) => (p[1] == null ? "" : `${i ? "L" : "M"}${X(i).toFixed(1)},${Y(p[1]).toFixed(1)}`)).join("");
    const area = s.area ? `<path d="${d}L${X(n - 1)},${Y(Math.max(lo, 0))}L${X(0)},${Y(Math.max(lo, 0))}Z" fill="${s.color}" opacity=".08"/>` : "";
    return `${area}<path d="${d}" fill="none" stroke="${s.color}" stroke-width="${s.w || 2}" ${s.dash ? 'stroke-dasharray="5 4"' : ""}/>`;
  }).join("");
  const legend = series.length > 1 ? `<div class="legend">${series.map((s) =>
    `<span><i style="background:${s.color}"></i>${s.name}</span>`).join("")}</div>` : "";
  const id = "c" + Math.random().toString(36).slice(2, 8);
  setTimeout(() => hover(id, series, X, Y, dates, opts), 0);
  return `${legend}<div class="chart" id="${id}"><svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">${grid}${paths}
    <line class="cross" x1="0" x2="0" y1="${T}" y2="${H - B}" style="display:none"/></svg><div class="tip" style="display:none"></div></div>`;
}
function hover(id, series, X, Y, dates, opts) {
  const el = document.getElementById(id);
  if (!el) return;
  const svg = el.querySelector("svg"), tip = el.querySelector(".tip"), cross = el.querySelector(".cross");
  const n = dates.length;
  el.addEventListener("mousemove", (e) => {
    const r = svg.getBoundingClientRect();
    const x = ((e.clientX - r.left) / r.width) * 1000;
    let i = Math.round(((x - 64) / (1000 - 80)) * (n - 1));
    i = Math.max(0, Math.min(n - 1, i));
    cross.setAttribute("x1", X(i)); cross.setAttribute("x2", X(i)); cross.style.display = "";
    tip.style.display = "";
    tip.innerHTML = `<b>${fdate(dates[i])}</b>` + series.map((s) =>
      `<div><i style="background:${s.color}"></i>${s.name}: ${(opts.tip || opts.fmt || ((v) => num(v, 2)))(s.values[i][1])}</div>`).join("");
    const left = ((X(i) / 1000) * r.width);
    tip.style.left = Math.min(left + 12, r.width - 190) + "px";
  });
  el.addEventListener("mouseleave", () => { tip.style.display = "none"; cross.style.display = "none"; });
}

function bars(items, opts = {}) {
  // horizontal bars: items = [{label, value, sub?}]
  const max = Math.max(...items.map((i) => Math.abs(i.value)), 1e-9);
  const hasNeg = items.some((i) => i.value < 0);
  return `<div class="bars">${items.map((i) => {
    const w = (Math.abs(i.value) / max) * (hasNeg ? 50 : 100);
    const style = hasNeg ? (i.value < 0 ? `right:50%;width:${w}%` : `left:50%;width:${w}%`) : `left:0;width:${w}%`;
    return `<div class="bar-row"><div class="bl">${esc(i.label)}</div><div class="bt">${hasNeg ? '<span class="mid"></span>' : ""}
      <span class="bf ${opts.color ? "" : i.value < 0 ? "neg" : "pos"}" style="${style}${opts.color ? `;background:${opts.color}` : ""}"></span></div>
      <div class="bv ${opts.signed ? sign(i.value) : ""}">${(opts.fmt || ((v) => num(v, 2)))(i.value)}</div></div>`;
  }).join("")}</div>`;
}
function columns(vals, labels, opts = {}) {
  // vertical bars, e.g. daily P&L or a histogram
  const W = 1000, H = opts.h || 220, L = 60, B = 26, T = 10;
  const lo = Math.min(0, ...vals), hi = Math.max(0, ...vals);
  const Y = (v) => T + (1 - (v - lo) / ((hi - lo) || 1)) * (H - T - B);
  const bw = (W - L - 10) / vals.length;
  let s = `<line x1="${L}" x2="${W - 10}" y1="${Y(0)}" y2="${Y(0)}" class="z"/>`;
  [...new Set([hi, 0, lo])].forEach((v) => { s += `<text x="${L - 8}" y="${Y(v) + 4}" class="ax" text-anchor="end">${(opts.fmt || big)(v)}</text>`; });
  vals.forEach((v, i) => {
    const y = Math.min(Y(v), Y(0)), h = Math.abs(Y(v) - Y(0));
    const col = opts.colorFn ? opts.colorFn(i, v) : v >= 0 ? "var(--green)" : "var(--red)";
    s += `<rect x="${L + i * bw + bw * 0.15}" y="${y}" width="${bw * 0.7}" height="${Math.max(h, 0.5)}" fill="${col}" opacity=".85"><title>${esc(labels[i])}: ${(opts.tip || usdS)(v)}</title></rect>`;
  });
  if (opts.xlabels) opts.xlabels.forEach(([i, t]) => { s += `<text x="${L + i * bw + bw / 2}" y="${H - 6}" class="ax" text-anchor="middle">${t}</text>`; });
  return `<div class="chart"><svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">${s}</svg></div>`;
}

/* ---------------- module pages ---------------- */
const R = {};

R.overview = async () => {
  const r = await load("report");
  const set = (id, html) => { const el = document.getElementById(id); if (el) el.innerHTML = html; };
  set("ov-nav", big(r.pnl.nav));
  set("ov-npu", "$" + num(r.pnl.nav_per_unit, 4));
  set("ov-ret", pct(r.pnl.itd_return));
  set("ov-stp", pctU(r.confirmations.stp_rate, 1));
  set("ov-var", pctU(r.risk.var99_pct, 2));
  set("ov-asof", fdate(r.as_of));
  document.querySelectorAll("[data-live]").forEach((el) => {
    const k = el.dataset.live, v = {
      prices: `${r.market_data.instruments} instruments`,
      trades: `${r.trading.trades_today} trades today`,
      confirmations: `${r.confirmations.open_breaks} open breaks`,
      positions: `NAV ${big(r.pnl.nav)}`,
      reconciliation: `${r.reconciliation.breaks} unexplained`,
      pnl: `${usdS(r.pnl.day_pnl)} today`,
      risk: `VaR ${pctU(r.risk.var99_pct, 2)}`,
      performance: `${pct(r.pnl.itd_return)} since launch`,
      report: `${r.actions.length} actions`,
    }[k];
    if (v) el.textContent = v;
  });
};

R.prices = async () => {
  const d = await load("prices");
  const issues = d.checks.filter((c) => c.status === "FAIL").length, reviews = d.checks.filter((c) => c.status === "REVIEW").length;
  $("#app").innerHTML = head("01", "Market data",
    "Every valuation, risk number and trade price in this lab starts here. Each business day the pipeline downloads closing prices for 15 instruments and checks them before anything else uses them.", "Real prices") +
    `<div class="wrap">` + kpis([
      ["Instruments", num(d.instruments.length)], ["Price history", num(d.trading_days) + " days", "", "since " + fdate(d.history_start)],
      ["Failed checks", num(issues), issues ? "neg" : "pos"], ["Moves to review", num(reviews), reviews ? "amb" : ""],
    ]) +
    panel("Prices", table([
      { h: "Symbol", f: (r) => `<b>${r.symbol}</b>` }, { h: "Name", f: (r) => esc(r.name) },
      { h: "Class", f: (r) => `<span class="muted">${esc(r.asset_class)}</span>` },
      { h: "Last", r: 1, f: (r) => num(r.last, r.last < 10 ? 4 : 2) },
      { h: "1 day", r: 1, f: (r) => pct(r.change_1d), cls: (r) => sign(r.change_1d) },
      { h: "1 month", r: 1, f: (r) => pct(r.change_1m), cls: (r) => sign(r.change_1m) },
      { h: "Year to date", r: 1, f: (r) => pct(r.change_ytd), cls: (r) => sign(r.change_ytd) },
      { h: "52-week range", f: (r) => { const p = ((r.last - r.low_52w) / ((r.high_52w - r.low_52w) || 1)) * 100;
        return `<div class="range"><span style="left:${p}%"></span></div>`; } },
      { h: "Last 90 days", f: (r) => spark(r.spark) },
    ], d.instruments), "Daily closes in each instrument's own quote currency") +
    panel("Data quality checks", table([
      { h: "Status", f: (r) => badge(r.status, r.status === "FAIL" ? "red" : r.status === "WARN" ? "amber" : "blue") },
      { h: "Symbol", f: (r) => `<b>${r.symbol}</b>` }, { h: "Check", f: (r) => esc(r.check) }, { h: "Detail", f: (r) => esc(r.detail) },
    ], d.checks), "Run before prices are used") +
    how(["A bad price is the most common cause of a wrong NAV, so operations checks prices before valuation: is any price missing, stale, or moving too much to be believable?",
      "A missing close is carried forward from the last good price and flagged; a stale price (no update for more than a day) fails; a move above 8% in a day goes to a person to confirm against a second source.",
      "If today's download fails, the pipeline keeps yesterday's file and says so, rather than valuing the fund on nothing."]) + `</div>`;
};

R.trades = async () => {
  const d = await load("trades");
  const pending = d.trades.filter((t) => !t.status.startsWith("Settled")).length;
  $("#app").innerHTML = head("02", "Trade blotter",
    "Every trade the fund has done, with the fields operations needs to settle it: trade and settlement dates, quantity, price, broker and account.") +
    `<div class="wrap">` + kpis([
      ["Trades since launch", num(d.count)], ["Bought", big(d.bought_usd)], ["Sold", big(d.sold_usd)],
      ["Commissions", usd(d.commissions)], ["Not yet settled", num(pending), pending ? "amb" : ""],
    ]) +
    `<div class="filters"><input id="q" placeholder="Filter by symbol, trade ID, broker or status"><select id="st">
      <option value="">All statuses</option><option>Settled</option><option>Pending settlement</option>
      <option>Pending: confirmation break</option><option>Settled: break under review</option></select>
      <span class="muted" id="cnt"></span></div><div id="tt"></div>` +
    how(["Trades come from a simple rule: invest the starting capital, then each day trade any holding that has drifted more than 0.30% away from its target weight back to target, after investors add or withdraw money.",
      "US stocks and ETFs settle one business day after the trade (T+1, the US standard since May 2024); currency trades settle in two (T+2).",
      "Between trade date and settlement date a trade is 'pending': the fund owns the position, but the cash and securities haven't moved yet. That gap is what the reconciliation module has to explain."]) + `</div>`;
  const draw = () => {
    const q = $("#q").value.toLowerCase(), st = $("#st").value;
    const rows = d.trades.filter((t) => (!st || t.status === st) &&
      (!q || [t.symbol, t.trade_id, t.broker, t.status].join(" ").toLowerCase().includes(q)));
    $("#cnt").textContent = `${num(rows.length)} trades${rows.length > 300 ? ", latest 300 shown" : ""}`;
    $("#tt").innerHTML = panel("Trades, newest first", table([
      { h: "Trade ID", f: (r) => `<span class="mono">${r.trade_id}</span>` }, { h: "Trade date", f: (r) => fdate(r.trade_date) },
      { h: "Settles", f: (r) => fdate(r.settle_date) }, { h: "Symbol", f: (r) => `<b>${r.symbol}</b>` },
      { h: "Side", f: (r) => badge(r.side, r.side === "BUY" ? "green" : "red") },
      { h: "Quantity", r: 1, f: (r) => num(r.quantity) },
      { h: "Price", r: 1, f: (r) => r.fx_quote ? `${num(r.fx_quote.rate, r.fx_quote.pair === "USDJPY" ? 3 : 5)} <span class="muted">${r.fx_quote.pair}</span>` : num(r.price, 2) },
      { h: "Value (USD)", r: 1, f: (r) => usd(r.gross_usd) }, { h: "Broker", f: (r) => esc(r.broker) },
      { h: "Status", f: (r) => badge(r.status, r.status === "Settled" ? "grey" : r.status.includes("break") ? "red" : "amber") },
      { h: "Why", f: (r) => `<span class="muted small">${esc(r.reason)}</span>` },
    ], rows.slice(0, 300)));
  };
  $("#q").oninput = draw; $("#st").onchange = draw; draw();
};

R.confirmations = async () => {
  const d = await load("confirmations"), s = d.stats;
  const typeLabel = (t) => t.replace("_", " ").toLowerCase().replace(/^./, (c) => c.toUpperCase());
  $("#app").innerHTML = head("03", "Trade confirmation matching",
    "Every trade is checked against the broker's confirmation before it settles. If the two sides disagree, the difference becomes a 'break' with an owner, a priority and a next action.") +
    `<div class="wrap">` + kpis([
      ["Clean match rate", pctU(s.stp_rate, 1), s.stp_rate >= 90 ? "pos" : "amb", "trades matched with no difference"],
      ["Trades checked", num(s.trades_in_window), "", "last 15 business days"],
      ["Open breaks", num(s.open_breaks), s.open_breaks ? "amb" : "pos"], ["Priority 1", num(s.p1), s.p1 ? "neg" : "pos"],
    ]) +
    panel("Break queue", `<div class="queue">${d.breaks.map((b) => `
      <details class="qrow"><summary>${prBadge(b.priority)}<span class="qt">${typeLabel(b.break_type)}</span>
        <b>${b.symbol}</b><span class="mono muted">${b.trade_id || b.confirm_id}</span><span class="qd">${esc(b.detail)}</span>
        <span class="muted small">${b.days_to_settle > 0 ? `settles in ${b.days_to_settle} day${b.days_to_settle > 1 ? "s" : ""}` : b.days_to_settle === 0 ? "settles today" : `${-b.days_to_settle} days past settlement`}</span></summary>
        <div class="qbody"><div><span class="k">Owner</span>${esc(b.owner)}</div><div><span class="k">Broker</span>${esc(b.broker)}</div>
        <div><span class="k">USD at stake</span>${usd(b.usd_impact)}</div><div><span class="k">Priority score</span>${b.score}</div>
        <p>${esc(b.next_action)}</p>${b.chaser ? `<pre>${esc(b.chaser)}</pre>` : ""}</div></details>`).join("") ||
      `<p class="empty">No open breaks.</p>`}</div>`, "Click a break for the owner and next action") +
    `<div class="two">` + panel("Breaks by type", bars(Object.entries(s.by_type).map(([k, v]) => ({ label: typeLabel(k), value: v })),
      { fmt: (v) => num(v), color: "var(--accent)" })) +
    panel("How confirmations were matched", bars([{ label: "By our trade reference", value: s.by_method.Reference },
      { label: "By trade details (no reference)", value: s.by_method.Economic }], { fmt: (v) => num(v), color: "var(--accent)" })) + `</div>` +
    panel("Matched confirmations", table([
      { h: "Trade ID", f: (r) => `<span class="mono">${r.trade_id}</span>` }, { h: "Confirmation", f: (r) => `<span class="mono muted">${r.confirm_id}</span>` },
      { h: "Symbol", f: (r) => `<b>${r.symbol}</b>` }, { h: "Side", f: (r) => r.side }, { h: "Quantity", r: 1, f: (r) => num(r.quantity) },
      { h: "Broker", f: (r) => esc(r.broker) }, { h: "Matched by", f: (r) => r.method },
      { h: "Result", f: (r) => r.clean ? badge("Clean", "green") : badge("Break", "red") },
    ], d.matched)) +
    how(["Matching runs in passes: first remove duplicate confirmations, then match on our trade ID when the broker quotes it, then match the rest on trade details (broker, instrument, trade date, side and quantity).",
      "Each difference is classified: price, quantity, settlement date, side, missing confirmation, unknown confirmation (a trade we never booked) or duplicate.",
      "Priority = how serious the break type is + how close settlement is + how large the trade is. P1 means fix it before anything else today; a missing confirmation comes with a ready-to-send chaser email."]) + `</div>`;
};

R.positions = async () => {
  const d = await load("positions");
  const h = d.holdings, mv = h.reduce((a, r) => a + r.market_value, 0);
  const maxDrift = h.reduce((a, r) => Math.abs(r.drift) > Math.abs(a.drift) ? r : a, h[0]);
  $("#app").innerHTML = head("04", "Positions and cash",
    "What the fund owns right now, built from every trade. Shown two ways: on trade date (what we own) and on settlement date (what has actually arrived at the bank).") +
    `<div class="wrap">` + kpis([
      ["Net asset value", big(d.nav)], ["Invested", big(mv), "", pctU(mv / d.nav * 100, 1) + " of NAV"],
      ["USD cash (trade date)", big(d.cash_usd), "", pctU(d.cash_weight, 2) + " of NAV"], ["USD cash (settled)", big(d.cash_usd_settled)],
      ["Largest drift", pct(maxDrift.drift), Math.abs(maxDrift.drift) > 0.3 ? "amb" : "", maxDrift.symbol + " vs target"],
    ]) +
    panel("Holdings", table([
      { h: "Symbol", f: (r) => `<b>${r.symbol}</b>` }, { h: "Name", f: (r) => esc(r.name) },
      { h: "Quantity", r: 1, f: (r) => num(r.quantity) },
      { h: "Settled", r: 1, f: (r) => r.settled_quantity !== r.quantity ? `<span class="amb">${num(r.settled_quantity)}</span>` : num(r.settled_quantity) },
      { h: "Price (USD)", r: 1, f: (r) => num(r.price_usd, r.price_usd < 1 ? 6 : 2) }, { h: "Market value", r: 1, f: (r) => usd(r.market_value) },
      { h: "Weight", r: 1, f: (r) => pctU(r.weight) }, { h: "Target", r: 1, f: (r) => pctU(r.target, 0) },
      { h: "Drift", r: 1, f: (r) => { const w = Math.min(Math.abs(r.drift) / 0.6 * 50, 50);
        return `<span class="${sign(r.drift)}">${pct(r.drift)}</span> <div class="drift"><span class="mid"></span><span class="${r.drift < 0 ? "neg" : "pos"}" style="${r.drift < 0 ? "right" : "left"}:50%;width:${w}%"></span></div>`; } },
    ], h)) +
    panel("Settlement ladder", table([
      { h: "Settlement date", f: (r) => fdate(r.date) }, { h: "Net USD cash movement", r: 1, f: (r) => usdS(r.flows), cls: (r) => sign(r.flows) },
    ], d.ladder), "Cash still to move for trades already done") +
    how(["Positions are rebuilt from scratch every day by adding up every trade: buys add, sells subtract. Nothing is typed in by hand, so the books always trace back to trades.",
      "Trade-date and settled quantities differ only by trades still waiting to settle. Cash works the same way: the settlement ladder shows the cash that will leave or arrive on each coming day.",
      "Drift is the gap between each holding's weight and its target. When it passes 0.30%, the next day's rebalancing trades it back."]) + `</div>`;
};

R.reconciliation = async () => {
  const d = await load("reconciliation"), s = d.summary;
  const causeBadge = (c) => badge(c, c === "Unexplained" ? "red" : c === "Timing" ? "blue" : "amber");
  $("#app").innerHTML = head("05", "Custodian reconciliation",
    `Our books compared, holding by holding, with the statement from the custodian bank (${esc(d.custodian)}) that actually holds the fund's securities and cash. Every difference must be explained.`) +
    `<div class="wrap">` + kpis([
      ["Lines compared", num(s.lines)], ["Matched", num(s.matched), "pos"], ["Explained differences", num(s.explained), s.explained ? "amb" : ""],
      ["Unexplained breaks", num(s.breaks), s.breaks ? "neg" : "pos"], ["Unexplained value", usd(s.usd_unexplained), s.usd_unexplained ? "neg" : ""],
    ]) +
    panel(`Statement of ${fdate(d.statement_date)}`, `<div class="recon">${d.lines.map((l) => `
      <div class="rl ${l.status.toLowerCase()}"><div class="rh"><b>${l.symbol}</b><span class="muted">${esc(l.name)}</span>
        <span class="r">Book ${num(l.book, l.symbol === "USD" ? 2 : 0)}</span><span class="r">Custodian ${num(l.custodian, l.symbol === "USD" ? 2 : 0)}</span>
        <span class="r ${l.difference ? "amb" : ""}">Difference ${num(l.difference, l.symbol === "USD" ? 2 : 0)}</span>
        ${badge(l.status, l.status === "Matched" ? "green" : l.status === "Break" ? "red" : "amber")}</div>
        ${l.explanations.length ? `<ul>${l.explanations.map((e) => `<li>${causeBadge(e.cause)}<span class="mono">${num(e.amount, l.symbol === "USD" ? 2 : 0)}</span>${esc(e.text)}</li>`).join("")}</ul>` : ""}
      </div>`).join("")}</div>`, "Book = our records on trade date · Custodian = what has settled at the bank") +
    how(["The custodian only records what has settled, while our books record trades on trade date. So unsettled trades always show as differences: those are 'timing' items and clear by themselves on settlement date.",
      "The custodian also books things we may not have yet, such as dividends received or fees charged. These are matched to the custodian's own transaction lines and booked.",
      "Anything left over is unexplained and gets escalated the same day: the usual next step is to request the custodian's transaction history and compare it trade by trade."]) + `</div>`;
};

R.pnl = async () => {
  const d = await load("pnl");
  const last = d.series.slice(-90);
  $("#app").innerHTML = head("06", "P&amp;L and NAV",
    "The fund's value every day (net asset value), its value per unit, and the profit or loss behind it, split by holding and asset class. Investor money in or out is not counted as profit.") +
    `<div class="wrap">` + kpis([
      ["NAV per unit", "$" + num(d.nav_per_unit, 4), "", "started at $10.0000"], ["Net asset value", big(d.nav), "", num(d.units, 0) + " units"],
      ["Today's P&L", usdS(d.day_pnl), sign(d.day_pnl), pct(d.day_return, 3)], ["Month to date", usdS(d.mtd_pnl), sign(d.mtd_pnl)],
      ["Since launch", usdS(d.itd_pnl), sign(d.itd_pnl), `realised ${big(d.realised)} · unrealised ${big(d.unrealised)}`],
    ]) +
    panel("NAV per unit", lineChart([{ name: "NAV per unit", color: "var(--accent)", area: true, values: d.series.map((p) => [p.date, p.nav_per_unit]) }],
      { fmt: (v) => "$" + num(v, 2), tip: (v) => "$" + num(v, 4) }), "Since launch on " + fdate(d.inception)) +
    panel("Daily P&L, last 90 days", columns(last.map((p) => p.daily_pnl), last.map((p) => fdate(p.date)),
      { xlabels: [[0, fdate(last[0].date).slice(0, -5)], [last.length - 1, fdate(last[last.length - 1].date).slice(0, -5)]] })) +
    `<div class="two">` + panel("By asset class", table([
      { h: "Asset class", f: (r) => esc(r.asset_class) }, { h: "Value", r: 1, f: (r) => big(r.market_value) },
      { h: "Today", r: 1, f: (r) => usdS(r.day_pnl), cls: (r) => sign(r.day_pnl) }, { h: "Since launch", r: 1, f: (r) => usdS(r.total_pnl), cls: (r) => sign(r.total_pnl) },
    ], d.by_class)) +
    panel("Investor flows", table([
      { h: "Date", f: (r) => fdate(r.date) }, { h: "Investor", f: (r) => esc(r.investor) },
      { h: "Type", f: (r) => badge(r.type, r.type === "Subscription" ? "green" : "red") },
      { h: "Amount", r: 1, f: (r) => usdS(r.amount), cls: (r) => sign(r.amount) }, { h: "Units", r: 1, f: (r) => num(r.units, 0) },
      { h: "At NAV/unit", r: 1, f: (r) => "$" + num(r.dealing_npu, 4) },
    ], d.flows.slice(0, 12)), `Net since launch ${usdS(d.net_flows)}`) + `</div>` +
    panel("P&L by holding", table([
      { h: "Symbol", f: (r) => `<b>${r.symbol}</b>` }, { h: "Name", f: (r) => esc(r.name) }, { h: "Market value", r: 1, f: (r) => usd(r.market_value) },
      { h: "Today", r: 1, f: (r) => usdS(r.day_pnl), cls: (r) => sign(r.day_pnl) }, { h: "Price move", r: 1, f: (r) => pct(r.day_return), cls: (r) => sign(r.day_return) },
      { h: "Unrealised", r: 1, f: (r) => usdS(r.unrealised), cls: (r) => sign(r.unrealised) }, { h: "Realised", r: 1, f: (r) => usdS(r.realised), cls: (r) => sign(r.realised) },
      { h: "Total", r: 1, f: (r) => usdS(r.total_pnl), cls: (r) => sign(r.total_pnl) },
    ], d.holdings)) +
    how(["NAV = value of every holding at today's closing price, converted to US dollars, plus cash. NAV per unit = NAV divided by the units investors hold; it is the fund's 'share price'.",
      "When an investor subscribes, they get new units at the previous day's NAV per unit, so existing investors are not diluted. That is why P&L and returns use NAV per unit, not total NAV.",
      "Unrealised P&L is the gain on what we still hold (value minus average cost); realised P&L is locked in when we sell. Prices are price-only: dividends show up in the reconciliation instead."]) + `</div>`;
};

R.risk = async () => {
  const d = await load("risk");
  const edges = d.histogram.edges, cnt = d.histogram.counts;
  $("#app").innerHTML = head("07", "Risk",
    "How much the fund could lose: on a normal bad day (Value at Risk), in the worst days of the past year, and under five stress scenarios. Plus where the money is exposed and whether any limit is breached.") +
    `<div class="wrap">` + kpis([
      ["1-day VaR 99%", big(d.var99), "", pctU(d.var99_pct, 2) + " of NAV"], ["1-day VaR 95%", big(d.var95)],
      ["Expected shortfall 97.5%", big(d.es975), "", "average loss beyond VaR"], ["Volatility", pctU(d.vol_annual_pct), "", "annualised"],
      ["Beta to S&P 500", num(d.beta_spy, 2)],
    ]) +
    panel("Limits", table([
      { h: "Limit", f: (r) => esc(r.limit) }, { h: "Current", r: 1, f: (r) => pctU(r.value) },
      { h: "Limit", r: 1, f: (r) => pctU(r.limit_value, 1) }, { h: "Measured as", f: (r) => `<span class="muted">${esc(r.unit)}</span>` },
      { h: "Status", f: (r) => badge(r.status, r.status === "OK" ? "green" : "red") },
    ], d.limits)) +
    panel("Stress tests", bars(d.stress.map((s) => ({ label: s.scenario, value: s.pnl }))
      , { fmt: (v) => usdS(v), signed: true }) +
      `<div class="small muted pad">${d.stress.map((s) => `<div><b>${esc(s.scenario)}</b>: ${esc(s.description)} (${pct(s.pct)} of NAV)</div>`).join("")}</div>`) +
    `<div class="two">` + panel("Exposure by asset class", bars(Object.entries(d.exposure_by_class).map(([k, v]) => ({ label: k, value: v })), { fmt: (v) => pctU(v, 1), color: "var(--accent)" })) +
    panel("Exposure by currency", bars(Object.entries(d.exposure_by_currency).map(([k, v]) => ({ label: k, value: v })), { fmt: (v) => pctU(v, 1), color: "var(--accent)" })) + `</div>` +
    panel(`Distribution of daily P&L, today's portfolio over the last ${d.lookback_days} days`, columns(cnt, cnt.map((c, i) => `${big(edges[i])} to ${big(edges[i + 1])}`),
      { fmt: (v) => num(v), tip: (v) => num(v) + " days", colorFn: (i) => edges[i + 1] <= -d.var99 ? "var(--red)" : edges[i + 1] <= -d.var95 ? "var(--amber)" : "var(--accent)",
        xlabels: [[0, big(edges[0])], [cnt.length - 1, big(edges[edges.length - 1])]] }), "Red = beyond 99% VaR · amber = beyond 95% VaR") +
    panel("Worst five days in the lookback", table([{ h: "Date", f: (r) => fdate(r.date) }, { h: "P&L on today's portfolio", r: 1, f: (r) => usdS(r.pnl), cls: () => "neg" }], d.worst_days)) +
    how(["Historical VaR takes today's holdings and replays the last 250 days of real price moves on them. The 99% VaR is the loss exceeded on only 1% of those days; expected shortfall is the average of the losses beyond it.",
      "Stress tests ask a different question: not 'how bad is a normal bad day' but 'what if this specific crisis happened tomorrow'. Bond shocks use duration (price change ≈ −duration × rate change).",
      "Limits turn risk into rules: a breach goes on the daily report for the risk manager to act on."]) + `</div>`;
};

R.performance = async () => {
  const d = await load("performance"), s = d.stats;
  const months = d.monthly;
  $("#app").innerHTML = head("08", "Performance",
    `How the fund has done since launch against its benchmark (${esc(d.benchmark)}), measured on NAV per unit, and which holdings drove the result.`) +
    `<div class="wrap">` + kpis([
      ["Fund return", pct(s.fund_return), sign(s.fund_return), "since " + fdate(d.since)], ["Benchmark", pct(s.benchmark_return), sign(s.benchmark_return)],
      ["Active return", pct(s.active_return), sign(s.active_return), "fund minus benchmark"], ["Sharpe ratio", num(s.sharpe, 2), "", `risk-free ${num(s.risk_free_assumed, 1)}% assumed`],
      ["Max drawdown", pct(s.max_drawdown), "neg"], ["Volatility", pctU(s.volatility), "", "annualised"],
    ]) +
    panel("Cumulative return", lineChart([
      { name: "Fund", color: "var(--accent)", values: d.series.map((p) => [p.date, p.fund]) },
      { name: "Benchmark", color: "var(--dim)", dash: true, values: d.series.map((p) => [p.date, p.benchmark]) },
    ], { zero: true, fmt: (v) => num(v, 1) + "%", tip: (v) => pct(v) })) +
    panel("Drawdown", lineChart([{ name: "Drawdown", color: "var(--red)", area: true, values: d.series.map((p) => [p.date, p.drawdown]) }],
      { zero: true, h: 180, fmt: (v) => num(v, 1) + "%", tip: (v) => pct(v) }), "Fall from the previous peak") +
    `<div class="two">` + panel("Monthly returns", table([
      { h: "Month", f: (r) => r.month }, { h: "Fund", r: 1, f: (r) => pct(r.fund), cls: (r) => sign(r.fund) },
      { h: "Benchmark", r: 1, f: (r) => pct(r.benchmark), cls: (r) => sign(r.benchmark) },
      { h: "Difference", r: 1, f: (r) => pct(r.fund - r.benchmark), cls: (r) => sign(r.fund - r.benchmark) },
    ], [...months].reverse())) +
    panel("Contribution by holding", bars(d.contribution.map((c) => ({ label: c.symbol, value: c.contribution })), { fmt: (v) => pct(v, 2), signed: true }),
      "Percentage points of return since launch") + `</div>` +
    panel("Other measures", table([{ h: "Measure", f: (r) => r[0] }, { h: "Value", r: 1, f: (r) => r[1] }, { h: "Meaning", f: (r) => `<span class="muted">${r[2]}</span>` }], [
      ["Tracking error", pctU(s.tracking_error), "How much the fund's returns wander from the benchmark's, annualised"],
      ["Information ratio", num(s.information_ratio, 2), "Active return per unit of tracking error"],
      ["Beta to benchmark", num(s.beta, 2), "How much the fund moves when the benchmark moves 1%"],
      ["Best day", pct(s.best_day), ""], ["Worst day", pct(s.worst_day), ""],
      ["Annualised return", s.annualised_return == null ? "after one full year" : pct(s.annualised_return), "Shown only once the fund has a year of history"],
    ])) +
    how(["Returns are measured on NAV per unit, so investor money coming in or out does not distort them: this is the standard way funds report performance.",
      "The benchmark is what the fund is judged against: here a simple 60% stocks / 40% bonds mix. Active return is the difference.",
      "Contribution = each holding's weight the day before × its return that day, added up. It answers the client's question 'what made you money?'"]) + `</div>`;
};

R.report = async () => {
  const d = await load("report");
  const tile = (title, lines, state) => `<div class="tile ${state}"><div class="tt"><span class="dot ${state === "ok" ? "green" : state === "warn" ? "amber" : "red"}"></span>${title}</div>${lines.map((l) => `<div>${l}</div>`).join("")}</div>`;
  const rc = d.reconciliation, cf = d.confirmations;
  $("#app").innerHTML = head("09", "Daily operations report",
    "The one page an operations manager reads first thing in the morning: is the data clean, are trades confirmed, does the custodian agree, what did the fund make, and is any risk limit breached?") +
    `<div class="wrap"><div class="report-meta">Business date <b>${fdate(d.as_of)}</b> · generated ${esc(d.generated_at)}
      <button class="btn ghost small" onclick="window.print()">Print / save as PDF</button></div>
    <div class="tiles">` +
    tile("Market data", [`${d.market_data.instruments} instruments loaded`, `${d.market_data.issues} failed checks`, `${d.market_data.reviews} large moves to review`], d.market_data.issues ? "bad" : d.market_data.reviews ? "warn" : "ok") +
    tile("Trading", [`${d.trading.trades_today} trades today`, `Investor flows ${usdS(d.trading.flows_today)}`, `${d.trading.settling_next_day} trades settle next day (${big(d.trading.settling_usd)})`], "ok") +
    tile("Confirmations", [`Clean match rate ${pctU(cf.stp_rate, 1)}`, `${cf.open_breaks} open breaks`, `${cf.p1} priority-1`], cf.p1 ? "bad" : cf.open_breaks ? "warn" : "ok") +
    tile("Reconciliation", [`${rc.matched} of ${rc.lines} lines matched`, `${rc.explained} explained differences`, `${rc.breaks} unexplained (${usd(rc.usd_unexplained)})`], rc.breaks ? "bad" : rc.explained ? "warn" : "ok") +
    tile("P&amp;L", [`NAV ${big(d.pnl.nav)} · $${num(d.pnl.nav_per_unit, 4)} per unit`, `Today ${usdS(d.pnl.day_pnl)} (${pct(d.pnl.day_return, 3)})`, `Since launch ${pct(d.pnl.itd_return)}`], "ok") +
    tile("Risk", [`1-day VaR 99% ${big(d.risk.var99)}`, `${pctU(d.risk.var99_pct)} of NAV (limit ${pctU(d.risk.limit_pct, 1)})`, `${d.risk.breaches} limit breaches`], d.risk.breaches ? "bad" : "ok") +
    `</div>` +
    panel("Action items", table([
      { h: "Priority", f: (r) => prBadge(r.priority) }, { h: "Area", f: (r) => esc(r.area) }, { h: "What to do", f: (r) => esc(r.text) },
    ], d.actions), "Generated from every module") +
    panel("Biggest price moves today", bars(d.movers.map((m) => ({ label: m.symbol, value: m.change_1d })), { fmt: (v) => pct(v), signed: true })) +
    `</div>`;
};

/* ---------------- start ---------------- */
frame();
if (R[PAGE]) {
  R[PAGE]().then(() => {
    const p = document.getElementById("pill-asof");
    if (p) load("meta").then((m) => { p.textContent = "As of " + fdate(m.as_of); });
  }).catch(() => {
    const el = document.getElementById("app");
    if (el) el.innerHTML = `<div class="wrap"><div class="panel waiting"><h3>Waiting for the first data run</h3>
      <p>This page fills in after the daily pipeline has run once. In the repository, open <b>Actions → Daily update → Run workflow</b>.</p></div></div>`;
  });
}
