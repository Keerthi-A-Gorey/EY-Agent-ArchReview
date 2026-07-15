# -*- coding: utf-8 -*-
import os
import json
import logging
import httpx
import tempfile
import uuid
import hashlib
import time
import contextlib
from typing import Optional
from datetime import datetime, date
from collections import Counter
from pathlib import Path
import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from dotenv import load_dotenv

# Load env variables from project root
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

# Ensure core modules are importable
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Import core validation engines for in-process fallback execution
from orchestrator.graph import build_graph
from orchestrator.state import ArchGuardState
from llm.client import LLMClient
from tracking.comparison.comparator import ArchitectureComparator
from common.config import list_available_rule_packs

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Backend API URL
BACKEND_URL = os.environ.get("BACKEND_URL", "http://localhost:8000")

# Setup page layout
st.set_page_config(
    page_title="ArchGuard Enterprise Governance Suite",
    page_icon="\U0001f6e1\ufe0f",
    layout="wide",
)

# Color theme matching requirements
PRIMARY_COLOR = "#3B82F6"
SUCCESS_COLOR = "#22C55E"
WARNING_COLOR = "#F59E0B"
DANGER_COLOR = "#EF4444"
BACKGROUND_COLOR = "#0E1117"
CARD_BG = "#1C2128"
TEXT_PRIMARY = "#F3F4F6"
TEXT_SECONDARY = "#9CA3AF"
BORDER_COLOR = "#30363D"

# Inject custom clean CSS matching flat enterprise guidelines (Dark Mode)
st.markdown(f"""
<style>
    /* Force Dark Theme Colors and Light Text everywhere */
    html, body, [data-testid="stAppViewContainer"], .stApp {{
        background-color: {BACKGROUND_COLOR} !important;
        color: {TEXT_PRIMARY} !important;
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif !important;
    }}
    
    /* Force all text elements, headers, labels to be light gray/white */
    p, span, label, li, h1, h2, h3, h4, h5, h6, details, summary, table, th, td,
    [data-testid="stAppViewContainer"] p, [data-testid="stAppViewContainer"] span,
    [data-testid="stAppViewContainer"] label, [data-testid="stAppViewContainer"] li,
    [data-testid="stAppViewContainer"] h1, [data-testid="stAppViewContainer"] h2,
    [data-testid="stAppViewContainer"] h3, [data-testid="stAppViewContainer"] h4,
    [data-testid="stAppViewContainer"] h5, [data-testid="stAppViewContainer"] h6,
    div[data-testid="metric-container"] [data-testid="stMetricValue"],
    div[data-testid="metric-container"] [data-testid="stMetricLabel"] {{
        color: {TEXT_PRIMARY} !important;
    }}
    
    /* Target sidebar element */
    section[data-testid="stSidebar"] {{
        background-color: #161B22 !important;
        border-right: 1px solid {BORDER_COLOR} !important;
    }}
    
    /* Override input widgets text and background color */
    input, select, textarea, [data-baseweb="select"], [data-baseweb="select"] * {{
        color: {TEXT_PRIMARY} !important;
        background-color: #161B22 !important;
        border: 1px solid {BORDER_COLOR} !important;
    }}
    
    /* Select input display box value */
    div[data-baseweb="select"] > div {{
        color: {TEXT_PRIMARY} !important;
        background-color: #161B22 !important;
    }}
    
    /* Dropdown menu list & options popover */
    div[role="listbox"] li, 
    div[role="option"], 
    [data-baseweb="popover"],
    [data-baseweb="menu"],
    ul[role="listbox"],
    div[role="listbox"] li *, 
    div[role="option"] *,
    [data-baseweb="popover"] *,
    [data-baseweb="menu"] * {{
        color: {TEXT_PRIMARY} !important;
        background-color: #1C2128 !important;
    }}
    
    /* Card metrics styling */
    div[data-testid="metric-container"] {{
        background-color: {CARD_BG} !important;
        border: 1px solid {BORDER_COLOR} !important;
        padding: 16px !important;
        border-radius: 8px !important;
        box-shadow: 0 1px 3px rgba(0,0,0,0.2) !important;
        text-align: left !important;
    }}
    
    /* Expander panels card-like styling */
    div[data-testid="stExpander"] {{
        background-color: {CARD_BG} !important;
        border: 1px solid {BORDER_COLOR} !important;
        border-radius: 8px !important;
    }}
    
    div[data-testid="stExpander"] details summary {{
        color: {TEXT_PRIMARY} !important;
        font-weight: 500 !important;
    }}
    
    /* Tab labels */
    button[role="tab"] p {{
        color: {TEXT_SECONDARY} !important;
        font-weight: 500 !important;
    }}
    
    button[role="tab"][aria-selected="true"] p {{
        color: {PRIMARY_COLOR} !important;
        font-weight: 600 !important;
    }}
    
    /* Badges */
    .badge {{
        display: inline-block;
        padding: 4px 10px;
        border-radius: 12px;
        font-size: 11px;
        font-weight: 600;
        text-align: center;
    }}
    .badge-pass {{ background-color: #1b4d22 !important; color: {SUCCESS_COLOR} !important; }}
    .badge-pwc {{ background-color: #5d4017 !important; color: {WARNING_COLOR} !important; }}
    .badge-fail {{ background-color: #661e1e !important; color: {DANGER_COLOR} !important; }}
    
    .badge-crit {{ background-color: #661e1e !important; color: {DANGER_COLOR} !important; }}
    .badge-high {{ background-color: #5d4017 !important; color: #EA580C !important; }}
    .badge-med {{ background-color: #4b3e1d !important; color: {WARNING_COLOR} !important; }}
    .badge-low {{ background-color: #1d3557 !important; color: #3B82F6 !important; }}
    .badge-info {{ background-color: #2b2d42 !important; color: {TEXT_SECONDARY} !important; }}
 
    /* Flat Buttons: White text on blue background */
    .stButton>button, .stDownloadButton>button,
    .stButton>button *, .stDownloadButton>button * {{
        background-color: {PRIMARY_COLOR} !important;
        color: #FFFFFF !important;
        border: 1px solid {PRIMARY_COLOR} !important;
        border-radius: 6px !important;
        font-weight: 500 !important;
        transition: all 0.2s ease !important;
    }}
    .stButton>button:hover, .stDownloadButton>button:hover,
    .stButton>button:hover *, .stDownloadButton>button:hover * {{
        border-color: #2563EB !important;
        background-color: #2563EB !important;
        color: #FFFFFF !important;
    }}
</style>
""""", unsafe_allow_html=True)

# Helper for dark themed code/JSON viewer
def format_json_html(data: dict) -> str:
    raw_str = json.dumps(data, indent=2)
    html_str = raw_str.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    import re
    # Blue for keys
    html_str = re.sub(r'(".*?")\s*:', r'<span style="color:#60A5FA; font-weight:bold;">\1</span>:', html_str)
    # Green for values
    html_str = re.sub(r':\s*(".*?")', r': <span style="color:#34D399;">\1</span>', html_str)
    html_str = re.sub(r'\[\s*(".*?")', r'[ <span style="color:#34D399;">\1</span>', html_str)
    html_str = re.sub(r',\s*(".*?")', r', <span style="color:#34D399;">\1</span>', html_str)
    # Orange for numbers
    html_str = re.sub(r':\s*(\b\d+(?:\.\d+)?\b)', r': <span style="color:#F59E0B;">\1</span>', html_str)
    # Purple for booleans/nulls
    html_str = re.sub(r':\s*(\b(?:true|false|null)\b)', r': <span style="color:#A78BFA; font-weight:600;">\1</span>', html_str)
    
    return f"""
    <div style="
        background-color: #111827;
        border: 1px solid #374151;
        border-radius: 8px;
        padding: 16px;
        font-family: 'Fira Code', 'Courier New', Courier, monospace;
        font-size: 13px;
        line-height: 1.5;
        max-height: 500px;
        overflow-y: auto;
        color: #E5E7EB;
        white-space: pre-wrap;
    ">{html_str}</div>
    """

# Custom Loading Experience context manager
@contextlib.contextmanager
def loading_experience(message="Loading..."):
    st.markdown(f"""
    <div style="background-color:#161B22; border:1px solid #3B82F6; border-radius:8px; padding:12px; margin-bottom:12px; display:flex; align-items:center;">
        <div style="width:20px; height:20px; border:3px solid #F3F4F6; border-top:3px solid #3B82F6; border-radius:50%; animation: spin 1s linear infinite; margin-right:12px;"></div>
        <div style="color:#F3F4F6; font-size:14px; font-weight:500;">{message}</div>
    </div>
    <style>
    @keyframes spin {{
        0% {{ transform: rotate(0deg); }}
        100% {{ transform: rotate(360deg); }}
    }}
    </style>
    """, unsafe_allow_html=True)
    with st.spinner(""):
        yield

# \u2500\u2500 ERROR RENDERER \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500

