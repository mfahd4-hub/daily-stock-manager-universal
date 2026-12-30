"""Stock Manager V4 - Streamlit dashboard.   Run:  streamlit run app.py"""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from sm import scanner, storage
from sm.config import load_config
from sm.data import fetch_history
from sm.indicators import add_indicators
from sm.signals import position_size

st.set_page_config(page_title="Stock Manager V4", page_icon="📈", layout="wide")
cfg = load_config()

SIG_LABEL = {"Confirmed Buy": "🟢 Confirmed Buy", "Early Entry": "🟡 Early Entry", "Watch": "🔵 Watch", "None": "⚪ No signal"}
DISCLAIMER = ("Educational/analytical tool, not investment advice. Signals are rule-based and can be wrong; data comes "
              "from free sources (Yahoo Finance, SEC EDGAR, Nasdaq Trader) and may be delayed or incomplete. "
              "Always verify prices, size positions you can afford to lose, and use your own judgment.")


# ----------------------------------------------------------------- cached loaders
@st.cache_data(show_spinner=False)
def load_run_cached(date: str, _mtime: float):
    return storage.load_run(date, cfg)


@st.cache_data(ttl=900, show_spinner="Downloading price history...")
def history_cached(symbol: str):
    return fetch_history(symbol, "2y")


@st.cache_data(ttl=900, show_spinner="Analyzing ticker (prices, catalysts, SEC)...")
def analyze_cached(symbol: str):
    return scanner.analyze_symbol(symbol, cfg)


def run_mtime(date: str) -> float:
    return (cfg.subdir("runs") / f"{date}.json").stat().st_mtime


# ----------------------------------------------------------------- sidebar
st.sidebar.title("📈 Stock Manager V4")
runs = storage.list_runs(cfg)

with st.sidebar.expander("▶ Run scan", expanded=not runs):
    limit = st.number_input("Limit universe (0 = all US stocks)", min_value=0, value=0, step=100,
                            help="Use e.g. 300 for a quick test. A full scan takes several minutes.")
    if st.button("Run daily scan now", type="primary"):
        bar = st.progress(0.0, text="Starting...")
        try:
            scanner.run_scan(cfg, progress=lambda fr, m: bar.progress(min(max(fr, 0.0), 1.0), text=m),
                             limit=int(limit) or None)
        except Exception as e:  # noqa: BLE001
            st.error(f"Scan failed: {e}")
        else:
            st.cache_data.clear()
            st.rerun()

if not runs:
    st.title("Stock Manager V4")
    st.info("No scan results yet. Open **Run scan** in the sidebar and click *Run daily scan now* "
            "(or run `python run_scan.py` in a terminal). Best time: after the US market close.")
    st.stop()

run_date = st.sidebar.selectbox("Scan date", runs)
run = load_run_cached(run_date, run_mtime(run_date))
top = run["top"]

st.sidebar.subheader("Position sizing")
account = st.sidebar.number_input("Account size ($)", min_value=1000.0, value=float(cfg.account_size), step=1000.0)
risk_pct = st.sidebar.slider("Risk per trade (%)", 0.1, 3.0, float(cfg.risk_per_trade_pct), 0.1)

st.sidebar.subheader("Filters")
sig_filter = st.sidebar.multiselect("Signals", ["Confirmed Buy", "Early Entry", "Watch"],
                                    default=["Confirmed Buy", "Early Entry", "Watch"])
min_score = st.sidebar.slider("Min score", 0, 100, 0)
min_rr = st.sidebar.slider("Min reward/risk to T2", 0.0, 6.0, 0.0, 0.5)
st.sidebar.caption(DISCLAIMER)


# ----------------------------------------------------------------- helpers
def fmt_flags(r):
    return r["flags"]


