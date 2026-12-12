"""
Portfolio Operations & Risk Lab: the daily pipeline.

Runs once per business day (GitHub Actions, see .github/workflows/update.yml) and
rebuilds every number on the website, in the same order a fund's operations day runs:

  1. Market data        download real closing prices, check their quality
  2. Trade blotter      the fund's trades (rule-based weekly rebalancing)
  3. Confirmations      match each trade to the broker's confirmation, raise breaks
  4. Positions & cash   holdings on trade-date and settlement-date basis
  5. Reconciliation     our books vs the custodian bank's statement
  6. P&L and NAV        daily value of the fund and value per unit
  7. Risk               Value at Risk, exposures, stress tests, limits
  8. Performance        returns vs a 60/40 benchmark, contribution by holding
  9. Daily ops report   one page summarising all of the above

Prices are REAL market closes (Yahoo Finance). The fund, its trades, the broker
confirmations and the custodian statement are SIMULATED, but generated with fixed
rules and a fixed random seed, so they are identical every time the pipeline runs.

Output: JSON and CSV files in ./data, read by the web pages.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import time
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd

# ------------------------------------------------------------------ settings
DATA = "data"
HISTORY_START = date(2025, 1, 2)      # price history used for risk (about 2 years)
INCEPTION = date(2026, 1, 2)          # first day of the fund
CAPITAL = 10_000_000.0                # starting cash, USD
UNITS = 1_000_000.0                   # units issued at inception (NAV per unit starts at 10.00)
REBALANCE_BAND = 0.0030               # trade a holding back to target if it drifts more than 0.30%
RISK_FREE = 0.040                     # annual risk-free rate assumed for the Sharpe ratio
VAR_LIMIT = 0.025                     # 1-day 99% VaR limit, as a share of NAV
SINGLE_NAME_LIMIT = 0.10              # no single stock above 10% of NAV
CONFIRM_WINDOW = 15                   # business days of trades shown in the confirmation queue

# Security master ("static data"): every instrument the lab knows about.
# kind: SEC = listed security priced in USD; CCY = a foreign-currency cash balance; FXREF = reference rate only
INSTRUMENTS = [
    # symbol, name, asset class, kind, Yahoo symbol, settlement lag (business days)
    ("AAPL", "Apple Inc.", "US equity", "SEC", "AAPL", 1),
    ("MSFT", "Microsoft Corp.", "US equity", "SEC", "MSFT", 1),
    ("NVDA", "NVIDIA Corp.", "US equity", "SEC", "NVDA", 1),
    ("JPM", "JPMorgan Chase & Co.", "US equity", "SEC", "JPM", 1),
    ("GS", "Goldman Sachs Group Inc.", "US equity", "SEC", "GS", 1),
    ("XOM", "Exxon Mobil Corp.", "US equity", "SEC", "XOM", 1),
    ("SPY", "SPDR S&P 500 ETF", "US equity ETF", "SEC", "SPY", 1),
    ("EFA", "iShares MSCI EAFE ETF", "Intl equity ETF", "SEC", "EFA", 1),
    ("AGG", "iShares Core US Aggregate Bond ETF", "Bonds", "SEC", "AGG", 1),
    ("TLT", "iShares 20+ Year Treasury Bond ETF", "Bonds", "SEC", "TLT", 1),
    ("GLD", "SPDR Gold Shares", "Commodities", "SEC", "GLD", 1),
    ("EURUSD", "Euro / US Dollar", "FX", "FXREF", "EURUSD=X", 2),
    ("GBPUSD", "British Pound / US Dollar", "FX", "FXREF", "GBPUSD=X", 2),
    ("USDJPY", "US Dollar / Japanese Yen", "FX", "FXREF", "JPY=X", 2),
    ("USDINR", "US Dollar / Indian Rupee", "FX", "FXREF", "INR=X", 2),
]
INFO = {s: dict(name=n, asset_class=a, kind=k, yahoo=y, lag=l) for s, n, a, k, y, l in INSTRUMENTS}
# Foreign-currency cash balances the fund holds (bought with FX spot trades, settle T+2).
CURRENCIES = {"EUR": "Euro cash", "GBP": "British pound cash", "JPY": "Japanese yen cash"}

# Target portfolio, as a share of NAV. The rest (2%) stays in USD cash.
TARGET = {
    "AAPL": .07, "MSFT": .07, "NVDA": .06, "JPM": .05, "GS": .05, "XOM": .05,
    "SPY": .15, "EFA": .10, "AGG": .15, "TLT": .08, "GLD": .05,
    "EUR": .05, "GBP": .03, "JPY": .02,
}
ASSET_CLASS = {**{s: INFO[s]["asset_class"] for s in INFO}, "EUR": "FX cash", "GBP": "FX cash", "JPY": "FX cash",
               "USD": "USD cash"}
NAME = {**{s: INFO[s]["name"] for s in INFO}, **CURRENCIES, "USD": "US dollar cash"}

# Fictional counterparties (names and BICs are made up).
EQUITY_BROKERS = [("Northfield Securities", "NFSCUS33"), ("Halvorsen & Co.", "HALVUS44"),
                  ("Meridian Capital Markets", "MCMKUS31")]
FX_BANKS = [("Atlas Bank NA", "ATLBUS33"), ("Kingsway Bank plc", "KWBKGB2L")]
CUSTODIAN = ("Harbor Trust Custody", "HBTCUS33")

# US market holidays (NYSE) used for settlement dates.
US_HOLIDAYS = {date(*d) for d in [
    (2025, 1, 1), (2025, 1, 9), (2025, 1, 20), (2025, 2, 17), (2025, 4, 18), (2025, 5, 26), (2025, 6, 19),
    (2025, 7, 4), (2025, 9, 1), (2025, 11, 27), (2025, 12, 25),
    (2026, 1, 1), (2026, 1, 19), (2026, 2, 16), (2026, 4, 3), (2026, 5, 25), (2026, 6, 19), (2026, 7, 3),
    (2026, 9, 7), (2026, 11, 26), (2026, 12, 25),
    (2027, 1, 1), (2027, 1, 18), (2027, 2, 15), (2027, 3, 26), (2027, 5, 31), (2027, 6, 18), (2027, 7, 5),
    (2027, 9, 6), (2027, 11, 25), (2027, 12, 24)]}


# ------------------------------------------------------------------ small helpers
def is_bday(d: date) -> bool:
    return d.weekday() < 5 and d not in US_HOLIDAYS


def add_bdays(d: date, n: int) -> date:
    step = 1 if n >= 0 else -1
    while n:
        d += timedelta(days=step)
        if is_bday(d):
            n -= step
    return d


def bdays_between(a: date, b: date) -> int:
    """Business days from a (exclusive) to b (inclusive); negative if b < a."""
    if a == b:
        return 0
    sign = 1 if b > a else -1
    lo, hi = (a, b) if sign > 0 else (b, a)
    n, d = 0, lo
    while d < hi:
        d += timedelta(days=1)
        n += is_bday(d)
    return sign * n


def rng_for(*key) -> np.random.Generator:
    """A random generator seeded from a text key, so simulated events never change between runs."""
    h = hashlib.sha256("|".join(map(str, key)).encode()).hexdigest()
    return np.random.default_rng(int(h[:16], 16))


def r2(x, n=2):
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else round(float(x), n)


def write_json(name, obj):
    with open(os.path.join(DATA, name), "w") as f:
        json.dump(obj, f, indent=1, default=str)


# ------------------------------------------------------------------ 1. market data
def _yahoo_chart(symbol: str, start: date) -> pd.Series:
    """Daily closes from Yahoo Finance's public chart endpoint (fallback source)."""
    import requests
    p1 = int(datetime.combine(start, datetime.min.time(), timezone.utc).timestamp())
    p2 = int(time.time()) + 86400
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    hdr = {"User-Agent": "Mozilla/5.0 (portfolio-ops-lab daily update)"}
    for host in ("query1", "query2"):
        try:
            r = requests.get(url.replace("query1", host), params={"period1": p1, "period2": p2, "interval": "1d"},
                             headers=hdr, timeout=30)
            res = r.json()["chart"]["result"][0]
            idx = [datetime.fromtimestamp(t, timezone.utc).date() for t in res["timestamp"]]
            close = res["indicators"]["quote"][0]["close"]
            s = pd.Series(close, index=pd.to_datetime(idx), dtype="float64").dropna()
            if len(s):
                return s[~s.index.duplicated(keep="last")]
        except Exception:
            time.sleep(2)
    raise RuntimeError("chart endpoint failed")


