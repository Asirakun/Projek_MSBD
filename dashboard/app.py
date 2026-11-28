"""Optional Streamlit shell for the exact same WebSocket-driven dashboard."""

import os

import streamlit as st

st.set_page_config(page_title="CrossTick · Crypto Dashboard", page_icon="₿", layout="wide", initial_sidebar_state="collapsed")
st.markdown("""<style>
  .block-container {padding:0;max-width:100%;}
  header[data-testid="stHeader"] {display:none;}
  .stAppViewContainer, .stMain, .block-container, [data-testid="stVerticalBlock"] {height:100dvh;min-height:0;}
  iframe {border:none;height:100dvh;width:100%;}
  .stApp {background:#0c0e12;}
</style>""", unsafe_allow_html=True)
st.iframe(
    os.environ.get("DASHBOARD_URL", "http://localhost:8000/?embed=1"),
    height="stretch",
    alt="CrossTick — dashboard perbandingan harga Bitcoin",
)
