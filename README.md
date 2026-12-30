> **عن هذه النسخة**
> المصدر: [kaps929/Daily-stock-manager-universal](https://github.com/kaps929/Daily-stock-manager-universal) عند `f1e6b17`. ملفاته الثمانية هنا كما هي (عدا هذه الملاحظة).
> المستودع الأصلي نُشر بدون مجلد `sm/`، وفيه كل الحساب، فلا يعمل كما هو. مجلد `sm/` هنا كُتب من جديد (Claude، 30 ديسمبر 2026) حسب القواعد المكتوبة أدناه:
> الحدود وشروط Confirmed Buy / Early Entry / Watch والوقف والأهداف وأوزان الفئات الأربع من هذا الملف نفسه، أما توزيع النقاط داخل كل فئة فاجتهاد (`sm/analysis.py`) وقد يختلف عن الأصل.
> أضيف أيضًا `.github/workflows/scan.yml` و`tests/`. ملفات SEC لا تُقرأ حتى يُضبط `SEC_USER_AGENT`. لا يوجد اختبار خلفي لهذه النقاط.

# Stock Manager V4

Daily US-equity opportunity scanner + Streamlit dashboard.

| Component | Implementation |
|---|---|
| Market universe | All US-listed common stocks (Nasdaq Trader directories, ~5-6k symbols), ETFs optional, + `watchlist.txt` |
| Ranking | Best 20 each trading day (score 0-100, tiered: Tier 1 = #1-5, Tier 2 = #6-12, Tier 3 = #13-20) |
| Technical | RSI, MACD, Bollinger Bands (+squeeze), Fibonacci retracements/extensions |
| Trend | Supertrend, SMA 20/50/200, EMA 9/21, Chandelier Exit |
| Volume | Accumulation/Distribution, relative volume, 20-day breakouts |
| Patterns | Springs, upthrusts, false breakouts / breakdowns (Wyckoff traps) |
| Catalysts | Earnings (date + surprise), news tone, SEC EDGAR filings (8-K items, offerings, 13D, late filings), analyst upgrades/downgrades |
| Signals | 🟢 Confirmed Buy · 🟡 Early Entry · 🔵 Watch (each lists what is missing to upgrade) |
| Risk | Entry, stop, T1/T2/T3 from real resistance levels, reward/risk, position size, risk disclosures |
| Dashboard | Streamlit: sortable/filterable tables, candlestick analysis chart, catalysts, pattern alerts, history |

## Quick start (Windows / Mac / Linux, Python 3.10+)

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

1. **Edit `config.json`** and set `sec_user_agent` to something like `"StockManagerV4 you@yourmail.com"`
   (the SEC requires a contact in the User-Agent; without a real one EDGAR may block requests).
2. Start the dashboard: `streamlit run app.py`
3. In the sidebar open **Run scan** → *Run daily scan now*
   (first try "Limit universe" = 300 for a quick test; a full scan takes roughly 5-15 minutes depending on your connection).

Or run the scan from a terminal (and schedule it):

```bash
python run_scan.py                    # full scan -> data/runs/<date>.json and data/exports/top20_<date>.csv
python run_scan.py --limit 300        # quick test
python run_scan.py --ticker NVDA AMD  # analyze specific tickers
```

Schedule after the close (US Eastern ~4:30 pm+): cron `30 16 * * 1-5` (set your machine's timezone accordingly)
or Windows Task Scheduler. Scanning during market hours is allowed: the unfinished daily candle is dropped automatically.

## How the score works
`Score = Technical (0-80) + Catalysts (-10..+20)`, clipped to 0-100.
Technical = Trend 25 + Momentum 20 + Volume 20 + Patterns/structure 15.
Ranking = score + bonus (Confirmed +10, Early +5) so actionable setups outrank "Watch".
All thresholds live in `config.json` / `sm/config.py` (`confirm_min_score`, `early_min_score`, `min_rr_t2`, ...).

**Confirmed Buy**: score ≥ 60 (+8 when SPY < 200-day MA), close above 50d & 200d MA, Supertrend bullish, MACD hist > 0, RSI 45-78,
volume confirmation, above Chandelier Exit, no upthrust / false breakout, R/R ≥ 1.0 to T1 and ≥ 2.0 to T2.
**Early Entry**: score ≥ 45 plus an early setup (spring / false breakdown, fresh Supertrend flip, Fibonacci 50-61.8% pullback, squeeze + accumulation, fresh MACD cross) with MACD turning up.
**Watch**: score ≥ 38, something is missing; the entry shown is a buy-stop trigger above recent highs.
Earnings within 2 days downgrade Confirmed/Early to Watch (gap risk).

**Stops/targets**: stop = tightest of swing low / 2×ATR / Chandelier that is 1-3.5 ATR from entry (spring low − 0.2 ATR for springs).
Targets = real overhead resistance (clustered swing highs, 52-week high, Fibonacci extensions); R multiples (1.5/3/4.5) only when none exist.
Position size = (account × risk %) ÷ (entry − stop), capped at 25% of the account.

## Project layout
```
app.py            Streamlit dashboard          run_scan.py   CLI scanner
config.json       your settings                watchlist.txt always-scan tickers
sm/universe.py    symbol universe              sm/data.py    price download + cache
sm/indicators.py  RSI/MACD/BB/Supertrend/...   sm/patterns.py springs/upthrusts/traps
sm/analysis.py    features + technical score   sm/signals.py  signals, plan, sizing
sm/catalysts.py   earnings/news/SEC/analysts   sm/scanner.py  pipeline
tests/            python tests/test_core.py ; python tests/test_integration.py
```

## Known limitations (read these)
- Data is free Yahoo Finance (unofficial, can be delayed, throttled, or occasionally wrong) and SEC EDGAR. If a full scan gets throttled, re-run later or lower `download_chunk`.
- News tone is a keyword heuristic, not NLP. Form 4 (insider) filings are counted but direction (buy/sell) is not parsed.
- Analyst data = rating changes (no price-target tracking). Earnings dates come from Yahoo and can be estimates.
- Long-only. There is no backtest: thresholds are sensible defaults, not optimized or validated. Paper-trade first and tune.
- The tool is educational analysis, not investment advice. Markets gap through stops; position size accordingly.