def to_table(recs: list[dict]) -> pd.DataFrame:
    rows = []
    for r in recs:
        p = r["plan"]
        sz = position_size(p, account, risk_pct)
        rows.append({
            "Rank": r.get("rank"), "Tier": r.get("tier"), "Symbol": r["symbol"], "Name": (r.get("name") or "")[:30],
            "Signal": SIG_LABEL[r["signal"]], "Bias": r["bias"], "Score": r["score"],
            "Price": r["close"], "Chg %": r["chg_pct"],
            "Entry": p["entry"], "Stop": p["stop"], "T1": p["t1"], "T2": p["t2"], "T3": p["t3"],
            "R/R T1": p["rr_t1"], "R/R T2": p["rr_t2"], "Stop %": p["stop_pct"], "Shares": sz["shares"],
            "RSI": r["rsi"], "RVOL": r["rvol"], "Trend": r["parts"]["trend"], "Momentum": r["parts"]["momentum"],
            "Volume": r["parts"]["volume"], "Patterns": r["parts"]["patterns"], "Catalyst": r["parts"].get("catalyst", 0),
            "Pattern alerts": ", ".join(a["type"] for a in r["patterns"]),
            "Catalysts": (r.get("catalysts") or {}).get("summary", ""), "Flags": len(r["flags"]),
        })
    return pd.DataFrame(rows)


TABLE_CFG = {
    "Score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%.0f"),
    "Price": st.column_config.NumberColumn(format="$%.2f"), "Entry": st.column_config.NumberColumn(format="$%.2f"),
    "Stop": st.column_config.NumberColumn(format="$%.2f"), "T1": st.column_config.NumberColumn(format="$%.2f"),
    "T2": st.column_config.NumberColumn(format="$%.2f"), "T3": st.column_config.NumberColumn(format="$%.2f"),
    "Chg %": st.column_config.NumberColumn(format="%+.2f%%"), "Stop %": st.column_config.NumberColumn(format="%.1f%%"),
    "R/R T1": st.column_config.NumberColumn(format="%.1f"), "R/R T2": st.column_config.NumberColumn(format="%.1f"),
    "RSI": st.column_config.NumberColumn(format="%.0f"), "RVOL": st.column_config.NumberColumn(format="%.1fx"),
    "Trend": st.column_config.NumberColumn(help="0-25"), "Momentum": st.column_config.NumberColumn(help="0-20"),
    "Volume": st.column_config.NumberColumn(help="-8 to 20"), "Patterns": st.column_config.NumberColumn(help="-12 to 15"),
    "Catalyst": st.column_config.NumberColumn(help="-10 to +20"),
}


def plan_block(r: dict):
    p = r["plan"]
    sz = position_size(p, account, risk_pct)
    st.markdown(f"**{SIG_LABEL[r['signal']]}** · {r['bias']} · Score **{r['score']:.0f}/100**")
    c = st.columns(6)
    c[0].metric("Entry" + (" (trigger)" if r["signal"] == "Watch" else ""), f"${p['entry']:.2f}")
    c[1].metric("Stop", f"${p['stop']:.2f}", f"-{p['stop_pct']:.1f}%", delta_color="off")
    c[2].metric("T1", f"${p['t1']:.2f}", f"{p['rr_t1']:.1f}R", delta_color="off")
    c[3].metric("T2", f"${p['t2']:.2f}", f"{p['rr_t2']:.1f}R", delta_color="off")
    c[4].metric("T3", f"${p['t3']:.2f}", f"{p['rr_t3']:.1f}R", delta_color="off")
    c[5].metric("Shares", f"{sz['shares']:,}", f"risk ${sz['actual_risk']:,.0f}", delta_color="off")
    st.caption(f"{p['entry_type']} · targets: {', '.join(p['target_basis'])} · {p['trail']} · "
               f"position ${sz['position_value']:,.0f}" + (" (capped at 25% of account)" if sz["capped"] else ""))


def why_block(r: dict):
    a, b = st.columns(2)
    with a:
        st.markdown("**Why it ranked**")
        if r["signal_why"]:
            st.write("Signal rationale: " + "; ".join(r["signal_why"]))
        rs = pd.DataFrame(r["reasons"])
        if len(rs):
            rs = rs.rename(columns={"cat": "Factor", "pts": "Pts", "text": "Detail"}).sort_values("Pts", ascending=False)
            st.dataframe(rs, hide_index=True)
    with b:
        st.markdown("**Risk disclosures**")
        if r["flags"]:
            for fl in r["flags"]:
                st.warning(fl, icon="⚠️")
        else:
            st.success("No special risk flags. Normal market risk still applies.")
        if r.get("upgrade_needs"):
            st.markdown("**To upgrade to Confirmed Buy:**")
            for u in r["upgrade_needs"]:
                st.write("• " + u)