def render_error_page(error_type: str, details: str = ""):
    st.markdown("<br>", unsafe_allow_html=True)
    if error_type == "unsupported_format":
        st.markdown(
            """
            <div style='background-color:#3a1c1c; border:1px solid #EF4444; padding:20px; border-radius:8px; margin-bottom: 20px;'>
                <h3 style='color:#EF4444; margin-top:0; font-size: 18px;'>\u26a0\ufe0f Unsupported File Format</h3>
                <p style='color:#F3F4F6; font-size:14px;'>The uploaded file format could not be processed.</p>
                <p style='color:#F3F4F6; font-size:14px;'><b>Supported formats:</b> .drawio, .xml, .png, .jpg, .jpeg</p>
                <p style='color:#9CA3AF; font-size:12px; margin-top:10px;'>Please upload a supported AWS architecture diagram.</p>
            </div>
            """,
            unsafe_allow_html=True
        )
    elif error_type == "corrupted_file":
        st.markdown(
            f"""
            <div style='background-color:#3a1c1c; border:1px solid #EF4444; padding:20px; border-radius:8px; margin-bottom: 20px;'>
                <h3 style='color:#EF4444; margin-top:0; font-size: 18px;'>\u26a0\ufe0f Corrupted File</h3>
                <p style='color:#F3F4F6; font-size:14px;'>Unable to read this architecture file.</p>
                <p style='color:#F3F4F6; font-size:14px;'>The file appears to be corrupted or contains invalid XML layout definitions.</p>
                <p style='color:#9CA3AF; font-size:12px; font-family:monospace; background-color:#161B22; padding:6px; border-radius:4px; margin-top:10px;'>Details: {details}</p>
                <p style='color:#F3F4F6; font-size:14px; margin-top:10px;'><b>Recommendation:</b> Try exporting it again from Draw.io and re-uploading.</p>
            </div>
            """,
            unsafe_allow_html=True
        )
    else:
        st.markdown(
            f"""
            <div style='background-color:#3a1c1c; border:1px solid #EF4444; padding:20px; border-radius:8px; margin-bottom: 20px;'>
                <h3 style='color:#EF4444; margin-top:0; font-size: 18px;'>\u26a0\ufe0f Unexpected Internal Error</h3>
                <p style='color:#F3F4F6; font-size:14px;'>An unexpected error occurred during review pipeline execution.</p>
                <p style='color:#9CA3AF; font-size:12px; font-family:monospace; background-color:#161B22; padding:6px; border-radius:4px; margin-top:10px;'>Details: {details}</p>
                <p style='color:#F3F4F6; font-size:14px; margin-top:10px;'>Please try again. If the problem persists, please contact your administrator.</p>
            </div>
            """,
            unsafe_allow_html=True
        )

# \u2500\u2500 API HELPERS \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500

def api_request(method: str, path: str, **kwargs) -> httpx.Response:
    url = f"{BACKEND_URL}{path}"
    try:
        with httpx.Client(timeout=20.0) as client:
            response = client.request(method, url, **kwargs)
            return response
    except Exception as e:
        logger.warning("Backend API connection error on path %s: %s", path, e)
        return None

def get_db_health() -> bool:
    res = api_request("GET", "/api/v1/health")
    if res and res.status_code == 200:
        return res.json().get("database") == "connected"
    return False

def get_projects() -> list:
    res = api_request("GET", "/api/v1/projects")
    if res and res.status_code == 200:
        return res.json()
    return []

# \u2500\u2500 OFFLINE QUEUE SECTOR & SYNC \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500

STORAGE_DIR = Path("storage")
QUEUE_DIR = STORAGE_DIR / "queue"
DIAGRAMS_DIR = STORAGE_DIR / "diagrams"

# Ensure directories exist
DIAGRAMS_DIR.mkdir(parents=True, exist_ok=True)
QUEUE_DIR.mkdir(parents=True, exist_ok=True)

# Copy default sample images to diagrams storage for seed cases
for img_name in ["sample_secure.png", "sample_vulnerable.png"]:
    src_img = Path("ui") / img_name
    dest_img = DIAGRAMS_DIR / img_name
    if src_img.exists() and not dest_img.exists():
        import shutil
        shutil.copy2(src_img, dest_img)

def get_queued_count() -> int:
    if not QUEUE_DIR.exists():
        return 0
    return len([f for f in os.listdir(QUEUE_DIR) if f.startswith("queued_") and f.endswith(".json")])

def run_sync_action():
    from tracking.event_interface import sync_queued_reviews
    import asyncio
    try:
        synced = asyncio.run(sync_queued_reviews())
        if synced > 0:
            st.success(f"Successfully synchronized {synced} queued reviews with the database!")
            st.rerun()
        else:
            st.info("No reviews synced. Either database is still offline or queue is empty.")
    except Exception as e:
        st.error(f"Synchronization failed: {e}")

# \u2500\u2500 IN-PROCESS ANALYSIS FALLBACK (When API is down) \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500

_DEMO_VULNERABLE_RESPONSE = json.dumps({
    "nodes": [
        {"id": "igw", "label": "Internet Gateway", "type": "network", "aws_service": "igw"},
        {"id": "ec2", "label": "EC2 Web Server", "type": "compute", "aws_service": "ec2"},
        {"id": "rds", "label": "RDS-Public", "type": "datastore", "aws_service": "rds", "encryption_at_rest": False, "public_exposure": True, "multi_az": False},
        {"id": "s3", "label": "S3-Unencrypted", "type": "storage", "aws_service": "s3", "encryption_at_rest": False, "public_exposure": True},
    ],
    "edges": [
        {"id": "e1", "source": "igw", "target": "ec2", "protocol": "HTTP", "port": 80, "encryption_in_transit": False},
        {"id": "e2", "source": "igw", "target": "rds", "protocol": "TCP", "port": 5432, "encryption_in_transit": False},
    ],
    "boundaries": [
        {"id": "vpc1", "label": "Public VPC", "type": "vpc", "contains": ["ec2", "rds", "s3"]},
    ],
})

_DEMO_SECURE_RESPONSE = json.dumps({
    "nodes": [
        {"id": "waf", "label": "WAF + Shield", "type": "network", "aws_service": "waf", "public_exposure": True, "multi_az": True},
        {"id": "alb", "label": "ALB", "type": "network", "aws_service": "alb", "public_exposure": False, "multi_az": True},
        {"id": "ec2", "label": "EC2 Web Tier", "type": "compute", "aws_service": "ec2", "encryption_at_rest": True, "multi_az": True},
        {"id": "rds", "label": "RDS Multi-AZ", "type": "datastore", "aws_service": "rds", "encryption_at_rest": True, "multi_az": True},
        {"id": "s3", "label": "S3 Bucket", "type": "storage", "aws_service": "s3", "encryption_at_rest": True},
    ],
    "edges": [
        {"id": "e1", "source": "waf", "target": "alb", "protocol": "HTTPS", "port": 443, "encryption_in_transit": True},
        {"id": "e2", "source": "alb", "target": "ec2", "protocol": "HTTPS", "port": 443, "encryption_in_transit": True},
        {"id": "e3", "source": "ec2", "target": "rds", "protocol": "TLS", "port": 5432, "encryption_in_transit": True},
    ],
    "boundaries": [
        {"id": "vpc1", "label": "Private VPC", "type": "vpc", "contains": ["ec2", "rds", "s3"]},
    ],
})

def run_review_local(
    diagram_bytes: bytes,
    filename: str,
    rule_pack_ids: Optional[list] = None,
    custom_rules: Optional[list] = None,
) -> dict:
    ext = Path(filename).suffix.lower()
    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as f:
        f.write(diagram_bytes)
        tmp_path = f.name

    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if api_key:
        llm_client = LLMClient(api_key=api_key)
    elif ext in {".jpg", ".jpeg", ".png"}:
        name = Path(filename).stem.lower()
        mock_resp = _DEMO_SECURE_RESPONSE if "secure" in name else _DEMO_VULNERABLE_RESPONSE
        llm_client = LLMClient.create_mock(response=mock_resp)
    else:
        llm_client = LLMClient.create_mock(response="[]")

    from common.config import load_config
    config = load_config(pack_ids=rule_pack_ids, custom_rules=custom_rules)

    graph = build_graph()
    initial: ArchGuardState = {
        "input_path": tmp_path,
        "diagram_path": tmp_path,
        "compliance_profile": "default",
        "llm_client": llm_client,
        "config": config,
        "canonical_model": None,
        "findings": [],
        "all_findings": [],
        "verdict": None,
        "gate_decision": None,
        "review_id": str(uuid.uuid4()),
        "scores": {},
        "remediation": [],
        "errors": [],
    }

    try:
        result = graph.invoke(initial)
    finally:
        try:
            os.remove(tmp_path)
        except Exception:
            pass

    serialised = {}
    for k, v in result.items():
        if k == "canonical_model":
            continue
        if k == "scoring_result" and v is not None:
            serialised["verdict"] = v.verdict.value if hasattr(v.verdict, "value") else str(v.verdict)
            serialised["score"] = float(v.score)
            serialised["scores"] = v.deductions
            continue
        if k == "deduplicated_findings":
            serialised["findings"] = [
                {
                    "title": f.title,
                    "severity": f.severity.value if hasattr(f.severity, "value") else str(f.severity),
                    "category": f.category,
                    "affected_components": f.affected_components,
                    "controls": f.controls,
                    "evidence": f.evidence,
                    "recommendation": getattr(f, "recommendation", "") or getattr(f, "remediation", ""),
                    "confidence": float(f.confidence),
                    "rule_pack": f.rule_pack,
                    "rule_id": f.rule_id,
                    "source_agent": f.source_agent
                }
                for f in v
            ]
            continue
        serialised[k] = v.value if hasattr(v, "value") else v

    if "verdict" not in serialised and "scoring_result" in result:
        sr = result["scoring_result"]
        if sr:
            serialised["verdict"] = sr.verdict.value if hasattr(sr.verdict, "value") else str(sr.verdict)
            serialised["score"] = float(sr.score)
            serialised["scores"] = sr.deductions
            
    if "findings" not in serialised:
        serialised["findings"] = []
        
    return serialised

