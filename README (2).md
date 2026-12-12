# Portfolio Operations & Risk Lab

**Live site:** https://mantreshagrawal2048-netizen.github.io/portfolio-ops-lab/

A working model of what happens behind an investment fund every business day. One simulated $10 million multi-asset fund is followed from trade to report, on **real market prices**, and every page updates itself automatically after the US market closes.

## The nine modules

| # | Module | Page | What it shows | Roles it relates to |
|---|---|---|---|---|
| 01 | Market data | `prices.html` | Daily closes for 15 instruments (stocks, ETFs, FX, gold) and data-quality checks: gaps, stale prices, large moves | All markets roles |
| 02 | Trade blotter | `trades.html` | Every trade with trade and settlement dates (T+1 US securities, T+2 FX), broker and status | Operations, trade support |
| 03 | Confirmation matching | `confirmations.html` | Trades matched to broker confirmations in passes; each difference becomes a ranked break with an owner and next action | Trade operations |
| 04 | Positions and cash | `positions.html` | Holdings on trade-date and settlement-date basis, weights vs target, settlement ladder | Middle office, fund operations |
| 05 | Custodian reconciliation | `reconciliation.html` | Our books vs the custodian's statement; differences classified as timing, income not booked, fee or unexplained | Operations, fund administration |
| 06 | P&L and NAV | `pnl.html` | Daily NAV and NAV per unit, investor subscriptions and redemptions, realised and unrealised P&L | Fund accounting, product control |
| 07 | Risk | `risk.html` | Historical VaR (95%, 99%), expected shortfall, exposures, five stress scenarios, limit checks | Market risk |
| 08 | Performance | `performance.html` | Returns vs a 60/40 benchmark, Sharpe ratio, drawdown, monthly returns, contribution by holding | Asset and wealth management |
| 09 | Daily operations report | `report.html` | One page with the status of every module and the day's action items | All |

## How it runs

```
GitHub Actions (5:30 pm New York, Mon–Fri)
  └─ pipeline.py
       1. download prices (Yahoo Finance) and check them
       2. build the fund's trades and investor flows
       3. match trades to broker confirmations
       4. build positions and cash
       5. reconcile with the custodian statement
       6. value the fund: NAV, NAV per unit, P&L
       7. measure risk
       8. measure performance
       9. write the daily report
  └─ data/*.json  →  read by the web pages (app.js)
```

## Files

| File | Purpose |
|---|---|
| `pipeline.py` | The whole daily process, in Python |
| `requirements.txt` | Python packages the pipeline needs |
| `.github/workflows/update.yml` | Runs the pipeline every business day and publishes the site |
| `index.html` + 9 module pages | The website |
| `app.js` | Draws every table and chart from the data files |
| `style.css` | The site's design |
| `data/` | Written by the pipeline each day (prices, trades, results) |

## What is real and what is simulated

- **Real:** daily closing prices for every instrument, from Yahoo Finance.
- **Simulated:** the fund, its investors, its trades, the broker confirmations and the custodian statement. They are generated with fixed rules and a fixed random seed, so they are the same on every run and every module has realistic data to work on. Counterparty names are fictional.
- Prices are price-only (dividends are not reinvested); the reconciliation module shows how a dividend would appear.

## Author

Mantresh Agrawal, MS Finance (STEM), University of Rochester Simon Business School, May 2027.
