import time
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
import pandas as pd
import requests
import streamlit as st
import plotly.graph_objects as go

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
.vexa-brand { margin: 8px 0 18px 0; }
.vexa-wordmark {
  color: #D6B84A;
  font-size: clamp(2.8rem, 5vw, 4.2rem);
  line-height: 1;
  font-weight: 850;
  letter-spacing: 0.16em;
  font-family: Inter, "Segoe UI", sans-serif;
}
.vexa-subtitle {
  color: #E7E7E7;
  font-size: 0.88rem;
  font-weight: 700;
  letter-spacing: 0.23em;
  margin-top: 10px;
}
.vexa-description {
  color: #858B96;
  font-size: 0.72rem;
  letter-spacing: 0.13em;
  margin-top: 5px;
}
.vexa-notice {
  background: #191919;
  border: 1px solid #806A25;
  border-left: 4px solid #D6B84A;
  border-radius: 9px;
  padding: 15px 18px;
  margin: 14px 0 20px 0;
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