def _yfinance(symbol: str, start: date) -> pd.Series:
    import yfinance as yf
    df = yf.download(symbol, start=start.isoformat(), interval="1d", auto_adjust=False,
                     progress=False, threads=False)
    if df is None or df.empty:
        raise RuntimeError("no rows")
    col = df["Close"]
    if isinstance(col, pd.DataFrame):
        col = col.iloc[:, 0]
    s = col.dropna().astype("float64")
    s.index = pd.to_datetime(s.index.date)
    return s[~s.index.duplicated(keep="last")]


def fetch_prices():
    """Download closes for every instrument. Falls back to the last saved file if a source fails."""
    old = None
    path = os.path.join(DATA, "prices.csv")
    if os.path.exists(path):
        old = pd.read_csv(path, index_col=0, parse_dates=True)
    series, source = {}, {}
    for sym in INFO:
        ysym = INFO[sym]["yahoo"]
        got = None
        for name, fn in (("Yahoo Finance (yfinance)", _yfinance), ("Yahoo Finance (chart API)", _yahoo_chart)):
            for attempt in range(3):
                try:
                    got = fn(ysym, HISTORY_START)
                    source[sym] = name
                    break
                except Exception:
                    time.sleep(1.5 * (attempt + 1))
            if got is not None:
                break
        if got is None and old is not None and sym in old:
            got = old[sym].dropna()
            source[sym] = "Previous run (download failed today)"
        if got is not None:
            series[sym] = got
    if "SPY" not in series:
        raise SystemExit("Could not get any SPY prices; nothing to update.")
    raw = pd.DataFrame(series).sort_index()
    raw = raw[raw.index >= pd.Timestamp(HISTORY_START)]
    # The fund's calendar = US trading days (the days SPY has a close).
    cal = raw["SPY"].dropna().index
    px = raw.reindex(cal)
    return raw, px, source


def quality_checks(raw: pd.DataFrame, px: pd.DataFrame, source: dict):
    """Data checks an operations team runs before using prices: missing, stale, big moves, source."""
    checks = []
    last_day = px.index[-1]
    for sym in INFO:
        if sym not in px:
            checks.append(dict(symbol=sym, check="Missing instrument", status="FAIL",
                               detail="No prices from any source"))
            continue
        s = px[sym]
        gaps = int(s.isna().sum())
        last_valid = s.last_valid_index()
        stale_days = int(np.busday_count(last_valid.date(), last_day.date())) if last_valid is not None else 999
        rets = s.ffill().pct_change().dropna().tail(20)      # review big moves from the last 20 trading days
        big = rets[rets.abs() > 0.08]
        if gaps:
            checks.append(dict(symbol=sym, check="Gaps filled", status="WARN",
                               detail=f"{gaps} trading days with no close; last available price carried forward"))
        if stale_days > 1:
            checks.append(dict(symbol=sym, check="Stale price", status="FAIL",
                               detail=f"Last price is {stale_days} business days old"))
        for d, v in big.tail(3).items():
            checks.append(dict(symbol=sym, check="Large move", status="REVIEW",
                               detail=f"{v * 100:+.1f}% on {d.date()}: confirm against a second source"))
        if source.get(sym, "").startswith("Previous run"):
            checks.append(dict(symbol=sym, check="Source fallback", status="WARN", detail=source[sym]))
    return checks


def usd_price_table(px: pd.DataFrame) -> pd.DataFrame:
    """USD value of one unit of each holding, per day (FX converted)."""
    t = pd.DataFrame(index=px.index)
    for s in TARGET:
        if s in CURRENCIES:
            continue
        t[s] = px[s]
    t["EUR"] = px["EURUSD"]
    t["GBP"] = px["GBPUSD"]
    t["JPY"] = 1.0 / px["USDJPY"]
    return t.ffill()