def build_chart(hist: pd.DataFrame, r: dict, show: dict, bars: int = 180) -> go.Figure:
    d = add_indicators(hist).iloc[-bars:]
    fig = make_subplots(rows=5, cols=1, shared_xaxes=True, vertical_spacing=0.02,
                        row_heights=[0.42, 0.1, 0.12, 0.16, 0.2])
    fig.add_trace(go.Candlestick(x=d.index, open=d.open, high=d.high, low=d.low, close=d.close, name="Price",
                                 increasing_line_color="#26a69a", decreasing_line_color="#ef5350"), row=1, col=1)
    if show["ma"]:
        for col, color in (("sma20", "#ffb74d"), ("sma50", "#42a5f5"), ("sma200", "#ab47bc")):
            fig.add_trace(go.Scatter(x=d.index, y=d[col], name=col.upper(), line=dict(width=1.2, color=color)), row=1, col=1)
    if show["bb"]:
        fig.add_trace(go.Scatter(x=d.index, y=d.bb_up, name="BB upper", line=dict(width=0.8, color="rgba(150,150,150,.7)")), row=1, col=1)
        fig.add_trace(go.Scatter(x=d.index, y=d.bb_lo, name="BB lower", line=dict(width=0.8, color="rgba(150,150,150,.7)"),
                                 fill="tonexty", fillcolor="rgba(150,150,150,.08)"), row=1, col=1)
    if show["st"]:
        up, dn = d.st.where(d.st_dir == 1), d.st.where(d.st_dir == -1)
        fig.add_trace(go.Scatter(x=d.index, y=up, name="Supertrend ↑", line=dict(width=1.5, color="#00c853")), row=1, col=1)
        fig.add_trace(go.Scatter(x=d.index, y=dn, name="Supertrend ↓", line=dict(width=1.5, color="#ff1744")), row=1, col=1)
    if show["chand"]:
        fig.add_trace(go.Scatter(x=d.index, y=d.chand_long, name="Chandelier (long)",
                                 line=dict(width=1.2, color="#ff9800", dash="dot")), row=1, col=1)
    if show["fib"] and r.get("fib"):
        for k, v in r["fib"]["retracements"].items():
            fig.add_hline(y=v, line=dict(width=0.7, dash="dash", color="rgba(255,193,7,.6)"), row=1, col=1,
                          annotation_text=f"Fib {k}", annotation_position="left", annotation_font_size=9)
        for k, v in r["fib"]["extensions"].items():
            fig.add_hline(y=v, line=dict(width=0.7, dash="dashdot", color="rgba(255,152,0,.5)"), row=1, col=1,
                          annotation_text=f"Ext {k}", annotation_position="left", annotation_font_size=9)
    if show["plan"]:
        p = r["plan"]
        for lbl, val, color in (("Entry", p["entry"], "#2196f3"), ("Stop", p["stop"], "#f44336"),
                                ("T1", p["t1"], "#66bb6a"), ("T2", p["t2"], "#43a047"), ("T3", p["t3"], "#2e7d32")):
            fig.add_hline(y=val, line=dict(width=1.2, color=color), row=1, col=1,
                          annotation_text=f"{lbl} {val:.2f}", annotation_position="right", annotation_font_size=10)
    if show["pat"]:
        for a in r["patterns"]:
            bull = a["bias"] == "bullish"
            fig.add_trace(go.Scatter(x=[a["date"]], y=[a["level"]], mode="markers+text", text=[a["type"]],
                                     textposition="bottom center" if bull else "top center", name=a["type"],
                                     marker=dict(size=13, symbol="triangle-up" if bull else "triangle-down",
                                                 color="#00e676" if bull else "#ff5252")), row=1, col=1)
    colors = np.where(d.close >= d.open, "#26a69a", "#ef5350")
    fig.add_trace(go.Bar(x=d.index, y=d.volume, marker_color=colors, name="Volume", showlegend=False), row=2, col=1)
    fig.add_trace(go.Scatter(x=d.index, y=d.vol_avg20, name="Vol avg20", line=dict(width=1, color="#9e9e9e")), row=2, col=1)
    fig.add_trace(go.Scatter(x=d.index, y=d.ad, name="A/D line", line=dict(width=1.4, color="#26c6da")), row=3, col=1)
    fig.add_trace(go.Scatter(x=d.index, y=d.rsi, name="RSI", line=dict(width=1.4, color="#ab47bc")), row=4, col=1)
    for y in (30, 70):
        fig.add_hline(y=y, line=dict(width=0.6, dash="dot", color="gray"), row=4, col=1)
    hc = np.where(d.macd_hist >= 0, "#26a69a", "#ef5350")
    fig.add_trace(go.Bar(x=d.index, y=d.macd_hist, marker_color=hc, name="MACD hist", showlegend=False), row=5, col=1)
    fig.add_trace(go.Scatter(x=d.index, y=d.macd, name="MACD", line=dict(width=1.2, color="#42a5f5")), row=5, col=1)
    fig.add_trace(go.Scatter(x=d.index, y=d.macd_sig, name="Signal", line=dict(width=1.2, color="#ffa726")), row=5, col=1)
    fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])])
    fig.update_layout(height=980, xaxis_rangeslider_visible=False, margin=dict(l=10, r=60, t=30, b=10),
                      legend=dict(orientation="h", y=1.03), hovermode="x unified")
    for i, t in enumerate(("Price", "Volume", "A/D", "RSI", "MACD"), 1):
        fig.update_yaxes(title_text=t, row=i, col=1, title_font_size=10)
    return fig


