import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
import streamlit.components.v1 as components
from streamlit_autorefresh import st_autorefresh

# ============================================================
# PEYTN PICKS | Kalshi BTC 15-minute PAPER analysis
# Read-only market data. No order placement or account access.
# Existing Polymarket `predictions` table is left untouched.
# ============================================================

st.set_page_config(
    page_title="PEYTN PICKS | Kalshi BTC 15M",
    page_icon="₿",
    layout="wide",
    initial_sidebar_state="expanded",
)
st_autorefresh(interval=5000, key="peytn_kalshi_refresh")

KALSHI_BASES = [
    "https://api.elections.kalshi.com/trade-api/v2",
    "https://external-api.kalshi.com/trade-api/v2",
]
COINBASE_CANDLES = "https://api.exchange.coinbase.com/products/BTC-USD/candles"
COINBASE_TICKER = "https://api.exchange.coinbase.com/products/BTC-USD/ticker"
SERIES_TICKER = "KXBTC15M"
HEADERS = {"User-Agent": "PeytnPicks/4.0", "Accept": "application/json"}
DB_PATH = Path(__file__).resolve().parent / "peytn_picks.db"

# -------------------- VISUAL DESIGN --------------------

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=DM+Mono:wght@400;500&family=Inter:wght@400;500;600;700;800&display=swap');
    :root { color-scheme: dark; }
    .stApp { background: #080d17; }
    [data-testid="stHeader"] { background: rgba(8,13,23,.92); }
    [data-testid="stSidebar"] { background: #0c1422; border-right: 1px solid #1d2a3d; }
    .block-container { padding-top: 1.25rem; padding-bottom: 2rem; max-width: 1600px; }
    html, body, [class*="css"] { font-family: 'Inter', sans-serif; }
    h1, h2, h3 { letter-spacing: -0.035em; }
    .eyebrow { color:#8292aa; font-size:.72rem; font-weight:700; letter-spacing:.14em; text-transform:uppercase; }
    .brand-title { font-size:2.15rem; line-height:1.05; font-weight:800; letter-spacing:-.06em; color:#f4f7fb; }
    .brand-sub { color:#8292aa; font-size:.88rem; margin-top:.35rem; }
    .panel { background:linear-gradient(145deg,#111c2d,#0d1625); border:1px solid #223149; border-radius:16px; padding:18px 20px; }
    .panel-label { color:#8ea0b9; font-size:.72rem; text-transform:uppercase; letter-spacing:.12em; font-weight:700; }
    .signal-card { border-radius:18px; padding:22px 24px; border:1px solid; margin:.25rem 0 1rem 0; }
    .signal-up { background:linear-gradient(120deg,rgba(14,100,73,.27),rgba(12,24,35,.96)); border-color:#1c805e; }
    .signal-down { background:linear-gradient(120deg,rgba(130,39,54,.27),rgba(12,24,35,.96)); border-color:#9b4051; }
    .signal-hold { background:linear-gradient(120deg,rgba(113,86,31,.24),rgba(12,24,35,.96)); border-color:#80662e; }
    .signal-word { font-size:2.35rem; font-weight:800; letter-spacing:-.055em; line-height:1.1; margin:.35rem 0; }
    .signal-up .signal-word { color:#4adea6; }
    .signal-down .signal-word { color:#ff7185; }
    .signal-hold .signal-word { color:#f4c96b; }
    .signal-copy { color:#c1ccda; font-size:.92rem; line-height:1.5; max-width:850px; }
    .signal-meta { color:#94a3b8; font-size:.78rem; margin-top:.85rem; }
    .status-dot { display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:7px; background:#42d39a; }
    .paper-warning { background:#3a1b20; border:2px solid #e05b68; color:#fff1f2; border-radius:14px; padding:16px 18px; margin:14px 0 18px 0; font-size:1rem; line-height:1.5; }
    .paper-warning strong { color:#ffffff; font-size:1.08rem; }
    .paper-label { color:#ffb4bb; font-size:.72rem; font-weight:800; letter-spacing:.12em; text-transform:uppercase; }
    div[data-testid="stMetric"] { background:#101a2a; border:1px solid #223149; border-radius:13px; padding:12px 14px; }
    div[data-testid="stMetricLabel"] { color:#91a2b9; }
    div[data-testid="stMetricValue"] { color:#f4f7fb; }
    [data-testid="stDataFrame"] { border:1px solid #223149; border-radius:12px; overflow:hidden; }
    hr { border-color:#223149; }
    </style>
    """,
    unsafe_allow_html=True,
)

# -------------------- GENERAL HELPERS --------------------

def safe_float(value):
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def money(value, decimals=2):
    return f"${value:,.{decimals}f}" if value is not None else "—"


def parse_time(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return int(parsed.timestamp())
    except (ValueError, TypeError):
        return None


def utc_string(epoch):
    return datetime.fromtimestamp(int(epoch), tz=timezone.utc).strftime("%b %d, %Y %H:%M:%S UTC")


def request_json(url, params=None):
    response = requests.get(url, params=params, headers=HEADERS, timeout=12)
    response.raise_for_status()
    return response.json()


def kalshi_json(path, params=None):
    last_error = None
    for base in KALSHI_BASES:
        try:
            return request_json(f"{base}{path}", params)
        except Exception as exc:
            last_error = exc
    raise RuntimeError(f"Kalshi market-data request failed on both public API hosts: {last_error}")


def direction_from_words(text):
    value = str(text or "").lower()
    up_words = ("above", "higher", "up", "increase", "greater than")
    down_words = ("below", "lower", "down", "decrease", "less than")
    has_up = any(word in value for word in up_words)
    has_down = any(word in value for word in down_words)
    if has_up and not has_down:
        return "UP"
    if has_down and not has_up:
        return "DOWN"
    return None

# -------------------- DATABASE --------------------
# This is a NEW table. The old Polymarket predictions table is not modified.

CREATE_KALSHI_TABLE = """
CREATE TABLE IF NOT EXISTS kalshi_predictions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    market_ticker TEXT NOT NULL UNIQUE,
    market_title TEXT,
    market_url TEXT,
    open_ts INTEGER NOT NULL,
    close_ts INTEGER NOT NULL,
    yes_direction TEXT,
    prediction TEXT NOT NULL CHECK(prediction IN ('UP','DOWN','HOLD')),
    btc_price REAL,
    strike REAL,
    ema9 REAL,
    ema21 REAL,
    rsi REAL,
    momentum_pct REAL,
    bullish_votes INTEGER,
    bearish_votes INTEGER,
    explanation TEXT,
    indicator_details TEXT,
    recorded_at TEXT NOT NULL,
    actual_outcome TEXT,
    grade TEXT NOT NULL DEFAULT 'PENDING',
    resolved_at TEXT,
    resolution_note TEXT
)
"""


def db_connect():
    connection = sqlite3.connect(DB_PATH, timeout=15)
    connection.row_factory = sqlite3.Row
    return connection


def init_database():
    with db_connect() as connection:
        connection.execute(CREATE_KALSHI_TABLE)
        connection.execute("CREATE INDEX IF NOT EXISTS idx_kalshi_grade ON kalshi_predictions(grade)")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_kalshi_close ON kalshi_predictions(close_ts)")


def get_history():
    with db_connect() as connection:
        return pd.read_sql_query("SELECT * FROM kalshi_predictions ORDER BY recorded_at DESC", connection)


def save_prediction(market, result):
    ticker = str(market.get("ticker") or "").strip()
    if not ticker:
        return False, "Kalshi did not return an exact market ticker; nothing was saved."
    details = {
        "timeframe": "15-minute",
        "data_source": "Coinbase BTC-USD 15-minute candles",
        "market_source": "Kalshi public market-data API",
        "settlement_source": "Kalshi market result field; only explicit YES/NO outcomes are graded",
        "indicator_readings": result.get("readings", []),
        "notes": result.get("notes", []),
    }
    now_text = datetime.now(timezone.utc).isoformat()
    grade = "NO TRADE" if result["decision"] == "HOLD" else "PENDING"
    with db_connect() as connection:
        cursor = connection.execute(
            """INSERT OR IGNORE INTO kalshi_predictions (
                market_ticker, market_title, market_url, open_ts, close_ts, yes_direction,
                prediction, btc_price, strike, ema9, ema21, rsi, momentum_pct,
                bullish_votes, bearish_votes, explanation, indicator_details, recorded_at, grade
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                ticker, market.get("title"), "https://kalshi.com/markets",
                int(market["open_ts"]), int(market["close_ts"]), market.get("yes_direction"),
                result["decision"], result.get("btc_price"), market.get("strike"),
                result.get("ema9"), result.get("ema21"), result.get("rsi"),
                result.get("momentum_pct"), result.get("bullish_votes"),
                result.get("bearish_votes"), result.get("reason"), json.dumps(details),
                now_text, grade,
            ),
        )
        inserted = cursor.rowcount == 1
    if inserted:
        return True, f"First paper prediction saved for Kalshi market {ticker}."
    return False, f"A prediction already exists for {ticker}; the original was left unchanged."


def update_grade(ticker, actual, grade, note):
    with db_connect() as connection:
        connection.execute(
            """UPDATE kalshi_predictions
               SET actual_outcome=?, grade=?, resolved_at=?, resolution_note=?
               WHERE market_ticker=? AND grade='PENDING'""",
            (actual, grade, datetime.now(timezone.utc).isoformat(), note, ticker),
        )

# -------------------- LIVE MARKET DATA --------------------

@st.cache_data(ttl=4, show_spinner=False)
def get_coinbase_candles():
    raw = request_json(COINBASE_CANDLES, {"granularity": 900})
    if not raw:
        raise ValueError("Coinbase returned no 15-minute BTC candles.")
    frame = pd.DataFrame(raw, columns=["time", "low", "high", "open", "close", "volume"])
    frame = frame.sort_values("time").drop_duplicates("time")
    frame["time"] = pd.to_datetime(frame["time"], unit="s", utc=True)
    for column in ["low", "high", "open", "close", "volume"]:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    return frame.dropna().reset_index(drop=True)


@st.cache_data(ttl=2, show_spinner=False)
def get_coinbase_ticker():
    data = request_json(COINBASE_TICKER)
    price = safe_float(data.get("price")) if isinstance(data, dict) else None
    if price is None:
        raise ValueError("Coinbase live ticker did not return a BTC price.")
    return {"price": price, "time": data.get("time")}


@st.cache_data(ttl=4, show_spinner=False)
def get_current_kalshi_market():
    payload = kalshi_json("/markets", {
        "series_ticker": SERIES_TICKER,
        "status": "open",
        "limit": 50,
        "mve_filter": "exclude",
    })
    markets = payload.get("markets", []) if isinstance(payload, dict) else []
    now = int(datetime.now(timezone.utc).timestamp())
    candidates = []
    for item in markets:
        if not isinstance(item, dict):
            continue
        close_ts = parse_time(item.get("close_time") or item.get("expiration_time"))
        open_ts = parse_time(item.get("open_time"))
        if close_ts is None:
            continue
        if open_ts is None:
            open_ts = close_ts - 900
        if open_ts <= now < close_ts:
            candidates.append((close_ts, open_ts, item))
    if not candidates:
        return {"found": False, "series_ticker": SERIES_TICKER}

    # The active contract with the nearest close is the current 15-minute window.
    candidates.sort(key=lambda row: row[0])
    close_ts, open_ts, item = candidates[0]
    ticker = str(item.get("ticker") or "")
    title = str(item.get("title") or item.get("subtitle") or "Bitcoin 15-minute market")
    strike = safe_float(item.get("floor_strike"))
    if strike is None:
        strike = safe_float(item.get("custom_strike"))
    # Prefer the explicit YES sub-title. Only fall back to the market title;
    # rules text often mentions both sides and must not be used to guess.
    yes_direction = direction_from_words(item.get("yes_sub_title"))
    if yes_direction is None:
        yes_direction = direction_from_words(" ".join(str(item.get(key) or "") for key in ["title", "subtitle"]))
    return {
        "found": bool(ticker),
        "ticker": ticker,
        "title": title,
        "open_ts": open_ts,
        "close_ts": close_ts,
        "strike": strike,
        "yes_direction": yes_direction,
        "yes_bid": safe_float(item.get("yes_bid_dollars")),
        "yes_ask": safe_float(item.get("yes_ask_dollars")),
        "no_bid": safe_float(item.get("no_bid_dollars")),
        "no_ask": safe_float(item.get("no_ask_dollars")),
        "status": item.get("status"),
        "url": "https://kalshi.com/markets" if ticker else None,
        "raw_title": item.get("title"),
        "yes_sub_title": item.get("yes_sub_title"),
        "no_sub_title": item.get("no_sub_title"),
    }


def calculate_indicators(frame):
    x = frame.copy()
    x["ema9"] = x.close.ewm(span=9, adjust=False).mean()
    x["ema21"] = x.close.ewm(span=21, adjust=False).mean()
    delta = x.close.diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    rs = gain / loss.replace(0, float("nan"))
    x["rsi"] = 100 - 100 / (1 + rs)
    x["vol_avg"] = x.volume.rolling(20).mean()
    return x


def analyze(frame, market, seconds_left, live_price):
    x = calculate_indicators(frame)
    last = x.iloc[-1]
    price = float(live_price if live_price is not None else last.close)
    ema9 = float(last.ema9)
    ema21 = float(last.ema21)
    rsi = float(last.rsi) if pd.notna(last.rsi) else 50.0
    avg_vol = float(last.vol_avg) if pd.notna(last.vol_avg) else 0.0
    vol_ratio = float(last.volume / avg_vol) if avg_vol > 0 else 1.0
    momentum = ((float(x.iloc[-1].close) / float(x.iloc[-2].close)) - 1) * 100 if len(x) >= 2 else 0.0

    bullish = 0
    bearish = 0
    readings = []
    notes = []

    if ema9 > ema21:
        bullish += 1
        readings.append(("15m EMA trend", "Bullish", "EMA 9 is above EMA 21."))
    elif ema9 < ema21:
        bearish += 1
        readings.append(("15m EMA trend", "Bearish", "EMA 9 is below EMA 21."))
    else:
        readings.append(("15m EMA trend", "Neutral", "The two EMAs are effectively equal."))

    if momentum > 0.10:
        bullish += 1
        readings.append(("Latest 15m momentum", "Bullish", f"The latest candle close is up {momentum:.3f}% versus the previous close."))
    elif momentum < -0.10:
        bearish += 1
        readings.append(("Latest 15m momentum", "Bearish", f"The latest candle close is down {abs(momentum):.3f}% versus the previous close."))
    else:
        readings.append(("Latest 15m momentum", "Neutral", f"The latest candle move is {momentum:+.3f}%, below the rule threshold."))

    if 52 <= rsi <= 68:
        bullish += 1
        readings.append(("RSI (14)", "Bullish", f"RSI is {rsi:.1f}."))
    elif 32 <= rsi <= 48:
        bearish += 1
        readings.append(("RSI (14)", "Bearish", f"RSI is {rsi:.1f}."))
    else:
        readings.append(("RSI (14)", "Neutral", f"RSI is {rsi:.1f}; outside the bot's directional bands."))

    readings.append(("Volume", "Elevated" if vol_ratio >= 1.15 else "Normal / low", f"{vol_ratio:.2f}x the 20-candle average."))
    strike = market.get("strike")
    if strike is not None:
        gap = price - strike
        gap_pct = gap / strike * 100 if strike else 0.0
        notes.append(f"Live BTC is {money(gap)} ({gap_pct:+.4f}%) versus the Kalshi strike.")
    else:
        gap = None
        notes.append("Kalshi did not provide a numeric strike/target for this market.")
    notes.append("Indicators use Coinbase BTC-USD 15-minute candles; the Kalshi market determines the tracked contract and final result.")

    if not market.get("found"):
        decision = "HOLD"
        reason = "No exact active Kalshi KXBTC15M market was verified, so no directional paper call is made."
    elif market.get("strike") is None:
        decision = "HOLD"
        reason = "Kalshi's numeric strike was unavailable. The bot will not guess the contract target."
    elif market.get("yes_direction") is None:
        decision = "HOLD"
        reason = "The market's YES wording could not be safely mapped to above/below. The bot will not guess what YES means."
    elif seconds_left <= 45:
        decision = "HOLD"
        reason = "Fewer than 45 seconds remain in the Kalshi window; the bot avoids late paper calls."
    elif bullish >= 2 and bearish == 0:
        decision = "UP"
        reason = "At least two 15-minute indicators agree bullishly, with no bearish indicator vote."
    elif bearish >= 2 and bullish == 0:
        decision = "DOWN"
        reason = "At least two 15-minute indicators agree bearishly, with no bullish indicator vote."
    else:
        decision = "HOLD"
        reason = "The 15-minute indicators are weak or conflicting. The bot is not forcing a direction."

    return {
        "decision": decision,
        "reason": reason,
        "btc_price": price,
        "ema9": ema9,
        "ema21": ema21,
        "rsi": rsi,
        "volume_ratio": vol_ratio,
        "momentum_pct": momentum,
        "bullish_votes": bullish,
        "bearish_votes": bearish,
        "readings": readings,
        "notes": notes,
        "gap": gap,
    }

# -------------------- OFFICIAL KALSHI RESULT CHECK --------------------

def outcome_to_direction(result, yes_direction):
    value = str(result or "").strip().lower()
    if value not in ("yes", "no") or yes_direction not in ("UP", "DOWN"):
        return None
    if value == "yes":
        return yes_direction
    return "DOWN" if yes_direction == "UP" else "UP"


def check_pending_predictions():
    now = int(datetime.now(timezone.utc).timestamp())
    with db_connect() as connection:
        rows = connection.execute(
            "SELECT market_ticker, yes_direction, prediction FROM kalshi_predictions "
            "WHERE grade='PENDING' AND close_ts<=? ORDER BY close_ts ASC LIMIT 30",
            (now,),
        ).fetchall()
    checked = 0
    graded = 0
    errors = []
    for row in rows:
        checked += 1
        try:
            payload = kalshi_json(f"/markets/{row['market_ticker']}")
            market = payload.get("market", payload) if isinstance(payload, dict) else {}
            actual = outcome_to_direction(market.get("result"), row["yes_direction"])
            if actual not in ("UP", "DOWN"):
                continue
            grade = "WIN" if row["prediction"] == actual else "LOSS"
            update_grade(
                row["market_ticker"], actual, grade,
                "Kalshi's exact market endpoint returned an explicit YES/NO result; it was mapped using the saved YES contract wording.",
            )
            graded += 1
        except Exception as exc:
            errors.append(f"{row['market_ticker']}: {exc}")
    return checked, graded, errors

# -------------------- TRACKER UI --------------------

def render_tracker():
    history = get_history()
    st.markdown("<div class='eyebrow'>KALSHI 15M · PAPER TRACK RECORD</div>", unsafe_allow_html=True)
    st.header("15-minute prediction results")
    if history.empty:
        st.info("No Kalshi 15-minute paper predictions have been saved yet.")
        return
    wins = int((history.grade == "WIN").sum())
    losses = int((history.grade == "LOSS").sum())
    pending = int((history.grade == "PENDING").sum())
    no_trade = int((history.grade == "NO TRADE").sum())
    resolved = wins + losses
    rate = wins / resolved * 100 if resolved else None
    a, b, c, d, e = st.columns(5)
    a.metric("W / L", f"{wins} / {losses}")
    b.metric("Paper accuracy", f"{rate:.1f}%" if rate is not None else "—")
    c.metric("Total saved", len(history))
    d.metric("Pending", pending)
    e.metric("HOLD", no_trade)
    st.caption("Accuracy = resolved UP/DOWN paper calls matching Kalshi's final market result. It is not profit, trade performance, or a probability.")

    recent = history.head(10)[["recorded_at", "market_ticker", "prediction", "actual_outcome", "grade"]].copy()
    recent.columns = ["Recorded", "Kalshi market", "Paper prediction", "Actual result", "W/L"]
    st.dataframe(recent, width="stretch", hide_index=True)

    st.subheader("Prediction history")
    display = history[["market_ticker", "prediction", "actual_outcome", "grade", "btc_price", "strike", "recorded_at"]].copy()
    display.columns = ["Market ticker", "Paper direction", "Actual direction", "Grade", "BTC at prediction", "Kalshi strike", "Recorded at"]
    st.dataframe(display, width="stretch", hide_index=True)

    resolved_history = history[history.grade.isin(["WIN", "LOSS"])].copy()
    if not resolved_history.empty:
        resolved_history["recorded_at"] = pd.to_datetime(resolved_history.recorded_at, utc=True, errors="coerce")
        resolved_history = resolved_history.dropna(subset=["recorded_at"]).sort_values("recorded_at")
        resolved_history["running_accuracy"] = (resolved_history.grade == "WIN").astype(int).expanding().mean() * 100
        fig = go.Figure(go.Scatter(x=resolved_history.recorded_at, y=resolved_history.running_accuracy, mode="lines+markers", line={"color": "#5da9ff", "width": 3}, name="Paper accuracy"))
        fig.update_layout(template="plotly_dark", height=260, margin=dict(l=12, r=12, t=18, b=10), yaxis_title="Accuracy (%)", xaxis_title="Prediction time")
        fig.update_yaxes(range=[0, 100], ticksuffix="%")
        st.plotly_chart(fig, width="stretch")

# -------------------- APP --------------------

init_database()
st.markdown(
    "<div style='display:flex;align-items:flex-end;justify-content:space-between;gap:20px;flex-wrap:wrap'>"
    "<div><div class='brand-title'>₿ PEYTN PICKS</div><div class='brand-sub'>Kalshi Bitcoin 15-minute market research · PAPER MODE ONLY</div></div>"
    "<div style='color:#8ea0b9;font-size:.78rem;text-align:right'><span class='status-dot'></span>LIVE DATA · 5 SECONDS<br>PAPER MODE · NO BETTING</div></div>",
    unsafe_allow_html=True,
)
st.markdown("<hr>", unsafe_allow_html=True)
st.markdown(
    "<div class='paper-warning'><div class='paper-label'>Important · paper research only</div>"
    "<strong>THIS SITE DOES NOT TELL YOU TO PLACE A TRADE.</strong><br>"
    "UP / DOWN / HOLD are experimental paper predictions only. They are not buy/sell instructions, "
    "not guaranteed, and not a reliable forecast. No orders are placed and no account is connected.</div>",
    unsafe_allow_html=True,
)

try:
    checked_count, graded_count, grading_errors = check_pending_predictions()
except Exception as settlement_error:
    checked_count, graded_count, grading_errors = 0, 0, [str(settlement_error)]

try:
    candles = get_coinbase_candles()
    if len(candles) < 30:
        raise ValueError("Not enough 15-minute Coinbase candles for the indicator calculations.")
    ticker_data = get_coinbase_ticker()
    live_price = ticker_data["price"]
    market = get_current_kalshi_market()
    now = int(datetime.now(timezone.utc).timestamp())
    seconds_left = max(0, market["close_ts"] - now) if market.get("found") else 0
    result = analyze(candles, market, seconds_left, live_price)

    inserted, save_message = (False, "No verified active Kalshi market; no prediction saved.")
    if market.get("found"):
        inserted, save_message = save_prediction(market, result)

    call = result["decision"]
    css = "signal-up" if call == "UP" else "signal-down" if call == "DOWN" else "signal-hold"
    subtitle = "PAPER DIRECTION ONLY · NOT A BUY SIGNAL" if call == "UP" else "PAPER DIRECTION ONLY · NOT A SELL SIGNAL" if call == "DOWN" else "HOLD · NO PAPER DIRECTION"

    st.markdown("<div class='eyebrow'>CURRENT KALSHI WINDOW · LIVE PAPER READ</div>", unsafe_allow_html=True)
    hero_left, hero_right = st.columns([1.55, 1], gap="large")
    with hero_left:
        st.markdown(
            f"<div class='signal-card {css}'>"
            f"<div class='eyebrow'>EXPERIMENTAL 15M PAPER READ · NOT A TRADE SIGNAL</div>"
            f"<div class='signal-word'>{call}</div>"
            f"<div style='color:#dce5f0;font-weight:600;margin-bottom:8px'>{subtitle}</div>"
            f"<div class='signal-copy'>{result['reason']}</div>"
            f"<div class='signal-meta'>15-minute Coinbase indicators + exact Kalshi market metadata. No calibrated probability.</div>"
            f"</div>",
            unsafe_allow_html=True,
        )
        st.caption("A paper direction can be wrong and may change on refresh. Do not use it to risk money.")
    with hero_right:
        st.markdown("<div class='panel-label'>KALSHI BTC 15-MINUTE MARKET</div>", unsafe_allow_html=True)
        if market.get("found"):
            st.markdown(f"**{market['title']}**")
            st.markdown(f"[Open exact market on Kalshi ↗]({market['url']})")
            st.caption(f"Market ticker: `{market['ticker']}`")
            st.metric("Window countdown", f"{seconds_left // 60:02d}:{seconds_left % 60:02d}")
        else:
            st.warning("No active KXBTC15M market was returned by Kalshi. The app will retry automatically.")
            st.caption("Series requested: `KXBTC15M`")

    st.markdown("<div class='eyebrow'>LIVE BTC + KALSHI CONTRACT SNAPSHOT</div>", unsafe_allow_html=True)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("LIVE BTC · Coinbase", money(live_price))
    m2.metric("Kalshi strike / target", money(market.get("strike")))
    m3.metric("BTC minus strike", money(result.get("gap")))
    m4.metric("Time remaining", f"{seconds_left // 60:02d}:{seconds_left % 60:02d}")
    st.caption(f"Coinbase ticker timestamp: {ticker_data.get('time') or 'not supplied'}. BTC is the reference spot display; Kalshi's own market result is used for grading.")
    if market.get("found"):
        st.caption(f"Kalshi YES wording detected as: {market.get('yes_direction') or 'not safely identified'}. The bot will HOLD rather than guess how YES maps to price direction.")
        if any(value is not None for value in [market.get("yes_bid"), market.get("yes_ask"), market.get("no_bid"), market.get("no_ask")]):
            p1, p2, p3, p4 = st.columns(4)
            p1.metric("YES bid", f"{market['yes_bid']:.3f}" if market.get("yes_bid") is not None else "—")
            p2.metric("YES ask", f"{market['yes_ask']:.3f}" if market.get("yes_ask") is not None else "—")
            p3.metric("NO bid", f"{market['no_bid']:.3f}" if market.get("no_bid") is not None else "—")
            p4.metric("NO ask", f"{market['no_ask']:.3f}" if market.get("no_ask") is not None else "—")

    st.divider()
    render_tracker()

    st.divider()
    chart_col, info_col = st.columns([1.45, 1], gap="large")
    with chart_col:
        st.subheader("Bitcoin · 15-minute candles")
        candle_fig = go.Figure(go.Candlestick(
            x=candles.time, open=candles.open, high=candles.high,
            low=candles.low, close=candles.close, name="BTC/USD 15m",
        ))
        candle_fig.update_layout(template="plotly_dark", height=390, margin=dict(l=8, r=8, t=12, b=8), xaxis_rangeslider_visible=False, paper_bgcolor="#080d17", plot_bgcolor="#080d17")
        st.plotly_chart(candle_fig, width="stretch")
        st.caption("Chart and indicators use Coinbase BTC/USD 15-minute candles. Kalshi supplies the contract strike, YES/NO wording and final market result.")
    with info_col:
        st.subheader("Why the bot chose this")
        for name, status, evidence in result["readings"]:
            icon = "🟢" if status == "Bullish" else "🔴" if status == "Bearish" else "🟡"
            st.markdown(f"**{icon} {name} — {status}**")
            st.caption(evidence)
        st.divider()
        st.write(f"Bullish votes: **{result['bullish_votes']} / 3**")
        st.write(f"Bearish votes: **{result['bearish_votes']} / 3**")
        for note in result["notes"]:
            st.caption(note)
        st.info("A directional paper call requires two matching indicator votes and zero opposing votes. This rule has not been statistically validated.")

    st.divider()
    st.subheader("Kalshi market details")
    if market.get("found"):
        details = {
            "Ticker": market["ticker"],
            "Series": SERIES_TICKER,
            "Window open (UTC)": utc_string(market["open_ts"]),
            "Window close (UTC)": utc_string(market["close_ts"]),
            "Strike / target": money(market.get("strike")),
            "YES sub-title": market.get("yes_sub_title") or "Not provided",
            "NO sub-title": market.get("no_sub_title") or "Not provided",
            "Detected YES direction": market.get("yes_direction") or "Ambiguous — HOLD only",
        }
        st.json(details)
    else:
        st.info("Kalshi has not returned an active market for this series yet.")

    if inserted:
        st.toast("First paper prediction saved for this Kalshi window", icon="💾")
    st.caption(save_message)
    if checked_count:
        st.caption(f"Resolution checker reviewed {checked_count} pending Kalshi prediction(s); newly graded: {graded_count}.")
    if grading_errors:
        with st.expander("Kalshi result-check errors — predictions remain pending"):
            for error in grading_errors:
                st.write(error)

except Exception as exc:
    st.error("Live data could not be loaded. No new paper prediction was recorded.")
    st.code(str(exc))
    st.info("Your saved Kalshi paper prediction history remains in `peytn_picks.db` and will display when the data feed is available.")
    try:
        render_tracker()
    except Exception as history_exc:
        st.error(f"Prediction history could not be displayed: {history_exc}")

# -------------------- SIDEBAR --------------------
with st.sidebar:
    st.markdown("<div class='brand-title' style='font-size:1.55rem'>₿ PEYTN PICKS</div>", unsafe_allow_html=True)
    st.caption("Kalshi BTC 15-minute paper research only")
    st.divider()
    st.markdown("**Paper direction key — not trade advice**")
    st.markdown("🟢 **UP** — indicators lean upward")
    st.markdown("🔴 **DOWN** — indicators lean downward")
    st.markdown("🟡 **HOLD** — no clear direction")
    st.divider()
    st.markdown("**Data sources**")
    st.caption("Coinbase: BTC/USD live ticker and 15-minute candles.")
    st.caption("Kalshi: KXBTC15M market, strike, contract wording and final YES/NO result.")
    st.divider()
    st.markdown("**Prediction tracking**")
    st.caption("One immutable paper prediction per exact Kalshi market ticker.")
    st.caption("SQLite database: `peytn_picks.db` beside app.py.")
    st.caption("Old Polymarket history is preserved in its original table and is not mixed into Kalshi W/L.")
    st.caption("No Kalshi API key, account connection, order placement or automatic betting is used.")
    st.divider()
    st.caption("Page refreshes every 5 seconds. Kalshi market data is public read-only data.")
