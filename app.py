import time
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
import pandas as pd
import requests
import streamlit as st
from streamlit_autorefresh import st_autorefresh
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# Horário oficial de Brasília (UTC-3).
BR_TZ = ZoneInfo("America/Sao_Paulo")

def brasilia_now():
    """Retorna a data/hora atual com fuso explícito de Brasília."""
    return pd.Timestamp.now(tz=BR_TZ)

def format_brasilia(value):
    """Converte um timestamp armazenado em UTC para exibição em Brasília."""
    if value is None or pd.isna(value):
        return "—"
    timestamp = pd.to_datetime(value, utc=True)
    return timestamp.tz_convert(BR_TZ).strftime("%d/%m/%Y %H:%M:%S")

# ============================================================
# VEXA | Streamlit
# Public market data only. No order execution.
# ============================================================

st.set_page_config(
    page_title="VEXA | Market Intelligence",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Atualiza o scanner automaticamente para avaliar cada novo candle 5M fechado.
st_autorefresh(interval=60_000, key="vexa_scanner_auto_refresh")

st.markdown("""
<style>
.stApp { background:#090909; color:#F5F5F5; }
[data-testid="stHeader"] { background:rgba(9,9,9,0); }
[data-testid="stSidebar"] { background:#141414; }
h1,h2,h3,p,label,span { color:#F5F5F5; }
h1,h2 { color:#F5C518 !important; }
div[data-testid="stMetric"] {
  background:#171717; border:1px solid #3A3214;
  padding:14px; border-radius:10px;
}
div[data-testid="stMetricLabel"] { color:#F5C518 !important; }
div[data-testid="stMetricValue"] { color:#FFFFFF !important; }
.stButton>button { background:#F5C518; color:#090909; border:0; font-weight:700; }
.stButton>button:hover { background:#FFD83D; color:#090909; }
[data-testid="stDataFrame"] { border:1px solid #3A3214; }
small { color:#B7A96B !important; }
.vexa-brand { margin: 0 0 10px 0; }
.vexa-wordmark {
  color: #D6B84A;
  font-size: clamp(2.45rem, 4vw, 3.35rem);
  line-height: 0.98;
  font-weight: 850;
  font-style: italic;
  letter-spacing: 0.12em;
  font-family: Inter, "Segoe UI", sans-serif;
}
.vexa-subtitle {
  color: #E7E7E7;
  font-size: 0.76rem;
  font-weight: 700;
  letter-spacing: 0.20em;
  margin-top: 5px;
}
.vexa-description {
  color: #858B96;
  font-size: 0.66rem;
  letter-spacing: 0.11em;
  margin-top: 3px;
}
.block-container { padding-top: 1.35rem; padding-bottom: 2rem; }
div[data-testid="stVerticalBlock"] { gap: 0.75rem; }
div[data-testid="stTabs"] button { font-weight: 700; letter-spacing: 0.04em; }
div[data-testid="stMetric"] { padding: 10px 12px; }

.vexa-notice {
  background: #151515;
  border: 1px solid #51451f;
  border-left: 3px solid #D6B84A;
  border-radius: 8px;
  padding: 10px 14px;
  margin: 8px 0 12px 0;
}
.vexa-notice-title {
  color: #E4BD45;
  font-size: 0.78rem;
  font-weight: 800;
  letter-spacing: 0.09em;
  margin-bottom: 7px;
}
.vexa-notice-text {
  color: #E5E5E5;
  font-size: 0.94rem;
  line-height: 1.5;
}
</style>
""", unsafe_allow_html=True)

BASE_HL = "https://api.hyperliquid.xyz/info"
HEADERS = {"User-Agent": "VEXA-Signals", "Accept": "application/json"}
TIMEFRAME = "15m"  # timeframe das novas operações simuladas
SCANNER_CONTEXT_TIMEFRAME = "4h"
CONFIRMATION_TIMEFRAME = "1h"
ENTRY_TIMEFRAME = "15m"
MAX_MARKETS = 81
MIN_VOLUME_USD = 10_000_000
CANDLE_LIMIT = 500
SL_ATR = 1.5
TP_ATR = 3.0

st.markdown(
    """
    <div class="vexa-brand">
      <div class="vexa-wordmark">VEXA</div>
      <div class="vexa-subtitle">MARKET INTELLIGENCE</div>
      <div class="vexa-description">HYPERLIQUID MARKET ANALYSIS</div>
    </div>
    """,
    unsafe_allow_html=True,
)
st.caption("HYPERLIQUID | CONFLUÊNCIA 4H + 1H | SETUP 15M")
st.markdown(
    """
    <div class="vexa-notice">
      <div class="vexa-notice-title">⚠ ANALYTICAL MODE</div>
      <div class="vexa-notice-text">
        Signals for analysis only · No orders are executed.
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)

CHART_TIMEFRAMES = ["5m", "15m", "1h", "4h", "1d"]
if "vexa_chart_tf_inline" not in st.session_state:
    st.session_state["vexa_chart_tf_inline"] = "15m"


@st.cache_data(ttl=60, show_spinner=False)
def get_market_universe():
    rows = []

    # Hyperliquid perpetual markets
    r = requests.post(BASE_HL, json={"type": "metaAndAssetCtxs"},
                      headers=HEADERS, timeout=20)
    r.raise_for_status()
    payload = r.json()
    meta, contexts = payload[0], payload[1]
    for asset, ctx in zip(meta.get("universe", []), contexts):
        try:
            price = float(ctx.get("markPx") or 0)
            volume = float(ctx.get("dayNtlVlm") or 0)
            if price > 0 and volume >= MIN_VOLUME_USD:
                rows.append({
                    "exchange": "Hyperliquid",
                    "symbol": asset["name"],
                    "price": price,
                    "volume_24h_usd": volume,
                    "funding_rate": float(ctx.get("funding") or 0),
                })
        except (ValueError, TypeError, KeyError):
            continue


    frame = pd.DataFrame(rows)
    if frame.empty:
        return frame
    return frame.sort_values("volume_24h_usd", ascending=False).head(MAX_MARKETS).reset_index(drop=True)

def get_candles(market):
    now = int(time.time() * 1000)
    if market["exchange"] == "Hyperliquid":
        scanner_interval_ms = {"5m": 5*60*1000, "15m": 15*60*1000, "1h": 60*60*1000, "4h": 4*60*60*1000, "1d": 24*60*60*1000}.get(TIMEFRAME, 15*60*1000)
        start = now - CANDLE_LIMIT * scanner_interval_ms
        r = requests.post(
            BASE_HL,
            json={"type": "candleSnapshot",
                  "req": {"coin": market["symbol"], "interval": TIMEFRAME,
                          "startTime": start, "endTime": now}},
            headers=HEADERS, timeout=20
        )
        r.raise_for_status()
        raw = r.json()
        df = pd.DataFrame([{
            "timestamp": int(x["t"]),
            "open": float(x["o"]), "high": float(x["h"]),
            "low": float(x["l"]), "close": float(x["c"]),
            "volume": float(x["v"])
        } for x in raw])
    else:
        raise ValueError("Exchange não suportada: a VEXA opera exclusivamente na Hyperliquid.")

    if df.empty:
        raise ValueError("Sem candles retornados")
    df = df.drop_duplicates("timestamp").sort_values("timestamp").reset_index(drop=True)
    # Exclude the currently forming scanner-timeframe candle.
    scanner_interval_ms = {"5m": 5*60*1000, "15m": 15*60*1000, "1h": 60*60*1000, "4h": 4*60*60*1000, "1d": 24*60*60*1000}.get(TIMEFRAME, 15*60*1000)
    current_open = (now // scanner_interval_ms) * scanner_interval_ms
    df = df[df["timestamp"] < current_open].copy()
    if len(df) < 200:
        raise ValueError(f"Histórico insuficiente: {len(df)} candles fechados; mínimo 200")
    return df

@st.cache_data(ttl=300, show_spinner=False)
def get_chart_candles(exchange, symbol, chart_timeframe="15m", anchor_ms=None,
                      bars_before=None, bars_after=None):
    """Fetch closed candles at the selected timeframe, preserving signal timestamp."""
    timeframe_ms = {
        "5m": 5 * 60 * 1000,
        "15m": 15 * 60 * 1000,
        "1h": 60 * 60 * 1000,
        "4h": 4 * 60 * 60 * 1000,
        "1d": 24 * 60 * 60 * 1000,
    }
    if chart_timeframe not in timeframe_ms:
        raise ValueError(f"Timeframe não suportado: {chart_timeframe}")

    interval_ms = timeframe_ms[chart_timeframe]
    default_before = {"5m": 144, "15m": 96, "1h": 72, "4h": 60, "1d": 45}
    default_after = {"5m": 48, "15m": 48, "1h": 36, "4h": 30, "1d": 20}
    bars_before = default_before[chart_timeframe] if bars_before is None else bars_before
    bars_after = default_after[chart_timeframe] if bars_after is None else bars_after

    now_ms = int(time.time() * 1000)
    if anchor_ms is None:
        end_ms = now_ms
        start_ms = end_ms - (default_before[chart_timeframe] + default_after[chart_timeframe]) * interval_ms
    else:
        start_ms = max(0, int(anchor_ms) - bars_before * interval_ms)
        end_ms = min(now_ms, int(anchor_ms) + bars_after * interval_ms)

    if exchange != "Hyperliquid":
        raise ValueError("Exchange não suportada: a VEXA opera exclusivamente na Hyperliquid.")
    request = {
        "type": "candleSnapshot",
        "req": {
            "coin": symbol,
            "interval": chart_timeframe,
            "startTime": start_ms,
            "endTime": end_ms,
        },
    }
    response = requests.post(
        BASE_HL, json=request, headers=HEADERS, timeout=20
    )
    response.raise_for_status()
    raw = response.json()
    rows = [{
        "timestamp": int(item["t"]),
        "open": float(item["o"]),
        "high": float(item["h"]),
        "low": float(item["l"]),
        "close": float(item["c"]),
        "volume": float(item["v"]),
    } for item in raw]

    candles = pd.DataFrame(rows)
    if candles.empty:
        return candles
    candles = (
        candles.drop_duplicates("timestamp")
        .sort_values("timestamp")
        .reset_index(drop=True)
    )
    # Do not plot the still-forming candle.
    current_open = (now_ms // interval_ms) * interval_ms
    candles = candles[candles["timestamp"] < current_open].copy()
    if anchor_ms is not None:
        candles = candles[
            (candles["timestamp"] >= start_ms)
            & (candles["timestamp"] <= end_ms)
        ].copy()
    return candles


def render_candlestick_chart(candles, title, entry=None, stop_loss=None,
                             take_profit=None, signal_timestamp=None,
                             height=560):
    if candles.empty:
        st.info("Não há candles disponíveis para este gráfico.")
        return

    chart = candles.copy()
    chart["time"] = (
        pd.to_datetime(chart["timestamp"], unit="ms", utc=True)
        .dt.tz_convert(BR_TZ)
        .dt.tz_localize(None)
    )
    for period in (9, 21, 50, 200):
        chart[f"ema_{period}"] = chart["close"].ewm(
            span=period, adjust=False
        ).mean()

    colors = np.where(chart["close"] >= chart["open"], "#16A36A", "#E05252")
    fig = make_subplots(
        rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.025,
        row_heights=[0.68, 0.17, 0.15],
        subplot_titles=(title, "Volume", "RSI 14"),
    )
    fig.add_trace(go.Candlestick(
        x=chart["time"], open=chart["open"], high=chart["high"],
        low=chart["low"], close=chart["close"], name="Preço",
        increasing_line_color="#16A36A", decreasing_line_color="#E05252",
    ), row=1, col=1)

    for period, color in ((9, "#F5C518"), (21, "#4DA3FF"),
                          (50, "#B58AE8"), (200, "#E08B45")):
        fig.add_trace(go.Scatter(
            x=chart["time"], y=chart[f"ema_{period}"],
            mode="lines", name=f"EMA {period}",
            line={"width": 1.25, "color": color},
        ), row=1, col=1)

    fig.add_trace(go.Bar(
        x=chart["time"], y=chart["volume"], name="Volume",
        marker_color=colors, opacity=0.75,
    ), row=2, col=1)

    delta = chart["close"].diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    chart["rsi"] = (100 - 100 / (1 + rs)).fillna(50)
    fig.add_trace(go.Scatter(
        x=chart["time"], y=chart["rsi"], mode="lines",
        name="RSI 14", line={"color": "#B58AE8", "width": 1.4},
    ), row=3, col=1)
    fig.add_hline(y=70, line_dash="dot", line_color="#E05252",
                  opacity=0.65, row=3, col=1)
    fig.add_hline(y=30, line_dash="dot", line_color="#16A36A",
                  opacity=0.65, row=3, col=1)

    levels = [
        (entry, "Entrada", "#F5C518"),
        (stop_loss, "Stop", "#E05252"),
        (take_profit, "Alvo", "#16A36A"),
    ]
    for value, label, color in levels:
        if value is not None and pd.notna(value):
            fig.add_hline(
                y=float(value), line_dash="dash", line_color=color,
                annotation_text=label, annotation_position="left",
                row=1, col=1,
            )

    if signal_timestamp is not None:
        signal_time = (
            pd.to_datetime(int(signal_timestamp), unit="ms", utc=True)
            .tz_convert(BR_TZ).tz_localize(None)
        )
        fig.add_vline(
            x=signal_time, line_dash="dot", line_color="#FFFFFF",
            annotation_text="Sinal", annotation_position="top left",
        )

    fig.update_layout(
        template="plotly_dark", paper_bgcolor="#090909",
        plot_bgcolor="#090909", font={"color": "#F5F5F5"},
        height=height, margin={"l": 12, "r": 72, "t": 58, "b": 38},
        dragmode="pan", hovermode="x unified",
        legend={"orientation": "h", "y": 1.04, "x": 0},
        bargap=0.12,
    )
    fig.update_xaxes(showgrid=True, gridcolor="#252525", rangeslider_visible=False)
    fig.update_yaxes(showgrid=True, gridcolor="#252525", side="right", row=1, col=1)
    fig.update_yaxes(showgrid=False, side="right", row=2, col=1)
    fig.update_yaxes(showgrid=True, gridcolor="#252525", range=[0, 100],
                     side="right", row=3, col=1)
    fig.update_xaxes(title_text="Horário de Brasília (UTC−3)", row=3, col=1)

    st.plotly_chart(
        fig, use_container_width=True,
        config={
            "displayModeBar": True, "displaylogo": False,
            "scrollZoom": True, "doubleClick": "reset",
            "modeBarButtonsToRemove": ["select2d", "lasso2d", "toggleSpikelines"],
            "toImageButtonOptions": {
                "format": "png", "filename": "vexa-chart",
                "height": 1000, "width": 1600, "scale": 2,
            },
        },
    )



def add_indicators(df):
    d = df.copy()
    close, high, low = d["close"], d["high"], d["low"]
    for period in (9, 21, 50, 200):
        d[f"ema_{period}"] = close.ewm(span=period, adjust=False).mean()

    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    d["rsi"] = (100 - (100 / (1 + rs))).fillna(50)

    prev_close = close.shift(1)
    tr = pd.concat([(high-low), (high-prev_close).abs(),
                    (low-prev_close).abs()], axis=1).max(axis=1)
    d["atr"] = tr.ewm(alpha=1/14, adjust=False).mean()

    up = high.diff()
    down = -low.diff()
    plus_dm = up.where((up > down) & (up > 0), 0.0)
    minus_dm = down.where((down > up) & (down > 0), 0.0)
    atr_safe = d["atr"].replace(0, np.nan)
    plus_di = 100 * plus_dm.ewm(alpha=1/14, adjust=False).mean() / atr_safe
    minus_di = 100 * minus_dm.ewm(alpha=1/14, adjust=False).mean() / atr_safe
    dx = 100 * (plus_di-minus_di).abs() / (plus_di+minus_di).replace(0, np.nan)
    d["adx"] = dx.ewm(alpha=1/14, adjust=False).mean().fillna(0)
    d["plus_di"] = plus_di.fillna(0)
    d["minus_di"] = minus_di.fillna(0)
    d["rvol"] = d["volume"] / d["volume"].shift(1).rolling(20).mean()
    return d

def get_supabase_config():
    try:
        url = st.secrets.get("SUPABASE_URL", "").rstrip("/")
        key = st.secrets.get("SUPABASE_SECRET_KEY", "")
        if url and key:
            return url, key
    except Exception:
        pass
    return None, None


def supabase_request(method, endpoint, params=None, payload=None, prefer=None):
    url, key = get_supabase_config()
    if not url or not key:
        raise RuntimeError("Credenciais do Supabase não configuradas nos Secrets do Streamlit.")

    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    if prefer:
        headers["Prefer"] = prefer

    response = requests.request(
        method,
        f"{url}/rest/v1/{endpoint}",
        headers=headers,
        params=params,
        json=payload,
        timeout=20,
    )
    if not response.ok:
        raise RuntimeError(f"Supabase retornou HTTP {response.status_code}: {response.text[:300]}")
    return response


def db_value(value):
    if value is None or pd.isna(value):
        return None
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value)
    return value


def save_confirmed_opportunities(frame):
    if frame.empty:
        return 0

    # Defesa adicional: somente sinais originados na Hyperliquid entram no histórico.
    frame = frame[frame["exchange"] == "Hyperliquid"].copy()
    if frame.empty:
        return 0

    records = []
    for row in frame.to_dict("records"):
        records.append({
            "exchange": row["exchange"],
            "symbol": row["symbol"],
            "direction": row["signal"],
            "timeframe": str(row.get("paper_timeframe") or TIMEFRAME),
            "candle_timestamp": int(row.get("paper_candle_timestamp") or row["candle_timestamp"]),
            "entry": db_value(row["entry"]),
            "stop_loss": db_value(row["stop_loss"]),
            "take_profit": db_value(row["take_profit"]),
            "signal_score": int(row["signal_score"]),
            "score_long": int(row["score_long"]),
            "score_short": int(row["score_short"]),
            "atr": db_value(row["atr"]),
            "rsi": db_value(row["rsi"]),
            "adx": db_value(row["adx"]),
            "rvol": db_value(row["rvol"]),
            "price_at_signal": db_value(row["price"]),
            "volume_24h_usd": db_value(row["volume_24h_usd"]),
            "funding_rate": db_value(row["funding_rate"]),
        })

    supabase_request(
        "POST",
        "opportunities",
        params={"on_conflict": "exchange,symbol,timeframe,direction,candle_timestamp"},
        payload=records,
        prefer="resolution=ignore-duplicates,return=minimal",
    )
    return len(records)


def load_opportunity_history(limit=200):
    response = supabase_request(
        "GET",
        "opportunities",
        params={
            "select": "id,detected_at,exchange,symbol,direction,timeframe,status,entry,stop_loss,take_profit,signal_score,rsi,adx,rvol,candle_timestamp",
            "order": "detected_at.desc",
            "limit": str(limit),
            "exchange": "eq.Hyperliquid",
        },
    )
    return pd.DataFrame(response.json())


def confirm_opportunity(opportunity_id):
    supabase_request(
        "PATCH",
        "opportunities",
        params={"id": f"eq.{opportunity_id}", "status": "eq.NEW"},
        payload={
            "status": "CONFIRMED",
            "user_confirmed_at": pd.Timestamp.now(tz="UTC").isoformat(),
        },
        prefer="return=minimal",
    )



# ============================================================
# VEXA PAPER TRADING — simulação independente, sem ordens reais
# ============================================================
PAPER_INITIAL_CAPITAL = 30.0
PAPER_RISK_PCT = 0.02
PAPER_MIN_NOTIONAL = 8.0  # exposição nocional mínima desejada por operação
PAPER_MAX_EXPOSURE_PCT = 0.50  # exposição máxima por operação: 50% do patrimônio
PAPER_FEE_RATE = 0.0005  # estimativa: 0,05% por lado
PAPER_MAX_OPEN_TRADES = 10

# Laboratório independente do motor Momentum Continuation.
MOMENTUM_TABLE = "paper_momentum_trades"
MOMENTUM_INITIAL_CAPITAL = 30.0
MOMENTUM_RISK_PCT = 0.02
MOMENTUM_MIN_NOTIONAL = 8.0
MOMENTUM_MAX_EXPOSURE_PCT = 0.50
MOMENTUM_MAX_OPEN_TRADES = 5


def paper_load_trades(status=None, limit=1000):
    params = {
        "select": "*",
        "order": "created_at.desc",
        "limit": str(limit),
        "exchange": "eq.Hyperliquid",
    }
    if status:
        params["status"] = f"eq.{status}"
    response = supabase_request("GET", "paper_trades", params=params)
    return pd.DataFrame(response.json())


def paper_equity_and_exposure():
    trades = paper_load_trades(limit=5000)
    if trades.empty:
        return PAPER_INITIAL_CAPITAL, 0.0, 0.0, trades

    closed = trades[trades["status"] == "CLOSED"].copy()
    opened = trades[trades["status"] == "OPEN"].copy()
    realized = pd.to_numeric(closed.get("net_pnl", pd.Series(dtype=float)), errors="coerce").fillna(0).sum()
    exposure = pd.to_numeric(opened.get("notional_usdt", pd.Series(dtype=float)), errors="coerce").fillna(0).sum()
    equity = PAPER_INITIAL_CAPITAL + float(realized)
    return equity, float(exposure), float(realized), trades


def paper_open_confirmed_signals(confirmed_frame):
    """Abre simulações somente para sinais confirmados da Hyperliquid."""
    if confirmed_frame.empty:
        return 0, []

    confirmed_frame = confirmed_frame[
        confirmed_frame["exchange"] == "Hyperliquid"
    ].copy()
    if confirmed_frame.empty:
        return 0, []

    equity, exposure, _, existing = paper_equity_and_exposure()
    if equity <= 0:
        return 0, ["Capital simulado zerado ou negativo; novas entradas bloqueadas."]

    open_count = 0
    messages = []
    open_trades = int((existing["status"] == "OPEN").sum()) if not existing.empty else 0
    open_symbols = (
        set(existing.loc[existing["status"] == "OPEN", "symbol"].astype(str))
        if not existing.empty else set()
    )

    # Só sinais com direção confirmada e níveis válidos.
    candidates = confirmed_frame[
        confirmed_frame["signal"].isin(["LONG", "SHORT"])
    ].sort_values("signal_score", ascending=False)

    for row in candidates.to_dict("records"):
        symbol = str(row["symbol"])
        if symbol in open_symbols:
            messages.append(f"{symbol}: nova entrada bloqueada; já existe uma posição aberta neste ativo.")
            continue

        if open_count + open_trades >= PAPER_MAX_OPEN_TRADES:
            messages.append(f"Limite de {PAPER_MAX_OPEN_TRADES} operações abertas atingido.")
            break

        entry = float(row["entry"])
        stop = float(row["stop_loss"])
        target = float(row["take_profit"])
        direction = row["signal"]
        trade_timeframe = str(row.get("paper_timeframe") or TIMEFRAME)
        trade_candle_timestamp = int(row.get("paper_candle_timestamp") or row["candle_timestamp"])
        distance = abs(entry - stop)

        if not all(np.isfinite(v) and v > 0 for v in (entry, stop, target)) or distance <= 0:
            continue
        if (direction == "LONG" and not (stop < entry < target)) or (
            direction == "SHORT" and not (target < entry < stop)
        ):
            continue

        # Dimensionamento por exposição nocional, preservando o teto de risco.
        # Cada posição busca no mínimo 8 USDT e no máximo 50% do patrimônio.
        # O conjunto das posições abertas não pode exceder o patrimônio disponível.
        risk_budget = equity * PAPER_RISK_PCT
        max_exposure_per_trade = equity * PAPER_MAX_EXPOSURE_PCT
        available_notional = max(0.0, equity - exposure)
        quantity_by_risk = risk_budget / distance
        quantity_by_available = available_notional / entry
        quantity_by_exposure = max_exposure_per_trade / entry
        quantity = min(quantity_by_risk, quantity_by_available, quantity_by_exposure)
        if not np.isfinite(quantity) or quantity <= 0:
            continue

        notional = quantity * entry
        if not np.isfinite(notional) or notional < PAPER_MIN_NOTIONAL:
            messages.append(
                f"{row['symbol']}: sinal ignorado; exposição compatível com o limite de risco "
                f"ficou abaixo do mínimo de {PAPER_MIN_NOTIONAL:.2f} USDT."
            )
            continue

        actual_risk = quantity * distance
        if notional <= 0 or actual_risk <= 0:
            continue

        payload = {
            "exchange": row["exchange"],
            "symbol": row["symbol"],
            "timeframe": trade_timeframe,
            "direction": direction,
            "status": "OPEN",
            "candle_timestamp": trade_candle_timestamp,
            "opened_at": pd.to_datetime(
                trade_candle_timestamp + (5 if trade_timeframe == "5m" else 15) * 60 * 1000,
                unit="ms", utc=True
            ).isoformat(),
            "entry_price": entry,
            "stop_loss": stop,
            "take_profit": target,
            "quantity": quantity,
            "notional_usdt": notional,
            "risk_amount": actual_risk,
            "risk_pct": (actual_risk / equity) * 100 if equity else 0,
            "signal_score": int(row["signal_score"]),
            "initial_capital": PAPER_INITIAL_CAPITAL,
        }

        try:
            supabase_request(
                "POST",
                "paper_trades",
                params={"on_conflict": "exchange,symbol,timeframe,direction,candle_timestamp"},
                payload=payload,
                prefer="resolution=ignore-duplicates,return=representation",
            )
            # Recarrega para saber se a chave única realmente inseriu uma linha.
            check = supabase_request(
                "GET",
                "paper_trades",
                params={
                    "select": "id,status",
                    "exchange": f"eq.{row['exchange']}",
                    "symbol": f"eq.{row['symbol']}",
                    "timeframe": f"eq.{trade_timeframe}",
                    "direction": f"eq.{direction}",
                    "candle_timestamp": f"eq.{trade_candle_timestamp}",
                    "limit": "1",
                },
            ).json()
            if check:
                # Só incrementa exposição se a operação ainda não constava da lista inicial.
                already_present = (
                    not existing.empty
                    and (
                        (existing["exchange"] == row["exchange"])
                        & (existing["symbol"] == row["symbol"])
                        & (existing["timeframe"] == trade_timeframe)
                        & (existing["direction"] == direction)
                        & (pd.to_numeric(existing["candle_timestamp"], errors="coerce") == trade_candle_timestamp)
                    ).any()
                )
                if not already_present and check[0].get("status") == "OPEN":
                    open_count += 1
                    exposure += notional
                    open_symbols.add(symbol)
        except Exception as exc:
            messages.append(f"{row['symbol']}: falha ao registrar simulação ({exc}).")

    return open_count, messages


def momentum_paper_load_trades(status=None, limit=5000):
    params = {
        "select": "*",
        "order": "created_at.desc",
        "limit": str(limit),
        "exchange": "eq.Hyperliquid",
    }
    if status:
        params["status"] = f"eq.{status}"
    response = supabase_request("GET", MOMENTUM_TABLE, params=params)
    return pd.DataFrame(response.json())


def momentum_paper_equity_and_exposure():
    trades = momentum_paper_load_trades(limit=5000)
    if trades.empty:
        return MOMENTUM_INITIAL_CAPITAL, 0.0, 0.0, trades
    closed = trades[trades["status"] == "CLOSED"].copy()
    opened = trades[trades["status"] == "OPEN"].copy()
    realized = pd.to_numeric(closed.get("net_pnl", pd.Series(dtype=float)), errors="coerce").fillna(0).sum()
    exposure = pd.to_numeric(opened.get("notional_usdt", pd.Series(dtype=float)), errors="coerce").fillna(0).sum()
    return MOMENTUM_INITIAL_CAPITAL + float(realized), float(exposure), float(realized), trades


def momentum_paper_open_signals(frame):
    if frame.empty:
        return 0, []
    candidates = frame[
        (frame["exchange"] == "Hyperliquid")
        & (frame["momentum_status"] == "CONFIRMADO")
        & frame["momentum_direction"].isin(["LONG", "SHORT"])
    ].sort_values("momentum_score", ascending=False)
    if candidates.empty:
        return 0, []

    equity, exposure, _, existing = momentum_paper_equity_and_exposure()
    if equity <= 0:
        return 0, ["Momentum Paper: patrimônio independente zerado ou negativo."]
    open_count = int((existing["status"] == "OPEN").sum()) if not existing.empty else 0
    open_symbols = set(existing.loc[existing["status"] == "OPEN", "symbol"].astype(str)) if not existing.empty else set()
    opened_now, messages = 0, []

    for row in candidates.to_dict("records"):
        symbol = str(row["symbol"])
        if symbol in open_symbols:
            continue
        if open_count + opened_now >= MOMENTUM_MAX_OPEN_TRADES:
            messages.append(f"Momentum: limite de {MOMENTUM_MAX_OPEN_TRADES} posições abertas atingido.")
            break

        entry = float(row["momentum_entry"])
        stop = float(row["momentum_stop_loss"])
        target = float(row["momentum_take_profit"])
        direction = str(row["momentum_direction"])
        candle_ts = int(row["momentum_candle_timestamp"])
        distance = abs(entry - stop)
        valid = all(np.isfinite(v) and v > 0 for v in (entry, stop, target, distance))
        valid = valid and ((direction == "LONG" and stop < entry < target) or
                           (direction == "SHORT" and target < entry < stop))
        if not valid:
            messages.append(f"{symbol}: níveis Momentum inválidos; entrada ignorada.")
            continue

        risk_budget = equity * MOMENTUM_RISK_PCT
        available_notional = max(0.0, equity - exposure)
        quantity = min(
            risk_budget / distance,
            available_notional / entry,
            (equity * MOMENTUM_MAX_EXPOSURE_PCT) / entry,
        )
        notional = quantity * entry
        actual_risk = quantity * distance
        if not np.isfinite(quantity) or quantity <= 0 or notional < MOMENTUM_MIN_NOTIONAL:
            messages.append(f"{symbol}: exposição Momentum abaixo do mínimo de {MOMENTUM_MIN_NOTIONAL:.2f} USDT.")
            continue

        payload = {
            "exchange": row["exchange"],
            "symbol": symbol,
            "timeframe": "5m",
            "direction": direction,
            "status": "OPEN",
            "candle_timestamp": candle_ts,
            "opened_at": pd.to_datetime(candle_ts + 5 * 60 * 1000, unit="ms", utc=True).isoformat(),
            "entry_price": entry,
            "stop_loss": stop,
            "take_profit": target,
            "quantity": quantity,
            "notional_usdt": notional,
            "risk_amount": actual_risk,
            "risk_pct": (actual_risk / equity) * 100,
            "signal_score": int(row["momentum_score"]),
            "initial_capital": MOMENTUM_INITIAL_CAPITAL,
        }
        try:
            supabase_request(
                "POST", MOMENTUM_TABLE,
                params={"on_conflict": "exchange,symbol,timeframe,direction,candle_timestamp"},
                payload=payload,
                prefer="resolution=ignore-duplicates,return=representation",
            )
            check = supabase_request(
                "GET", MOMENTUM_TABLE,
                params={
                    "select": "id,status",
                    "exchange": "eq.Hyperliquid",
                    "symbol": f"eq.{symbol}",
                    "timeframe": "eq.5m",
                    "direction": f"eq.{direction}",
                    "candle_timestamp": f"eq.{candle_ts}",
                    "limit": "1",
                },
            ).json()
            if check and check[0].get("status") == "OPEN":
                opened_now += 1
                exposure += notional
                open_symbols.add(symbol)
        except Exception as exc:
            messages.append(f"{symbol}: falha ao abrir Momentum Paper ({exc}).")
    return opened_now, messages


def momentum_get_management_candles(exchange, symbol, entry_candle_timestamp):
    if exchange != "Hyperliquid":
        raise ValueError("Exchange não suportada no Momentum Paper.")
    candle_interval_ms = 5 * 60 * 1000
    now_ms = int(time.time() * 1000)
    start_ms = int(entry_candle_timestamp) + candle_interval_ms
    if start_ms >= now_ms:
        return pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume"])
    response = requests.post(
        BASE_HL,
        json={"type": "candleSnapshot", "req": {
            "coin": symbol, "interval": "5m", "startTime": start_ms, "endTime": now_ms,
        }},
        headers=HEADERS, timeout=20,
    )
    response.raise_for_status()
    candles = pd.DataFrame([{
        "timestamp": int(item["t"]), "open": float(item["o"]),
        "high": float(item["h"]), "low": float(item["l"]),
        "close": float(item["c"]), "volume": float(item["v"]),
    } for item in response.json()])
    if candles.empty:
        return candles
    candles = candles.drop_duplicates("timestamp").sort_values("timestamp").reset_index(drop=True)
    current_open = (now_ms // candle_interval_ms) * candle_interval_ms
    return candles[candles["timestamp"] < current_open].copy()


def momentum_paper_close_open_trades():
    try:
        opened = momentum_paper_load_trades(status="OPEN", limit=500)
    except Exception as exc:
        return 0, [f"Momentum Paper indisponível: {exc}"]
    if opened.empty:
        return 0, []

    closed_count, messages = 0, []
    for trade in opened.to_dict("records"):
        try:
            candles = momentum_get_management_candles(
                trade["exchange"], trade["symbol"], int(trade["candle_timestamp"])
            )
            entry = float(trade["entry_price"])
            qty = float(trade["quantity"])
            original_risk = float(trade.get("risk_amount") or 0) / qty if qty > 0 else 0.0
            direction = str(trade["direction"]).upper()
            if original_risk <= 0 or direction not in ("LONG", "SHORT"):
                messages.append(f'{trade.get("symbol", "Ativo")}: risco/direção inválidos no Momentum Paper.')
                continue
            future = candles[candles["timestamp"] > int(trade["candle_timestamp"])]
            if future.empty:
                continue

            target = float(trade["take_profit"])
            initial_stop = entry - original_risk if direction == "LONG" else entry + original_risk
            current_stop = initial_stop
            exit_price, exit_reason = None, None

            for candle in future.to_dict("records"):
                high, low = float(candle["high"]), float(candle["low"])
                hit_stop = low <= current_stop if direction == "LONG" else high >= current_stop
                hit_target = high >= target if direction == "LONG" else low <= target
                if hit_stop:
                    exit_price = current_stop
                    if abs(current_stop - initial_stop) <= original_risk * 0.05:
                        exit_reason = "SL"
                    elif abs(current_stop - entry) <= original_risk * 0.05:
                        exit_reason = "BE"
                    else:
                        exit_reason = "TRAILING_SL"
                    break
                if hit_target:
                    exit_price, exit_reason = target, "TP"
                    break

                favorable_r = (high - entry) / original_risk if direction == "LONG" else (entry - low) / original_risk
                locked_r = 0.5 if favorable_r >= 1.25 else (0.0 if favorable_r >= 1.0 else None)
                if locked_r is not None:
                    if direction == "LONG":
                        candidate = entry + locked_r * original_risk
                        if locked_r == 0.0:
                            candidate = max(candidate, entry * (1 + PAPER_FEE_RATE) / (1 - PAPER_FEE_RATE))
                        current_stop = max(current_stop, candidate)
                    else:
                        candidate = entry - locked_r * original_risk
                        if locked_r == 0.0:
                            candidate = min(candidate, entry * (1 - PAPER_FEE_RATE) / (1 + PAPER_FEE_RATE))
                        current_stop = min(current_stop, candidate)

            if exit_price is not None:
                gross = (exit_price - entry) * qty if direction == "LONG" else (entry - exit_price) * qty
                fees = float(trade["notional_usdt"]) * PAPER_FEE_RATE + exit_price * qty * PAPER_FEE_RATE
                net = gross - fees
                supabase_request(
                    "PATCH", MOMENTUM_TABLE,
                    params={"id": f'eq.{trade["id"]}', "status": "eq.OPEN"},
                    payload={
                        "status": "CLOSED", "stop_loss": current_stop,
                        "exit_price": exit_price, "exit_reason": exit_reason,
                        "closed_at": brasilia_now().tz_convert("UTC").isoformat(),
                        "gross_pnl": gross, "fees_usdt": fees, "net_pnl": net,
                    },
                    prefer="return=minimal",
                )
                closed_count += 1
            else:
                supabase_request(
                    "PATCH", MOMENTUM_TABLE,
                    params={"id": f'eq.{trade["id"]}', "status": "eq.OPEN"},
                    payload={"stop_loss": current_stop},
                    prefer="return=minimal",
                )
        except Exception as exc:
            messages.append(f'{trade.get("symbol", "Ativo")}: erro no gerenciamento Momentum ({exc}).')
    return closed_count, messages


def render_momentum_paper_dashboard():
    st.markdown("### VEXA MOMENTUM CONTINUATION · PAPER PARALELO")
    st.caption("Conta experimental independente do motor Pullback. Capital virtual próprio; sem execução de ordens.")
    if not all(get_supabase_config()):
        st.info("Configure SUPABASE_URL e SUPABASE_SECRET_KEY para ativar o laboratório Momentum.")
        return
    try:
        equity, exposure, realized, trades = momentum_paper_equity_and_exposure()
    except Exception as exc:
        st.warning(
            "Tabela do laboratório Momentum ainda não encontrada. Execute a migração "
            "`supabase/migrations/20261209_create_momentum_paper_trades.sql` no SQL Editor do Supabase. "
            f"Detalhe: {str(exc)[:180]}"
        )
        return

    opened = trades[trades["status"] == "OPEN"].copy() if not trades.empty else trades
    closed = trades[trades["status"] == "CLOSED"].copy() if not trades.empty else trades
    pnl_values = pd.to_numeric(closed.get("net_pnl", pd.Series(dtype=float)), errors="coerce").fillna(0)
    wins = int((pnl_values > 0).sum())
    losses = int((pnl_values <= 0).sum())
    win_rate = wins / len(closed) * 100 if len(closed) else 0.0
    gross_wins = float(pnl_values[pnl_values > 0].sum())
    gross_losses = abs(float(pnl_values[pnl_values < 0].sum()))
    factor = gross_wins / gross_losses if gross_losses else (float("inf") if gross_wins else 0.0)
    expectancy = realized / len(closed) if len(closed) else 0.0
    kpis = st.columns(5)
    values = [
        ("PATRIMÔNIO", f"{equity:.2f} USDT"),
        ("P&L LÍQUIDO", f"{realized:+.3f} USDT"),
        ("WIN RATE", f"{win_rate:.1f}%" if len(closed) else "—"),
        ("ABERTAS", str(len(opened))),
        ("PROFIT FACTOR", f"{factor:.2f}" if np.isfinite(factor) else "∞"),
    ]
    for col, (label, value) in zip(kpis, values):
        col.metric(label, value)
    st.caption(
        f"Capital independente: {MOMENTUM_INITIAL_CAPITAL:.2f} USDT · "
        f"Risco: {MOMENTUM_RISK_PCT*100:.1f}% por operação · "
        f"Exposição aberta: {exposure:.2f} USDT · "
        f"Encerradas: {len(closed)} · Expectância: {expectancy:+.3f} USDT"
    )
    if not opened.empty:
        st.markdown("**Operações abertas**")
        st.dataframe(opened[[
            "symbol", "direction", "entry_price", "stop_loss", "take_profit",
            "notional_usdt", "signal_score", "opened_at",
        ]].rename(columns={
            "symbol": "ATIVO", "direction": "DIREÇÃO", "entry_price": "ENTRADA",
            "stop_loss": "STOP", "take_profit": "ALVO", "notional_usdt": "EXPOSIÇÃO",
            "signal_score": "SCORE", "opened_at": "ABERTURA",
        }), hide_index=True, use_container_width=True)
    if not closed.empty:
        with st.expander(f"Histórico Momentum encerrado · {len(closed)} registros", expanded=False):
            st.dataframe(closed[[
                "symbol", "direction", "entry_price", "exit_price", "exit_reason",
                "gross_pnl", "fees_usdt", "net_pnl", "signal_score", "closed_at",
            ]].rename(columns={
                "symbol": "ATIVO", "direction": "DIREÇÃO", "entry_price": "ENTRADA",
                "exit_price": "SAÍDA", "exit_reason": "MOTIVO", "gross_pnl": "P&L BRUTO",
                "fees_usdt": "TAXAS", "net_pnl": "P&L LÍQ.", "signal_score": "SCORE",
                "closed_at": "FECHAMENTO",
            }), hide_index=True, use_container_width=True)
    st.caption("Amostra experimental: não comparar com o motor Pullback até haver volume suficiente de operações encerradas.")


def get_paper_management_candles(exchange, symbol, signal_candle_timestamp, timeframe=TIMEFRAME):
    """
    Busca candles fechados posteriores à entrada, respeitando o timeframe salvo
    (5m para confirmação tática; 15m para Pullback tradicional).
    """
    if exchange != "Hyperliquid":
        raise ValueError("Exchange não suportada no gerenciamento Paper Trading.")
    signal_interval_ms = {"5m": 5 * 60 * 1000, "15m": 15 * 60 * 1000}.get(str(timeframe))
    if signal_interval_ms is None:
        raise ValueError(f"Timeframe Paper não suportado: {timeframe}")
    candle_interval_ms = 5 * 60 * 1000
    now_ms = int(time.time() * 1000)
    start_ms = int(signal_candle_timestamp) + signal_interval_ms

    if start_ms >= now_ms:
        return pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume"])

    request = {
        "type": "candleSnapshot",
        "req": {
            "coin": symbol,
            "interval": "5m",
            "startTime": start_ms,
            "endTime": now_ms,
        },
    }
    response = requests.post(
        BASE_HL, json=request, headers=HEADERS, timeout=20
    )
    response.raise_for_status()
    raw = response.json()
    candles = pd.DataFrame([{
        "timestamp": int(item["t"]),
        "open": float(item["o"]),
        "high": float(item["h"]),
        "low": float(item["l"]),
        "close": float(item["c"]),
        "volume": float(item["v"]),
    } for item in raw])

    if candles.empty:
        return candles

    candles = (
        candles.drop_duplicates("timestamp")
        .sort_values("timestamp")
        .reset_index(drop=True)
    )
    current_open = (now_ms // candle_interval_ms) * candle_interval_ms
    return candles[candles["timestamp"] < current_open].copy()


def paper_close_open_trades():
    """
    Gerencia posições simuladas em candles fechados de 5m.
    Proteção progressiva compatível com alvo fixo de 1.5R:
    +1R move para break-even líquido; +1.25R protege +0.5R.
    O stop só avança, nunca recua.
    """
    try:
        opened = paper_load_trades(status="OPEN", limit=500)
    except Exception as exc:
        return 0, [f"Não foi possível carregar posições simuladas: {exc}"]

    if opened.empty:
        return 0, []

    closed_count = 0
    messages = []
    for trade in opened.to_dict("records"):
        try:
            trade_timeframe = str(trade.get("timeframe") or TIMEFRAME)
            candles = get_paper_management_candles(
                trade["exchange"], trade["symbol"],
                int(trade["candle_timestamp"]), trade_timeframe
            )

            entry = float(trade["entry_price"])
            qty = float(trade["quantity"])
            original_risk = (
                float(trade.get("risk_amount") or 0) / qty
                if qty > 0 else 0.0
            )
            if not np.isfinite(original_risk) or original_risk <= 0:
                messages.append(f"{trade.get('symbol', 'Ativo')}: risco inicial inválido; gerenciamento ignorado.")
                continue

            direction = str(trade["direction"]).upper()
            if direction not in ("LONG", "SHORT"):
                continue

            signal_candle_ts = int(trade["candle_timestamp"])
            # Reprocessa a sequência de candles 5m fechados desde a entrada para
            # reconstruir o trailing stop de forma determinística.
            future = candles[candles["timestamp"] > signal_candle_ts]
            if future.empty:
                continue

            target = float(trade["take_profit"])
            initial_stop = entry - original_risk if direction == "LONG" else entry + original_risk
            current_stop = initial_stop
            exit_price = None
            exit_reason = None

            for candle in future.sort_values("timestamp").to_dict("records"):
                high = float(candle["high"])
                low = float(candle["low"])
                if direction == "LONG":
                    hit_stop = low <= current_stop
                    hit_target = high >= target
                else:
                    hit_stop = high >= current_stop
                    hit_target = low <= target

                # Quando stop e alvo cabem no mesmo candle, assume o stop primeiro.
                if hit_stop:
                    exit_price = current_stop
                    tolerance = original_risk * 0.05
                    if direction == "LONG":
                        if abs(current_stop - initial_stop) <= tolerance:
                            exit_reason = "SL"
                        elif abs(current_stop - entry) <= tolerance:
                            exit_reason = "BE"
                        else:
                            exit_reason = "TRAILING_SL"
                    else:
                        if abs(current_stop - initial_stop) <= tolerance:
                            exit_reason = "SL"
                        elif abs(current_stop - entry) <= tolerance:
                            exit_reason = "BE"
                        else:
                            exit_reason = "TRAILING_SL"
                    break

                if hit_target:
                    exit_price = target
                    exit_reason = "TP"
                    break

                # Atualiza a proteção somente após o fechamento do candle.
                # O novo stop passa a valer a partir do candle seguinte.
                favorable_r = (
                    (high - entry) / original_risk
                    if direction == "LONG"
                    else (entry - low) / original_risk
                )
                locked_r = None
                if favorable_r >= 1.25:
                    locked_r = 0.5
                elif favorable_r >= 1.0:
                    locked_r = 0.0

                if locked_r is not None:
                    if direction == "LONG":
                        candidate_stop = entry + locked_r * original_risk
                        if locked_r == 0.0:
                            # Break-even líquido aproximado, incluindo taxa de entrada e saída.
                            candidate_stop = max(
                                candidate_stop,
                                entry * (1 + PAPER_FEE_RATE) / (1 - PAPER_FEE_RATE)
                            )
                        current_stop = max(current_stop, candidate_stop)
                    else:
                        candidate_stop = entry - locked_r * original_risk
                        if locked_r == 0.0:
                            candidate_stop = min(
                                candidate_stop,
                                entry * (1 - PAPER_FEE_RATE) / (1 + PAPER_FEE_RATE)
                            )
                        current_stop = min(current_stop, candidate_stop)


            if exit_price is not None:
                if direction == "LONG":
                    gross = (exit_price - entry) * qty
                else:
                    gross = (entry - exit_price) * qty

                entry_fee = float(trade["notional_usdt"]) * PAPER_FEE_RATE
                exit_fee = (exit_price * qty) * PAPER_FEE_RATE
                fees = entry_fee + exit_fee
                net = gross - fees

                supabase_request(
                    "PATCH",
                    "paper_trades",
                    params={"id": f"eq.{trade['id']}", "status": "eq.OPEN"},
                    payload={
                        "status": "CLOSED",
                        "stop_loss": current_stop,
                        "exit_price": exit_price,
                        "exit_reason": exit_reason,
                        "closed_at": brasilia_now().tz_convert("UTC").isoformat(),
                        "gross_pnl": gross,
                        "fees_usdt": fees,
                        "net_pnl": net,
                    },
                    prefer="return=minimal",
                )
                closed_count += 1
            else:
                # Persiste o stop atual para exibição. Na próxima atualização,
                # o algoritmo reconstrói a evolução desde o stop inicial original.
                supabase_request(
                    "PATCH",
                    "paper_trades",
                    params={"id": f"eq.{trade['id']}", "status": "eq.OPEN"},
                    payload={
                        "stop_loss": current_stop,
                    },
                    prefer="return=minimal",
                )
        except Exception as exc:
            messages.append(f"{trade.get('symbol', 'Ativo')}: erro ao monitorar ({exc}).")

    return closed_count, messages

def render_paper_trading_dashboard():
    st.markdown("## VEXA ANALYTICS")
    st.caption("Desempenho do Paper Trading | Dados reais do Supabase | Simulação, sem envio de ordens.")

    try:
        equity, exposure, realized, trades = paper_equity_and_exposure()
    except Exception as exc:
        st.error(f"Paper Trading indisponível: {exc}")
        return

    if trades.empty:
        closed = trades
        opened = trades
    else:
        closed = trades[trades["status"] == "CLOSED"].copy()
        opened = trades[trades["status"] == "OPEN"].copy()

    wins = int((pd.to_numeric(closed.get("net_pnl", pd.Series(dtype=float)), errors="coerce") > 0).sum()) if not closed.empty else 0
    losses = int((pd.to_numeric(closed.get("net_pnl", pd.Series(dtype=float)), errors="coerce") <= 0).sum()) if not closed.empty else 0
    total_closed = len(closed)
    win_rate = (wins / total_closed * 100) if total_closed else 0.0
    gross_wins = pd.to_numeric(closed.loc[pd.to_numeric(closed["net_pnl"], errors="coerce") > 0, "net_pnl"], errors="coerce").sum() if total_closed else 0.0
    gross_losses = abs(pd.to_numeric(closed.loc[pd.to_numeric(closed["net_pnl"], errors="coerce") < 0, "net_pnl"], errors="coerce").sum()) if total_closed else 0.0
    profit_factor = gross_wins / gross_losses if gross_losses > 0 else (float("inf") if gross_wins > 0 else 0.0)
    expectancy = realized / total_closed if total_closed else 0.0

    if total_closed:
        closed_sorted = closed.copy()
        closed_sorted["net_pnl"] = pd.to_numeric(closed_sorted["net_pnl"], errors="coerce").fillna(0)
        closed_sorted["risk_amount"] = pd.to_numeric(closed_sorted["risk_amount"], errors="coerce").replace(0, np.nan)
        closed_sorted = closed_sorted.sort_values("closed_at")
        closed_sorted["equity_curve"] = PAPER_INITIAL_CAPITAL + closed_sorted["net_pnl"].cumsum()
        closed_sorted["running_peak"] = closed_sorted["equity_curve"].cummax()
        drawdown_series = (closed_sorted["equity_curve"] - closed_sorted["running_peak"]) / closed_sorted["running_peak"] * 100
        max_drawdown = abs(float(drawdown_series.min())) if not drawdown_series.empty else 0.0
        average_r = float((closed_sorted["net_pnl"] / closed_sorted["risk_amount"]).replace([np.inf, -np.inf], np.nan).dropna().mean()) if closed_sorted["risk_amount"].notna().any() else 0.0
    else:
        max_drawdown = 0.0
        average_r = 0.0

    def analytics_kpi(label, value, accent="#d6b84a"):
        st.markdown(
            f'<div style="background:#15171c;border:1px solid #34302a;border-radius:10px;'
            f'padding:12px 13px;min-height:88px;">'
            f'<div style="font-size:10px;letter-spacing:.45px;color:#a1a1aa;font-weight:700;">{label}</div>'
            f'<div style="font-size:clamp(17px,2vw,25px);line-height:1.2;color:{accent};'
            f'font-weight:750;margin-top:9px;white-space:nowrap;">{value}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

    st.markdown("### Indicadores de desempenho")
    kpi_values = [
        ("PATRIMÔNIO", f"{equity:,.2f} USDT", "#f3f4f6"),
        ("P&L REALIZADO", f"{realized:+,.2f} USDT", "#4ade80" if realized >= 0 else "#f87171"),
        ("WIN RATE", f"{win_rate:.1f}%" if total_closed else "—", "#d6b84a"),
        ("OPERAÇÕES ABERTAS", str(len(opened)), "#f3f4f6"),
        ("PROFIT FACTOR LÍQ.", f"{profit_factor:.2f}" if np.isfinite(profit_factor) else "∞", "#4ade80" if profit_factor >= 1 else "#f87171"),
    ]
    kpi_cols = st.columns(5, gap="small")
    for col, (label, value, accent) in zip(kpi_cols, kpi_values):
        with col:
            analytics_kpi(label, value, accent)

    st.caption(
        f"Capital inicial: {PAPER_INITIAL_CAPITAL:.2f} USDT  ·  "
        f"Risco-alvo: {PAPER_RISK_PCT*100:.1f}%  ·  "
        f"Exposição máxima/operação: {PAPER_MAX_EXPOSURE_PCT*100:.0f}%  ·  "
        f"Exposição aberta: {exposure:.2f} USDT  ·  Taxa estimada: {PAPER_FEE_RATE*100:.2f}% por lado"
    )

    secondary_values = [
        ("ENCERRADAS", str(total_closed), "#f3f4f6"),
        ("EXPECTÂNCIA", f"{expectancy:+.3f} USDT" if total_closed else "—", "#4ade80" if expectancy >= 0 else "#f87171"),
        ("VITÓRIAS / DERROTAS", f"{wins} / {losses}", "#d6b84a"),
        ("DRAWDOWN MÁX.", f"{max_drawdown:.2f}%" if total_closed else "—", "#f87171"),
        ("RETORNO MÉDIO (R)", f"{average_r:+.2f}R" if total_closed else "—", "#4ade80" if average_r >= 0 else "#f87171"),
    ]
    secondary_cols = st.columns(5, gap="small")
    for col, (label, value, accent) in zip(secondary_cols, secondary_values):
        with col:
            analytics_kpi(label, value, accent)

    def style_analytics_table(frame, numeric_formats=None):
        styled = frame.style.set_properties(**{
            "background-color": "#111318",
            "color": "#e5e7eb",
            "border-color": "#30343d",
            "font-size": "12px",
            "padding": "7px 9px",
        }).set_table_styles([
            {"selector": "th", "props": [
                ("background-color", "#20242c"), ("color", "#d6b84a"),
                ("font-weight", "700"), ("border-color", "#343a46"),
                ("font-size", "10px"), ("text-transform", "uppercase"),
            ]},
            {"selector": "tbody tr:nth-child(even) td", "props": [
                ("background-color", "#191c22"),
            ]},
            {"selector": "tbody tr:hover td", "props": [
                ("background-color", "#252a33"),
            ]},
            {"selector": "td", "props": [("border-color", "#292d35")]},
        ])
        if numeric_formats:
            styled = styled.format(numeric_formats, na_rep="—")

        pnl_columns = [col for col in ["P&L BRUTO", "P&L LÍQ."] if col in frame.columns]
        if pnl_columns:
            def pnl_color(value):
                try:
                    amount = float(value)
                except (TypeError, ValueError):
                    return "color: #9ca3af;"
                if amount > 0:
                    return "color: #4ade80; font-weight: 700;"
                if amount < 0:
                    return "color: #f87171; font-weight: 700;"
                return "color: #d1d5db;"
            styled = styled.map(pnl_color, subset=pnl_columns)

        return styled

    def format_price(value):
        try:
            price = float(value)
        except (TypeError, ValueError):
            return "—"
        if not np.isfinite(price):
            return "—"
        decimals = 2 if abs(price) >= 100 else (3 if abs(price) >= 1 else 5)
        return f"{price:,.{decimals}f}"

    if not trades.empty:
        display = trades.copy()
        for col in ("opened_at", "closed_at"):
            if col in display:
                display[col] = pd.to_datetime(
                    display[col], utc=True, errors="coerce"
                ).dt.tz_convert(BR_TZ).dt.strftime("%d/%m %H:%M")

        display = display.rename(columns={
            "exchange": "CORRETORA", "symbol": "ATIVO", "timeframe": "TF",
            "direction": "DIREÇÃO", "status": "STATUS", "opened_at": "ABERTURA",
            "entry_price": "ENTRADA", "stop_loss": "STOP", "take_profit": "ALVO",
            "quantity": "QTD", "notional_usdt": "EXPOSIÇÃO",
            "risk_amount": "RISCO", "exit_price": "SAÍDA",
            "exit_reason": "MOTIVO", "closed_at": "FECHAMENTO",
            "gross_pnl": "P&L BRUTO", "fees_usdt": "TAXAS",
            "net_pnl": "P&L LÍQ.", "signal_score": "SCORE",
        })
        st.markdown("### Operações em andamento")
        if opened.empty:
            st.info("Nenhuma operação simulada aberta.")
        else:
            open_cols = ["CORRETORA", "ATIVO", "TF", "DIREÇÃO", "STATUS", "ABERTURA",
                         "ENTRADA", "STOP", "ALVO", "EXPOSIÇÃO", "RISCO", "SCORE"]
            open_table = display[display["STATUS"] == "OPEN"][open_cols].copy()
            st.table(
                style_analytics_table(open_table, {
                    "ENTRADA": format_price, "STOP": format_price, "ALVO": format_price,
                    "EXPOSIÇÃO": "{:.2f}", "RISCO": "{:.3f}", "SCORE": "{:.0f}",
                })
            )

        with st.expander(f"Histórico de operações encerradas · {len(closed)} registros", expanded=False):
            if closed.empty:
                st.info("Ainda não existem operações simuladas encerradas.")
            else:
                closed_cols = ["CORRETORA", "ATIVO", "TF", "DIREÇÃO", "ABERTURA",
                               "ENTRADA", "SAÍDA", "MOTIVO", "P&L BRUTO", "TAXAS",
                               "P&L LÍQ.", "FECHAMENTO", "SCORE"]
                closed_table = display[display["STATUS"] == "CLOSED"][closed_cols].copy()
                st.table(
                    style_analytics_table(closed_table, {
                        "ENTRADA": format_price, "SAÍDA": format_price,
                        "P&L BRUTO": "{:+.4f}", "TAXAS": "{:.4f}",
                        "P&L LÍQ.": "{:+.4f}", "SCORE": "{:.0f}",
                    })
                )
            # Base analítica: somente operações com quantidade e exposição válidas.
            chart_data = closed.copy()
            chart_data["net_pnl"] = pd.to_numeric(chart_data["net_pnl"], errors="coerce")
            chart_data["quantity"] = pd.to_numeric(chart_data["quantity"], errors="coerce")
            chart_data["notional_usdt"] = pd.to_numeric(chart_data["notional_usdt"], errors="coerce")
            chart_data["closed_at"] = pd.to_datetime(chart_data["closed_at"], utc=True, errors="coerce")
            chart_data = chart_data[
                (chart_data["quantity"] > 0)
                & (chart_data["notional_usdt"] > 0)
                & chart_data["net_pnl"].notna()
                & chart_data["closed_at"].notna()
            ].copy()

            st.markdown("### Análise gráfica")
            if chart_data.empty:
                st.info("Ainda não há operações válidas suficientes para montar os gráficos.")
            else:
                filter_col1, filter_col2 = st.columns(2)
                exchanges = ["Todas"] + sorted(chart_data["exchange"].dropna().astype(str).unique().tolist())
                timeframes = ["Todos"] + sorted(chart_data["timeframe"].dropna().astype(str).unique().tolist())
                with filter_col1:
                    selected_exchange = st.selectbox(
                        "Corretora para análise", exchanges,
                        index=exchanges.index("Hyperliquid") if "Hyperliquid" in exchanges else 0,
                        key="analytics_exchange_filter",
                    )
                with filter_col2:
                    selected_timeframe = st.selectbox(
                        "Timeframe para análise", timeframes,
                        index=0,
                        key="analytics_timeframe_filter",
                    )

                analysis_data = chart_data.copy()
                if selected_exchange != "Todas":
                    analysis_data = analysis_data[analysis_data["exchange"] == selected_exchange]
                if selected_timeframe != "Todos":
                    analysis_data = analysis_data[analysis_data["timeframe"] == selected_timeframe]
                analysis_data = analysis_data.sort_values("closed_at").copy()

                st.caption(
                    f"Recorte: {selected_exchange} · {selected_timeframe} · "
                    f"{len(analysis_data)} operações válidas encerradas. "
                    "Registros com quantidade ou exposição zerada são excluídos dos gráficos. "
                    "A curva de patrimônio é reconstruída usando o capital inicial configurado "
                    "e o P&L líquido deste recorte; não representa saldo de carteira externa."
                )

                if analysis_data.empty:
                    st.info("Não há operações válidas para essa combinação de filtros.")
                else:
                    analysis_data["net_pnl"] = analysis_data["net_pnl"].astype(float)
                    analysis_data["pnl_cumulative"] = analysis_data["net_pnl"].cumsum()
                    analysis_data["equity_curve"] = PAPER_INITIAL_CAPITAL + analysis_data["pnl_cumulative"]
                    analysis_data["closed_at_local"] = (
                        analysis_data["closed_at"].dt.tz_convert(BR_TZ).dt.tz_localize(None)
                    )

                    chart_left, chart_right = st.columns(2, gap="medium")

                    with chart_left:
                        equity_fig = go.Figure()
                        equity_fig.add_trace(go.Scatter(
                            x=analysis_data["closed_at_local"],
                            y=analysis_data["equity_curve"],
                            mode="lines+markers",
                            name="Patrimônio",
                            line={"color": "#D6B84A", "width": 2.5},
                            marker={"size": 5, "color": "#D6B84A"},
                            hovertemplate="%{x|%d/%m/%Y %H:%M}<br>Patrimônio: %{y:.4f} USDT<extra></extra>",
                        ))
                        equity_fig.add_hline(
                            y=PAPER_INITIAL_CAPITAL,
                            line_dash="dot",
                            line_color="#777777",
                            annotation_text="Capital inicial",
                        )
                        equity_fig.update_layout(
                            title="Evolução do patrimônio",
                            template="plotly_dark",
                            paper_bgcolor="#090909",
                            plot_bgcolor="#111318",
                            font={"color": "#E5E7EB"},
                            xaxis_title="Fechamento",
                            yaxis_title="USDT",
                            height=330,
                            margin={"l": 12, "r": 12, "t": 48, "b": 38},
                            hovermode="x unified",
                        )
                        st.plotly_chart(equity_fig, use_container_width=True)

                    with chart_right:
                        pnl_fig = go.Figure()
                        pnl_fig.add_trace(go.Scatter(
                            x=analysis_data["closed_at_local"],
                            y=analysis_data["pnl_cumulative"],
                            mode="lines+markers",
                            name="P&L acumulado",
                            line={"color": "#4ade80", "width": 2.5},
                            marker={"size": 5},
                            fill="tozeroy",
                            fillcolor="rgba(74,222,128,0.08)",
                            hovertemplate="%{x|%d/%m/%Y %H:%M}<br>P&L: %{y:+.4f} USDT<extra></extra>",
                        ))
                        pnl_fig.add_hline(y=0, line_dash="dot", line_color="#888888")
                        pnl_fig.update_layout(
                            title="P&L líquido acumulado",
                            template="plotly_dark",
                            paper_bgcolor="#090909",
                            plot_bgcolor="#111318",
                            font={"color": "#E5E7EB"},
                            xaxis_title="Fechamento",
                            yaxis_title="USDT",
                            height=330,
                            margin={"l": 12, "r": 12, "t": 48, "b": 38},
                            hovermode="x unified",
                        )
                        st.plotly_chart(pnl_fig, use_container_width=True)

                    asset_stats = (
                        analysis_data.groupby("symbol", as_index=False)
                        .agg(total_pnl=("net_pnl", "sum"), operations=("net_pnl", "count"))
                        .sort_values("total_pnl", ascending=True)
                    )
                    direction_stats = (
                        analysis_data.groupby("direction", as_index=False)
                        .agg(
                            total_pnl=("net_pnl", "sum"),
                            operations=("net_pnl", "count"),
                            wins=("net_pnl", lambda values: int((values > 0).sum())),
                        )
                    )
                    direction_stats["win_rate"] = (
                        direction_stats["wins"] / direction_stats["operations"] * 100
                    )

                    chart_left2, chart_right2 = st.columns(2, gap="medium")
                    with chart_left2:
                        asset_fig = go.Figure()
                        asset_colors = [
                            "#4ade80" if value >= 0 else "#f87171"
                            for value in asset_stats["total_pnl"]
                        ]
                        asset_fig.add_trace(go.Bar(
                            x=asset_stats["total_pnl"],
                            y=asset_stats["symbol"],
                            orientation="h",
                            marker={"color": asset_colors},
                            customdata=asset_stats[["operations"]],
                            hovertemplate="%{y}<br>P&L: %{x:+.4f} USDT<br>Operações: %{customdata[0]}<extra></extra>",
                        ))
                        asset_fig.add_vline(x=0, line_color="#888888", line_dash="dot")
                        asset_fig.update_layout(
                            title="Resultado líquido por ativo",
                            template="plotly_dark",
                            paper_bgcolor="#090909",
                            plot_bgcolor="#111318",
                            font={"color": "#E5E7EB"},
                            xaxis_title="P&L líquido (USDT)",
                            yaxis_title="",
                            height=330,
                            margin={"l": 12, "r": 12, "t": 48, "b": 38},
                        )
                        st.plotly_chart(asset_fig, use_container_width=True)

                    with chart_right2:
                        direction_view = direction_stats.set_index("direction").reindex(
                            ["LONG", "SHORT"], fill_value=0
                        ).reset_index()
                        direction_colors = [
                            "#4ade80" if direction == "LONG" else "#f87171"
                            for direction in direction_view["direction"]
                        ]
                        direction_fig = go.Figure()
                        direction_fig.add_trace(go.Bar(
                            x=direction_view["total_pnl"],
                            y=direction_view["direction"],
                            orientation="h",
                            marker={"color": direction_colors, "cornerradius": 5},
                            text=[
                                f'{pnl:+.3f} USDT  ·  {int(ops)} ops  ·  {rate:.1f}% win'
                                for pnl, ops, rate in zip(
                                    direction_view["total_pnl"],
                                    direction_view["operations"],
                                    direction_view["win_rate"],
                                )
                            ],
                            textposition="auto",
                            insidetextanchor="middle",
                            customdata=direction_view[["operations", "win_rate"]],
                            hovertemplate=(
                                "%{y}<br>P&L: %{x:+.4f} USDT"
                                "<br>Operações: %{customdata[0]}"
                                "<br>Win rate: %{customdata[1]:.1f}%<extra></extra>"
                            ),
                        ))
                        direction_fig.add_vline(x=0, line_color="#888888", line_dash="dot")
                        direction_fig.update_layout(
                            title="Resultado por direção",
                            template="plotly_dark",
                            paper_bgcolor="#090909",
                            plot_bgcolor="#111318",
                            font={"color": "#E5E7EB"},
                            xaxis_title="P&L líquido (USDT)",
                            yaxis_title="",
                            yaxis={"categoryorder": "array", "categoryarray": ["LONG", "SHORT"]},
                            height=330,
                            margin={"l": 55, "r": 18, "t": 48, "b": 38},
                            showlegend=False,
                        )
                        st.plotly_chart(direction_fig, use_container_width=True)
    else:
        st.info("Aguardando os primeiros sinais LONG/SHORT confirmados para iniciar as simulações.")

def get_recent_closed_candles(exchange, symbol, timeframe, bars):
    """Carrega candles fechados para análise multi-timeframe."""
    now_ms = int(time.time() * 1000)
    return get_chart_candles(
        exchange, symbol, chart_timeframe=timeframe,
        anchor_ms=now_ms, bars_before=bars, bars_after=0,
    )


def analyze_momentum_continuation(market, context_4h, context_1h, trigger_15m, trigger_5m):
    """
    Motor de scalping 5M independente do Pullback principal.
    Três gatilhos: continuação após retração EMA 9/21, rompimento curto
    e reclaim da EMA 9/21. Os timeframes maiores são contexto, não
    pré-requisito absoluto para cada entrada.
    """
    result = {
        "momentum_status": "SEM SETUP",
        "momentum_direction": "—",
        "momentum_score": 0,
        "momentum_setup_type": "—",
        "momentum_reason": "Aguardando gatilho fechado de 5M.",
        "momentum_entry": np.nan,
        "momentum_stop_loss": np.nan,
        "momentum_take_profit": np.nan,
        "momentum_candle_timestamp": np.nan,
        "momentum_breakout_level": np.nan,
        "momentum_rvol_5m": np.nan,
        "momentum_adx_5m": np.nan,
        "momentum_context_1h": "LATERAL",
    }
    if market["exchange"] != "Hyperliquid" or min(len(context_4h), len(context_1h), len(trigger_15m), len(trigger_5m)) < 205:
        result["momentum_reason"] = "Histórico insuficiente para avaliar o setup 5M."
        return result

    macro = context_4h.iloc[-1]
    confirm = context_1h.iloc[-1]
    last15 = trigger_15m.iloc[-1]
    last5 = trigger_5m.iloc[-1]
    prev5 = trigger_5m.iloc[-2]
    recent5 = trigger_5m.iloc[-9:-1]
    prior_breakout = trigger_5m.iloc[-13:-1]

    def state(row, require_ema200=False):
        up = bool(row["ema_9"] > row["ema_21"] and row["close"] > row["ema_50"])
        down = bool(row["ema_9"] < row["ema_21"] and row["close"] < row["ema_50"])
        if require_ema200:
            up = up and bool(row["ema_50"] > row["ema_200"] and row["close"] > row["ema_200"])
            down = down and bool(row["ema_50"] < row["ema_200"] and row["close"] < row["ema_200"])
        return up, down

    bull4, bear4 = state(macro, True)
    bull1, bear1 = state(confirm, True)
    bull15, bear15 = state(last15)
    bull5, bear5 = state(last5)

    entry = float(last5["close"])
    open5 = float(last5["open"])
    high5 = float(last5["high"])
    low5 = float(last5["low"])
    atr5 = float(last5["atr"])
    rsi5 = float(last5["rsi"])
    adx5 = float(last5["adx"])
    rvol5 = float(last5["rvol"]) if pd.notna(last5["rvol"]) else 0.0
    plus5 = float(last5["plus_di"])
    minus5 = float(last5["minus_di"])
    ema9 = float(last5["ema_9"])
    ema21 = float(last5["ema_21"])
    prev_ema9 = float(prev5["ema_9"])
    prev_ema21 = float(prev5["ema_21"])
    candle_range = max(0.0, high5 - low5)
    range_atr = candle_range / atr5 if atr5 > 0 else np.inf
    ema9_distance = abs(entry - ema9) / atr5 if atr5 > 0 else np.inf
    ema21_distance = abs(entry - ema21) / atr5 if atr5 > 0 else np.inf
    bullish_candle = entry > open5
    bearish_candle = entry < open5

    # Gatilho 1 — retração curta em EMA 9/21 e retomada na direção do fluxo.
    touched_long = bool((
        (recent5["low"] <= recent5["ema_9"] + 0.30 * atr5)
        | (recent5["low"] <= recent5["ema_21"] + 0.20 * atr5)
    ).any())
    touched_short = bool((
        (recent5["high"] >= recent5["ema_9"] - 0.30 * atr5)
        | (recent5["high"] >= recent5["ema_21"] - 0.20 * atr5)
    ).any())
    pullback_long = bool(
        touched_long and entry > ema9 and bullish_candle
        and ema9 >= ema21 and (plus5 > minus5 or rsi5 >= 56)
    )
    pullback_short = bool(
        touched_short and entry < ema9 and bearish_candle
        and ema9 <= ema21 and (minus5 > plus5 or rsi5 <= 44)
    )

    # Gatilho 2 — rompimento de microestrutura de 12 candles fechados.
    micro_high = float(prior_breakout["high"].max())
    micro_low = float(prior_breakout["low"].min())
    breakout_long = bool(
        entry > micro_high and entry > ema9 and bullish_candle
        and (plus5 > minus5 or rsi5 >= 57)
    )
    breakout_short = bool(
        entry < micro_low and entry < ema9 and bearish_candle
        and (minus5 > plus5 or rsi5 <= 43)
    )

    # Gatilho 3 — reclaim/perda da EMA 9 após cruzar ou recuperar EMA 21.
    reclaim_long = bool(
        float(prev5["close"]) <= prev_ema9
        and entry > ema9 and entry > ema21 and bullish_candle
        and rsi5 >= 49 and (plus5 > minus5 or rsi5 >= 57)
    )
    reclaim_short = bool(
        float(prev5["close"]) >= prev_ema9
        and entry < ema9 and entry < ema21 and bearish_candle
        and rsi5 <= 51 and (minus5 > plus5 or rsi5 <= 43)
    )

    long_setups = [
        (pullback_long, "PULLBACK EMA 9/21"),
        (breakout_long, "ROMPIMENTO MICRO 5M"),
        (reclaim_long, "RECLAIM EMA 9/21"),
    ]
    short_setups = [
        (pullback_short, "PULLBACK EMA 9/21"),
        (breakout_short, "ROMPIMENTO MICRO 5M"),
        (reclaim_short, "PERDA EMA 9/21"),
    ]
    long_setup = next((name for passed, name in long_setups if passed), None)
    short_setup = next((name for passed, name in short_setups if passed), None)

    def score(direction):
        is_long = direction == "LONG"
        setup = long_setup if is_long else short_setup
        aligned5 = bull5 if is_long else bear5
        aligned15 = bull15 if is_long else bear15
        aligned1 = bull1 if is_long else bear1
        aligned4 = bull4 if is_long else bear4
        directional = plus5 > minus5 if is_long else minus5 > plus5
        rsi_ok = 46 <= rsi5 <= 76 if is_long else 24 <= rsi5 <= 54
        return (
            (38 if setup == "PULLBACK EMA 9/21" else 0)
            + (40 if setup and "ROMPIMENTO" in setup else 0)
            + (36 if setup in ("RECLAIM EMA 9/21", "PERDA EMA 9/21") else 0)
            + (15 if aligned5 else 0)
            + (10 if aligned15 else 0)
            + (8 if aligned1 else 0)
            + (4 if aligned4 else 0)
            + (8 if directional else 0)
            + (5 if adx5 >= 12 else 0)
            + (5 if rvol5 >= 0.45 else 0)
            + (7 if rsi_ok else 0)
        )

    score_long = score("LONG")
    score_short = score("SHORT")
    if long_setup and (not short_setup or score_long >= score_short):
        direction, setup_type, signal_score = "LONG", long_setup, score_long
    elif short_setup:
        direction, setup_type, signal_score = "SHORT", short_setup, score_short
    else:
        # Exibe aproximações para diagnóstico sem abrir Paper Trade.
        near_long = bull5 and min(ema9_distance, ema21_distance) <= 0.45 and entry >= ema21
        near_short = bear5 and min(ema9_distance, ema21_distance) <= 0.45 and entry <= ema21
        if near_long or near_short:
            result["momentum_status"] = "MONITORAR"
            result["momentum_direction"] = "LONG" if near_long else "SHORT"
            result["momentum_score"] = max(score_long, score_short)
            result["momentum_reason"] = "Preço próximo das EMAs 9/21; aguardando candle de retomada 5M."
        result["momentum_adx_5m"] = adx5
        result["momentum_rvol_5m"] = rvol5
        result["momentum_context_1h"] = "ALTA" if bull1 else ("BAIXA" if bear1 else "LATERAL")
        return result

    opposite_macro = (bear4 and bear1) if direction == "LONG" else (bull4 and bull1)
    aligned5 = bull5 if direction == "LONG" else bear5
    aligned15 = bull15 if direction == "LONG" else bear15
    directional = plus5 > minus5 if direction == "LONG" else minus5 > plus5
    not_chasing = bool(range_atr <= 2.20 and ema9_distance <= 1.60 and ema21_distance <= 2.00)

    # Stop curto pela estrutura recente do próprio 5M; alvo de scalping em 1,3R.
    structure = trigger_5m.tail(8)
    if direction == "LONG":
        stop = float(structure["low"].min()) - 0.15 * atr5
        stop_side_ok = stop < entry
    else:
        stop = float(structure["high"].max()) + 0.15 * atr5
        stop_side_ok = stop > entry
    risk_distance = abs(entry - stop)
    risk_atr = risk_distance / atr5 if atr5 > 0 else np.inf
    target = entry + 1.30 * risk_distance if direction == "LONG" else entry - 1.30 * risk_distance
    target_valid = target > 0 and np.isfinite(target)
    blockers = []
    if opposite_macro:
        blockers.append("4H e 1H fortemente contrários")
    if not not_chasing:
        blockers.append("Preço esticado no candle 5M")
    if not (0.35 <= risk_atr <= 2.80):
        blockers.append("Stop 5M fora da faixa de 0,35 a 2,80 ATR")
    if not stop_side_ok or not target_valid:
        blockers.append("Níveis de stop/alvo inválidos")
    if signal_score < 58:
        blockers.append("Confluência abaixo do score mínimo 58")
    if not directional and not (direction == "LONG" and rsi5 >= 58) and not (direction == "SHORT" and rsi5 <= 42):
        blockers.append("Fluxo DI ainda não confirmou a direção")

    result.update({
        "momentum_direction": direction,
        "momentum_score": int(signal_score),
        "momentum_setup_type": setup_type,
        "momentum_entry": entry,
        "momentum_stop_loss": stop,
        "momentum_take_profit": target,
        "momentum_candle_timestamp": int(last5["timestamp"]),
        "momentum_breakout_level": micro_high if direction == "LONG" else micro_low,
        "momentum_rvol_5m": rvol5,
        "momentum_adx_5m": adx5,
        "momentum_context_1h": "ALTA" if bull1 else ("BAIXA" if bear1 else "LATERAL"),
        "momentum_reason": "; ".join(blockers) if blockers else (
            f"{setup_type} confirmado no candle fechado 5M."
        ),
        "momentum_status": "CONFIRMADO" if not blockers else "MONITORAR",
    })
    return result

def analyze_market(market):
    # Multi-timeframe: 4H (macro), 1H (confirmação), 15M (setup e gatilho).
    context_4h = add_indicators(get_recent_closed_candles(
        market["exchange"], market["symbol"], "4h", 260
    ))
    context_1h = add_indicators(get_recent_closed_candles(
        market["exchange"], market["symbol"], "1h", 260
    ))
    trigger = add_indicators(get_recent_closed_candles(
        market["exchange"], market["symbol"], "15m", 260
    ))
    if min(len(context_4h), len(context_1h), len(trigger)) < 205:
        raise ValueError("Histórico insuficiente para análise 4H + 1H + 15M.")

    macro = context_4h.iloc[-1]
    confirm = context_1h.iloc[-1]
    last = trigger.iloc[-1]
    prev = trigger.iloc[-2]

    price = float(last["close"])
    atr = float(last["atr"])
    atr_ref = float(prev["atr"]) if pd.notna(prev["atr"]) else atr
    rsi = float(last["rsi"])
    adx = float(last["adx"])
    rvol = float(last["rvol"]) if pd.notna(last["rvol"]) else 0.0
    plus_di = float(last["plus_di"])
    minus_di = float(last["minus_di"])

    def trend_state(row, require_ema200=False):
        bullish = bool(row["ema_9"] > row["ema_21"] and row["close"] > row["ema_50"])
        bearish = bool(row["ema_9"] < row["ema_21"] and row["close"] < row["ema_50"])
        if require_ema200:
            bullish = bullish and bool(row["ema_50"] > row["ema_200"] and row["close"] > row["ema_200"])
            bearish = bearish and bool(row["ema_50"] < row["ema_200"] and row["close"] < row["ema_200"])
        return bullish, bearish

    # EMA 200 passa a validar a tendência macro (4H e 1H).
    # O 15M continua responsável pelo setup e gatilho de entrada.
    bull_4h, bear_4h = trend_state(macro, require_ema200=True)
    bull_1h, bear_1h = trend_state(confirm, require_ema200=True)
    bull_15m, bear_15m = trend_state(last)

    ema9 = float(last["ema_9"])
    ema21 = float(last["ema_21"])
    prev_ema9 = float(prev["ema_9"])
    prev_ema21 = float(prev["ema_21"])

    long_pullback_touch = (
        float(last["low"]) <= ema9 + 0.15 * atr_ref
        or float(last["low"]) <= ema21 + 0.20 * atr_ref
        or float(prev["low"]) <= prev_ema9 + 0.15 * atr_ref
        or float(prev["low"]) <= prev_ema21 + 0.20 * atr_ref
    )
    short_pullback_touch = (
        float(last["high"]) >= ema9 - 0.15 * atr_ref
        or float(last["high"]) >= ema21 - 0.20 * atr_ref
        or float(prev["high"]) >= prev_ema9 - 0.15 * atr_ref
        or float(prev["high"]) >= prev_ema21 - 0.20 * atr_ref
    )

    candle_range = max(0.0, float(last["high"]) - float(last["low"]))
    candle_range_atr = candle_range / atr_ref if atr_ref > 0 else np.inf
    ema9_distance_atr = abs(price - ema9) / atr_ref if atr_ref > 0 else np.inf
    ema21_distance_atr = abs(price - ema21) / atr_ref if atr_ref > 0 else np.inf
    candle_position = (
        (price - float(last["low"])) / candle_range
        if candle_range > 0 else 0.5
    )
    bullish_close = (
        price > float(last["open"]) and price > ema9 and candle_position >= 0.68
    )
    bearish_close = (
        price < float(last["open"]) and price < ema9 and candle_position <= 0.32
    )
    not_chasing = (
        candle_range_atr <= 1.60
        and ema9_distance_atr <= 0.85
        and ema21_distance_atr <= 1.35
    )

    # O gatilho precisa de força e fluxo direcional, não apenas alinhamento de EMAs.
    trend_strength = adx >= 18
    long_directional = plus_di > minus_di
    short_directional = minus_di > plus_di
    long_momentum = 50 <= rsi <= 68
    short_momentum = 32 <= rsi <= 50
    volume_ok = rvol >= 0.75

    long_trigger = bool(
        long_pullback_touch and bullish_close and not_chasing
        and trend_strength and long_directional
    )
    short_trigger = bool(
        short_pullback_touch and bearish_close and not_chasing
        and trend_strength and short_directional
    )

    # Pontuação graduada: 4H=30, 1H=25, contexto 15M=15,
    # gatilho 15M=15, momentum=5, ADX=4, RVOL=3, DI=3.
    score_long = (
        (30 if bull_4h else 0)
        + (25 if bull_1h else 0)
        + (15 if bull_15m else 0)
        + (15 if long_trigger else 0)
        + (5 if long_momentum else 0)
        + (4 if trend_strength else 0)
        + (3 if volume_ok else 0)
        + (3 if long_directional else 0)
    )
    score_short = (
        (30 if bear_4h else 0)
        + (25 if bear_1h else 0)
        + (15 if bear_15m else 0)
        + (15 if short_trigger else 0)
        + (5 if short_momentum else 0)
        + (4 if trend_strength else 0)
        + (3 if volume_ok else 0)
        + (3 if short_directional else 0)
    )

    # O gatilho 15M, tendência macro, força e DI precisam estar alinhados.
    # Score mínimo de 75 reduz aprovações baseadas apenas em confluência parcial.
    long_confirmed = long_trigger and bull_4h and bull_1h and score_long >= 75
    short_confirmed = short_trigger and bear_4h and bear_1h and score_short >= 75

    signal = "AGUARDAR"
    direction_score = max(score_long, score_short)
    setup_type = "SEM SETUP"
    if long_confirmed and score_long > score_short:
        signal, direction_score = "LONG", score_long
        setup_type = "CONFLUÊNCIA MTF + PULLBACK"
    elif short_confirmed and score_short > score_long:
        signal, direction_score = "SHORT", score_short
        setup_type = "CONFLUÊNCIA MTF + PULLBACK"

    opportunity = "SEM SINAL"
    if signal in ("LONG", "SHORT"):
        opportunity = "CONFIRMADO"
    elif not not_chasing and direction_score >= 45:
        opportunity = "BLOQUEADO — ENTRADA ESTICADA"
        setup_type = "ANTI-FOMO"
    elif direction_score >= 45:
        opportunity = "EM FORMAÇÃO"

    # Filtro de espaço até a próxima estrutura contrária.
    # Usa pivôs 15M confirmados (duas velas à esquerda e à direita),
    # evitando considerar como pivô a própria vela de sinal ainda em formação.
    recent = trigger.tail(60).reset_index(drop=True)
    pivot_highs, pivot_lows = [], []
    for i in range(2, len(recent) - 2):
        left_highs = recent["high"].iloc[i - 2:i]
        right_highs = recent["high"].iloc[i + 1:i + 3]
        left_lows = recent["low"].iloc[i - 2:i]
        right_lows = recent["low"].iloc[i + 1:i + 3]
        pivot_high = float(recent["high"].iloc[i])
        pivot_low = float(recent["low"].iloc[i])
        if pivot_high > float(left_highs.max()) and pivot_high >= float(right_highs.max()):
            if pivot_high > price:
                pivot_highs.append(pivot_high)
        if pivot_low < float(left_lows.min()) and pivot_low <= float(right_lows.min()):
            if pivot_low < price:
                pivot_lows.append(pivot_low)

    nearest_resistance = min(pivot_highs) if pivot_highs else np.nan
    nearest_support = max(pivot_lows) if pivot_lows else np.nan
    room_to_obstacle_atr = np.nan
    structure_room_ok = None
    stop_distance_ok = None

    # Stop estrutural no timeframe de entrada (15M):
    # usa extremos das últimas 12 velas fechadas, com buffer de 0,25 ATR.
    # O alvo mantém relação risco/retorno de 1:1,5 calculada sobre o stop real.
    entry = sl = tp = np.nan
    if signal in ("LONG", "SHORT") and atr > 0 and np.isfinite(atr):
        structure = trigger.tail(12)
        if len(structure) == 12:
            if signal == "LONG":
                structural_low = float(structure["low"].min())
                candidate_sl = structural_low - 0.25 * atr
                risk_distance = price - candidate_sl
                risk_atr = risk_distance / atr if atr > 0 else np.inf
                stop_distance_ok = bool(np.isfinite(candidate_sl) and 0.60 <= risk_atr <= 2.20)
                target_distance = 1.5 * risk_distance
                room_ok = (
                    not np.isfinite(nearest_resistance)
                    or (nearest_resistance - price) >= target_distance + 0.10 * atr
                )
                if np.isfinite(nearest_resistance):
                    room_to_obstacle_atr = (nearest_resistance - price) / atr
                structure_room_ok = bool(room_ok)
                if stop_distance_ok and room_ok:
                    entry = price
                    sl = candidate_sl
                    tp = entry + target_distance
                elif stop_distance_ok and not room_ok:
                    signal = "AGUARDAR"
                    opportunity = "BLOQUEADO — ESPAÇO INSUFICIENTE"
                    setup_type = "RESISTÊNCIA PRÓXIMA DO ALVO"
            elif signal == "SHORT":
                structural_high = float(structure["high"].max())
                candidate_sl = structural_high + 0.25 * atr
                risk_distance = candidate_sl - price
                risk_atr = risk_distance / atr if atr > 0 else np.inf
                stop_distance_ok = bool(np.isfinite(candidate_sl) and 0.60 <= risk_atr <= 2.20)
                target_distance = 1.5 * risk_distance
                room_ok = (
                    not np.isfinite(nearest_support)
                    or (price - nearest_support) >= target_distance + 0.10 * atr
                )
                if np.isfinite(nearest_support):
                    room_to_obstacle_atr = (price - nearest_support) / atr
                structure_room_ok = bool(room_ok)
                if stop_distance_ok and room_ok:
                    entry = price
                    sl = candidate_sl
                    tp = entry - target_distance
                elif stop_distance_ok and not room_ok:
                    signal = "AGUARDAR"
                    opportunity = "BLOQUEADO — ESPAÇO INSUFICIENTE"
                    setup_type = "SUPORTE PRÓXIMO DO ALVO"

    # Sem estrutura válida, não publicar um sinal confirmado com níveis inválidos.
    if signal in ("LONG", "SHORT") and not (
        np.isfinite(entry) and np.isfinite(sl) and np.isfinite(tp)
    ):
        signal = "AGUARDAR"
        opportunity = "EM FORMAÇÃO"
        setup_type = "STOP FORA DA FAIXA ATR OU ESTRUTURA INDISPONÍVEL"
        direction_score = max(score_long, score_short)

    # Diagnóstico da direção mais forte, mesmo quando ainda não existe entrada.
    diagnostic_direction = "LONG" if score_long >= score_short else "SHORT"
    if diagnostic_direction == "LONG":
        macro_aligned = bool(bull_4h and bull_1h)
        trend_15m_aligned = bool(bull_15m)
        pullback_ok = bool(long_pullback_touch)
        candle_ok = bool(bullish_close)
        directional_ok = bool(long_directional)
        momentum_ok = bool(long_momentum)
        opposite_obstacle = "resistência"
    else:
        macro_aligned = bool(bear_4h and bear_1h)
        trend_15m_aligned = bool(bear_15m)
        pullback_ok = bool(short_pullback_touch)
        candle_ok = bool(bearish_close)
        directional_ok = bool(short_directional)
        momentum_ok = bool(short_momentum)
        opposite_obstacle = "suporte"

    diagnostic_checks = [
        ("Confluência macro 4H + 1H", macro_aligned, "obrigatório"),
        ("Tendência 15M alinhada", trend_15m_aligned, "contexto"),
        ("Retração nas EMAs", pullback_ok, "obrigatório"),
        ("Fechamento do candle a favor", candle_ok, "obrigatório"),
        ("ADX >= 18", bool(trend_strength), "obrigatório"),
        ("DI na direção do sinal", directional_ok, "obrigatório"),
        ("Preço sem extensão excessiva", bool(not_chasing), "obrigatório"),
        ("RSI na faixa de momentum", momentum_ok, "pontuação"),
        ("RVOL >= 0,75x", bool(volume_ok), "pontuação"),
        ("Score >= 75", bool((score_long if diagnostic_direction == "LONG" else score_short) >= 75), "obrigatório"),
    ]
    if structure_room_ok is not None:
        diagnostic_checks.append((f"Espaço até {opposite_obstacle}", structure_room_ok, "obrigatório"))
    if stop_distance_ok is not None:
        diagnostic_checks.append(("Stop estrutural entre 0,60 e 2,20 ATR", stop_distance_ok, "obrigatório"))

    diagnostic_blockers = [
        name for name, passed, requirement in diagnostic_checks
        if requirement == "obrigatório" and not passed
    ]
    if signal == "AGUARDAR" and opportunity == "BLOQUEADO — ESPAÇO INSUFICIENTE":
        if not any(opposite_obstacle in item for item in diagnostic_blockers):
            diagnostic_blockers.append(f"Pouco espaço até {opposite_obstacle} para alcançar 1,5R")
    if signal == "AGUARDAR" and "STOP FORA" in setup_type:
        diagnostic_blockers.append("Stop estrutural fora da faixa ATR ou indisponível")
    if not diagnostic_blockers and signal == "AGUARDAR":
        diagnostic_blockers.append("Confluência parcial: aguardar novo candle fechado de 15M")

    trigger_5m = pd.DataFrame()
    try:
        trigger_5m = add_indicators(get_recent_closed_candles(
            market["exchange"], market["symbol"], "5m", 260
        ))
        momentum = analyze_momentum_continuation(market, context_4h, context_1h, trigger, trigger_5m)
    except Exception as momentum_error:
        momentum = {
            "momentum_status": "INDISPONÍVEL",
            "momentum_direction": "—",
            "momentum_score": 0,
            "momentum_setup_type": "—",
            "momentum_reason": f"Falha isolada no motor Momentum: {str(momentum_error)[:180]}",
            "momentum_entry": np.nan,
            "momentum_stop_loss": np.nan,
            "momentum_take_profit": np.nan,
            "momentum_candle_timestamp": np.nan,
            "momentum_breakout_level": np.nan,
            "momentum_rvol_5m": np.nan,
            "momentum_adx_5m": np.nan,
            "momentum_context_1h": "LATERAL",
        }

    # Camada antecipada de rejeição EMA 9/21 em 5M.
    # É apenas PRÉ-SINAL visual: nunca alimenta a lista de ordens Paper.
    early = {
        "early_signal_status": "SEM PRÉ-SINAL",
        "early_signal_direction": "—",
        "early_signal_score": 0,
        "early_signal_setup": "—",
        "early_signal_trigger": np.nan,
        "early_signal_invalidation": np.nan,
        "early_signal_reason": "Aguardando rejeição de EMA no candle fechado de 5M.",
        "early_signal_timestamp": np.nan,
    }
    if len(trigger_5m) >= 205:
        e5 = trigger_5m.iloc[-1]
        p5 = trigger_5m.iloc[-2]
        e_open = float(e5["open"])
        e_high = float(e5["high"])
        e_low = float(e5["low"])
        e_close = float(e5["close"])
        e_atr = float(e5["atr"])
        e_ema9 = float(e5["ema_9"])
        e_ema21 = float(e5["ema_21"])
        e_rsi = float(e5["rsi"])
        e_adx = float(e5["adx"])
        e_plus = float(e5["plus_di"])
        e_minus = float(e5["minus_di"])
        e_rvol = float(e5["rvol"]) if pd.notna(e5["rvol"]) else 0.0
        e_range = max(e_high - e_low, 0.0)
        upper_wick = e_high - max(e_open, e_close)
        lower_wick = min(e_open, e_close) - e_low
        upper_ratio = upper_wick / e_range if e_range > 0 else 0.0
        lower_ratio = lower_wick / e_range if e_range > 0 else 0.0
        prev_rsi = float(p5["rsi"])
        near_short_ema = (
            e_high >= e_ema9 - 0.25 * e_atr
            or e_high >= e_ema21 - 0.20 * e_atr
        ) if e_atr > 0 else False
        near_long_ema = (
            e_low <= e_ema9 + 0.25 * e_atr
            or e_low <= e_ema21 + 0.20 * e_atr
        ) if e_atr > 0 else False
        short_rejection = bool(
            near_short_ema and e_close < e_ema9
            and (e_close < e_open or upper_ratio >= 0.28)
            and e_close <= e_low + 0.58 * e_range
        )
        long_rejection = bool(
            near_long_ema and e_close > e_ema9
            and (e_close > e_open or lower_ratio >= 0.28)
            and e_close >= e_high - 0.58 * e_range
        )
        short_veto = bool(bull_4h and bull_1h)
        long_veto = bool(bear_4h and bear_1h)
        e_bear15 = bear_15m
        e_bull15 = bull_15m
        e_short_score = (
            (30 if short_rejection else 0)
            + (15 if e_close < e_ema9 and e_ema9 <= e_ema21 else 8 if e_close < e_ema9 else 0)
            + (10 if e_minus > e_plus else 0)
            + (10 if e_rsi <= 50 or e_rsi < prev_rsi else 0)
            + (10 if e_bear15 else 0)
            + (8 if bear_1h else 0)
            + (5 if bear_4h else 0)
            + (5 if e_adx >= 12 else 0)
            + (5 if e_rvol >= 0.45 else 0)
        )
        e_long_score = (
            (30 if long_rejection else 0)
            + (15 if e_close > e_ema9 and e_ema9 >= e_ema21 else 8 if e_close > e_ema9 else 0)
            + (10 if e_plus > e_minus else 0)
            + (10 if e_rsi >= 50 or e_rsi > prev_rsi else 0)
            + (10 if e_bull15 else 0)
            + (8 if bull_1h else 0)
            + (5 if bull_4h else 0)
            + (5 if e_adx >= 12 else 0)
            + (5 if e_rvol >= 0.45 else 0)
        )
        e_not_stretched = bool(
            e_atr > 0 and e_range <= 2.5 * e_atr
            and abs(e_close - e_ema9) <= 1.8 * e_atr
        )
        if short_rejection and not short_veto and e_not_stretched and e_short_score >= 55:
            early.update({
                "early_signal_status": "PRÉ-SINAL",
                "early_signal_direction": "SHORT",
                "early_signal_score": int(e_short_score),
                "early_signal_setup": "REJEIÇÃO EMA 9/21 · SHORT",
                "early_signal_trigger": e_low,
                "early_signal_invalidation": e_high + 0.15 * e_atr,
                "early_signal_reason": "Rejeição 5M em EMA 9/21; gatilho na perda da mínima do candle. Não é entrada confirmada.",
                "early_signal_timestamp": int(e5["timestamp"]),
            })
        elif long_rejection and not long_veto and e_not_stretched and e_long_score >= 55:
            early.update({
                "early_signal_status": "PRÉ-SINAL",
                "early_signal_direction": "LONG",
                "early_signal_score": int(e_long_score),
                "early_signal_setup": "REJEIÇÃO EMA 9/21 · LONG",
                "early_signal_trigger": e_high,
                "early_signal_invalidation": e_low - 0.15 * e_atr,
                "early_signal_reason": "Rejeição 5M em EMA 9/21; gatilho no rompimento da máxima do candle. Não é entrada confirmada.",
                "early_signal_timestamp": int(e5["timestamp"]),
            })

        # Segundo setup antecipado: continuação macro + rompimento de estrutura.
        # Não depende de toque/rejeição nas EMAs; procura o nível que o usuário
        # pode antecipar manualmente ao ler a tendência macro.
        structure5 = trigger_5m.iloc[-13:-1].copy()
        if len(structure5) >= 8 and e_atr > 0:
            structure_low = float(structure5["low"].min())
            structure_high = float(structure5["high"].max())
            bearish_macro = bool((bear_4h or bear_1h) and not (bull_4h and bull_1h))
            bullish_macro = bool((bull_4h or bull_1h) and not (bear_4h and bear_1h))
            short_structure_distance = (e_close - structure_low) / e_atr
            long_structure_distance = (structure_high - e_close) / e_atr
            short_structure_triggered = bool(
                e_close < structure_low and abs(short_structure_distance) <= 0.45
            )
            long_structure_triggered = bool(
                e_close > structure_high and abs(long_structure_distance) <= 0.45
            )
            short_structure_near = bool(
                0 <= short_structure_distance <= 1.25
            )
            long_structure_near = bool(
                0 <= long_structure_distance <= 1.25
            )
            short_structure_score = (
                (24 if bear_4h else 0)
                + (20 if bear_1h else 0)
                + (12 if bear_15m else 0)
                + (12 if e_ema9 < e_ema21 else 0)
                + (8 if e_close < e_ema21 else 0)
                + (8 if e_minus > e_plus else 0)
                + (6 if e_rsi < 50 else 0)
                + (5 if e_adx >= 12 else 0)
                + (5 if e_rvol >= 0.45 else 0)
            )
            long_structure_score = (
                (24 if bull_4h else 0)
                + (20 if bull_1h else 0)
                + (12 if bull_15m else 0)
                + (12 if e_ema9 > e_ema21 else 0)
                + (8 if e_close > e_ema21 else 0)
                + (8 if e_plus > e_minus else 0)
                + (6 if e_rsi > 50 else 0)
                + (5 if e_adx >= 12 else 0)
                + (5 if e_rvol >= 0.45 else 0)
            )
            if (
                bearish_macro and not short_veto
                and (short_structure_near or short_structure_triggered)
                and short_structure_score >= 55
                and short_structure_score > int(early.get("early_signal_score", 0))
            ):
                early.update({
                    "early_signal_status": "GATILHO ATIVADO" if short_structure_triggered else "PRÉ-SINAL",
                    "early_signal_direction": "SHORT",
                    "early_signal_score": int(short_structure_score),
                    "early_signal_setup": "CONTINUAÇÃO MACRO · ROMPIMENTO 5M · SHORT",
                    "early_signal_trigger": structure_low,
                    "early_signal_invalidation": structure_high + 0.15 * e_atr,
                    "early_signal_reason": (
                        "Preço perdeu o suporte estrutural de 5M alinhado à tendência macro. "
                        "Gatilho já atravessado; avaliar distância/risco antes de qualquer entrada."
                        if short_structure_triggered else
                        "Tendência macro baixista com suporte 5M próximo. Gatilho antecipado na perda do suporte; não é entrada confirmada."
                    ),
                    "early_signal_timestamp": int(e5["timestamp"]),
                })
            elif (
                bullish_macro and not long_veto
                and (long_structure_near or long_structure_triggered)
                and long_structure_score >= 55
                and long_structure_score > int(early.get("early_signal_score", 0))
            ):
                early.update({
                    "early_signal_status": "GATILHO ATIVADO" if long_structure_triggered else "PRÉ-SINAL",
                    "early_signal_direction": "LONG",
                    "early_signal_score": int(long_structure_score),
                    "early_signal_setup": "CONTINUAÇÃO MACRO · ROMPIMENTO 5M · LONG",
                    "early_signal_trigger": structure_high,
                    "early_signal_invalidation": structure_low - 0.15 * e_atr,
                    "early_signal_reason": (
                        "Preço rompeu a resistência estrutural de 5M alinhada à tendência macro. "
                        "Gatilho já atravessado; avaliar distância/risco antes de qualquer entrada."
                        if long_structure_triggered else
                        "Tendência macro altista com resistência 5M próxima. Gatilho antecipado no rompimento da resistência; não é entrada confirmada."
                    ),
                    "early_signal_timestamp": int(e5["timestamp"]),
                })

    if signal == "AGUARDAR" and early["early_signal_status"] in ("PRÉ-SINAL", "GATILHO ATIVADO"):
        opportunity = early["early_signal_status"]
        setup_type = early["early_signal_setup"]
        direction_score = max(direction_score, early["early_signal_score"])

    # Confirmação tática unificada: rejeição 5M fechada já pode ser operacional
    # quando contexto, stop, alvo e distância de risco são válidos.
    # Continuação estrutural só entra quando o rompimento foi efetivamente ativado.
    paper_timeframe = TIMEFRAME
    paper_candle_timestamp = int(last["timestamp"])
    tactical_signal = "—"
    tactical_entry = tactical_stop = tactical_target = np.nan
    tactical_score = 0
    tactical_reason = ""

    early_direction = str(early.get("early_signal_direction", "—"))
    early_setup = str(early.get("early_signal_setup", ""))
    early_status = str(early.get("early_signal_status", ""))
    tactical_candidate = (
        early_status == "PRÉ-SINAL" and early_setup.startswith("REJEIÇÃO EMA 9/21")
    ) or early_status == "GATILHO ATIVADO"
    tactical_macro_aligned = (
        (early_direction == "SHORT" and (
            (bear_4h and not bull_1h) or (bear_1h and not bull_4h)
        ))
        or (early_direction == "LONG" and (
            (bull_4h and not bear_1h) or (bull_1h and not bear_4h)
        ))
    )

    if (
        tactical_candidate and tactical_macro_aligned
        and len(trigger_5m) >= 205 and early_direction in ("LONG", "SHORT")
    ):
        tactical_candle = trigger_5m.iloc[-1]
        tactical_entry = float(tactical_candle["close"])
        tactical_atr = float(tactical_candle["atr"])
        tactical_stop = float(early.get("early_signal_invalidation", np.nan))
        tactical_score = int(early.get("early_signal_score", 0))
        tactical_risk = (
            tactical_stop - tactical_entry if early_direction == "SHORT"
            else tactical_entry - tactical_stop
        )
        tactical_risk_atr = tactical_risk / tactical_atr if tactical_atr > 0 else np.inf

        # Alvo 1.3R, limitado por suporte/resistência 15M quando existir.
        tactical_target_distance = 1.30 * tactical_risk
        if early_direction == "SHORT" and np.isfinite(nearest_support):
            available_room = tactical_entry - nearest_support - 0.10 * tactical_atr
            tactical_target_distance = min(tactical_target_distance, available_room)
        elif early_direction == "LONG" and np.isfinite(nearest_resistance):
            available_room = nearest_resistance - tactical_entry - 0.10 * tactical_atr
            tactical_target_distance = min(tactical_target_distance, available_room)

        tactical_valid = (
            np.isfinite(tactical_entry) and np.isfinite(tactical_stop)
            and np.isfinite(tactical_risk_atr)
            and 0.35 <= tactical_risk_atr <= 2.00
            and tactical_target_distance >= 0.85 * tactical_risk
            and tactical_score >= 55
            and tactical_entry > 0 and tactical_risk > 0
        )
        if tactical_valid:
            tactical_signal = early_direction
            tactical_target = (
                tactical_entry - tactical_target_distance
                if early_direction == "SHORT"
                else tactical_entry + tactical_target_distance
            )
            paper_timeframe = "5m"
            paper_candle_timestamp = int(tactical_candle["timestamp"])
            tactical_reason = (
                "Rejeição 5M fechada validada pelo contexto macro."
                if early_status == "PRÉ-SINAL"
                else "Rompimento estrutural 5M ativado e alinhado ao contexto macro."
            )

    # Sinal tático alimenta o Paper Trading principal. Pullback 15M confirmado
    # mantém prioridade; ambos compartilham a mesma conta e o mesmo histórico.
    signal_source = "PULLBACK_15M" if signal in ("LONG", "SHORT") else "—"
    if signal not in ("LONG", "SHORT") and tactical_signal in ("LONG", "SHORT"):
        signal = tactical_signal
        entry = tactical_entry
        sl = tactical_stop
        tp = tactical_target
        opportunity = "CONFIRMADO TÁTICO"
        setup_type = f"{early_setup} · CONFIRMAÇÃO TÁTICA 5M"
        direction_score = tactical_score
        if tactical_signal == "LONG":
            score_long = tactical_score
        else:
            score_short = tactical_score
        signal_source = "TACTICAL_5M"
    elif signal in ("LONG", "SHORT"):
        paper_timeframe = TIMEFRAME
        paper_candle_timestamp = int(last["timestamp"])

    return {
        **market,
        **momentum,
        **early,
        "diagnostic_direction": diagnostic_direction,
        "diagnostic_checks": " | ".join(
            f'{"OK" if passed else "PENDENTE"}: {name} ({requirement})'
            for name, passed, requirement in diagnostic_checks
        ),
        "diagnostic_blockers": "; ".join(diagnostic_blockers),
        "signal": signal,
        "signal_source": signal_source,
        "paper_timeframe": paper_timeframe,
        "paper_candle_timestamp": paper_candle_timestamp,
        "tactical_reason": tactical_reason,
        "opportunity_status": opportunity,
        "setup_type": setup_type,
        "signal_score": int(direction_score),
        "score_long": int(score_long),
        "score_short": int(score_short),
        "entry": entry,
        "stop_loss": sl,
        "take_profit": tp,
        "atr": atr,
        "ema9_distance_atr": float(ema9_distance_atr),
        "ema21_distance_atr": float(ema21_distance_atr),
        "candle_range_atr": float(candle_range_atr),
        "room_to_obstacle_atr": float(room_to_obstacle_atr) if np.isfinite(room_to_obstacle_atr) else np.nan,
        "risk_reward": "1:1.5 (estrutural)" if signal in ("LONG", "SHORT") else "—",
        "rsi": rsi, "adx": adx, "rvol": rvol,
        "context_15m": "ALTA" if bull_15m else ("BAIXA" if bear_15m else "LATERAL"),
        "context_1h": "ALTA" if bull_1h else ("BAIXA" if bear_1h else "LATERAL"),
        "context_4h": "ALTA" if bull_4h else ("BAIXA" if bear_4h else "LATERAL"),
        "candle_timestamp": int(last["timestamp"]),
    }



if st.button("🔄 Atualizar scanner", type="primary"):
    st.cache_data.clear()

try:
    with st.spinner("Consultando mercados públicos das corretoras..."):
        markets = get_market_universe()
    if markets.empty:
        st.error("Nenhum mercado encontrado. Verifique as APIs.")
        st.stop()

    st.caption(f"Mercados Hyperliquid na fila: {len(markets)} | Última consulta: {brasilia_now().strftime('%d/%m/%Y %H:%M:%S')} (Brasília)")
    results, errors = [], []
    progress = st.progress(0, text="Analisando mercados...")
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = {pool.submit(analyze_market, row.to_dict()): row.to_dict()
                   for _, row in markets.iterrows()}
        total = len(futures)
        for i, future in enumerate(as_completed(futures), start=1):
            try:
                results.append(future.result())
            except Exception as exc:
                m = futures[future]
                errors.append({"exchange": m["exchange"], "symbol": m["symbol"], "error": str(exc)})
            progress.progress(i / total, text=f"Analisados {i}/{total} | Falhas: {len(errors)}")

    df = pd.DataFrame(results)
    if df.empty:
        st.error("Nenhum mercado pôde ser analisado.")
        st.stop()

    df = df.sort_values(["opportunity_status", "signal_score"],
                        ascending=[True, False])
    # Explicit priority order for stable ranking.
    order = {"CONFIRMADO": 0, "CONFIRMADO TÁTICO": 1, "PRÉ-SINAL": 2, "GATILHO ATIVADO": 3, "EM FORMAÇÃO": 4, "SEM SINAL": 5}
    df["_priority"] = df["opportunity_status"].map(order).fillna(3)
    df = df.sort_values(["_priority", "signal_score"], ascending=[True, False]).drop(columns="_priority")

    confirmed = df[df["signal"].isin(["LONG", "SHORT"])]

    # Atualiza posições existentes antes de abrir novas simulações.
    supabase_ready = bool(get_supabase_config()[0] and get_supabase_config()[1])
    if supabase_ready:
        paper_closed_count, paper_close_messages = paper_close_open_trades()
        paper_open_count, paper_open_messages = paper_open_confirmed_signals(confirmed)
        if paper_closed_count:
            st.caption(f"Paper Trading: {paper_closed_count} operação(ões) encerrada(s) neste ciclo.")
        for paper_message in paper_close_messages + paper_open_messages:
            st.warning(paper_message)

        try:
            momentum_closed_count, momentum_close_messages = momentum_paper_close_open_trades()
            momentum_open_count, momentum_open_messages = momentum_paper_open_signals(df)
            if momentum_closed_count:
                st.caption(f"Momentum Paper: {momentum_closed_count} operação(ões) encerrada(s) neste ciclo.")
            for momentum_message in momentum_close_messages + momentum_open_messages:
                st.warning(momentum_message)
        except Exception as momentum_db_error:
            st.warning(
                "Laboratório Momentum ainda não foi ativado no Supabase. Execute a migração "
                "supabase/migrations/20261209_create_momentum_paper_trades.sql. "
                f"Detalhe: {str(momentum_db_error)[:180]}"
            )



    if supabase_ready:
        try:
            saved_count = save_confirmed_opportunities(confirmed)
            if saved_count:
                st.caption(f"Histórico: {saved_count} sinais confirmados enviados ao banco; duplicatas são ignoradas automaticamente.")
        except Exception as db_error:
            st.warning(f"Histórico Supabase indisponível nesta atualização: {db_error}")
    else:
        st.info("Configure SUPABASE_URL e SUPABASE_SECRET_KEY nos Secrets do Streamlit para ativar o histórico permanente.")
    longs = int((df["signal"] == "LONG").sum())
    shorts = int((df["signal"] == "SHORT").sum())
    pre = int(df["opportunity_status"].isin(["EM FORMAÇÃO", "PRÉ-SINAL", "GATILHO ATIVADO"]).sum())

    scanner_tab, charts_tab, analytics_tab = st.tabs(["SCANNER", "GRÁFICOS", "ANALYTICS"])

    with charts_tab:
        st.markdown("### Gráfico de mercado")
        chart_market_options = (
            markets[["exchange", "symbol"]]
            .drop_duplicates()
            .sort_values(["symbol", "exchange"])
            .to_dict("records")
        )
        if chart_market_options:
            chart_labels = [
                f'{item["symbol"]} — {item["exchange"]}'
                for item in chart_market_options
            ]
            preferred_index = next(
                (i for i, item in enumerate(chart_market_options)
                 if item["symbol"] == "BTC"),
                0,
            )
            selected_chart_label = st.selectbox(
                "Ativo do gráfico",
                options=chart_labels,
                index=preferred_index,
                key="vexa_market_chart_asset",
            )
            selected_chart_market = chart_market_options[chart_labels.index(selected_chart_label)]

            st.caption("PERÍODO DO GRÁFICO")
            st.segmented_control(
                "Período no gráfico",
                options=CHART_TIMEFRAMES,
                key="vexa_chart_tf_inline",
                label_visibility="collapsed",
            )
            market_chart_timeframe = st.session_state["vexa_chart_tf_inline"]
            try:
                market_candles = get_chart_candles(
                    selected_chart_market["exchange"],
                    selected_chart_market["symbol"],
                    chart_timeframe=market_chart_timeframe,
                    anchor_ms=None,
                )
                render_candlestick_chart(
                    market_candles,
                    f'{selected_chart_market["symbol"]} | {selected_chart_market["exchange"]} | {market_chart_timeframe.upper()}',
                    height=520,
                )
            except Exception as chart_error:
                st.warning(f"Gráfico indisponível: {chart_error}")
        else:
            st.info("Nenhum ativo disponível para exibição no gráfico.")

    with scanner_tab:
        st.markdown("### Visão geral")
        c1,c2,c3,c4,c5 = st.columns(5)
        c1.metric("MERCADOS ANALISADOS", len(df))
        c2.metric("LONG", longs)
        c3.metric("SHORT", shorts)
        c4.metric("PRÉ / FORMAÇÃO", pre)
        c5.metric("FALHAS", len(errors))

        with st.expander("🔎 DIAGNÓSTICO DOS SINAIS", expanded=False):
            st.caption("Mostra por que cada ativo ainda não confirmou uma entrada. Itens de pontuação não são bloqueios obrigatórios.")
            diagnostic_view = df[df["signal"] == "AGUARDAR"].copy()
            if diagnostic_view.empty:
                st.success("Todos os ativos com sinal direcional foram confirmados ou não há setups pendentes.")
            else:
                diagnostic_table = diagnostic_view[[
                    "symbol", "diagnostic_direction", "signal_score",
                    "opportunity_status", "setup_type", "diagnostic_blockers",
                ]].rename(columns={
                    "symbol": "ATIVO",
                    "diagnostic_direction": "DIREÇÃO AVALIADA",
                    "signal_score": "SCORE",
                    "opportunity_status": "STATUS",
                    "setup_type": "SETUP",
                    "diagnostic_blockers": "MOTIVOS PARA AGUARDAR",
                })
                st.dataframe(diagnostic_table, hide_index=True, use_container_width=True)
                with st.expander("Ver todas as verificações por ativo", expanded=False):
                    detail = diagnostic_view[["symbol", "diagnostic_direction", "diagnostic_checks"]].rename(columns={
                        "symbol": "ATIVO",
                        "diagnostic_direction": "DIREÇÃO",
                        "diagnostic_checks": "VERIFICAÇÕES",
                    })
                    st.dataframe(detail, hide_index=True, use_container_width=True)

        with st.expander("⚙️ FILTROS AVANÇADOS", expanded=False):
            filter_col1, filter_col2 = st.columns(2)
            with filter_col1:
                direction_filter = st.multiselect(
                    "Direção", ["LONG", "SHORT", "AGUARDAR"],
                    default=["LONG", "SHORT", "AGUARDAR"]
                )
            with filter_col2:
                min_score = st.slider("Pontuação mínima", 0, 100, 0, 5)

        view = df[
            (df["exchange"] == "Hyperliquid")
            & df["signal"].isin(direction_filter)
            & (df["signal_score"] >= min_score)
        ].copy()

    with scanner_tab:
        # Cards compactos de oportunidade — visão principal do scanner.
        st.markdown("### Oportunidades")
        st.caption("Sinais ordenados por confirmação e pontuação.")
        if view.empty:
            st.info("Nenhum ativo corresponde aos filtros selecionados.")
        else:
            cards_view = view.copy()
            status_priority = {
                "CONFIRMADO": 0,
                "CONFIRMADO TÁTICO": 1,
                "PRÉ-SINAL": 2,
                "GATILHO ATIVADO": 3,
                "EM FORMAÇÃO": 4,
                "BLOQUEADO — ENTRADA ESTICADA": 3,
                "SEM SINAL": 5,
            }
            cards_view["_priority"] = cards_view["opportunity_status"].map(status_priority).fillna(4)
            cards_view = cards_view.sort_values(
                ["_priority", "signal_score"], ascending=[True, False]
            )

            def card_number(row, key, digits=1, suffix=""):
                value = pd.to_numeric(pd.Series([row.get(key)]), errors="coerce").iloc[0]
                return f"{value:.{digits}f}{suffix}" if pd.notna(value) else "—"

            def card_price(row, key):
                value = pd.to_numeric(pd.Series([row.get(key)]), errors="coerce").iloc[0]
                if pd.isna(value) or not np.isfinite(value):
                    return "—"
                absolute = abs(float(value))
                digits = (
                    2 if absolute >= 100 else
                    4 if absolute >= 1 else
                    6 if absolute >= 0.01 else
                    8 if absolute >= 0.0001 else 10
                )
                return f"{value:,.{digits}f}"

            def context_badge(value):
                palette = {
                    "ALTA": ("#123b2a", "#86efac", "▲"),
                    "BAIXA": ("#421d24", "#fca5a5", "▼"),
                    "LATERAL": ("#3b3218", "#e8d58a", "◆"),
                }
                bg, fg, arrow = palette.get(str(value), ("#252932", "#cbd5e1", "•"))
                return (
                    f'<div style="background:{bg};color:{fg};padding:5px 3px;'
                    f'border-radius:6px;text-align:center;font-size:10px;font-weight:700;">'
                    f'{arrow} {value}</div>'
                )

            card_cols = st.columns(3, gap="small")
            for index, (_, row) in enumerate(cards_view.iterrows()):
                with card_cols[index % 3]:
                    with st.container(border=True):
                        status = str(row.get("opportunity_status", "SEM SINAL"))
                        signal = (
                            str(row.get("early_signal_direction", "AGUARDAR"))
                            if status in ("PRÉ-SINAL", "GATILHO ATIVADO") else str(row.get("signal", "AGUARDAR"))
                        )
                        raw_score = row.get("early_signal_score", 0) if status in ("PRÉ-SINAL", "GATILHO ATIVADO") else row.get("signal_score", 0)
                        score = int(max(0, min(100, float(raw_score or 0))))
                        if signal == "LONG":
                            signal_color, signal_icon = "#4ade80", "▲"
                        elif signal == "SHORT":
                            signal_color, signal_icon = "#f87171", "▼"
                        else:
                            signal_color, signal_icon = "#d6b84a", "Ⅱ"

                        if status in ("CONFIRMADO", "CONFIRMADO TÁTICO"):
                            status_color, status_bg = "#86efac", "#123b2a"
                        elif "ESTICADA" in status:
                            status_color, status_bg = "#fca5a5", "#421d24"
                        elif status in ("EM FORMAÇÃO", "PRÉ-SINAL", "GATILHO ATIVADO"):
                            status_color, status_bg = "#e8d58a", "#3b3218"
                        else:
                            status_color, status_bg = "#cbd5e1", "#252932"

                        score_color = (
                            "#f87171" if score < 50 else
                            "#d6b84a" if score < 70 else
                            "#86efac" if score < 85 else "#4ade80"
                        )
                        head_left, head_right = st.columns([2, 1])
                        with head_left:
                            st.markdown(
                                f'<div style="font-size:11px;color:#9ca3af;">{row.get("exchange", "—")}</div>'
                                f'<div style="font-size:18px;font-weight:750;color:#f3f4f6;">{row.get("symbol", "—")}</div>',
                                unsafe_allow_html=True,
                            )
                        with head_right:
                            st.markdown(
                                f'<div style="text-align:right;padding-top:7px;font-size:13px;'
                                f'font-weight:800;color:{signal_color};">{signal_icon} {signal}</div>',
                                unsafe_allow_html=True,
                            )

                        if status == "CONFIRMADO TÁTICO":
                            st.caption("Entrada operacional identificada em 5M · Paper Trading com gestão 5M.")
                        st.markdown(
                            f'<div style="display:inline-block;background:{status_bg};color:{status_color};'
                            f'padding:4px 7px;border-radius:5px;font-size:9px;font-weight:750;'
                            f'letter-spacing:.4px;">{status}</div>',
                            unsafe_allow_html=True,
                        )
                        score_left, score_right = st.columns([3, 1])
                        with score_left:
                            st.markdown(
                                f'<div style="font-size:9px;color:#9ca3af;margin-top:8px;">SCORE</div>'
                                f'<div style="height:6px;background:#292d35;border-radius:20px;margin-top:5px;">'
                                f'<div style="height:6px;width:{score}%;background:{score_color};border-radius:20px;"></div></div>',
                                unsafe_allow_html=True,
                            )
                        with score_right:
                            st.markdown(
                                f'<div style="text-align:right;font-size:18px;font-weight:800;'
                                f'color:{score_color};padding-top:10px;">{score}<span style="font-size:9px;color:#9ca3af;">/100</span></div>',
                                unsafe_allow_html=True,
                            )

                        ctx1, ctx2, ctx3 = st.columns(3)
                        for col, label, key in [
                            (ctx1, "4H · MACRO", "context_4h"),
                            (ctx2, "1H · CONFIRMAÇÃO", "context_1h"),
                            (ctx3, "15M · SETUP", "context_15m"),
                        ]:
                            with col:
                                st.markdown(
                                    f'<div style="font-size:8px;color:#9ca3af;margin:7px 0 4px;">{label}</div>'
                                    f'{context_badge(row.get(key, "—"))}',
                                    unsafe_allow_html=True,
                                )

                        metrics_html = (
                            '<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));'
                            'gap:6px;margin-top:8px;">'
                            + ''.join([
                                f'<div style="background:#17191f;border:1px solid #30343d;border-radius:7px;'
                                f'padding:7px 8px;"><div style="font-size:9px;color:#9ca3af;">{label}</div>'
                                f'<div style="font-size:17px;font-weight:700;color:#f3f4f6;margin-top:2px;">{value}</div></div>'
                                for label, value in [
                                    ("RSI", card_number(row, "rsi", 1)),
                                    ("ADX", card_number(row, "adx", 1)),
                                    ("RVOL", card_number(row, "rvol", 2, "x")),
                                ]
                            ])
                            + '</div>'
                        )
                        st.markdown(metrics_html, unsafe_allow_html=True)

                        if status in ("PRÉ-SINAL", "GATILHO ATIVADO"):
                            early_items = [
                                ("NÍVEL ESTRUTURAL 5M", "early_signal_trigger", "#f5c518"),
                                ("INVALIDAÇÃO", "early_signal_invalidation", "#f87171"),
                                ("PREÇO ATUAL", "price", "#e5e7eb"),
                            ]
                            early_html = (
                                '<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));'
                                'gap:6px;margin-top:7px;">'
                                + ''.join([
                                    f'<div style="background:#17191f;border:1px solid #51451f;border-radius:7px;'
                                    f'padding:7px 8px;min-width:0;">'
                                    f'<div style="font-size:9px;color:#9ca3af;white-space:nowrap;">{label}</div>'
                                    f'<div style="font-size:clamp(11px,1.15vw,14px);font-weight:750;'
                                    f'color:{accent};margin-top:3px;overflow-wrap:anywhere;">'
                                    f'{card_price(row, key)}</div></div>'
                                    for label, key, accent in early_items
                                ])
                                + '</div>'
                            )
                            st.markdown(early_html, unsafe_allow_html=True)
                            st.caption(str(row.get("early_signal_reason", "Pré-sinal; aguardar gatilho.")))
                            if status == "GATILHO ATIVADO":
                                st.warning("Gatilho atravessado — não perseguir preço sem reavaliar risco e distância do nível.")

                        # ENTRY, SL e TP aparecem apenas em oportunidades confirmadas.
                        if status == "CONFIRMADO" and signal in ("LONG", "SHORT"):
                            level_items = [
                                ("ENTRY", "entry", "#f5c518"),
                                ("STOP LOSS", "stop_loss", "#f87171"),
                                ("TAKE PROFIT", "take_profit", "#4ade80"),
                            ]
                            levels_html = (
                                '<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));'
                                'gap:6px;margin-top:7px;">'
                                + ''.join([
                                    f'<div style="background:#17191f;border:1px solid #30343d;border-radius:7px;'
                                    f'padding:7px 8px;min-width:0;">'
                                    f'<div style="font-size:9px;color:#9ca3af;white-space:nowrap;">{label}</div>'
                                    f'<div style="font-size:clamp(11px,1.15vw,14px);font-weight:750;'
                                    f'color:{accent};margin-top:3px;overflow-wrap:anywhere;">'
                                    f'{card_price(row, key)}</div></div>'
                                    for label, key, accent in level_items
                                ])
                                + '</div>'
                            )
                            st.markdown(levels_html, unsafe_allow_html=True)
                            risk_reward = str(row.get("risk_reward", "—"))
                            st.markdown(
                                f'<div style="text-align:right;font-size:9px;color:#9ca3af;margin-top:5px;">'
                                f'RISK / REWARD: <span style="color:#d6b84a;font-weight:750;">{risk_reward}</span></div>',
                                unsafe_allow_html=True,
                            )
    
        momentum_view = df[df["momentum_status"].isin(["CONFIRMADO", "MONITORAR"])].copy()
        with st.expander(
            f"⚡ VEXA MOMENTUM CONTINUATION · {len(momentum_view)} candidatos",
            expanded=True,
        ):
            st.caption(
                "Motor de scalping independente no 5M: retração EMA 9/21, rompimento de microestrutura "
                "e reclaim/perda de EMA. 15M/1H/4H funcionam como contexto; Pullback permanece separado."
            )
            if momentum_view.empty:
                st.info("Nenhum gatilho 5M confirmado ou próximo das EMAs neste ciclo. O scanner reavalia automaticamente.")
            else:
                momentum_display = momentum_view[[
                    "symbol", "momentum_direction", "momentum_status", "momentum_setup_type", "momentum_score",
                    "momentum_context_1h", "momentum_adx_5m", "momentum_rvol_5m",
                    "momentum_reason",
                ]].rename(columns={
                    "symbol": "ATIVO",
                    "momentum_direction": "DIREÇÃO",
                    "momentum_status": "STATUS",
                    "momentum_setup_type": "SETUP",
                    "momentum_score": "SCORE",
                    "momentum_context_1h": "CONTEXTO 1H",
                    "momentum_adx_5m": "ADX 5M",
                    "momentum_rvol_5m": "RVOL 5M",
                    "momentum_reason": "DIAGNÓSTICO",
                })
                st.dataframe(momentum_display, hide_index=True, use_container_width=True)
                confirmed_momentum = momentum_view[momentum_view["momentum_status"] == "CONFIRMADO"]
                if not confirmed_momentum.empty:
                    st.caption("Níveis de referência do laboratório — não são ordens reais.")
                    st.dataframe(confirmed_momentum[[
                        "symbol", "momentum_direction", "momentum_entry",
                        "momentum_stop_loss", "momentum_take_profit", "momentum_score",
                    ]].rename(columns={
                        "symbol": "ATIVO", "momentum_direction": "DIREÇÃO",
                        "momentum_entry": "ENTRADA 5M", "momentum_stop_loss": "STOP",
                        "momentum_take_profit": "ALVO 1,3R", "momentum_score": "SCORE",
                    }), hide_index=True, use_container_width=True)

        # Gráficos de sinais confirmados ficam recolhidos para reduzir ruído visual.
        if not confirmed.empty:
            with st.expander(f"Gráficos dos {len(confirmed)} sinais confirmados", expanded=False):
                for _, opportunity in confirmed.iterrows():
                    chart_title = (
                        f'{opportunity["exchange"]} | {opportunity["symbol"]} '
                        f'| {opportunity["signal"]}'
                    )
                    with st.expander(f"📊 {chart_title}", expanded=False):
                        try:
                            opportunity_candles = get_chart_candles(
                                opportunity["exchange"],
                                opportunity["symbol"],
                                anchor_ms=int(opportunity["candle_timestamp"]),
                            )
                            render_candlestick_chart(
                                opportunity_candles,
                                chart_title + " | 15M",
                                entry=opportunity["entry"],
                                stop_loss=opportunity["stop_loss"],
                                take_profit=opportunity["take_profit"],
                                signal_timestamp=opportunity["candle_timestamp"],
                                height=360,
                            )
                        except Exception as chart_error:
                            st.warning(f"Não foi possível carregar este gráfico: {chart_error}")
    
        with st.expander("VEXA — OPPORTUNITY HISTORY", expanded=False):
            if not supabase_ready:
                st.info("O histórico será exibido assim que a conexão com o Supabase estiver configurada.")
            else:
                try:
                    history_df = load_opportunity_history()
                    if history_df.empty:
                        st.info("Ainda não existem oportunidades registradas.")
                    else:
                        history_display = history_df.copy()
                        history_display["detected_at"] = (
                            pd.to_datetime(history_display["detected_at"], utc=True)
                            .dt.tz_convert(BR_TZ)
                            .dt.strftime("%d/%m %H:%M")
                        )
                        history_display = history_display.rename(columns={
                            "detected_at": "Data (Brasília)",
                            "exchange": "Exchange",
                            "symbol": "Ativo",
                            "direction": "Direção",
                            "timeframe": "TF",
                            "status": "Status",
                            "signal_score": "Score",
                        })
                        st.dataframe(
                            history_display[[
                                "Data (Brasília)", "Exchange", "Ativo",
                                "Direção", "TF", "Status", "Score"
                            ]],
                            use_container_width=True,
                            hide_index=True,
                            height=300,
                        )
    
                        with st.expander("Abrir gráfico de uma oportunidade histórica", expanded=False):
                            history_chart_timeframe = st.segmented_control(
                                "Período do gráfico histórico",
                                options=["5m", "15m", "1h", "4h", "1d"],
                                default="15m",
                                key="vexa_history_chart_timeframe",
                            )
                            history_options = history_df.to_dict("records")
                            history_selected_id = st.selectbox(
                                "Oportunidade",
                                options=[item["id"] for item in history_options],
                                format_func=lambda value: next(
                                    f'{item["exchange"]} | {item["symbol"]} | {item["direction"]} | {format_brasilia(item["detected_at"])}'
                                    for item in history_options if item["id"] == value
                                ),
                                key="vexa_history_chart_select",
                            )
                            selected_history = next(
                                item for item in history_options
                                if item["id"] == history_selected_id
                            )
                            try:
                                historical_candles = get_chart_candles(
                                    selected_history["exchange"],
                                    selected_history["symbol"],
                                    chart_timeframe=history_chart_timeframe,
                                    anchor_ms=int(selected_history["candle_timestamp"]),
                                )
                                render_candlestick_chart(
                                    historical_candles,
                                    f'{selected_history["exchange"]} | {selected_history["symbol"]} | {selected_history["direction"]} | {history_chart_timeframe.upper()}',
                                    entry=selected_history["entry"],
                                    stop_loss=selected_history["stop_loss"],
                                    take_profit=selected_history["take_profit"],
                                    signal_timestamp=selected_history["candle_timestamp"],
                                    height=360,
                                )
                            except Exception as chart_error:
                                st.warning(f"Gráfico histórico indisponível: {chart_error}")
                except Exception as db_error:
                    st.warning(f"Não foi possível consultar o histórico Supabase: {db_error}")

    with analytics_tab:
        render_paper_trading_dashboard()
        st.divider()
        render_momentum_paper_dashboard()


    if errors:
        with st.expander(f"Detalhes das {len(errors)} falhas"):
            st.dataframe(pd.DataFrame(errors), use_container_width=True, hide_index=True)

    st.caption("Universo: Hyperliquid. Confluência ponderada: 4H (30 pontos), 1H (25), contexto 15M (15) e gatilho 15M (15), com momentum, ADX, RVOL e DI complementares. Somente candles fechados. Anti-FOMO e gatilho 15M continuam obrigatórios. Entrada é preço de referência; stop e alvo são níveis técnicos por ATR (1,2x / 1,8x), não garantias de execução. Sinais são analíticos, não recomendações financeiras.")
except Exception as exc:
    st.error(f"Falha ao carregar o VEXA: {exc}")
    st.info("Tente atualizar a aplicação. Se o erro persistir, envie a mensagem completa.")