# \u2500\u2500 STATE & NAVIGATION \u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500

if "stage" not in st.session_state:
    st.session_state.stage = "catalog"
if "current_arch" not in st.session_state:
    st.session_state.current_arch = {}
if "review_result" not in st.session_state:
    st.session_state.review_result = None

# Sidebar Configuration & Health Warning
is_api_online = get_db_health()

with st.sidebar:
    st.markdown("""
    <div style="display:flex; align-items:center; gap:8px; margin-bottom: 20px;">
        <div style="background-color:#3B82F6; color:#FFFFFF; padding:6px 10px; border-radius:6px; font-weight:bold; font-size:22px;">\U0001f6e1\ufe0f</div>
        <div>
            <div style="font-weight:bold; font-size:18px; color:#F3F4F6; line-height:1.2;">ArchGuard</div>
            <div style="font-size:10px; color:#9CA3AF;">Unified Governance Suite</div>
        </div>
    </div>
    """, unsafe_allow_html=True)
    
    if not is_api_online:
        st.warning("\u26a0\ufe0f Offline Mode: Backend API database is unreachable. Reviews will run locally and queue for sync.")
        queued_count = get_queued_count()
        if queued_count > 0:
            st.info(f"Local queue has {queued_count} reviews.")
            if st.button("\U0001f504 Sync Local Queue", use_container_width=True):
                run_sync_action()
    else:
        st.success("\u2705 Connected to Governance Registry")
        queued_count = get_queued_count()
        if queued_count > 0:
            st.warning(f"Found {queued_count} queued reviews offline.")
            if st.button("\U0001f504 Push to Database", use_container_width=True):
                run_sync_action()

    st.divider()

    st.subheader("Navigation")
    menu_options = [
        "Upload Architecture",
        "Recent Reviews",
        "Tracking & Governance",
        "Project View",
        "Comparison Engine"
    ]
    if "nav_selection" not in st.session_state:
        st.session_state["nav_selection"] = "Upload Architecture"
    if st.session_state.get("nav_selection_override"):
        st.session_state["nav_selection"] = st.session_state["nav_selection_override"]
        st.session_state["nav_selection_override"] = None
        
    default_idx = 0
    if st.session_state["nav_selection"] in menu_options:
        default_idx = menu_options.index(st.session_state["nav_selection"])
        
    nav_radio = st.radio(
        "Menu Scope",
        menu_options,
        index=default_idx,
        label_visibility="collapsed",
        key="nav_radio"
    )
    nav_selection = nav_radio
    st.session_state["nav_selection"] = nav_selection
    
    st.divider()
    st.markdown("**Verdict Legend**")
    st.markdown("\U0001f7e2 **PASS** \u2014 No critical/high issues")
    st.markdown("\U0001f7e1 **CONDITIONAL PASS** \u2014 Highs present; no criticals")
    st.markdown("\U0001f534 **FAIL** \u2014 Critical issues found")

# --- POPUP DETAILS DIALOG (Streamlit Modal Dialog) ---
def get_verdict_badge(verdict: str):
    v = str(verdict).upper()
    if "PASS" in v and "CONDITION" not in v:
        return f'<span class="badge badge-pass">PASS</span>'
    elif "CONDITION" in v or "PWC" in v:
        return f'<span class="badge badge-pwc">CONDITIONAL PASS</span>'
    else:
        return f'<span class="badge badge-fail">FAIL</span>'

def get_severity_badge(severity: str):
    s = str(severity).upper()
    if s == "CRITICAL":
        return f'<span class="badge badge-crit">{s}</span>'
    elif s == "HIGH":
        return f'<span class="badge badge-high">{s}</span>'
    elif s == "MEDIUM":
        return f'<span class="badge badge-med">{s}</span>'
    elif s == "LOW":
        return f'<span class="badge badge-low">{s}</span>'
    else:
        return f'<span class="badge badge-info">{s}</span>'

def resolve_display_image(ref: str) -> str:
    if not ref:
        return "ui/sample_secure.png"
    ref_clean = str(ref).strip().strip("'\"")
    ext = os.path.splitext(ref_clean)[1].lower()
    if ext in {".png", ".jpg", ".jpeg", ".svg", ".webp", ".gif"}:
        if os.path.exists(ref_clean):
            return ref_clean
    if "vulnerable" in ref_clean.lower():
        fallback = "ui/sample_vulnerable.png"
    else:
        fallback = "ui/sample_secure.png"
    if os.path.exists(fallback):
        return fallback
    return "ui/sample_secure.png"

@st.dialog("Version Details", width="large")
def render_details_dialog(v_detail):
    doc = v_detail.get("raw_doc") or {}
    snap = doc.get("summary_snapshot") or {}
    report = doc.get("analysis") or {}
    findings = report.get("findings") or []
    remediations = report.get("remediation") or []
    
    st.markdown(f"### {v_detail.get('project_name')} \u2014 Version {v_detail.get('version')}")
    st.markdown("---")
    
    # Dialog Horizontal Tabs
    tab_ov, tab_rk, tab_rec, tab_met, tab_json = st.tabs([
        "Overview", 
        f"Risks ({len(findings)})", 
        f"Recommendations ({len(remediations)})", 
        "Metrics", 
        "Full JSON"
    ])
    
    with tab_ov:
        ov_col_left, ov_col_right = st.columns([1, 1])
        
        with ov_col_left:
            score_val = float(snap.get('overall_score') or 0.0)
            verdict_val = snap.get('verdict') or 'FAIL'
            gate_val = str(report.get('gate_decision') or 'BLOCK').upper()
            high_sev = v_detail.get('highest_severity') or 'INFO'
            
            st.markdown(f"""
            <div style="background-color:#161B22; border:1px solid #30363D; border-radius:8px; padding:12px; margin-bottom:12px;">
                <div style="font-size:11px; color:#9CA3AF; font-weight:500; text-transform:uppercase;">Overall Score</div>
                <div style="font-size:26px; font-weight:bold; color:#3B82F6; margin:4px 0;">{score_val:.1f} / 100</div>
                <div style="margin-bottom:6px;">Verdict: {get_verdict_badge(verdict_val)}</div>
                <div style="font-size:12px; color:#F3F4F6;">Gate Decision: <code>{gate_val}</code></div>
                <div style="font-size:12px; color:#F3F4F6; margin-top:2px;">Highest Severity: {get_severity_badge(high_sev)}</div>
            </div>
            """, unsafe_allow_html=True)
            
            st.markdown("**Findings Severity Counts**")
            st.markdown(f"""
            - Critical: `{snap.get('critical', 0)}`
            - High: `{snap.get('high', 0)}`
            - Medium: `{snap.get('medium', 0)}`
            - Low: `{snap.get('low', 0)}`
            """)
            
            st.markdown("**Architecture Diagram**")
            ref = doc.get("diagram", {}).get("reference", "ui/sample_secure.png")
            display_ref = resolve_display_image(ref)
            st.image(display_ref, use_container_width=True)
 
        with ov_col_right:
            st.markdown("**Risk Summary**")
            st.markdown(f"""
            - Critical severity: `{snap.get('critical', 0)}` open
            - High severity: `{snap.get('high', 0)}` open
            - Medium severity: `{snap.get('medium', 0)}` open
            - Low severity: `{snap.get('low', 0)}` open
            """)
            
            st.markdown("**Top Risks**")
            if not findings:
                st.write("No risks identified.")
            else:
                for idx, f in enumerate(findings[:3], 1):
                    f_title = f.get('title') or "Untitled Finding"
                    f_sev = f.get('severity') or "INFO"
                    f_sev_str = f_sev.value if hasattr(f_sev, "value") else str(f_sev)
                    st.markdown(f"{idx}. \U0001f6a9 **{f_title}** {get_severity_badge(f_sev_str)}", unsafe_allow_html=True)
                    components = f.get("affected_components", [])
                    if components:
                        st.markdown(f"&nbsp;&nbsp;&nbsp;&nbsp;*Affected Components:* {', '.join(components)}")
                
        st.markdown("---")
        st.markdown("**Version Information**")
        st.markdown(f"""
        - Uploaded At: `{v_detail.get('uploaded_at')}`
        - Uploaded By: `{doc.get('diagram', {}).get('uploaded_by', 'Admin')}`
        - Review ID: `{report.get('review_id', doc.get('_id'))}`
        - Schema Version: `{doc.get('analysis', {}).get('schema_version', '1.0.0')}`
        """)
        
    with tab_rk:
        st.subheader("Analysis Findings")
        if not findings:
            st.success("No findings in this version. Design is clean!")
        else:
            for f in findings:
                f_title = f.get('title') or "Untitled Finding"
                f_sev = f.get('severity') or "INFO"
                f_sev_str = f_sev.value if hasattr(f_sev, "value") else str(f_sev)
                with st.expander(f"{f_title} \u2014 {f_sev_str}"):
                    st.write(f"**Category:** {str(f.get('category') or '').title()}")
                    st.write(f"**Affected Components:** {', '.join(f.get('affected_components') or [])}")
                    st.write(f"**Evidence:** {f.get('evidence') or ''}")
                    st.write(f"**Controls:** {', '.join(f.get('controls') or [])}")
                    if f.get("recommendation"):
                        st.info(f"**Recommendation:** {f.get('recommendation')}")
                    
    with tab_rec:
        st.subheader("Actionable Remediations")
        if not remediations:
            # Fallback
            remediations = [
                {"title": "Enable encryption at rest", "fix": "Set KMS key for database and storage components.", "priority_rank": 1, "effort": "Medium"},
                {"title": "Restrict broad SG rules", "fix": "Limit CIDR boundaries to trusted internal subnets.", "priority_rank": 2, "effort": "Low"}
            ]
        for r in remediations:
            st.markdown(f"\U0001f511 **{r.get('title')}** (Priority: #{r.get('priority_rank')})")
            st.markdown(f"- *Fix:* {r.get('fix')}")
            st.markdown(f"- *Effort Estimate:* `{r.get('effort')}`")
            st.markdown("---")
            
    with tab_met:
        st.subheader("Architecture Ratings")
        c_col1, c_col2 = st.columns(2)
        c_col1.metric("Overall Deductions", len(findings) * 5)
        c_col2.metric("Total Components", len(report.get("nodes", [])) or len(report.get("canonical_model", {}).get("nodes", [])))
        
        st.markdown("**Vulnerability Density**")
        comp_counts = len(report.get("nodes", [])) or len(report.get("canonical_model", {}).get("nodes", [])) or 1
        density = len(findings) / comp_counts
        st.progress(min(1.0, density))
        st.write(f"{density:.2f} findings per component")
        
    with tab_json:
        st.subheader("Original Report JSON")
        st.markdown(format_json_html(report), unsafe_allow_html=True)
        
    st.markdown("<br>", unsafe_allow_html=True)
    
    # Download JSON
    raw_rep_json = json.dumps(report, indent=2)
    st.download_button(
        label="\U0001f4e5 Download JSON Report",
        data=raw_rep_json,
        file_name=f"report_{v_detail.get('project_name')}_v{v_detail.get('version')}.json",
        mime="application/json",
        key="btn_download_dialog"
    )
    
    if st.button("Close Details Report", key="btn_close_dialog"):
        st.rerun()