# ------------------------------------------------------------------ 2. trade blotter
def build_trades(pu: pd.DataFrame, px: pd.DataFrame):
    """The fund's activity, day by day.
    Investor flows: most business days an investor subscribes (adds cash) or redeems (takes cash out),
    dealt at the previous day's NAV per unit. Trading rule: invest the starting capital on day one, then
    each day trade any holding whose weight is more than the band away from target, back to target.
    Trades execute at the day's close plus a small cost (2bp for securities, 1bp for FX)."""
    days = [d.date() for d in pu.index if d.date() >= INCEPTION]
    trades, flows = [], []
    qty = {s: 0.0 for s in TARGET}
    cash, units, prev_npu = CAPITAL, UNITS, CAPITAL / UNITS
    seq = 0
    for d in days:
        p = pu.loc[pd.Timestamp(d)]
        if d != days[0]:
            rng = rng_for("flow", d)
            if rng.random() < 0.7:
                nav_prev = units * prev_npu
                amount = round(nav_prev * float(rng.uniform(0.002, 0.012)) / 1000) * 1000
                if rng.random() < 0.35:
                    amount = -amount
                u = amount / prev_npu
                investor = ["Pension client A", "Endowment client B", "Family office C", "Wealth platform D"][
                    int(rng.integers(4))]
                flows.append(dict(date=d, type="Subscription" if amount > 0 else "Redemption", investor=investor,
                                  amount=r2(amount), units=r2(u, 4), dealing_npu=r2(prev_npu, 6)))
                cash += amount
                units += u
        nav = cash + sum(qty[s] * float(p[s]) for s in TARGET)
        for s, w in TARGET.items():
            cur_w = qty[s] * float(p[s]) / nav
            if d != days[0] and abs(cur_w - w) <= REBALANCE_BAND:
                continue
            delta = w * nav / float(p[s]) - qty[s]
            if s in CURRENCIES:
                delta = round(delta / 1000) * 1000 if s != "JPY" else round(delta / 100000) * 100000
            else:
                delta = float(round(delta))
            if delta == 0:
                continue
            side = "BUY" if delta > 0 else "SELL"
            rng = rng_for("exec", d, s)
            if s in CURRENCIES:
                bps = 1.0
                broker, bic = FX_BANKS[int(rng.integers(len(FX_BANKS)))]
            else:
                bps = 2.0
                broker, bic = EQUITY_BROKERS[int(rng.integers(len(EQUITY_BROKERS)))]
            exec_px = float(p[s]) * (1 + (bps / 1e4) * (1 if side == "BUY" else -1))
            q = abs(delta)
            gross = q * exec_px
            commission = 0.0 if s in CURRENCIES else max(1.0, 0.005 * q)
            lag = 2 if s in CURRENCIES else INFO[s]["lag"]
            seq += 1
            quote = None
            if s == "JPY":
                quote = dict(pair="USDJPY", rate=r2(1 / exec_px, 3))
            elif s in CURRENCIES:
                quote = dict(pair=f"{s}USD", rate=r2(exec_px, 5))
            reason = "Initial investment" if d == days[0] else \
                f"Rebalance: weight {cur_w * 100:.2f}% vs target {w * 100:.0f}%"
            trades.append(dict(
                trade_id=f"T{d.strftime('%y%m%d')}{seq:05d}", trade_date=d, settle_date=add_bdays(d, lag),
                symbol=s, name=NAME[s], asset_class=ASSET_CLASS[s], side=side, quantity=q,
                price=r2(exec_px, 6), gross_usd=r2(gross), commission=r2(commission),
                net_usd=r2(gross + commission if side == "BUY" else gross - commission),
                broker=broker, broker_bic=bic, account="FUND-001", fx_quote=quote, reason=reason))
            qty[s] += delta
            cash += -(gross + commission) if side == "BUY" else (gross - commission)
        prev_npu = (cash + sum(qty[s] * float(p[s]) for s in TARGET)) / units
    return trades, flows


# ------------------------------------------------------------------ 4. positions (needed by 3, 5, 6)
FLOWS: list = []   # investor subscriptions and redemptions, filled in by main()


def holdings_asof(trades, d: date, basis="trade"):
    """Quantities and USD cash as of a day, on trade-date or settlement-date basis.
    Investor cash flows settle on the day they are dealt."""
    key = "trade_date" if basis == "trade" else "settle_date"
    q = {s: 0.0 for s in TARGET}
    cash = CAPITAL + sum(f["amount"] for f in FLOWS if f["date"] <= d)
    for t in trades:
        if t[key] <= d:
            sign = 1 if t["side"] == "BUY" else -1
            q[t["symbol"]] += sign * t["quantity"]
            cash -= sign * t["gross_usd"] + t["commission"]
    return q, cash


def cost_and_realised(trades, d: date):
    """Average-cost book value and realised P&L per holding (trade-date basis)."""
    pos, cost, realised = {}, {}, {}
    for t in sorted(trades, key=lambda t: (t["trade_date"], t["trade_id"])):
        if t["trade_date"] > d:
            break
        s, q = t["symbol"], t["quantity"]
        pos.setdefault(s, 0.0), cost.setdefault(s, 0.0), realised.setdefault(s, 0.0)
        if t["side"] == "BUY":
            pos[s] += q
            cost[s] += t["gross_usd"] + t["commission"]
        else:
            avg = cost[s] / pos[s] if pos[s] else 0
            realised[s] += t["gross_usd"] - t["commission"] - avg * q
            cost[s] -= avg * q
            pos[s] -= q
    return cost, realised


# ------------------------------------------------------------------ 3. confirmations
CONFIRM_BREAKS = {
    # type: (weight, owner, next action)
    "PRICE": (22, "Trading desk", "Execution price differs. Check the broker's execution report and our order record; "
                                   "agree the correct price before settlement, then amend whichever side is wrong."),
    "QUANTITY": (24, "Middle office", "Quantity differs. Compare the order, the fills and the broker confirm; a partial "
                                       "fill or a booking typo is the usual cause. Amend before settlement."),
    "SETTLE_DATE": (18, "Middle office", "Settlement date differs from the market standard (T+1 for US securities, "
                                          "T+2 for FX). Agree the date with the broker so cash and stock move together."),
    "SIDE": (26, "Trading desk + middle office", "Broker shows the opposite direction. Confirm with the trader from the "
                                                 "order record and hold settlement until fixed."),
    "UNCONFIRMED": (15, "Confirmations team", "No confirmation received. Chase the broker (draft below) and escalate if it "
                                              "is still missing the day before settlement."),
    "UNKNOWN": (18, "Confirmations team + trading desk", "Broker confirmed a trade we have no record of. Ask the desk "
                                                         "today: either a missed booking or the broker's error."),
    "DUPLICATE": (4, "Confirmations team", "Same confirmation received twice. Mark it so the trade is not settled twice."),
}