def tech_snapshot(r: dict) -> pd.DataFrame:
    def money(x):
        return "n/a" if x is None else f"${x:,.2f}"
    rows = [
        ("RSI(14)", f"{r['rsi']:.1f}" if r["rsi"] is not None else "n/a"),
        ("MACD / signal / hist", f"{(r['macd'] or 0):.3f} / {(r['macd_sig'] or 0):.3f} / {(r['macd_hist'] or 0):.3f}"),
        ("Bollinger %B / bandwidth", f"{(r['pctb'] or 0):.2f} / {(r['bw'] or 0)*100:.1f}%" + (" (squeeze)" if r["squeeze"] else "")),
        ("SMA 20 / 50 / 200", f"{money(r['sma20'])} / {money(r['sma50'])} / {money(r['sma200'])}"),
        ("EMA 9 / 21", f"{money(r['ema9'])} / {money(r['ema21'])}"),
        ("Supertrend", ("Bullish" if r["st_dir"] == 1 else "Bearish") + f" @ {money(r['st'])}"),
        ("Chandelier Exit (long)", money(r["chand_long"])),
        ("ATR(14)", f"{money(r['atr'])} ({(r['atr_pct'] or 0):.1f}% of price)"),
        ("Relative volume", f"{(r['rvol'] or 0):.2f}x"),
        ("A/D 20d trend", f"{r['ad_pct']:+.2f}" + (" (bullish divergence)" if r["ad_divergence"] else "")),
        ("3-mo return / vs SPY", f"{(r['ret63'] or 0)*100:+.1f}% / {(r['rs63'] or 0)*100:+.1f}%" if r["ret63"] is not None else "n/a"),
        ("52-week high", f"{money(r['high52'])} ({r['dist_52w_pct']:+.1f}%)"),
        ("Avg $ volume (20d)", f"${r['avg_dollar_vol']/1e6:,.1f}M"),
    ]
    fib = r.get("fib")
    if fib:
        rows.append(("Fibonacci swing", f"{fib['direction']} swing {money(fib['swing_low'])} → {money(fib['swing_high'])}; "
                                          f"retrace depth {fib['depth']*100:.0f}%" + (" (golden zone)" if fib["golden_zone"] else "")))
    return pd.DataFrame(rows, columns=["Indicator", "Value"])