# \u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550
# PAGE 1 \u2014 UPLOAD ARCHITECTURE
# \u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550
try:
    if nav_selection == "Upload Architecture":
        st.header("\U0001f4e4 Review & Upload Architecture")
    
        if st.session_state.stage == "catalog":
            st.subheader("\U0001f4da Catalog of Services")
            st.markdown(
                """
                Welcome to the ArchGuard Architecture Review Wizard. This pipeline guides you through validating cloud architecture diagrams:
            
                - \U0001f6e1\ufe0f **Well-Architected Analysis:** Validates your AWS diagrams against the AWS Well-Architected Framework.
                - \U0001f4d0 **Diagram Ingest:** Parses Draw.io / XML files or reads PNG / JPG designs using Claude vision intelligence.
                - \U0001f5c2\ufe0f **Automated Tracking:** Automatically versions your designs and saves them in the central Registry & Governance dashboard.
                - \U0001f6a8 **Risk Lifecycle Tracking:** Track vulnerabilities from NEW/OPEN to RESOLVED across iterations.
                """
            )
        
            st.divider()
            if st.button("\u25b6 Start Review Process", type="primary"):
                st.session_state.stage = "arch_info"
                st.rerun()
            
        elif st.session_state.stage == "arch_info":
            st.subheader("\U0001f4dd Project Scope & Version metadata")
        
            # Load project list from API if online
            db_projects = get_projects() if is_api_online else []
            proj_names = [p["name"] for p in db_projects]
        
            st.write("Link this design to an existing project scope or start a one one.")
        
            # Initialize session state keys for the inputs if not present, and re-sync
            # the smart default whenever project availability flips (e.g. the user's
            # first visit had no projects yet, but one now exists after creating it) —
            # otherwise the radio silently keeps showing the New Project fields forever.
            has_projects = bool(proj_names)
            if "proj_context" not in st.session_state or st.session_state.get("_proj_context_has_projects") != has_projects:
                st.session_state.proj_context = "Choose Existing Project" if has_projects else "Start New Project"
            st.session_state["_proj_context_has_projects"] = has_projects
            
            if proj_names:
                selected_project_type = st.radio("Project Context", ["Choose Existing Project", "Start New Project"], horizontal=True, key="proj_context")
                if selected_project_type == "Choose Existing Project":
                    proj_name = st.selectbox("Select Project", proj_names)
                    new_proj_desc = ""
                else:
                    proj_name = st.text_input("New Project Name", placeholder="e.g. Payments Gateway")
                    new_proj_desc = st.text_input("New Project Description")
            else:
                st.info("No projects found in database. Please enter a name to start a new project scope.")
                proj_name = st.text_input("New Project Name", placeholder="e.g. Payments Gateway")
                new_proj_desc = st.text_input("New Project Description")
            
            owner = st.text_input("Uploaded By / Owner", value="Admin")
            fmt = st.selectbox("Diagram Format", ["drawio", "xml", "jpg", "jpeg", "png"])
        
            col_btn1, col_btn2 = st.columns([1, 8])
            with col_btn1:
                back_clicked = st.button("\u2190 Back")
            with col_btn2:
                continue_clicked = st.button("Continue", type="primary")
            
            if continue_clicked:
                if not proj_name or not owner:
                    st.error("Project name and owner are required.")
                else:
                    st.session_state.current_arch = {
                        "project_name": proj_name,
                        "owner": owner,
                        "format": fmt,
                        "new_desc": new_proj_desc or "Enterprise Project"
                    }
                    st.session_state.stage = "upload"
                    st.rerun()
                
            if back_clicked:
                st.session_state.stage = "catalog"
                st.rerun()
            
        elif st.session_state.stage == "upload":
            arch = st.session_state.current_arch
            st.subheader(f"\U0001f4e4 Upload File \u2014 Project: {arch['project_name']}")
            st.write(f"Owner: `{arch['owner']}` | Format: `{arch['format']}`")
        
            uploaded_file = st.file_uploader(
                "Select architecture diagram file",
                type=["drawio", "xml", "jpg", "jpeg", "png"],
                help="XML/Draw.io parsed deterministically. Images require ANTHROPIC_API_KEY for vision ingestion."
            )
        
            if uploaded_file:
                ext = Path(uploaded_file.name).suffix.lower().lstrip(".")
                expected = arch["format"].lower()
                if ext != expected and not (expected in ("jpg", "jpeg") and ext in ("jpg", "jpeg")):
                    st.warning(f"Warning: Selected file is `.{ext}`, but expected format is `{expected}`.")
                else:
                    st.success("Format matches specification \u2705")
                
                st.success(f"File loaded: **{uploaded_file.name}** ({len(uploaded_file.getvalue()):,} bytes)")

                # ── Compliance rule packs ─────────────────────────────────
                st.markdown("#### \U0001f4cb Compliance Rule Packs")
                available_packs = list_available_rule_packs()
                pack_labels = {p["pack_id"]: p["name"] for p in available_packs}
                selected_pack_ids = st.multiselect(
                    "Test the architecture against:",
                    options=list(pack_labels.keys()),
                    default=["aws_well_architected"],
                    format_func=lambda pid: pack_labels.get(pid, pid),
                    key="selected_rule_packs",
                    help="AWS Well-Architected is the baseline check. Add HIPAA / RBI to also test against those compliance frameworks.",
                )

                # ── Custom policies ───────────────────────────────────────
                if "custom_policies" not in st.session_state:
                    st.session_state.custom_policies = []

                with st.expander("➕ Custom Policies", expanded=False):
                    st.caption(
                        "Write any policy in plain English — an AI reviewer checks the architecture "
                        "against it. Requires ANTHROPIC_API_KEY to be set; without it these policies "
                        "are skipped."
                    )
                    with st.form("add_custom_policy", clear_on_submit=True):
                        c_title = st.text_input("Policy title", placeholder="e.g. Lambda functions must have a DLQ")
                        c_policy_text = st.text_area(
                            "Policy",
                            placeholder="Describe the rule the architecture must satisfy, e.g. "
                                        "\"Every database must sit behind an application load balancer, "
                                        "never receive traffic directly from the internet.\"",
                        )
                        c_severity = st.selectbox("Severity", ["CRITICAL", "HIGH", "MEDIUM", "LOW"])
                        c_recommendation = st.text_area("Recommendation (shown when this policy fails)")
                        if st.form_submit_button("Add Policy") and c_title and c_policy_text:
                            st.session_state.custom_policies.append({
                                "id": f"CUSTOM-{len(st.session_state.custom_policies) + 1}",
                                "title": c_title,
                                "policy_text": c_policy_text,
                                "severity": c_severity,
                                "recommendation": c_recommendation,
                            })

                    for i, p in enumerate(st.session_state.custom_policies):
                        cols = st.columns([5, 1])
                        cols[0].write(f"**{p['id']}** — {p['title']} ({p['severity']}): {p['policy_text']}")
                        if cols[1].button("Remove", key=f"rm_custom_{i}"):
                            st.session_state.custom_policies.pop(i)
                            st.rerun()

                # Initialize pipeline_error in session_state if not present
                if "pipeline_error" not in st.session_state:
                    st.session_state.pipeline_error = None
                
                # If there's an error, display it first!
                if st.session_state.get("pipeline_error"):
                    err = st.session_state.pipeline_error
                    render_error_page(err["type"], err["details"])
                    if st.button("\U0001f504 Try Again", key="btn_clear_pipeline_err"):
                        st.session_state.pipeline_error = None
                        st.rerun()
                    
                if st.button("\u25b6 Run Review Pipeline", type="primary"):
                    st.session_state.pipeline_error = None
                
                    # Check extension format first
                    ext = Path(uploaded_file.name).suffix.lower()
                    if ext not in (".drawio", ".xml", ".png", ".jpg", ".jpeg"):
                        st.session_state.pipeline_error = {
                            "type": "unsupported_format",
                            "details": f"File extension: {ext}"
                        }
                        st.rerun()
                
                    # Live project scope info updates during review
                    st.markdown(f"""
                    <div style="background-color:#161B22; border:1px solid #30363D; border-radius:8px; padding:16px; margin-bottom:16px;">
                        <h4 style="margin:0; color:#3B82F6;">\U0001f504 Running Architecture Review...</h4>
                        <table style="width:100%; border:none; margin-top:8px; font-size:13px; color:#F3F4F6;">
                            <tr style="background:transparent;"><td style="padding:2px 0; border:none; font-weight:bold; width:140px;">Project Name:</td><td style="padding:2px 0; border:none;">{arch['project_name']}</td></tr>
                            <tr style="background:transparent;"><td style="padding:2px 0; border:none; font-weight:bold;">Owner / Uploaded By:</td><td style="padding:2px 0; border:none;">{arch['owner']}</td></tr>
                            <tr style="background:transparent;"><td style="padding:2px 0; border:none; font-weight:bold;">File Format:</td><td style="padding:2px 0; border:none;">{arch['format'].upper()}</td></tr>
                            <tr style="background:transparent;"><td style="padding:2px 0; border:none; font-weight:bold;">Target Version:</td><td style="padding:2px 0; border:none;">Next Version</td></tr>
                        </table>
                    </div>
                    """, unsafe_allow_html=True)
                
                    status_placeholder = st.empty()
                    progress_bar = st.progress(0)
                
                    stages = [
                        ("Uploading Diagram", 0.1),
                        ("Parsing Diagram Layout", 0.25),
                        ("Vision Analysis / Extraction", 0.4),
                        ("Graph Construction", 0.55),
                        ("Agent Compliance Review", 0.7),
                        ("Rule-Pack Evaluation", 0.8),
                        ("Generating Governance Report", 0.9),
                        ("Saving Version History", 0.95),
                        ("Completed Successfully", 1.0)
                    ]
                
                    try:
                        # Run steps up to Agent Compliance Review
                        for label, val in stages[:5]:
                            status_placeholder.info(f"\u26a1 **Current Step:** {label}...")
                            progress_bar.progress(int(val * 100))
                            time.sleep(0.3)
                        
                        diagram_bytes = uploaded_file.getvalue()
                        filename = uploaded_file.name

                        custom_rules = [
                            {
                                "id": p["id"],
                                "title": p["title"],
                                "severity": p["severity"],
                                "check_type": "llm_custom",
                                "policy_text": p["policy_text"],
                                "recommendation": p.get("recommendation", ""),
                                "reference": "Custom Policy",
                                "controls": [p["id"]],
                            }
                            for p in st.session_state.get("custom_policies", [])
                        ]

                        # 1. Pipeline execution: Run locally or call API depending on health
                        if is_api_online:
                            url = f"{BACKEND_URL}/reviews"
                            files = {"diagram": (filename, diagram_bytes)}
                            data = {
                                "project_name": arch["project_name"],
                                "uploaded_by": arch["owner"],
                                "compliance_profile": "default",
                                "rule_pack_ids": ",".join(selected_pack_ids),
                                "custom_rules": json.dumps(custom_rules),
                            }
                            res = httpx.post(url, files=files, data=data, timeout=30.0)
                            if res.status_code == 201:
                                result = res.json()
                            elif res.status_code == 500:
                                st.session_state.pipeline_error = {
                                    "type": "internal_error",
                                    "details": res.text
                                }
                                st.rerun()
                            else:
                                st.session_state.pipeline_error = {
                                    "type": "internal_error",
                                    "details": f"API returned status {res.status_code}: {res.text}"
                                }
                                st.rerun()
                        else:
                            # FALLBACK: Execute locally in-process when API is down
                            try:
                                result = run_review_local(diagram_bytes, filename, selected_pack_ids, custom_rules)
                            except Exception as parse_err:
                                err_str = str(parse_err).lower()
                                if "xml" in err_str or "syntax" in err_str or "parse" in err_str or "corrupt" in err_str:
                                    st.session_state.pipeline_error = {
                                        "type": "corrupted_file",
                                        "details": str(parse_err)
                                    }
                                else:
                                    st.session_state.pipeline_error = {
                                        "type": "internal_error",
                                        "details": str(parse_err)
                                    }
                                st.rerun()
                            
                        # Run remaining steps
                        for label, val in stages[5:]:
                            status_placeholder.info(f"\u26a1 **Current Step:** {label}...")
                            progress_bar.progress(int(val * 100))
                            time.sleep(0.3)
                        
                        st.session_state.review_result = result
                        st.session_state.stage = "results"
                    
                        if not is_api_online:
                            # Queue review locally for later sync
                            from tracking.event_interface import publish_review_event
                            import asyncio
                            queued = asyncio.run(publish_review_event(
                                project_name=arch["project_name"],
                                raw_report=result,
                                diagram_filename=filename,
                                diagram_bytes=diagram_bytes,
                                uploaded_by=arch["owner"]
                            ))
                        st.rerun()
                    
                    except Exception as run_err:
                        logger.error("Error during run review: %s", run_err, exc_info=True)
                        if not st.session_state.pipeline_error:
                            st.session_state.pipeline_error = {
                                "type": "internal_error",
                                "details": str(run_err)
                            }
                        st.rerun()
                        
            if st.button("\u2190 Back"):
                st.session_state.stage = "arch_info"
                st.rerun()
            
        elif st.session_state.stage == "results":
            arch = st.session_state.current_arch
            result = st.session_state.review_result
        
            st.subheader("\U0001f3af Review Results")
            st.write(f"Project Scope: `{arch.get('project_name')}`")
        
            verdict = result.get("verdict") or "FAIL"
            score = result.get("score") or 0.0
            gate = result.get("gate_decision") or "BLOCK"
        
            # Display Score & Verdict banner
            v_color = SUCCESS_COLOR if verdict == "PASS" else (WARNING_COLOR if "CONDITION" in verdict or "PWC" in verdict else DANGER_COLOR)
            st.markdown(
                f"<h2 style='color:{v_color}'>{verdict} &nbsp; (Score {score:.1f}/100) &nbsp; Gate: {gate.upper()}</h2>",
                unsafe_allow_html=True
            )
            st.divider()
        
            # Score breakdowns
            scores = result.get("scores", {})
            if scores:
                cols = st.columns(min(len(scores), 4))
                for i, (k, v) in enumerate(scores.items()):
                    if k == "overall":
                        continue
                    with cols[i % len(cols)]:
                        st.metric(k.replace("_", " ").title(), f"{v:.1f}/100")
                st.divider()
            
            # Findings List
            findings = result.get("findings", [])
            st.subheader(f"Findings ({len(findings)})")
        
            if not findings:
                st.success("No risks identified! Design conforms to standard rules.")
            else:
                sorted_findings = sorted(
                    findings,
                    key=lambda x: ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"].index(x.get("severity", "INFO")),
                )
                for idx, f in enumerate(sorted_findings, 1):
                    sev = f.get("severity", "INFO")
                    emoji = {"CRITICAL": "\U0001f534", "HIGH": "\U0001f7e0", "MEDIUM": "\U0001f7e1", "LOW": "\U0001f535", "INFO": "\u26aa"}.get(sev, "\u26aa")
                
                    with st.container(border=True):
                        st.markdown(f"##### {emoji} {idx}. [{sev}] {f.get('title')}")
                    
                        comps = f.get("affected_components", [])
                        if comps:
                            st.markdown(f"**Components:** {', '.join(comps)}")
                        
                        st.markdown(f"**Evidence:** {f.get('evidence', '')}")
                    
                        controls = f.get("controls", [])
                        if controls:
                            st.markdown(f"**Flagged controls:** `{', '.join(controls)}`")
                        
                        rec = f.get("recommendation")
                        if rec:
                            st.info(f"**Recommendation:** {rec}")
                        
            st.divider()
            with st.expander("Raw JSON Report payload"):
                st.markdown(format_json_html(result), unsafe_allow_html=True)
            
            if st.button("\u2705 Finish & Return to Catalog", type="primary"):
                st.session_state.review_result = None
                st.session_state.stage = "catalog"
                st.rerun()

    # \u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550
    # PAGE 2 \u2014 RECENT REVIEWS
    # \u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550
    elif nav_selection == "Recent Reviews":
        st.header("Recent Architecture Versions")
        st.markdown("List of all analyzed architecture diagram versions. Click '\u22ee' to open the Details Modal.")
    
        if not is_api_online:
            st.info("Governance database is currently offline. Recent reviews table is not available.")
        else:
            # Fetch all projects
            db_projects = get_projects()
            p_name_map = {p["_id"]: p["name"] for p in db_projects}
            p_id_map = {p["name"]: p["_id"] for p in db_projects}
        
            all_db_analyses = []
            for p in db_projects:
                res_a = api_request("GET", f"/api/v1/project/{p['_id']}/versions")
                if res_a and res_a.status_code == 200:
                    all_db_analyses.extend(res_a.json())
                
            versions_list = []
            for a in all_db_analyses:
                snap = a.get("summary_snapshot", {})
                findings = a.get("analysis", {}).get("findings", [])
            
                severities = [f.get("severity", "INFO") for f in findings]
                highest_sev = "INFO"
                for s in ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]:
                    if s in severities:
                        highest_sev = s
                        break
                    
                raw_time = a.get("timestamp", "")
                try:
                    dt = datetime.fromisoformat(raw_time.replace("Z", ""))
                    formatted_time = dt.strftime("%b %d, %Y %I:%M %p")
                except Exception:
                    formatted_time = raw_time[:19].replace("T", " ") if raw_time else ""
                
                versions_list.append({
                    "id": a["_id"],
                    "project_id": a["project_id"],
                    "project_name": p_name_map.get(a["project_id"], "Unknown"),
                    "version": a["version"],
                    "uploaded_at": formatted_time,
                    "raw_timestamp": a.get("timestamp", ""),
                    "score": snap.get("overall_score", 0.0),
                    "verdict": snap.get("verdict", "FAIL"),
                    "highest_severity": highest_sev,
                    "risks_count": len(findings),
                    "raw_doc": a
                })
            
            versions_list = sorted(versions_list, key=lambda x: x["raw_timestamp"], reverse=True)
        
            # Filters bar
            col_s1, col_s2, col_s3, col_s4 = st.columns([2, 1, 1, 1])
            search_q = col_s1.text_input("Search Project...", placeholder="Type project name...")
            verdict_q = col_s2.selectbox("Filter Verdict", ["All Verdicts", "PASS", "PASS_WITH_CONDITIONS", "FAIL"])
            page_size = col_s3.selectbox("Page Size", [5, 10, 20], index=1)
        
            # Apply filters
            filtered_versions = list(versions_list)
            if search_q.strip():
                filtered_versions = [v for v in filtered_versions if search_q.lower() in v["project_name"].lower()]
            if verdict_q != "All Verdicts":
                filtered_versions = [v for v in filtered_versions if v["verdict"] == verdict_q]
            
            # Pagination
            total_items = len(filtered_versions)
            total_pages = max(1, (total_items + page_size - 1) // page_size)
        
            if "recent_page" not in st.session_state:
                st.session_state["recent_page"] = 1
            if st.session_state["recent_page"] > total_pages:
                st.session_state["recent_page"] = total_pages
            
            start_idx = (st.session_state["recent_page"] - 1) * page_size
            end_idx = min(start_idx + page_size, total_items)
            visible_versions = filtered_versions[start_idx:end_idx]
        
            # Table Grid Layout
            st.markdown("<br>", unsafe_allow_html=True)
            h_cols = st.columns([2.5, 0.8, 2.5, 0.8, 1.5, 1.5, 0.8, 0.8])
            h_cols[0].markdown("**Project**")
            h_cols[1].markdown("**Ver.**")
            h_cols[2].markdown("**Uploaded At**")
            h_cols[3].markdown("**Score**")
            h_cols[4].markdown("**Verdict**")
            h_cols[5].markdown("**Severity**")
            h_cols[6].markdown("**Risks**")
            h_cols[7].markdown("**Action**")
            st.markdown("<hr style='margin:4px 0 8px 0; border:0; border-top:1px solid #30363D;'>", unsafe_allow_html=True)
        
            if not visible_versions:
                st.info("No architecture versions found.")
            else:
                for idx, v in enumerate(visible_versions):
                    row_cols = st.columns([2.5, 0.8, 2.5, 0.8, 1.5, 1.5, 0.8, 0.8])
                    row_cols[0].write(v["project_name"])
                    row_cols[1].write(f"v{v['version']}")
                    row_cols[2].write(v["uploaded_at"])
                    row_cols[3].write(f"{v['score']:.1f}")
                    row_cols[4].markdown(get_verdict_badge(v["verdict"]), unsafe_allow_html=True)
                    row_cols[5].markdown(get_severity_badge(v["highest_severity"]), unsafe_allow_html=True)
                    row_cols[6].write(f"&nbsp;&nbsp;{v['risks_count']}")
                
                    with row_cols[7]:
                        with st.popover("\u22ee", help="Action Menu"):
                            # 1. View Details
                            if st.button("\U0001f441\ufe0f View Details", key=f"act_view_{v['id']}_{idx}"):
                                st.session_state["selected_version_id"] = v["id"]
                                st.rerun()
                        
                            # 2. Download JSON
                            raw_json_str = json.dumps(v["raw_doc"].get("analysis", {}), indent=2)
                            st.download_button(
                                label="\U0001f4e5 Download JSON",
                                data=raw_json_str,
                                file_name=f"report_{v['project_name']}_v{v['version']}.json",
                                mime="application/json",
                                key=f"act_dl_{v['id']}_{idx}"
                            )
                        
                            # 3. Open Diagram
                            if st.button("\U0001f5bc\ufe0f Open Diagram", key=f"act_diag_{v['id']}_{idx}"):
                                st.session_state["selected_diagram_version_id"] = v["id"]
                                st.rerun()
                        
                            # 4. Delete
                            if st.button("\U0001f5d1\ufe0f Delete Version", key=f"act_del_{v['id']}_{idx}"):
                                res_del = api_request("DELETE", f"/api/v1/analysis/{v['id']}")
                                if res_del and res_del.status_code == 200:
                                    st.success("Version deleted successfully!")
                                    time.sleep(1.0)
                                    st.rerun()
                                else:
                                    st.error("Failed to delete version.")
                        
                            # 5. Compare
                            if st.button("\u2696\ufe0f Compare", key=f"act_comp_{v['id']}_{idx}"):
                                st.session_state["compare_target_version"] = v
                                st.session_state["nav_selection_override"] = "Comparison Engine"
                                st.rerun()
                            
                st.markdown("<br>", unsafe_allow_html=True)
                col_f1, col_f2 = st.columns([2, 1])
                col_f1.write(f"Showing {start_idx+1} to {end_idx} of {total_items} results")
            
                p_cols = col_f2.columns(5)
                if p_cols[0].button("\u25c0", disabled=(st.session_state["recent_page"] == 1), key="btn_prev"):
                    st.session_state["recent_page"] -= 1
                    st.rerun()
                p_cols[1].write(f"Page {st.session_state['recent_page']} / {total_pages}")
                if p_cols[2].button("\u25b6", disabled=(st.session_state["recent_page"] == total_pages), key="btn_next"):
                    st.session_state["recent_page"] += 1
                    st.rerun()

            # Trigger Dialog Modal
            if st.session_state.get("selected_version_id"):
                v_id = st.session_state["selected_version_id"]
                st.session_state["selected_version_id"] = None
                v_detail_doc = next((item for item in versions_list if item["id"] == v_id), None)
                if v_detail_doc:
                    render_details_dialog(v_detail_doc)
                
            # Trigger Diagram Dialog Modal
            if st.session_state.get("selected_diagram_version_id"):
                v_id = st.session_state["selected_diagram_version_id"]
                st.session_state["selected_diagram_version_id"] = None
                v_detail_doc = next((item for item in versions_list if item["id"] == v_id), None)
                if v_detail_doc:
                    st.markdown("---")
                    st.subheader(f"\U0001f5bc\ufe0f Architecture Diagram: {v_detail_doc['project_name']} (v{v_detail_doc['version']})")
                    doc = v_detail_doc["raw_doc"]
                    ref = doc.get("diagram", {}).get("reference", "ui/sample_secure.png")
                    display_ref = resolve_display_image(ref)
                    st.image(display_ref, use_container_width=True)
                    if st.button("Close Diagram Viewer", key="btn_close_diag_viewer"):
                        st.rerun()


    # \u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550
    # PAGE 3 \u2014 TRACKING & GOVERNANCE (DASHBOARD)
    # \u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550
    elif nav_selection == "Tracking & Governance":
        st.header("Governance Dashboard")
        st.markdown("Centralized view of compliance and security posture across all projects.")
        st.divider()
    
        if not is_api_online:
            st.info("Governance dashboard metrics are not available because the backend database is offline.")
        else:
            db_projects = get_projects()
            p_id_map = {p["name"]: p["_id"] for p in db_projects}
        
            # Filters Header Bar
            col_logo, col_title, col_filters = st.columns([1, 4, 3])
            with col_filters:
                filt_col1, filt_col2 = st.columns(2)
                proj_names = ["All Projects"] + [p["name"] for p in db_projects]
                selected_proj = filt_col1.selectbox("Scope Project", proj_names)
                date_range = filt_col2.date_input("Date Scope", value=[date(2025, 7, 2), date(2026, 7, 2)])
            
            metrics_path = "/api/v1/dashboard"
            if selected_proj != "All Projects":
                pid = p_id_map.get(selected_proj)
                if pid:
                    metrics_path += f"?project_id={pid}"
                
            res = api_request("GET", metrics_path)
            metrics = res.json() if res and res.status_code == 200 else {}
        
            # KPI Row
            k1, k2, k3, k4, k5, k6 = st.columns(6)
            with k1:
                st.metric("Total Projects", metrics.get("total_projects", len(db_projects)))
            with k2:
                st.metric("Total Reviews", metrics.get("total_analyses", 0))
            with k3:
                st.metric("Avg Governance Score", f"{metrics.get('average_score', 0.0):.1f} / 100")
            with k4:
                st.metric("Compliance Rate", f"{metrics.get('average_compliance', 0.0):.1f}%")
            with k5:
                st.metric("Security Score", f"{metrics.get('average_security', 0.0):.1f}%")
            with k6:
                st.metric("Open Risks", metrics.get("open_risks", 0))
            
            st.markdown("<br>", unsafe_allow_html=True)
        
            # Analytics charts
            ch1, ch2, ch3 = st.columns([1.2, 1.5, 1.2])
        
            # Fetch Risks
            path_risks = "/api/v1/risks"
            if selected_proj != "All Projects":
                pid = p_id_map.get(selected_proj)
                if pid:
                    path_risks += f"?project_id={pid}"
            res_r = api_request("GET", path_risks)
            risks_list = res_r.json() if res_r and res_r.status_code == 200 else []
        
            with ch1:
                # Risk Severity distribution donut chart
                severity_counts = Counter([r["severity"] for r in risks_list if r.get("status") in ("NEW", "OPEN", "RECURRING")])
                if not severity_counts:
                    severity_counts = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
                
                fig_donut1 = px.pie(
                    names=list(severity_counts.keys()),
                    values=list(severity_counts.values()),
                    title="Risk Severity Distribution",
                    color=list(severity_counts.keys()),
                    color_discrete_map={
                        "CRITICAL": DANGER_COLOR,
                        "HIGH": "#EA580C",
                        "MEDIUM": WARNING_COLOR,
                        "LOW": "#8B5CF6",
                        "INFO": "#3B82F6"
                    },
                    hole=0.55
                )
                fig_donut1.update_layout(
                    title=dict(text="Risk Severity Distribution", font=dict(color="#FFFFFF")),
                    font=dict(color="#FFFFFF"),
                    legend=dict(font=dict(color="#FFFFFF")),
                    margin=dict(l=10, r=10, t=40, b=10),
                    plot_bgcolor="#0E1117",
                    paper_bgcolor="#0E1117",
                    height=260
                )
                st.plotly_chart(fig_donut1, use_container_width=True)
                st.markdown(f"<div style='text-align:center; font-size:12px; color:#FFFFFF; font-weight:600; margin-top:-20px;'>Total Risks: {sum(severity_counts.values())}</div>", unsafe_allow_html=True)
            
            with ch2:
                # Governance Score Trend line chart
                trends = metrics.get("trends", [])
                if trends:
                    trends_sorted = sorted(trends, key=lambda x: x["timestamp"])
                    x_vals = [datetime.fromisoformat(t["timestamp"].replace("Z", "")).strftime("%b %d") for t in trends_sorted]
                    y_vals = [t["score"] for t in trends_sorted]
                else:
                    x_vals = ["V1", "V2"]
                    y_vals = [0, 0]
                
                fig_trend = go.Figure()
                fig_trend.add_trace(go.Scatter(
                    x=x_vals,
                    y=y_vals,
                    mode='lines+markers',
                    name='Average Score',
                    line=dict(color=PRIMARY_COLOR, width=2.5),
                    marker=dict(size=7, color=PRIMARY_COLOR)
                ))
                fig_trend.update_layout(
                    title=dict(text="Governance Score Trend", font=dict(color="#FFFFFF")),
                    font=dict(color="#FFFFFF"),
                    yaxis=dict(range=[0, 100], gridcolor="#2A2F3A", tickfont=dict(color="#D4D4D4")),
                    xaxis=dict(gridcolor="#2A2F3A", tickfont=dict(color="#D4D4D4")),
                    margin=dict(l=20, r=20, t=45, b=20),
                    plot_bgcolor="#0E1117",
                    paper_bgcolor="#0E1117",
                    height=260
                )
                st.plotly_chart(fig_trend, use_container_width=True)
            
            with ch3:
                # Verdict Distribution donut chart
                verdict_dist = metrics.get("verdict_distribution", {})
                if not verdict_dist:
                    verdict_dist = {"PASS": 0, "PASS_WITH_CONDITIONS": 0, "FAIL": 0}
            
                fig_donut2 = px.pie(
                    names=list(verdict_dist.keys()),
                    values=list(verdict_dist.values()),
                    title="Verdict Distribution",
                    color=list(verdict_dist.keys()),
                    color_discrete_map={
                        "PASS": SUCCESS_COLOR,
                        "PASS_WITH_CONDITIONS": WARNING_COLOR,
                        "FAIL": DANGER_COLOR
                    },
                    hole=0.55
                )
                fig_donut2.update_layout(
                    title=dict(text="Verdict Distribution", font=dict(color="#FFFFFF")),
                    font=dict(color="#FFFFFF"),
                    legend=dict(font=dict(color="#FFFFFF")),
                    margin=dict(l=10, r=10, t=40, b=10),
                    plot_bgcolor="#0E1117",
                    paper_bgcolor="#0E1117",
                    height=260
                )
                st.plotly_chart(fig_donut2, use_container_width=True)
                st.markdown(f"<div style='text-align:center; font-size:12px; color:#FFFFFF; font-weight:600; margin-top:-20px;'>Total Analyses: {sum(verdict_dist.values())}</div>", unsafe_allow_html=True)

    # \u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550
    # PAGE 4 \u2014 PROJECT VIEW
    # \u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550
    elif nav_selection == "Project View":
        st.header("Project View")
        st.markdown("Deeper analysis on score and risk evolution per specific project.")
        st.divider()
    
        if not is_api_online:
            st.info("Project views are not available in offline mode.")
        else:
            db_projects = get_projects()
            proj_names = [p["name"] for p in db_projects]
        
            if not proj_names:
                st.info("No projects exist in the registry database.")
            else:
                selected_proj = st.selectbox("Select Project to View", proj_names)
            
                # Fetch details
                p_id = next(p["_id"] for p in db_projects if p["name"] == selected_proj)
                res_v = api_request("GET", f"/api/v1/project/{p_id}/versions")
                versions = res_v.json() if res_v and res_v.status_code == 200 else []
            
                if not versions:
                    st.info("No reviews exist for this project yet. Upload a diagram to create a version.")
                else:
                    versions = sorted(versions, key=lambda x: x["version"])
                
                    # Plotly Trend lines
                    v_nums = [f"v{v['version']}" for v in versions]
                    scores = [v["summary_snapshot"]["overall_score"] for v in versions]
                
                    fig_scores = go.Figure()
                    fig_scores.add_trace(go.Scatter(
                        x=v_nums, y=scores,
                        mode="lines+markers",
                        name="Score Evolution",
                        line=dict(color=PRIMARY_COLOR, width=2.5),
                        marker=dict(size=7)
                    ))
                    fig_scores.update_layout(
                        title=dict(text="Score Evolution Over Versions", font=dict(color="#FFFFFF")),
                        font=dict(color="#FFFFFF"),
                        yaxis=dict(range=[0, 100], gridcolor="#2A2F3A", tickfont=dict(color="#D4D4D4")),
                        xaxis=dict(gridcolor="#2A2F3A", tickfont=dict(color="#D4D4D4")),
                        plot_bgcolor="#0E1117",
                        paper_bgcolor="#0E1117",
                        height=280
                    )
                
                    # Risk evolution over versions
                    criticals = [v["summary_snapshot"].get("critical", 0) for v in versions]
                    highs = [v["summary_snapshot"].get("high", 0) for v in versions]
                    mediums = [v["summary_snapshot"].get("medium", 0) for v in versions]
                    lows = [v["summary_snapshot"].get("low", 0) for v in versions]
                
                    fig_risks = go.Figure()
                    fig_risks.add_trace(go.Bar(x=v_nums, y=criticals, name="Critical", marker_color=DANGER_COLOR))
                    fig_risks.add_trace(go.Bar(x=v_nums, y=highs, name="High", marker_color="#EA580C"))
                    fig_risks.add_trace(go.Bar(x=v_nums, y=mediums, name="Medium", marker_color=WARNING_COLOR))
                    fig_risks.add_trace(go.Bar(x=v_nums, y=lows, name="Low", marker_color="#8B5CF6"))
                    fig_risks.update_layout(
                        barmode="stack",
                        title=dict(text="Open Risks Stack Over Versions", font=dict(color="#FFFFFF")),
                        font=dict(color="#FFFFFF"),
                        yaxis=dict(gridcolor="#2A2F3A", tickfont=dict(color="#D4D4D4")),
                        xaxis=dict(gridcolor="#2A2F3A", tickfont=dict(color="#D4D4D4")),
                        legend=dict(font=dict(color="#FFFFFF")),
                        plot_bgcolor="#0E1117",
                        paper_bgcolor="#0E1117",
                        height=280
                    )
                
                    col_c1, col_c2 = st.columns(2)
                    with col_c1:
                        st.plotly_chart(fig_scores, use_container_width=True)
                    with col_c2:
                        st.plotly_chart(fig_risks, use_container_width=True)
                    
                    st.subheader("Version Timeline & History")
                    for v in reversed(versions):
                        with st.container(border=True):
                            v_col1, v_col2, v_col3 = st.columns([1, 4, 1])
                            v_col1.markdown(f"#### Version {v['version']}")
                        
                            snap = v["summary_snapshot"]
                            verdict = snap["verdict"]
                            v_col2.markdown(f"Verdict: {get_verdict_badge(verdict)} | Score: **{snap['overall_score']:.1f}** | Criticals: `{snap.get('critical', 0)}` | Highs: `{snap.get('high', 0)}`", unsafe_allow_html=True)
                        
                            # Click detailed row launches the details modal
                            if v_col3.button("View Detail", key=f"proj_v_{v['_id']}"):
                                st.session_state["selected_version_id"] = v["_id"]
                                st.rerun()

                    # Modal hook
                    if st.session_state.get("selected_version_id"):
                        v_id = st.session_state["selected_version_id"]
                        st.session_state["selected_version_id"] = None
                        p_name_map = {p["_id"]: p["name"] for p in db_projects}
                    
                        # Search target doc
                        res_all_v = api_request("GET", f"/api/v1/project/{p_id}/versions")
                        all_v_docs = res_all_v.json() if res_all_v else []
                        tgt_doc = next((item for item in all_v_docs if item["_id"] == v_id), None)
                    
                        if tgt_doc:
                            findings = tgt_doc.get("analysis", {}).get("findings", [])
                            severities = [f.get("severity", "INFO") for f in findings]
                            highest_sev = "INFO"
                            for s in ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]:
                                if s in severities:
                                    highest_sev = s
                                    break
                            formatted_doc = {
                                "id": tgt_doc["_id"],
                                "project_id": tgt_doc["project_id"],
                                "project_name": p_name_map.get(tgt_doc["project_id"], "Unknown"),
                                "version": tgt_doc["version"],
                                "uploaded_at": tgt_doc["timestamp"],
                                "highest_severity": highest_sev,
                                "raw_doc": tgt_doc
                            }
                            render_details_dialog(formatted_doc)

    # \u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550
    # PAGE 5 \u2014 COMPARISON ENGINE
    # \u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550\u2550
    elif nav_selection == "Comparison Engine":
        st.header("Version Comparison Engine")
        st.markdown("Analyze architectural shifts, delta scores, and risk transitions between any two design versions.")
        st.divider()
    
        if not is_api_online:
            st.info("Comparison engine is not available in offline mode.")
        else:
            db_projects = get_projects()
            proj_names = [p["name"] for p in db_projects]
        
            if not proj_names:
                st.info("No projects exist in the registry database.")
            else:
                # Check if there is a pre-selected target version in session state
                target_v = st.session_state.get("compare_target_version")
            
                default_proj_idx = 0
                if target_v:
                    t_proj_name = target_v["project_name"]
                    if t_proj_name in proj_names:
                        default_proj_idx = proj_names.index(t_proj_name)
                    
                col_comp_1, col_comp_2, col_comp_3 = st.columns([2, 1, 1])
                selected_proj = col_comp_1.selectbox("Select Project scope", proj_names, index=default_proj_idx)
            
                p_id = next(p["_id"] for p in db_projects if p["name"] == selected_proj)
                res_v = api_request("GET", f"/api/v1/project/{p_id}/versions")
                versions = res_v.json() if res_v and res_v.status_code == 200 else []
            
                if len(versions) < 2:
                    st.info("Need at least two design versions of this project to compare them.")
                else:
                    v_nums = [v["version"] for v in versions]
                
                    default_v1_idx = 0
                    default_v2_idx = len(v_nums) - 1
                
                    if target_v and target_v["project_name"] == selected_proj:
                        t_ver = target_v["version"]
                        if t_ver in v_nums:
                            default_v2_idx = sorted(v_nums, reverse=True).index(t_ver)
                            # V1 is one version before the target, or the oldest version
                            v1_ver = t_ver - 1 if (t_ver - 1) in v_nums else (v_nums[0] if v_nums else t_ver)
                            if v1_ver in v_nums:
                                default_v1_idx = sorted(v_nums).index(v1_ver)
                            
                    v1 = col_comp_2.selectbox("Baseline Version (V1)", sorted(v_nums), index=default_v1_idx)
                    v2 = col_comp_3.selectbox("Target Version (V2)", sorted(v_nums, reverse=True), index=default_v2_idx)
                
                    # Clear pre-selected target version
                    if target_v:
                        st.session_state["compare_target_version"] = None
                
                    if v1 == v2:
                        st.warning("Please choose two different versions to compare.")
                    else:
                        if st.button("Compare Architecture Versions", type="primary"):
                            with loading_experience("Comparing baseline (v1) and target (v2) design versions..."):
                                res_c = api_request("GET", f"/api/v1/compare?project_id={p_id}&v1={v1}&v2={v2}")
                        
                            if res_c and res_c.status_code == 200:
                                delta = res_c.json()
                            
                                # Display KPI Deltas
                                d_col1, d_col2, d_col3 = st.columns(3)
                            
                                s1 = delta.get("score_v1", 0.0)
                                s2 = delta.get("score_v2", 0.0)
                                score_diff = delta.get("score_delta", 0.0)
                            
                                d_col1.metric("Baseline Score (V1)", f"{s1:.1f}", delta=None)
                                d_col2.metric("Target Score (V2)", f"{s2:.1f}", delta=f"{score_diff:+.1f}")
                            
                                verdict_changed = delta.get("verdict_changed", False)
                                verdict1 = delta.get("verdict_v1", "FAIL")
                                verdict2 = delta.get("verdict_v2", "FAIL")
                            
                                if verdict_changed:
                                    d_col3.markdown(f"**Verdict Shift:**<br>{get_verdict_badge(verdict1)} \u2794 {get_verdict_badge(verdict2)}", unsafe_allow_html=True)
                                else:
                                    d_col3.markdown(f"**Verdict Status:**<br>{get_verdict_badge(verdict2)} (No change)", unsafe_allow_html=True)
                                
                                st.markdown("<br>", unsafe_allow_html=True)
                            
                                # Risks delta lists
                                st.subheader("Vulnerability & Risk shifts")
                            
                                new_risks = delta.get("added_findings", [])
                                res_risks = delta.get("removed_findings", [])
                            
                                r_col1, r_col2 = st.columns(2)
                                with r_col1:
                                    st.markdown(f"\U0001f6a8 **New Risks Introduced ({len(new_risks)})**")
                                    if not new_risks:
                                        st.success("No new risks introduced! Good job.")
                                    else:
                                        for r in new_risks:
                                            st.markdown(f"- \U0001f6a9 **{r.get('title')}** \u2014 {get_severity_badge(r.get('severity'))}", unsafe_allow_html=True)
                                        
                                with r_col2:
                                    st.markdown(f"\u2705 **Resolved Risks ({len(res_risks)})**")
                                    if not res_risks:
                                        st.write("No previous risks resolved.")
                                    else:
                                        for r in res_risks:
                                            st.markdown(f"- \U0001f7e2 **{r.get('title')}** \u2014 *Resolved*", unsafe_allow_html=True)
                                        
                                st.divider()
                            
                                # Component additions/removals
                                st.subheader("Component Shifts")
                                add_comps = delta.get("added_components", [])
                                rem_comps = delta.get("removed_components", [])
                            
                                c_col1, c_col2 = st.columns(2)
                                with c_col1:
                                    st.markdown(f"\u2795 **Added Components ({len(add_comps)})**")
                                    if not add_comps:
                                        st.write("No new components added.")
                                    else:
                                        for c in add_comps:
                                            st.write(f"- `{c.get('label') or c.get('id')}` ({c.get('type') or 'unknown'})")
                                        
                                with c_col2:
                                    st.markdown(f"\u2796 **Removed Components ({len(rem_comps)})**")
                                    if not rem_comps:
                                        st.write("No components removed.")
                                    else:
                                        for c in rem_comps:
                                            st.write(f"- `{c.get('label') or c.get('id')}` ({c.get('type') or 'unknown'})")
                                        
                                st.divider()
                            
                                # Recommendations additions/removals
                                st.subheader("Recommendation Shifts")
                                add_recs = delta.get("added_recommendations", [])
                                rem_recs = delta.get("removed_recommendations", [])
                            
                                rec_col1, rec_col2 = st.columns(2)
                                with rec_col1:
                                    st.markdown(f"\U0001f511 **New Recommendations Added ({len(add_recs)})**")
                                    if not add_recs:
                                        st.write("No new recommendations.")
                                    else:
                                        for r in add_recs:
                                            st.markdown(f"- {r}")
                                        
                                with rec_col2:
                                    st.markdown(f"\U0001f5d1\ufe0f **Outdated Recommendations Removed ({len(rem_recs)})**")
                                    if not rem_recs:
                                        st.write("No recommendations removed.")
                                    else:
                                        for r in rem_recs:
                                            st.markdown(f"- {r}")
                            else:
                                st.error(f"Failed to fetch comparisons: {res_c.text if res_c else 'Connection Error'}")

except Exception as global_exc:
    logger.error("Global UI crash caught: %s", global_exc, exc_info=True)
    st.markdown("<br>", unsafe_allow_html=True)
    st.markdown(
        f"""
        <div style='background-color:#3a1c1c; border:1px solid #EF4444; padding:24px; border-radius:8px;'>
            <h3 style='color:#EF4444; margin-top:0;'>\u26a0\ufe0f Unexpected Application Error</h3>
            <p style='color:#F3F4F6; font-size:14px;'>An unexpected error occurred while loading this page.</p>
            <p style='color:#9CA3AF; font-size:12px; font-family:monospace; background-color:#161B22; padding:8px; border-radius:4px;'>
                Error details: {str(global_exc)}
            </p>
            <p style='color:#F3F4F6; font-size:14px; margin-top:12px;'>Please try refreshing the page. If the issue persists, contact the system administrator.</p>
            <a href="/" target="_self" style="display:inline-block; margin-top:12px; background-color:#3B82F6; color:#FFFFFF; padding:8px 16px; border-radius:4px; text-decoration:none; font-weight:500;">
                \U0001f504 Refresh Application
            </a>
        </div>
        """,
        unsafe_allow_html=True
    )