def build_confirmations(trades, asof: date):
    window_start = add_bdays(asof, -CONFIRM_WINDOW)
    recent = [t for t in trades if t["trade_date"] > window_start]
    confirms, injected = [], []
    for t in recent:
        rng = rng_for("confirm", t["trade_id"])
        roll = rng.random()
        c = dict(confirm_id=f"C-{t['trade_id'][1:]}", broker=t["broker"], broker_bic=t["broker_bic"],
                 our_ref=t["trade_id"] if rng.random() < 0.7 else None, trade_date=t["trade_date"],
                 settle_date=t["settle_date"], symbol=t["symbol"], side=t["side"], quantity=t["quantity"],
                 price=t["price"], received=str(t["trade_date"]) + (" 16:4" + str(int(rng.integers(0, 10)))))
        kind = None
        if roll < 0.035:
            kind = "UNCONFIRMED"
        elif roll < 0.07:
            kind = "PRICE"
            c["price"] = r2(t["price"] * (1 + rng.choice([-1, 1]) * rng.choice([0.0005, 0.001, 0.002])), 6)
        elif roll < 0.10:
            kind = "QUANTITY"
            c["quantity"] = float(round(t["quantity"] * rng.choice([0.5, 0.9, 1.1])))
        elif roll < 0.12:
            kind = "SETTLE_DATE"
            c["settle_date"] = add_bdays(t["settle_date"], 1)
        elif roll < 0.135:
            kind = "SIDE"
            c["side"] = "SELL" if t["side"] == "BUY" else "BUY"
        if kind != "UNCONFIRMED":
            confirms.append(c)
            if roll > 0.985:
                confirms.append(dict(c, confirm_id=c["confirm_id"] + "-DUP"))
                injected.append((t["trade_id"], "DUPLICATE"))
        if kind:
            injected.append((t["trade_id"], kind))
    # one confirmation for a trade we never booked
    if recent:
        rng = rng_for("unknown", asof.isocalendar()[:2])
        base = recent[int(rng.integers(len(recent)))]
        confirms.append(dict(confirm_id=f"C-X{asof.strftime('%y%m%d')}", broker=base["broker"],
                             broker_bic=base["broker_bic"], our_ref=None, trade_date=base["trade_date"],
                             settle_date=base["settle_date"], symbol=base["symbol"],
                             side="SELL" if base["side"] == "BUY" else "BUY",
                             quantity=float(round(base["quantity"] * 0.37)), price=base["price"],
                             received=str(base["trade_date"]) + " 17:05"))
        injected.append((None, "UNKNOWN"))

    # ---- matching: duplicates, then by our reference, then by economics
    by_id = {t["trade_id"]: t for t in recent}
    open_t = dict(by_id)
    matched, breaks, seen = [], [], set()
    pending = []
    for c in confirms:
        k = (c["broker_bic"], c["confirm_id"].replace("-DUP", ""))
        if k in seen:
            breaks.append(("DUPLICATE", by_id.get("T" + k[1][2:]), c, f"Duplicate of {k[1]}"))
            continue
        seen.add(k)
        pending.append(c)
    rest = []
    for c in pending:
        t = open_t.get(c["our_ref"]) if c["our_ref"] else None
        if t and t["broker_bic"] == c["broker_bic"]:
            matched.append((t, c, "Reference"))
            del open_t[t["trade_id"]]
        else:
            rest.append(c)
    still = []
    for c in rest:
        cands = [t for t in open_t.values() if t["broker_bic"] == c["broker_bic"] and t["symbol"] == c["symbol"]
                 and t["trade_date"] == c["trade_date"]]

        def score(t):
            return (t["side"] != c["side"]) * 2 + abs(t["quantity"] - c["quantity"]) / max(t["quantity"], 1)

        cands.sort(key=score)
        if cands and score(cands[0]) < 1.5:
            t = cands[0]
            matched.append((t, c, "Economic"))
            del open_t[t["trade_id"]]
        else:
            still.append(c)
    for c in still:
        breaks.append(("UNKNOWN", None, c, f"No booking for {c['side']} {c['quantity']:,.0f} {c['symbol']}"))
    for t in open_t.values():
        breaks.append(("UNCONFIRMED", t, None, "No confirmation received"))
    for t, c, how in matched:
        if c["side"] != t["side"]:
            breaks.append(("SIDE", t, c, f"We {t['side']}, broker says {c['side']}"))
            continue
        if abs(c["quantity"] - t["quantity"]) > 0.5:
            breaks.append(("QUANTITY", t, c, f"Ours {t['quantity']:,.0f}, broker {c['quantity']:,.0f}"))
        if abs(c["price"] - t["price"]) > 1e-9:
            breaks.append(("PRICE", t, c, f"Ours {t['price']:,.4f}, broker {c['price']:,.4f}"))
        if c["settle_date"] != t["settle_date"]:
            breaks.append(("SETTLE_DATE", t, c, f"Ours {t['settle_date']}, broker {c['settle_date']}"))

    rows = []
    for kind, t, c, detail in breaks:
        ref = t or c
        sd = ref["settle_date"]
        dts = bdays_between(asof, sd)
        notional = t["gross_usd"] if t else c["quantity"] * c["price"]
        w, owner, action = CONFIRM_BREAKS[kind]
        urgency = 45 if dts <= 0 else 35 if dts == 1 else 22 if dts == 2 else 8
        size = max(0.0, min(20.0, 5 * math.log10(max(notional, 1) / 1e5)))
        if kind == "PRICE" and t and c:
            impact = abs(c["price"] - t["price"]) * t["quantity"]
        elif kind == "QUANTITY" and t and c:
            impact = abs(c["quantity"] - t["quantity"]) * t["price"]
        else:
            impact = notional
        score = round(w + urgency + size, 1)
        chaser = ""
        if kind == "UNCONFIRMED":
            chaser = (f"Subject: Missing confirmation, {t['side']} {t['quantity']:,.0f} {t['symbol']} on {t['trade_date']}\n\n"
                      f"Hello {t['broker']} confirmations team,\n\nWe have not received your confirmation for our ref "
                      f"{t['trade_id']}: {t['side']} {t['quantity']:,.0f} {t['symbol']} at {t['price']}, trade date "
                      f"{t['trade_date']}, settling {t['settle_date']}. Please send it or tell us of any difference today.\n\n"
                      f"Thank you,\nFund operations")
        rows.append(dict(break_type=kind, trade_id=t["trade_id"] if t else None,
                         confirm_id=c["confirm_id"] if c else None, symbol=ref["symbol"],
                         broker=ref["broker"], trade_date=ref["trade_date"], settle_date=sd,
                         days_to_settle=dts, detail=detail, usd_notional=r2(notional), usd_impact=r2(impact),
                         owner=owner, next_action=action, score=score,
                         priority="P1" if score >= 70 else "P2" if score >= 50 else "P3", chaser=chaser))
    rows.sort(key=lambda r: -r["score"])
    broken_ids = {r["trade_id"] for r in rows if r["trade_id"]}
    clean = [t for t, c, how in matched if t["trade_id"] not in broken_ids]
    stats = dict(trades_in_window=len(recent), confirms_received=len(confirms), matched=len(matched),
                 clean=len(clean), stp_rate=r2(100 * len(clean) / max(len(recent), 1), 1),
                 open_breaks=len(rows), p1=sum(r["priority"] == "P1" for r in rows),
                 by_method={m: sum(1 for *_, h in matched if h == m) for m in ("Reference", "Economic")},
                 by_type={k: sum(r["break_type"] == k for r in rows) for k in CONFIRM_BREAKS})
    return dict(window_start=window_start, stats=stats, breaks=rows,
                matched=[dict(trade_id=t["trade_id"], confirm_id=c["confirm_id"], symbol=t["symbol"],
                              side=t["side"], quantity=t["quantity"], price=t["price"], broker=t["broker"],
                              method=how, clean=t["trade_id"] not in broken_ids) for t, c, how in matched],
                injected=[dict(trade_id=i, type=k) for i, k in injected])


