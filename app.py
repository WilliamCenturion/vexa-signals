            )

    if signal_timestamp is not None:
        signal_time = (
            pd.to_datetime(int(signal_timestamp), unit="ms", utc=True)
            .tz_convert(BR_TZ)
            .tz_localize(None)
        )
        fig.add_vline(
            x=signal_time,
            line_dash="dot",
            line_color="#FFFFFF",
            annotation_text="Sinal",
            annotation_position="top left",
        )

    fig.update_layout(
        title=title,
        template="plotly_dark",
        paper_bgcolor="#090909",
        plot_bgcolor="#090909",
        font={"color": "#F5F5F5"},
        height=height,
        margin={"l": 12, "r": 72, "t": 58, "b": 42},
        dragmode="pan",
        hovermode="x unified",
        legend={"orientation": "h", "y": 1.08, "x": 0},
        xaxis={
            "showgrid": True,
            "gridcolor": "#252525",
            "title": "Horário de Brasília (UTC−3)",
            "rangeslider": {"visible": True, "thickness": 0.07},
        },
        yaxis={"showgrid": True, "gridcolor": "#252525", "side": "right"},
    )
    st.plotly_chart(
        fig,
        use_container_width=True,
        config={
            "displayModeBar": True,
            "displaylogo": False,
            "scrollZoom": True,
            "doubleClick": "reset",
            "modeBarButtonsToRemove": ["select2d", "lasso2d", "toggleSpikelines"],
            "toImageButtonOptions": {
                "format": "png",
                "filename": "vexa-chart",
                "height": 900,
                "width": 1600,
                "scale": 2,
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

    records = []
    for row in frame.to_dict("records"):
        records.append({
            "exchange": row["exchange"],
            "symbol": row["symbol"],
            "direction": row["signal"],
            "timeframe": TIMEFRAME,
            "candle_timestamp": int(row["candle_timestamp"]),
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