def catalyst_block(r: dict):
    c = r.get("catalysts")
    if not c:
        st.info("No catalyst data for this stock (it was outside the top technical candidates, or sources were unavailable).")
        return
    e, a, n, s = c.get("earnings") or {}, c.get("analyst") or {}, c.get("news") or {}, c.get("sec") or {}
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Next earnings", e.get("next_date") or "n/a", f"in {e['days_to']}d" if e.get("days_to") is not None else None, delta_color="off")
    k2.metric("Last EPS surprise", f"{e['last_surprise_pct']:+.1f}%" if e.get("last_surprise_pct") is not None else "n/a")
    k3.metric("Analysts (21d)", f"{a.get('up', 0)}↑ / {a.get('down', 0)}↓")
    k4.metric("Catalyst score", f"{c.get('score', 0):+.1f}")
    t1, t2, t3 = st.tabs(["📰 News", "🏛 SEC filings (30d)", "🎯 Analyst actions"])
    with t1:
        for it in n.get("items", []):
            tone = {1: "🟢", -1: "🔴", 0: "⚪"}[it["sentiment"]]
            age = f"{it['age_days']}d" if it["age_days"] is not None else ""
            link = f"[{it['title']}]({it['link']})" if it.get("link") else it["title"]
            st.markdown(f"{tone} {link} — *{it.get('publisher') or ''} {age}*")
        if not n.get("items"):
            st.caption("No recent headlines.")
        st.caption("Tone is keyword-based and only indicative; read the headline.")
    with t2:
        if s.get("filings"):
            st.dataframe(pd.DataFrame(s["filings"]), hide_index=True,
                         column_config={"url": st.column_config.LinkColumn("Link", display_text="open")})
        else:
            st.caption("No filings in the last 30 days (or SEC lookup unavailable).")
    with t3:
        if a.get("recent"):
            st.dataframe(pd.DataFrame(a["recent"]), hide_index=True)
        else:
            st.caption("No analyst actions in the last 21 days.")
    if c.get("errors"):
        st.caption("Data notes: " + ", ".join(c["errors"]))


# ----------------------------------------------------------------- header
reg = run["regime"]
st.title("📈 Stock Manager V4")
msg = (f"Market regime: **{reg['label']}** — SPY {reg['spy_close']:.2f} vs 50d {reg['spy_sma50']:.2f}"
       + (f" / 200d {reg['spy_sma200']:.2f}" if reg.get("spy_sma200") else "")) if reg.get("spy_close") else "Market regime unavailable"
{"Risk-on": st.success, "Neutral": st.warning, "Risk-off": st.error}.get(reg["label"], st.info)(msg)
m = st.columns(6)
m[0].metric("Data as of", run["run_date"])
m[1].metric("Stocks analyzed", f"{run['analyzed']:,}", f"of {run['universe_size']:,} listed", delta_color="off")
m[2].metric("🟢 Confirmed", run["counts"].get("Confirmed Buy", 0))
m[3].metric("🟡 Early", run["counts"].get("Early Entry", 0))
m[4].metric("🔵 Watch", run["counts"].get("Watch", 0))
m[5].metric("Scan time", f"{run['elapsed_sec']:.0f}s")

flt = [r for r in top if r["signal"] in sig_filter and r["score"] >= min_score and r["plan"]["rr_t2"] >= min_rr]

tab_top, tab_an, tab_cat, tab_pat, tab_hist, tab_about = st.tabs(
    ["🏆 Top 20", "🔍 Stock analysis", "📣 Catalysts", "🪤 Pattern alerts", "🗓 History", "ℹ️ How it works"])

# ----------------------------------------------------------------- Top 20
with tab_top:
    if not flt:
        st.info("No stocks match the filters.")
    else:
        df = to_table(flt)
        st.caption("Click a column header to sort. Select a row for the trade plan below. "
                   "Tier 1 = ranks 1-5, Tier 2 = 6-12, Tier 3 = 13-20.")
        ev = st.dataframe(df, hide_index=True, column_config=TABLE_CFG, on_select="rerun",
                          selection_mode="single-row", key="top_table")
        rows = ev.selection.rows if ev is not None else []
        sel_sym = df.iloc[rows[0]]["Symbol"] if rows else df.iloc[0]["Symbol"]
        st.session_state["selected_symbol"] = sel_sym
        rec = next(r for r in flt if r["symbol"] == sel_sym)
        st.subheader(f"{rec['symbol']} — {rec.get('name', '')}")
        plan_block(rec)
        why_block(rec)
        st.download_button("⬇ Download table (CSV)", df.to_csv(index=False).encode(), f"top20_{run_date}.csv", "text/csv")