# ------------------------------------------------------------------ 5. custodian reconciliation
def build_reconciliation(trades, pu, asof: date):
    """Custodian statement = what has actually SETTLED, plus a few simulated real-world differences.
    Our book = trade-date positions. Every difference is classified and explained where possible."""
    book_q, book_cash = holdings_asof(trades, asof, "trade")
    cust_q, cust_cash = holdings_asof(trades, asof, "settle")
    p = pu.loc[pd.Timestamp(asof)]
    rng = rng_for("custodian", asof)
    held = [s for s in TARGET if s not in CURRENCIES and cust_q[s] > 0]
    notes = {}
    # Simulated: a dividend the custodian credited that we have not booked yet.
    div_sym = held[int(rng.integers(len(held)))] if held else None
    div_amt = r2(cust_q[div_sym] * float(rng.choice([0.24, 0.31, 0.52, 0.83]))) if div_sym else 0
    cust_cash += div_amt
    # Simulated: custody fee debited by the custodian.
    fee = 35.0
    cust_cash -= fee
    # Simulated: an unexplained quantity difference on one holding (custodian shows fewer shares).
    qb_sym = held[int(rng.integers(len(held)))] if held and rng.random() < 0.6 else None
    if qb_sym:
        cust_q[qb_sym] -= float(rng.choice([10, 25, 50, 100]))

    pending = [t for t in trades if t["trade_date"] <= asof < t["settle_date"]]
    rows = []
    for s in list(TARGET) + ["USD"]:
        b = book_cash if s == "USD" else book_q[s]
        c = cust_cash if s == "USD" else cust_q[s]
        diff = b - c
        unit = 1.0 if s == "USD" else float(p[s])
        expl, status = [], "Matched"
        if abs(diff) > 0.005:
            remaining = diff
            if s == "USD":
                pend_cash = sum(-(t["gross_usd"] + t["commission"]) if t["side"] == "BUY"
                                else (t["gross_usd"] - t["commission"]) for t in pending)
                if abs(pend_cash) > 0.005:
                    expl.append(dict(cause="Timing", amount=r2(pend_cash),
                                     text=f"{len(pending)} trade(s) not yet settled; cash moves on settlement date"))
                    remaining -= pend_cash
                if div_amt:
                    expl.append(dict(cause="Income not booked", amount=r2(-div_amt),
                                     text=f"Custodian statement shows a {div_sym} dividend credit of ${div_amt:,.2f} that "
                                          f"is not in our books; book it from the custodian's income advice"))
                    remaining += div_amt
                expl.append(dict(cause="Fee", amount=r2(fee),
                                 text=f"Custodian statement shows a ${fee:,.2f} custody fee debit; accrue it in the books"))
                remaining -= fee
            else:
                pend_q = sum((t["quantity"] if t["side"] == "BUY" else -t["quantity"])
                             for t in pending if t["symbol"] == s)
                if abs(pend_q) > 0.005:
                    tids = ", ".join(t["trade_id"] for t in pending if t["symbol"] == s)
                    expl.append(dict(cause="Timing", amount=r2(pend_q, 0),
                                     text=f"Unsettled trade {tids}; clears on settlement date"))
                    remaining -= pend_q
            if abs(remaining) > 0.005:
                expl.append(dict(cause="Unexplained", amount=r2(remaining, 2 if s == "USD" else 0),
                                 text="Request the custodian's transaction history for this holding and compare "
                                      "trade by trade; escalate if not resolved today"))
                status = "Break"
            else:
                status = "Explained"
        rows.append(dict(symbol=s, name=NAME[s], book=r2(b, 2), custodian=r2(c, 2), difference=r2(diff, 2),
                         usd_difference=r2(diff * unit), status=status, explanations=expl))
    summary = dict(lines=len(rows), matched=sum(r["status"] == "Matched" for r in rows),
                   explained=sum(r["status"] == "Explained" for r in rows),
                   breaks=sum(r["status"] == "Break" for r in rows),
                   usd_unexplained=r2(sum(abs(e["amount"]) * (1 if r["symbol"] == "USD" else float(p[r["symbol"]]))
                                          for r in rows for e in r["explanations"] if e["cause"] == "Unexplained")),
                   pending_trades=len(pending))
    return dict(custodian=CUSTODIAN[0], custodian_bic=CUSTODIAN[1], statement_date=asof, summary=summary, lines=rows)


# ------------------------------------------------------------------ 6. NAV and P&L
def build_nav(trades, pu):
    days = [d for d in pu.index if d.date() >= INCEPTION]
    tr = sorted(trades, key=lambda t: t["trade_date"])
    fl = {}
    for f in FLOWS:
        fl.setdefault(f["date"], []).append(f)
    q = {s: 0.0 for s in TARGET}
    cash, units, i = CAPITAL, UNITS, 0
    out, weights = [], []
    for ts in days:
        d = ts.date()
        flow = sum(f["amount"] for f in fl.get(d, []))
        cash += flow
        units += sum(f["units"] for f in fl.get(d, []))
        while i < len(tr) and tr[i]["trade_date"] <= d:
            t = tr[i]
            sign = 1 if t["side"] == "BUY" else -1
            q[t["symbol"]] += sign * t["quantity"]
            cash -= sign * t["gross_usd"] + t["commission"]
            i += 1
        p = pu.loc[ts]
        mv = {s: q[s] * float(p[s]) for s in TARGET}
        nav = cash + sum(mv.values())
        out.append(dict(date=d, nav=nav, cash=cash, units=units, flow=flow, nav_per_unit=nav / units))
        weights.append({**{s: mv[s] / nav for s in TARGET}, "USD": cash / nav})
    nav = pd.DataFrame(out).set_index("date")
    w = pd.DataFrame(weights, index=nav.index)
    prev_nav = nav["nav"].shift(1).fillna(CAPITAL)
    nav["daily_pnl"] = nav["nav"] - prev_nav - nav["flow"]          # P&L excludes investor money in or out
    nav["daily_return"] = nav["nav_per_unit"] / nav["nav_per_unit"].shift(1).fillna(CAPITAL / UNITS) - 1
    return nav, w


def pnl_by_holding(trades, pu, asof: date, prev: date):
    q, cash = holdings_asof(trades, asof)
    qp, _ = holdings_asof(trades, prev)
    cost, realised = cost_and_realised(trades, asof)
    p, pp = pu.loc[pd.Timestamp(asof)], pu.loc[pd.Timestamp(prev)]
    rows = []
    for s in TARGET:
        mv = q[s] * float(p[s])
        unreal = mv - cost.get(s, 0.0)
        # day P&L = today's value - yesterday's value - what we paid (net) for trades done today
        flows = sum((t["gross_usd"] + t["commission"]) if t["side"] == "BUY" else -(t["gross_usd"] - t["commission"])
                    for t in trades if t["symbol"] == s and t["trade_date"] == asof)
        day = mv - qp[s] * float(pp[s]) - flows
        rows.append(dict(symbol=s, name=NAME[s], asset_class=ASSET_CLASS[s], quantity=q[s], price_usd=r2(p[s], 6),
                         market_value=r2(mv), cost=r2(cost.get(s, 0.0)), unrealised=r2(unreal),
                         realised=r2(realised.get(s, 0.0)), total_pnl=r2(unreal + realised.get(s, 0.0)),
                         day_pnl=r2(day), day_return=r2((float(p[s]) / float(pp[s]) - 1) * 100, 2)))
    return rows, cash


# ------------------------------------------------------------------ 7. risk
STRESS = [
    ("Equity crash", "Stocks fall 20%, international 22%", {"US equity": -.20, "US equity ETF": -.20,
                                                             "Intl equity ETF": -.22}),
    ("Rates up 100bp", "Bond prices fall by duration: TLT about -17%, AGG about -6%", {"TLT": -.17, "AGG": -.06}),
    ("US dollar +10%", "Foreign-currency cash loses about 9.1% in USD", {"FX cash": -.091, "Intl equity ETF": -.06}),
    ("Gold -15%", "Gold sells off", {"Commodities": -.15}),
    ("2022 replay", "Stocks -18%, long bonds -30%, broad bonds -13%, USD +8%",
     {"US equity": -.18, "US equity ETF": -.18, "Intl equity ETF": -.20, "TLT": -.30, "AGG": -.13,
      "FX cash": -.074}),
]


def build_risk(pu, nav, weights, asof):
    rets = pu.pct_change().dropna(how="all").fillna(0).tail(250)
    w = weights.iloc[-1]
    nv = float(nav["nav"].iloc[-1])
    hold = [s for s in TARGET]
    port = (rets[hold] * w[hold]).sum(axis=1)  # today's portfolio, replayed over the last 250 days
    pnl = port * nv
    var95, var99 = -np.percentile(pnl, 5), -np.percentile(pnl, 1)
    es975 = -pnl[pnl <= np.percentile(pnl, 2.5)].mean()
    sd = port.std()
    param99 = 2.326 * sd * nv
    vol = sd * math.sqrt(252)
    beta = float(np.cov(port, rets["SPY"])[0, 1] / rets["SPY"].var())
    by_class = {}
    for s in hold + ["USD"]:
        by_class[ASSET_CLASS[s]] = by_class.get(ASSET_CLASS[s], 0) + float(w[s])
    ccy = {"USD": float(w["USD"]) + sum(float(w[s]) for s in hold if s not in CURRENCIES),
           **{c: float(w[c]) for c in CURRENCIES}}
    stress = []
    for name, desc, shocks in STRESS:
        loss = 0.0
        for s in hold:
            shock = shocks.get(s, shocks.get(ASSET_CLASS[s], 0.0))
            loss += float(w[s]) * shock
        stress.append(dict(scenario=name, description=desc, pnl=r2(loss * nv), pct=r2(loss * 100, 2)))
    names = [s for s in hold if ASSET_CLASS[s] == "US equity"]
    top = sorted(((s, float(w[s])) for s in hold + ["USD"]), key=lambda x: -x[1])[:5]
    limits = [
        dict(limit="1-day VaR 99%", value=r2(var99 / nv * 100, 2), limit_value=VAR_LIMIT * 100, unit="% of NAV",
             status="OK" if var99 / nv <= VAR_LIMIT else "BREACH"),
        dict(limit="Largest single stock", value=r2(max(float(w[s]) for s in names) * 100, 2),
             limit_value=SINGLE_NAME_LIMIT * 100, unit="% of NAV",
             status="OK" if max(float(w[s]) for s in names) <= SINGLE_NAME_LIMIT else "BREACH"),
        dict(limit="USD cash floor", value=r2(float(w["USD"]) * 100, 2), limit_value=0.5, unit="% of NAV (minimum)",
             status="OK" if float(w["USD"]) >= 0.005 else "BREACH"),
    ]
    hist = np.histogram(pnl, bins=30)
    return dict(as_of=asof, nav=r2(nv), lookback_days=len(port),
                var95=r2(var95), var99=r2(var99), es975=r2(es975), param_var99=r2(param99),
                var99_pct=r2(var99 / nv * 100, 3), vol_annual_pct=r2(vol * 100, 2), beta_spy=r2(beta, 2),
                exposure_by_class={k: r2(v * 100, 2) for k, v in sorted(by_class.items(), key=lambda x: -x[1])},
                exposure_by_currency={k: r2(v * 100, 2) for k, v in ccy.items()},
                top_holdings=[dict(symbol=s, weight=r2(v * 100, 2)) for s, v in top],
                stress=stress, limits=limits,
                histogram=dict(counts=hist[0].tolist(), edges=[r2(x) for x in hist[1]]),
                worst_days=[dict(date=d.date(), pnl=r2(v)) for d, v in pnl.nsmallest(5).items()])