# ----------------------------------------------------------------- Stock analysis
with tab_an:
    syms = [r["symbol"] for r in top]
    c1, c2 = st.columns([1, 1])
    default = st.session_state.get("selected_symbol")
    pick = c1.selectbox("Pick from today's list", syms, index=syms.index(default) if default in syms else 0) if syms else None
    custom = c2.text_input("...or analyze any US ticker", placeholder="e.g. NVDA").strip().upper()
    rec, source = None, ""
    if custom:
        rec = analyze_cached(custom)
        source = "on-demand analysis"
        if rec is None:
            st.error(f"Could not analyze {custom}: no data or fewer than {cfg.min_bars} trading days of history.")
    elif pick:
        rec = next(r for r in top if r["symbol"] == pick)
        source = f"scan {run_date}"
    if rec:
        st.subheader(f"{rec['symbol']} — {rec.get('name', '')}  ·  ${rec['close']:.2f} ({rec['chg_pct']:+.2f}%)  ·  {source}")
        plan_block(rec)
        o = st.columns(7)
        show = {k: o[i].checkbox(lbl, True) for i, (k, lbl) in enumerate(
            [("ma", "MAs"), ("bb", "Bollinger"), ("st", "Supertrend"), ("chand", "Chandelier"),
             ("fib", "Fibonacci"), ("plan", "Trade plan"), ("pat", "Patterns")])}
        hist = history_cached(rec["symbol"])
        if hist is None or len(hist) < 60:
            st.warning("Could not download price history for the chart (check your internet connection).")
        else:
            st.plotly_chart(build_chart(hist, rec, show))
        why_block(rec)
        a, b = st.columns(2)
        with a:
            st.markdown("**Technical snapshot**")
            st.dataframe(tech_snapshot(rec), hide_index=True)
        with b:
            st.markdown("**Pattern alerts (last 5 bars)**")
            if rec["patterns"]:
                for p_ in rec["patterns"]:
                    icon = "🟢" if p_["bias"] == "bullish" else "🔴"
                    st.write(f"{icon} **{p_['type']}** ({p_['date']}, {p_['bars_ago']} bar(s) ago) — {p_['detail']}")
            else:
                st.caption("None detected.")
            st.markdown("**Score breakdown**")
            st.dataframe(pd.DataFrame([{"Component": k.title(), "Points": v} for k, v in rec["parts"].items()]), hide_index=True)
        st.markdown("### Catalysts")
        catalyst_block(rec)

# ----------------------------------------------------------------- Catalysts
with tab_cat:
    rows = []
    for r in top:
        c = r.get("catalysts") or {}
        e, a, n = c.get("earnings") or {}, c.get("analyst") or {}, c.get("news") or {}
        rows.append({"Rank": r["rank"], "Symbol": r["symbol"], "Signal": SIG_LABEL[r["signal"]],
                     "Next earnings": e.get("next_date"), "Days": e.get("days_to"),
                     "Last EPS surprise %": e.get("last_surprise_pct"), "Analyst ↑": a.get("up", 0), "Analyst ↓": a.get("down", 0),
                     "News net (3d)": n.get("net_3d", 0), "SEC": ", ".join(sorted({f["form"] for f in (c.get("sec") or {}).get("filings", []) if f["form"] != "4"})),
                     "Catalyst pts": c.get("score", 0.0), "Summary": c.get("summary", "")})
    st.dataframe(pd.DataFrame(rows), hide_index=True)
    st.caption("Earnings within 2 days downgrade Confirmed/Early signals to Watch (gap risk). "
               "Offering/shelf filings (S-3, 424B*) and late-filing notices subtract points (dilution/reporting risk).")

# ----------------------------------------------------------------- Pattern alerts
with tab_pat:
    al = pd.DataFrame(run.get("alerts", []))
    if al.empty:
        st.info("No pattern alerts in this scan.")
    else:
        types = st.multiselect("Pattern types", sorted(al["type"].unique()), default=sorted(al["type"].unique()))
        topset = {r["symbol"] for r in top}
        al = al[al["type"].isin(types)].copy()
        al["In Top list"] = al["symbol"].isin(topset)
        al["Alert"] = al.apply(lambda x: ("🟢 " if x["bias"] == "bullish" else "🔴 ") + x["type"], axis=1)
        view = al[["symbol", "name", "Alert", "date", "bars_ago", "level", "close", "rvol", "avg_dollar_vol", "In Top list", "detail"]]
        view = view.rename(columns={"symbol": "Symbol", "name": "Name", "date": "Bar date", "bars_ago": "Bars ago",
                                    "level": "Key level", "close": "Close", "rvol": "RVOL", "avg_dollar_vol": "Avg $ vol", "detail": "Detail"})
        st.dataframe(view, hide_index=True, column_config={
            "Key level": st.column_config.NumberColumn(format="$%.2f"), "Close": st.column_config.NumberColumn(format="$%.2f"),
            "RVOL": st.column_config.NumberColumn(format="%.1fx"), "Avg $ vol": st.column_config.NumberColumn(format="$%.0f")})
        st.caption("Universe-wide alerts for liquid stocks (largest $ volume first). Springs / false breakdowns are bullish "
                   "setups; upthrusts / false breakouts warn that a breakout failed.")