# ------------------------------------------------------------------ 8. performance
def build_performance(pu, nav, weights):
    idx = nav.index
    r = nav["daily_return"]
    b_daily = (0.6 * pu["SPY"].pct_change() + 0.4 * pu["AGG"].pct_change())
    b = pd.Series([b_daily.get(pd.Timestamp(d), 0.0) for d in idx], index=idx).fillna(0)
    b.iloc[0] = 0.0
    fund_cum = (1 + r).cumprod() - 1
    bench_cum = (1 + b).cumprod() - 1
    n = len(r)
    years = n / 252
    total, btotal = float(fund_cum.iloc[-1]), float(bench_cum.iloc[-1])
    vol = float(r.std() * math.sqrt(252))
    ann = (1 + total) ** (1 / years) - 1 if years >= 1 else None
    excess = r - RISK_FREE / 252
    sharpe = float(excess.mean() / r.std() * math.sqrt(252)) if r.std() else None
    wealth = (1 + r).cumprod()
    dd = wealth / wealth.cummax() - 1
    te = float((r - b).std() * math.sqrt(252))
    ir = float((r - b).mean() / (r - b).std() * math.sqrt(252)) if (r - b).std() else None
    beta = float(np.cov(r[1:], b[1:])[0, 1] / b[1:].var()) if b[1:].var() else None
    s = pd.Series(r.values, index=pd.to_datetime(idx))
    bs = pd.Series(b.values, index=pd.to_datetime(idx))
    monthly = []
    for m, g in s.groupby(s.index.to_period("M")):
        bg = bs[bs.index.to_period("M") == m]
        monthly.append(dict(month=str(m), fund=r2(((1 + g).prod() - 1) * 100, 2),
                            benchmark=r2(((1 + bg).prod() - 1) * 100, 2)))
    # contribution by holding: yesterday's weight x today's return, summed
    rets = pu.pct_change().reindex(pd.to_datetime(idx)).fillna(0)
    wprev = weights.shift(1).fillna(0)
    wprev.index = pd.to_datetime(wprev.index)
    contrib = {s_: float((wprev[s_] * rets[s_]).sum()) for s_ in TARGET}
    contrib_rows = sorted(({"symbol": k, "name": NAME[k], "asset_class": ASSET_CLASS[k], "contribution": r2(v * 100, 3)}
                           for k, v in contrib.items()), key=lambda x: -x["contribution"])
    return dict(since=INCEPTION, benchmark="60% SPY / 40% AGG, rebalanced daily",
                stats=dict(fund_return=r2(total * 100, 2), benchmark_return=r2(btotal * 100, 2),
                           active_return=r2((total - btotal) * 100, 2),
                           annualised_return=r2(ann * 100, 2) if ann is not None else None,
                           volatility=r2(vol * 100, 2), sharpe=r2(sharpe, 2), max_drawdown=r2(dd.min() * 100, 2),
                           tracking_error=r2(te * 100, 2), information_ratio=r2(ir, 2), beta=r2(beta, 2),
                           best_day=r2(r.max() * 100, 2), worst_day=r2(r.min() * 100, 2),
                           risk_free_assumed=RISK_FREE * 100),
                series=[dict(date=d, fund=r2(fund_cum[d] * 100, 3), benchmark=r2(bench_cum[d] * 100, 3),
                             drawdown=r2(dd[d] * 100, 3)) for d in idx],
                monthly=monthly, contribution=contrib_rows)