# ----------------------------------------------------------------- History
with tab_hist:
    hist_rows, appear = [], {}
    for d_ in runs[:30]:
        try:
            rr = load_run_cached(d_, run_mtime(d_))
        except Exception:
            continue
        syms_ = [(r["symbol"], r["rank"], r["signal"]) for r in rr["top"]]
        hist_rows.append({"Date": d_, "Regime": rr["regime"]["label"], "Confirmed": rr["counts"].get("Confirmed Buy", 0),
                          "Early": rr["counts"].get("Early Entry", 0), "Watch": rr["counts"].get("Watch", 0),
                          "Top 5": ", ".join(s for s, _, _ in syms_[:5])})
        for s, rk, sg in syms_:
            a_ = appear.setdefault(s, {"days": 0, "ranks": [], "confirmed": 0})
            a_["days"] += 1
            a_["ranks"].append(rk)
            a_["confirmed"] += sg == "Confirmed Buy"
    st.dataframe(pd.DataFrame(hist_rows), hide_index=True)
    if appear:
        pers = pd.DataFrame([{"Symbol": s, "Days in Top list": v["days"], "Avg rank": round(float(np.mean(v["ranks"])), 1),
                              "Days Confirmed": v["confirmed"]} for s, v in appear.items()])
        st.markdown("**Persistence** (names that keep showing up are stronger candidates)")
        st.dataframe(pers.sort_values(["Days in Top list", "Avg rank"], ascending=[False, True]), hide_index=True)

# ----------------------------------------------------------------- About
with tab_about:
    st.markdown(f"""
### Pipeline
1. **Universe** — all US-listed common stocks from the Nasdaq Trader directory (ETFs {'included' if cfg.include_etfs else 'excluded'}), plus `watchlist.txt`.
2. **Liquidity filter** — price ≥ ${cfg.min_price:.0f}, 20-day average dollar volume ≥ ${cfg.min_avg_dollar_volume/1e6:.0f}M.
3. **Technical score (0-80)** — Trend 25 (MAs, Supertrend, Chandelier) · Momentum 20 (RSI, MACD, relative strength vs SPY) · Volume 20 (RVOL, A/D, breakouts) · Patterns 15 (springs, traps, Fibonacci, squeeze).
4. **Catalysts (−10…+20)** for the top {cfg.stage2_candidates} technical names — earnings surprise/timing, news tone, analyst upgrades/downgrades, SEC filings.
5. **Signal** and **trade plan**; ranked by score (+{cfg.bonus_confirmed:.0f} Confirmed, +{cfg.bonus_early:.0f} Early) → top {cfg.top_n}.

### Signals
- 🟢 **Confirmed Buy** — score ≥ {cfg.confirm_min_score:.0f} (+{cfg.risk_off_score_penalty:.0f} in Risk-off), close > 50d MA & > 200d MA, Supertrend bullish, MACD hist > 0, RSI 45-78, volume confirmation, above Chandelier, no trap pattern, R/R ≥ {cfg.min_rr_t1:.1f} to T1 and ≥ {cfg.min_rr_t2:.1f} to T2.
- 🟡 **Early Entry** — score ≥ {cfg.early_min_score:.0f} with an early setup (spring / false breakdown, fresh Supertrend flip, Fibonacci golden-zone pullback, squeeze + accumulation, fresh MACD cross), MACD turning up, R/R OK. Use smaller size.
- 🔵 **Watch** — score ≥ {cfg.watch_min_score:.0f} but a confirmation is missing; the table lists what's needed. Entry shown is a buy-stop trigger above recent highs.

### Risk plan
Stop = tightest of swing-low / 2×ATR / Chandelier that is 1-3.5 ATR away (spring low − 0.2 ATR for spring setups). Targets T1-T3 = real overhead resistance (swing highs, 52-week high, Fibonacci extensions); if none exist they are 1.5R / 3R / 4.5R. R/R is computed honestly from those levels, so setups under heavy overhead supply are demoted.

**{DISCLAIMER}**
""")