# ------------------------------------------------------------------ main
def main():
    os.makedirs(DATA, exist_ok=True)
    raw, px, source = fetch_prices()
    raw.round(6).to_csv(os.path.join(DATA, "prices.csv"))
    checks = quality_checks(raw, px, source)
    pxf = px.ffill()
    pu = usd_price_table(pxf)
    asof = pu.index[-1].date()
    prev = pu.index[-2].date()

    # 1. market data
    ytd0 = pxf[pxf.index >= pd.Timestamp(date(asof.year, 1, 1))].iloc[0]
    instruments = []
    for sym in INFO:
        if sym not in pxf:
            continue
        s = pxf[sym].dropna()
        last = float(s.iloc[-1])
        m1 = s[s.index <= s.index[-1] - pd.Timedelta(days=30)]
        year = s[s.index > s.index[-1] - pd.Timedelta(days=365)]
        instruments.append(dict(
            symbol=sym, name=INFO[sym]["name"], asset_class=INFO[sym]["asset_class"], source=source.get(sym, ""),
            last=r2(last, 5), change_1d=r2((last / float(s.iloc[-2]) - 1) * 100, 2),
            change_1m=r2((last / float(m1.iloc[-1]) - 1) * 100, 2) if len(m1) else None,
            change_ytd=r2((last / float(ytd0[sym]) - 1) * 100, 2),
            high_52w=r2(year.max(), 5), low_52w=r2(year.min(), 5),
            spark=[r2(x, 5) for x in s.tail(90).tolist()]))
    write_json("prices.json", dict(as_of=asof, history_start=HISTORY_START, trading_days=len(px),
                                   instruments=instruments, checks=checks))

    # 2. trades
    trades, flows = build_trades(pu, pxf)
    FLOWS.extend(flows)
    for t in trades:
        t["status"] = "Settled" if t["settle_date"] <= asof else "Pending settlement"
    pd.DataFrame([{k: v for k, v in t.items() if k != "fx_quote"} for t in trades]).to_csv(
        os.path.join(DATA, "trades.csv"), index=False)

    # 3. confirmations
    conf = build_confirmations(trades, asof)
    broken = {b["trade_id"] for b in conf["breaks"] if b["trade_id"]}
    for t in trades:
        if t["trade_id"] in broken and t["status"] != "Settled":
            t["status"] = "Pending: confirmation break"
        elif t["trade_id"] in broken:
            t["status"] = "Settled: break under review"
    write_json("trades.json", dict(as_of=asof, count=len(trades),
                                   bought_usd=r2(sum(t["gross_usd"] for t in trades if t["side"] == "BUY")),
                                   sold_usd=r2(sum(t["gross_usd"] for t in trades if t["side"] == "SELL")),
                                   commissions=r2(sum(t["commission"] for t in trades)),
                                   trades=sorted(trades, key=lambda t: (t["trade_date"], t["trade_id"]), reverse=True)))
    write_json("confirmations.json", dict(as_of=asof, **conf))

    # 4. positions and cash
    nav, weights = build_nav(trades, pu)
    rows, cash = pnl_by_holding(trades, pu, asof, prev)
    q_settle, cash_settle = holdings_asof(trades, asof, "settle")
    nv = float(nav["nav"].iloc[-1])
    units_now = float(nav["units"].iloc[-1])
    npu = nv / units_now
    for row in rows:
        row["weight"] = r2(row["market_value"] / nv * 100, 2)
        row["target"] = r2(TARGET[row["symbol"]] * 100, 2)
        row["drift"] = r2(row["weight"] - row["target"], 2)
        row["settled_quantity"] = q_settle[row["symbol"]]
    write_json("positions.json", dict(as_of=asof, nav=r2(nv), cash_usd=r2(cash), cash_usd_settled=r2(cash_settle),
                                      cash_weight=r2(cash / nv * 100, 2), holdings=rows,
                                      ladder=[dict(date=d, flows=r2(sum(-(t["gross_usd"] + t["commission"])
                                                                        if t["side"] == "BUY" else
                                                                        (t["gross_usd"] - t["commission"])
                                                                        for t in trades if t["settle_date"] == d)))
                                              for d in sorted({t["settle_date"] for t in trades if t["settle_date"] > asof})]))

    # 5. reconciliation
    recon = build_reconciliation(trades, pu, asof)
    write_json("reconciliation.json", recon)

    # 6. NAV and P&L
    by_class = {}
    for row in rows:
        by_class.setdefault(row["asset_class"], dict(day=0.0, total=0.0, mv=0.0))
        by_class[row["asset_class"]]["day"] += row["day_pnl"]
        by_class[row["asset_class"]]["total"] += row["total_pnl"]
        by_class[row["asset_class"]]["mv"] += row["market_value"]
    write_json("pnl.json", dict(
        as_of=asof, inception=INCEPTION, units=r2(units_now, 4), nav=r2(nv), nav_per_unit=r2(npu, 4),
        day_pnl=r2(nav["daily_pnl"].iloc[-1]), day_return=r2(nav["daily_return"].iloc[-1] * 100, 3),
        mtd_pnl=r2(nav[[(d.year, d.month) == (asof.year, asof.month) for d in nav.index]]["daily_pnl"].sum()),
        itd_pnl=r2(nav["daily_pnl"].sum()),
        net_flows=r2(sum(f["amount"] for f in FLOWS)),
        flows=sorted(FLOWS, key=lambda f: f["date"], reverse=True)[:60],
        realised=r2(sum(r_["realised"] for r_ in rows)), unrealised=r2(sum(r_["unrealised"] for r_ in rows)),
        commissions=r2(sum(t["commission"] for t in trades)),
        by_class=[dict(asset_class=k, day_pnl=r2(v["day"]), total_pnl=r2(v["total"]), market_value=r2(v["mv"]))
                  for k, v in sorted(by_class.items(), key=lambda x: -x[1]["mv"])],
        holdings=sorted(rows, key=lambda r_: -abs(r_["day_pnl"])),
        series=[dict(date=d, nav=r2(v.nav), nav_per_unit=r2(v.nav_per_unit, 4), daily_pnl=r2(v.daily_pnl),
                     flow=r2(v.flow)) for d, v in nav.iterrows()]))

    # 7. risk
    risk = build_risk(pu, nav, weights, asof)
    write_json("risk.json", risk)

    # 8. performance
    perf = build_performance(pu, nav, weights)
    write_json("performance.json", perf)

    # 9. daily operations report
    stale = [c for c in checks if c["check"] in ("Stale price", "Missing instrument")]
    todays = [t for t in trades if t["trade_date"] == asof]
    settling = [t for t in trades if t["settle_date"] == add_bdays(asof, 1)]
    actions = []
    for b in conf["breaks"][:5]:
        if b["priority"] in ("P1", "P2"):
            actions.append(dict(area="Confirmations", priority=b["priority"],
                                text=f"{b['break_type'].replace('_', ' ').title()} on {b['symbol']} "
                                     f"({b['trade_id'] or b['confirm_id']}): {b['detail']}. Owner: {b['owner']}."))
    for line in recon["lines"]:
        if line["status"] == "Break":
            actions.append(dict(area="Reconciliation", priority="P1",
                                text=f"Unexplained difference on {line['symbol']}: book {line['book']:,.2f} vs custodian "
                                     f"{line['custodian']:,.2f}. Request the custodian's transaction history."))
    for e in [e for l in recon["lines"] for e in l["explanations"] if e["cause"] in ("Income not booked", "Fee")]:
        actions.append(dict(area="Accounting", priority="P3", text=e["text"]))
    for lim in risk["limits"]:
        if lim["status"] != "OK":
            actions.append(dict(area="Risk", priority="P1", text=f"Limit breach: {lim['limit']} at {lim['value']}"))
    for c in stale:
        actions.append(dict(area="Market data", priority="P2", text=f"{c['symbol']}: {c['detail']}"))
    write_json("report.json", dict(
        as_of=asof, generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        market_data=dict(instruments=len(instruments), issues=len(stale),
                         reviews=sum(c["status"] == "REVIEW" for c in checks)),
        trading=dict(trades_today=len(todays), settling_next_day=len(settling),
                     flows_today=r2(sum(f["amount"] for f in FLOWS if f["date"] == asof)),
                     settling_usd=r2(sum(t["gross_usd"] for t in settling))),
        confirmations=dict(stp_rate=conf["stats"]["stp_rate"], open_breaks=conf["stats"]["open_breaks"],
                           p1=conf["stats"]["p1"]),
        reconciliation=recon["summary"],
        pnl=dict(nav=r2(nv), nav_per_unit=r2(npu, 4), day_pnl=r2(nav["daily_pnl"].iloc[-1]),
                 day_return=r2(nav["daily_return"].iloc[-1] * 100, 3), itd_return=perf["stats"]["fund_return"]),
        risk=dict(var99=risk["var99"], var99_pct=risk["var99_pct"], limit_pct=VAR_LIMIT * 100,
                  breaches=sum(l["status"] != "OK" for l in risk["limits"])),
        movers=sorted(({"symbol": i["symbol"], "change_1d": i["change_1d"]} for i in instruments),
                      key=lambda x: -abs(x["change_1d"] or 0))[:5],
        actions=actions))
    write_json("meta.json", dict(as_of=asof, generated_at=datetime.now(timezone.utc).isoformat(timespec="minutes"),
                                 inception=INCEPTION, capital=CAPITAL, sources=sorted(set(source.values()))))
    print(f"Updated through {asof}: NAV {nv:,.0f}, {len(trades)} trades, "
          f"{conf['stats']['open_breaks']} confirmation breaks, {recon['summary']['breaks']} reconciliation breaks")


if __name__ == "__main__":
    main()
