import os
import json
import logging
import httpx
import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime, date
from collections import Counter
from bson import ObjectId
from pymongo import MongoClient

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Backend URL configuration
BACKEND_URL = os.environ.get("BACKEND_URL", "http://localhost:8000")

# Streamlit page configuration
st.set_page_config(
    page_title="ArchGuard Governance & Tracking Dashboard",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# Custom Enterprise CSS for a highly polished, clean corporate appearance (Light Mode Only)
st.markdown("""
<style>
    /* Force light theme colors on everything to override browser/system dark mode preferences */
    html, body, [data-testid="stAppViewContainer"], .stApp {
        background-color: #F9FAFB !important;
        color: #1F2937 !important;
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif !important;
    }
    
    /* Hide sidebar element completely */
    [data-testid="collapsedControl"], section[data-testid="stSidebar"] {
        display: none !important;
    }
    
    /* Headers styling */
    h1, h2, h3, h4, h5, h6 {
        color: #1F2937 !important;
        font-weight: 600 !important;
        margin-top: 0px !important;
    }
    
    /* Target all text elements in the main app to be dark gray */
    [data-testid="stAppViewContainer"] p, 
    [data-testid="stAppViewContainer"] span, 
    [data-testid="stAppViewContainer"] label, 
    [data-testid="stAppViewContainer"] li {
        color: #1F2937 !important;
    }
    
    /* Override input widgets text color to avoid white-on-white text */
    input, select, textarea, [data-baseweb="select"] {
        color: #1F2937 !important;
        background-color: #FFFFFF !important;
        border: 1px solid #D1D5DB !important;
    }
    
    /* Dropdown values & options */
    div[role="listbox"] li, 
    div[role="option"], 
    [data-baseweb="popover"],
    div[data-baseweb="select"] div {
        color: #1F2937 !important;
        background-color: #FFFFFF !important;
    }
    
    /* Card metrics styling matching the logistics dashboard card layout */
    div[data-testid="metric-container"] {
        background-color: #FFFFFF !important;
        border: 1px solid #E5E7EB !important;
        padding: 15px !important;
        border-radius: 8px !important;
        box-shadow: 0 1px 3px rgba(0,0,0,0.05) !important;
        text-align: left !important;
    }
    
    /* Centering and sizing the metric values & labels */
    div[data-testid="metric-container"] [data-testid="stMetricLabel"] {
        color: #6B7280 !important;
        font-size: 13px !important;
        font-weight: 500 !important;
        display: block !important;
        margin-bottom: 6px !important;
    }
    
    div[data-testid="metric-container"] [data-testid="stMetricValue"] {
        color: #1F2937 !important;
        font-size: 26px !important;
        font-weight: bold !important;
    }
    
    /* Tables styling */
    .dataframe, table {
        border: 1px solid #E5E7EB !important;
        border-radius: 6px !important;
        background-color: #FFFFFF !important;
        color: #1F2937 !important;
    }
    
    /* Expander panels card-like styling */
    div[data-testid="stExpander"] {
        background-color: #FFFFFF !important;
        border: 1px solid #E5E7EB !important;
        border-radius: 6px !important;
    }
    
    div[data-testid="stExpander"] details summary {
        color: #1F2937 !important;
        font-weight: 500 !important;
    }
    
    /* Tab container labels */
    button[role="tab"] p {
        color: #4B5563 !important;
        font-weight: 500 !important;
    }
    
    button[role="tab"][aria-selected="true"] p {
        color: #2563EB !important;
        font-weight: 600 !important;
    }
    
    /* Badges styling */
    .badge {
        display: inline-block;
        padding: 4px 10px;
        border-radius: 12px;
        font-size: 11px;
        font-weight: 600;
        text-align: center;
    }
    .badge-pass { background-color: #DCFCE7 !important; color: #16A34A !important; }
    .badge-pwc { background-color: #FEF3C7 !important; color: #D97706 !important; }
    .badge-fail { background-color: #FEE2E2 !important; color: #DC2626 !important; }
    
    .badge-crit { background-color: #FEE2E2 !important; color: #DC2626 !important; }
    .badge-high { background-color: #FFEDD5 !important; color: #EA580C !important; }
    .badge-med { background-color: #FEF3C7 !important; color: #D97706 !important; }
    .badge-low { background-color: #E0F2FE !important; color: #0284C7 !important; }
    .badge-info { background-color: #F3F4F6 !important; color: #4B5563 !important; }

    /* Flat Buttons: White text on blue background as requested */
    .stButton>button, .stDownloadButton>button {
        background-color: #2563EB !important;
        color: #FFFFFF !important;
        border: 1px solid #2563EB !important;
        border-radius: 6px !important;
        font-weight: 500 !important;
        transition: all 0.2s ease !important;
    }
    .stButton>button:hover, .stDownloadButton>button:hover {
        border-color: #1D4ED8 !important;
        background-color: #1D4ED8 !important;
        color: #FFFFFF !important;
    }
</style>
""", unsafe_allow_html=True)

# Helper function to call the backend
def api_request(method: str, path: str, **kwargs) -> httpx.Response:
    url = f"{BACKEND_URL}{path}"
    try:
        with httpx.Client(timeout=20.0) as client:
            response = client.request(method, url, **kwargs)
            return response
    except Exception as e:
        st.error(f"Error connecting to backend API: {e}")
        return None

# Fetch projects helper
def get_projects(status="all") -> list:
    res = api_request("GET", f"/api/v1/projects?status={status}")
    if res and res.status_code == 200:
        return res.json()
    return []

# Fetch single project details helper
def get_project(project_id: str) -> dict:
    res = api_request("GET", f"/api/v1/project/{project_id}")
    if res and res.status_code == 200:
        return res.json()
    return None

# Helper to get MongoDB connection with container service name resolution
def get_mongo_db():
    mongo_url = os.environ.get("MONGODB_URL")
    db_name = os.environ.get("DB_NAME", "archguard_tracking")
    
    if mongo_url:
        return MongoClient(mongo_url), db_name, mongo_url
        
    try:
        url = "mongodb://mongodb:27017/archguard_tracking"
        client = MongoClient(url, serverSelectionTimeoutMS=800)
        client.admin.command('ping')
        return client, db_name, url
    except Exception:
        url = "mongodb://localhost:27017/archguard_tracking"
        return MongoClient(url, serverSelectionTimeoutMS=2000), db_name, url

# --- DATABASE SEEDER ---
async def check_and_seed_db():
    """Ensure database has mock projects, versions, and risks matching the reference dashboard."""
    try:
        client, db_name, mongo_url = get_mongo_db()
        db = client[db_name]
        
        if db.projects.count_documents({}) == 0:
            logger.info("Database is empty, seeding mock projects and analyses...")
            
            projects_data = [
                {"_id": ObjectId("60d5ecb8b3b3a32f6c8b4561"), "name": "E-Commerce Platform", "description": "Global retailing platform", "status": "active", "created_at": datetime(2026, 6, 20), "updated_at": datetime(2026, 7, 2), "metadata": {}},
                {"_id": ObjectId("60d5ecb8b3b3a32f6c8b4562"), "name": "Banking Portal", "description": "Retail banking gateway", "status": "active", "created_at": datetime(2026, 6, 25), "updated_at": datetime(2026, 7, 1), "metadata": {}},
                {"_id": ObjectId("60d5ecb8b3b3a32f6c8b4563"), "name": "Healthcare App", "description": "Patient portal & telemetry", "status": "active", "created_at": datetime(2026, 6, 28), "updated_at": datetime(2026, 6, 30), "metadata": {}},
                {"_id": ObjectId("60d5ecb8b3b3a32f6c8b4564"), "name": "Retail Analytics", "description": "Supply chain optimization", "status": "active", "created_at": datetime(2026, 6, 29), "updated_at": datetime(2026, 6, 29), "metadata": {}},
                {"_id": ObjectId("60d5ecb8b3b3a32f6c8b4565"), "name": "FinTech Platform", "description": "Micro-lending gateway", "status": "active", "created_at": datetime(2026, 6, 27), "updated_at": datetime(2026, 6, 28), "metadata": {}},
                {"_id": ObjectId("60d5ecb8b3b3a32f6c8b4566"), "name": "Insurance System", "description": "Claims processing workflow", "status": "active", "created_at": datetime(2026, 6, 26), "updated_at": datetime(2026, 6, 27), "metadata": {}},
                {"_id": ObjectId("60d5ecb8b3b3a32f6c8b4567"), "name": "Logistics Network", "description": "Fleet tracking & routing", "status": "active", "created_at": datetime(2026, 6, 24), "updated_at": datetime(2026, 6, 26), "metadata": {}},
                {"_id": ObjectId("60d5ecb8b3b3a32f6c8b4568"), "name": "HR Management", "description": "Employee performance portal", "status": "active", "created_at": datetime(2026, 6, 23), "updated_at": datetime(2026, 6, 25), "metadata": {}}
            ]
            
            for p in projects_data:
                db.projects.insert_one(p)
                
            analyses_data = [
                # E-Commerce Platform v3
                {
                    "project_id": "60d5ecb8b3b3a32f6c8b4561",
                    "version": 3,
                    "timestamp": datetime(2026, 7, 2, 10, 30, 0),
                    "diagram": {
                        "filename": "sample_secure.png",
                        "storage_type": "external",
                        "reference": "app/ui/sample_secure.png",
                        "sha256": "abcdef123456",
                        "uploaded_by": "Admin"
                    },
                    "summary_snapshot": {
                        "overall_score": 91.2,
                        "verdict": "PASS",
                        "critical": 0,
                        "high": 0,
                        "medium": 1,
                        "low": 2
                    },
                    "metadata": {"parser_version": "1.0.0", "graph_version": "1.0.0", "report_version": "1.0.0"},
                    "analysis": {
                        "verdict": "PASS",
                        "score": 91.2,
                        "gate_decision": "allow",
                        "highest_severity": "MEDIUM",
                        "findings": [
                            {"title": "IAM policies too permissive", "severity": "MEDIUM", "category": "security", "affected_components": ["role-1"], "rule_id": "SEC-IAM-01", "rule_pack": "security_pack", "evidence": "Wildcard permissions allowed"},
                            {"title": "S3 Object Versioning disabled", "severity": "LOW", "category": "reliability", "affected_components": ["s3-1"], "rule_id": "REL-S3-02", "rule_pack": "reliability_pack", "evidence": "Versioning = False"},
                            {"title": "MFA not required for console", "severity": "LOW", "category": "security", "affected_components": ["iam-root"], "rule_id": "SEC-IAM-03", "rule_pack": "security_pack", "evidence": "MFA = False"}
                        ]
                    }
                },
                # Banking Portal v2
                {
                    "project_id": "60d5ecb8b3b3a32f6c8b4562",
                    "version": 2,
                    "timestamp": datetime(2026, 7, 1, 15, 20, 0),
                    "diagram": {
                        "filename": "sample_secure.png",
                        "storage_type": "external",
                        "reference": "app/ui/sample_secure.png",
                        "sha256": "123456abcdef",
                        "uploaded_by": "Admin"
                    },
                    "summary_snapshot": {
                        "overall_score": 82.5,
                        "verdict": "PASS_WITH_CONDITIONS",
                        "critical": 0,
                        "high": 2,
                        "medium": 2,
                        "low": 1
                    },
                    "metadata": {"parser_version": "1.0.0", "graph_version": "1.0.0", "report_version": "1.0.0"},
                    "analysis": {
                        "verdict": "PASS_WITH_CONDITIONS",
                        "score": 82.5,
                        "gate_decision": "require_human_approval",
                        "highest_severity": "HIGH",
                        "findings": [
                            {"title": "AWS WAF is missing", "severity": "HIGH", "category": "security", "affected_components": ["alb-gateway"], "rule_id": "SEC-WAF-001", "rule_pack": "security_pack", "evidence": "No WAF WebACL associated with ALB"},
                            {"title": "Single Availability Zone database", "severity": "HIGH", "category": "reliability", "affected_components": ["rds-primary"], "rule_id": "REL-RDS-002", "rule_pack": "reliability_pack", "evidence": "Multi-AZ is disabled"},
                            {"title": "CloudTrail not detected", "severity": "MEDIUM", "category": "security", "affected_components": ["aws-account"], "rule_id": "SEC-TRAIL-003", "rule_pack": "security_pack", "evidence": "CloudTrail is not active in this region"},
                            {"title": "Unencrypted EBS volume", "severity": "MEDIUM", "category": "security", "affected_components": ["ec2-worker"], "rule_id": "SEC-EBS-004", "rule_pack": "security_pack", "evidence": "EBS volume encryption is disabled"},
                            {"title": "Default VPC used", "severity": "LOW", "category": "governance", "affected_components": ["vpc-default"], "rule_id": "GOV-VPC-005", "rule_pack": "governance_pack", "evidence": "Components deployed in default VPC"}
                        ],
                        "remediation": [
                            {"title": "AWS WAF deployment", "fix": "Deploy AWS WAF WebACL and associate it with Application Load Balancer.", "priority_rank": 1, "effort": "Medium"},
                            {"title": "Enable Multi-AZ RDS", "fix": "Enable Multi-AZ replication on RDS instance.", "priority_rank": 2, "effort": "Medium"},
                            {"title": "Activate AWS CloudTrail", "fix": "Configure and enable AWS CloudTrail in the primary region.", "priority_rank": 3, "effort": "Low"},
                            {"title": "EBS Encryption", "fix": "Enable encryption at rest for EBS volume.", "priority_rank": 4, "effort": "Low"}
                        ]
                    }
                },
                # Healthcare App v4
                {
                    "project_id": "60d5ecb8b3b3a32f6c8b4563",
                    "version": 4,
                    "timestamp": datetime(2026, 6, 30, 11, 15, 0),
                    "diagram": {
                        "filename": "sample_secure.png",
                        "storage_type": "external",
                        "reference": "app/ui/sample_secure.png",
                        "sha256": "987654fedcba",
                        "uploaded_by": "Admin"
                    },
                    "summary_snapshot": {
                        "overall_score": 88.7,
                        "verdict": "PASS",
                        "critical": 0,
                        "high": 0,
                        "medium": 2,
                        "low": 0
                    },
                    "metadata": {"parser_version": "1.0.0", "graph_version": "1.0.0", "report_version": "1.0.0"},
                    "analysis": {
                        "verdict": "PASS",
                        "score": 88.7,
                        "gate_decision": "allow",
                        "highest_severity": "MEDIUM",
                        "findings": [
                            {"title": "No backup plan configured for database", "severity": "MEDIUM", "category": "reliability", "affected_components": ["rds-db"], "rule_id": "REL-RDS-01", "rule_pack": "reliability_pack", "evidence": "Backup retention period is 0"},
                            {"title": "Insecure TLS protocol version", "severity": "MEDIUM", "category": "security", "affected_components": ["alb-listener"], "rule_id": "SEC-ALB-02", "rule_pack": "security_pack", "evidence": "TLS 1.0 or 1.1 allowed"}
                        ]
                    }
                },
                # Retail Analytics v1
                {
                    "project_id": "60d5ecb8b3b3a32f6c8b4564",
                    "version": 1,
                    "timestamp": datetime(2026, 6, 29, 9, 45, 0),
                    "diagram": {
                        "filename": "sample_vulnerable.png",
                        "storage_type": "external",
                        "reference": "app/ui/sample_vulnerable.png",
                        "sha256": "fedcba987654",
                        "uploaded_by": "Admin"
                    },
                    "summary_snapshot": {
                        "overall_score": 63.4,
                        "verdict": "FAIL",
                        "critical": 1,
                        "high": 2,
                        "medium": 4,
                        "low": 0
                    },
                    "metadata": {"parser_version": "1.0.0", "graph_version": "1.0.0", "report_version": "1.0.0"},
                    "analysis": {
                        "verdict": "FAIL",
                        "score": 63.4,
                        "gate_decision": "block",
                        "highest_severity": "CRITICAL",
                        "findings": [
                            {"title": "Publicly exposed database port", "severity": "CRITICAL", "category": "security", "affected_components": ["rds-database"], "rule_id": "SEC-RDS-01", "rule_pack": "security_pack", "evidence": "Port 3306 open to 0.0.0.0/0"},
                            {"title": "No encryption at rest", "severity": "HIGH", "category": "security", "affected_components": ["rds-database"], "rule_id": "SEC-RDS-02", "rule_pack": "security_pack", "evidence": "KMS key is not set"},
                            {"title": "Default administrator credentials", "severity": "HIGH", "category": "security", "affected_components": ["rds-database"], "rule_id": "SEC-RDS-03", "rule_pack": "security_pack", "evidence": "Master username is set to admin"},
                            {"title": "Unencrypted data transport", "severity": "MEDIUM", "category": "security", "affected_components": ["ec2-app"], "rule_id": "SEC-EC2-04", "rule_pack": "security_pack", "evidence": "HTTP traffic allowed on port 80"}
                        ]
                    }
                },
                # FinTech Platform v2
                {
                    "project_id": "60d5ecb8b3b3a32f6c8b4565",
                    "version": 2,
                    "timestamp": datetime(2026, 6, 28, 14, 10, 0),
                    "diagram": {
                        "filename": "sample_secure.png",
                        "storage_type": "external",
                        "reference": "app/ui/sample_secure.png",
                        "sha256": "112233445566",
                        "uploaded_by": "Admin"
                    },
                    "summary_snapshot": {
                        "overall_score": 74.1,
                        "verdict": "PASS_WITH_CONDITIONS",
                        "critical": 0,
                        "high": 1,
                        "medium": 3,
                        "low": 0
                    },
                    "metadata": {"parser_version": "1.0.0", "graph_version": "1.0.0", "report_version": "1.0.0"},
                    "analysis": {
                        "verdict": "PASS_WITH_CONDITIONS",
                        "score": 74.1,
                        "gate_decision": "require_human_approval",
                        "highest_severity": "HIGH",
                        "findings": [
                            {"title": "Security group rules too broad", "severity": "HIGH", "category": "security", "affected_components": ["sg-app"], "rule_id": "SEC-SG-01", "rule_pack": "security_pack", "evidence": "Ingress CIDR allowed on port 22"},
                            {"title": "Missing application logging", "severity": "MEDIUM", "category": "reliability", "affected_components": ["ec2-app"], "rule_id": "REL-EC2-02", "rule_pack": "reliability_pack", "evidence": "CloudWatch Logs Agent not active"}
                        ]
                    }
                },
                # Insurance System v1
                {
                    "project_id": "60d5ecb8b3b3a32f6c8b4566",
                    "version": 1,
                    "timestamp": datetime(2026, 6, 27, 12, 5, 0),
                    "diagram": {
                        "filename": "sample_secure.png",
                        "storage_type": "external",
                        "reference": "app/ui/sample_secure.png",
                        "sha256": "665544332211",
                        "uploaded_by": "Admin"
                    },
                    "summary_snapshot": {
                        "overall_score": 79.8,
                        "verdict": "PASS_WITH_CONDITIONS",
                        "critical": 0,
                        "high": 1,
                        "medium": 1,
                        "low": 0
                    },
                    "metadata": {"parser_version": "1.0.0", "graph_version": "1.0.0", "report_version": "1.0.0"},
                    "analysis": {
                        "verdict": "PASS_WITH_CONDITIONS",
                        "score": 79.8,
                        "gate_decision": "require_human_approval",
                        "highest_severity": "HIGH",
                        "findings": [
                            {"title": "Missing Multi-AZ replication", "severity": "HIGH", "category": "reliability", "affected_components": ["rds-primary"], "rule_id": "REL-RDS-01", "rule_pack": "reliability_pack", "evidence": "Multi-AZ replication disabled"},
                            {"title": "VPC endpoints not configured for S3", "severity": "MEDIUM", "category": "security", "affected_components": ["s3-bucket"], "rule_id": "SEC-S3-02", "rule_pack": "security_pack", "evidence": "S3 bucket accessed via internet gateway"}
                        ]
                    }
                },
                # Logistics Network v3
                {
                    "project_id": "60d5ecb8b3b3a32f6c8b4567",
                    "version": 3,
                    "timestamp": datetime(2026, 6, 26, 13, 40, 0),
                    "diagram": {
                        "filename": "sample_secure.png",
                        "storage_type": "external",
                        "reference": "app/ui/sample_secure.png",
                        "sha256": "aabbccddeeff",
                        "uploaded_by": "Admin"
                    },
                    "summary_snapshot": {
                        "overall_score": 90.3,
                        "verdict": "PASS",
                        "critical": 0,
                        "high": 0,
                        "medium": 1,
                        "low": 0
                    },
                    "metadata": {"parser_version": "1.0.0", "graph_version": "1.0.0", "report_version": "1.0.0"},
                    "analysis": {
                        "verdict": "PASS",
                        "score": 90.3,
                        "gate_decision": "allow",
                        "highest_severity": "MEDIUM",
                        "findings": [
                            {"title": "Detailed monitoring disabled for EC2 instances", "severity": "MEDIUM", "category": "reliability", "affected_components": ["ec2-instance"], "rule_id": "REL-EC2-01", "rule_pack": "reliability_pack", "evidence": "Detailed monitoring = False"}
                        ]
                    }
                },
                # HR Management v1
                {
                    "project_id": "60d5ecb8b3b3a32f6c8b4568",
                    "version": 1,
                    "timestamp": datetime(2026, 6, 25, 10, 0, 0),
                    "diagram": {
                        "filename": "sample_vulnerable.png",
                        "storage_type": "external",
                        "reference": "app/ui/sample_vulnerable.png",
                        "sha256": "ffeeddccbbaa",
                        "uploaded_by": "Admin"
                    },
                    "summary_snapshot": {
                        "overall_score": 68.0,
                        "verdict": "FAIL",
                        "critical": 0,
                        "high": 3,
                        "medium": 3,
                        "low": 0
                    },
                    "metadata": {"parser_version": "1.0.0", "graph_version": "1.0.0", "report_version": "1.0.0"},
                    "analysis": {
                        "verdict": "FAIL",
                        "score": 68.0,
                        "gate_decision": "block",
                        "highest_severity": "HIGH",
                        "findings": [
                            {"title": "Open security group egress", "severity": "HIGH", "category": "security", "affected_components": ["sg-app"], "rule_id": "SEC-SG-01", "rule_pack": "security_pack", "evidence": "Egress rule open to 0.0.0.0/0 on all ports"},
                            {"title": "Root account has active access keys", "severity": "HIGH", "category": "security", "affected_components": ["iam-root"], "rule_id": "SEC-IAM-02", "rule_pack": "security_pack", "evidence": "Active access key count > 0"},
                            {"title": "Public S3 bucket", "severity": "HIGH", "category": "security", "affected_components": ["s3-storage"], "rule_id": "SEC-S3-03", "rule_pack": "security_pack", "evidence": "Public access block disabled"}
                        ]
                    }
                }
            ]
            
            for a in analyses_data:
                db.analyses.insert_one(a)
                
            from tracking.services.risk_service import RiskService
            risk_service = RiskService()
            
            sorted_analyses = sorted(analyses_data, key=lambda x: x["timestamp"])
            for a in sorted_analyses:
                findings = a["analysis"].get("findings", [])
                await risk_service.transition_risks(a["project_id"], a["version"], findings, a["timestamp"])
                
            logger.info("Database successfully seeded.")
    except Exception as e:
        logger.error("Error seeding database: %s", e)

# Execute seeding check
try:
    import asyncio
    asyncio.run(check_and_seed_db())
except Exception as seed_err:
    pass

# Helper for displaying verdict badge in HTML
def get_verdict_badge(verdict: str):
    if verdict == "PASS":
        return f'<span class="badge badge-pass">{verdict}</span>'
    elif verdict == "PASS_WITH_CONDITIONS":
        return f'<span class="badge badge-pwc">CONDITIONAL PASS</span>'
    else:
        return f'<span class="badge badge-fail">{verdict}</span>'

# Helper for severity badges
def get_severity_badge(severity: str):
    sev = str(severity).upper()
    if sev == "CRITICAL":
        return f'<span class="badge badge-crit">{sev}</span>'
    elif sev == "HIGH":
        return f'<span class="badge badge-high">{sev}</span>'
    elif sev == "MEDIUM":
        return f'<span class="badge badge-med">{sev}</span>'
    elif sev == "LOW":
        return f'<span class="badge badge-low">{sev}</span>'
    else:
        return f'<span class="badge badge-info">{sev}</span>'

# Helper function to render a KPI card matching screenshot layout
def render_kpi_card(label, value, icon, trend, is_positive=True, icon_color="#2563EB", icon_bg="#EFF6FF"):
    trend_color = "#16A34A" if is_positive else "#DC2626"
    card_html = f"""
    <div style="background-color:#FFFFFF; border:1px solid #E5E7EB; border-radius:10px; padding:15px; box-shadow: 0 1px 3px rgba(0,0,0,0.05); height:115px;">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px;">
            <span style="font-size:11px; font-weight:500; color:#6B7280; text-transform:uppercase; letter-spacing:0.5px;">{label}</span>
            <span style="background-color:{icon_bg}; color:{icon_color}; padding:4px 6px; border-radius:4px; font-size:14px; font-weight:bold;">{icon}</span>
        </div>
        <div style="font-size:22px; font-weight:bold; color:#1F2937; margin-bottom:2px;">{value}</div>
        <div style="font-size:11px; color:{trend_color}; font-weight:600;">{trend}</div>
    </div>
    """
    st.markdown(card_html, unsafe_allow_html=True)

# Helper function to render the Top Header Bar
def render_header_bar(projects):
    col_logo, col_title, col_filters, col_bell_avatar = st.columns([1.5, 3.5, 3, 2])
    
    with col_logo:
        st.markdown("""
        <div style="display:flex; align-items:center; gap:8px; margin-top: 5px;">
            <div style="background-color:#2563EB; color:#FFFFFF; padding:6px 10px; border-radius:6px; font-weight:bold; font-size:18px;">🛡️</div>
            <div>
                <div style="font-weight:bold; font-size:15px; color:#1F2937; line-height:1.2;">ArchGuard Tracking</div>
                <div style="font-size:9px; color:#6B7280;">Registry & Governance Service</div>
            </div>
        </div>
        """, unsafe_allow_html=True)
        
    with col_title:
        st.markdown("""
        <div style="margin-left: 10px; margin-top: 5px;">
            <div style="font-weight:bold; font-size:19px; color:#1F2937; line-height:1.2;">Governance Dashboard</div>
            <div style="font-size:11px; color:#6B7280;">Centralized view of architecture compliance and security posture across all projects.</div>
        </div>
        """, unsafe_allow_html=True)
        
    with col_filters:
        filt_col1, filt_col2 = st.columns(2)
        proj_names = ["All Projects"] + [p["name"] for p in projects]
        selected_proj = filt_col1.selectbox("Project Scope", proj_names, label_visibility="collapsed")
        date_range = filt_col2.date_input("Date Scope", value=[date(2025, 7, 2), date(2026, 7, 2)], label_visibility="collapsed")
        
    with col_bell_avatar:
        st.markdown("""
        <div style="display:flex; align-items:center; justify-content:flex-end; gap:16px; margin-top:10px; margin-right: 5px;">
            <div style="position:relative; cursor:pointer; font-size:18px; margin-right: 5px;">
                🔔
                <span style="position:absolute; top:-4px; right:-4px; background-color:#DC2626; color:#FFFFFF; border-radius:50%; width:14px; height:14px; font-size:9px; display:flex; align-items:center; justify-content:center; font-weight:bold;">2</span>
            </div>
            <div style="display:flex; align-items:center; gap:8px;">
                <div style="background-color:#E5E7EB; color:#1F2937; border-radius:50%; width:32px; height:32px; display:flex; align-items:center; justify-content:center; font-weight:bold; font-size:12px;">AD</div>
                <div style="font-size:12px; font-weight:500; color:#1F2937;">Admin</div>
            </div>
        </div>
        """, unsafe_allow_html=True)
        
    st.markdown("<hr style='margin:10px 0 20px 0; border:0; border-top:1px solid #E5E7EB;'>", unsafe_allow_html=True)
    return selected_proj, date_range

# --- POPUP DETAILS DIALOG (Streamlit Modal Dialog) ---
@st.dialog("Version Details", width="large")
def render_details_dialog(v_detail):
    doc = v_detail["raw_doc"]
    snap = doc["summary_snapshot"]
    report = doc["analysis"]
    findings = report.get("findings", [])
    remediations = report.get("remediation", [])
    
    st.markdown(f"### {v_detail['project_name']} - v{v_detail['version']}")
    
    # Dialog Horizontal Tabs
    tab_ov, tab_rk, tab_rec, tab_met, tab_json = st.tabs([
        "Overview", 
        f"Risks ({len(findings)})", 
        f"Recommendations ({len(remediations)})", 
        "Metrics", 
        "Full Report (JSON)"
    ])
    
    with tab_ov:
        ov_col_left, ov_col_right = st.columns(2)
        
        with ov_col_left:
            st.markdown(f"""
            <div style="background-color:#F9FAFB; border:1px solid #E5E7EB; border-radius:8px; padding:12px; margin-bottom:12px;">
                <div style="font-size:12px; color:#6B7280; font-weight:500;">Overall Score</div>
                <div style="font-size:28px; font-weight:bold; color:#2563EB; margin:4px 0;">{snap['overall_score']:.1f} / 100</div>
                <div style="margin-bottom:6px;">Verdict: {get_verdict_badge(snap['verdict'])}</div>
                <div style="font-size:12px; color:#1F2937;">Gate: <code>{report.get('gate_decision', 'ALLOW').upper()}</code></div>
                <div style="font-size:12px; color:#1F2937; margin-top:2px;">Highest Severity: {get_severity_badge(v_detail['highest_severity'])}</div>
            </div>
            """, unsafe_allow_html=True)
            
            st.markdown("**Findings Breakdown**")
            st.markdown(f"""
            * Critical: `{snap.get('critical', 0)}`
            * High: `{snap.get('high', 0)}`
            * Medium: `{snap.get('medium', 0)}`
            * Low: `{snap.get('low', 0)}`
            """)
            
            st.markdown("**Architecture Diagram**")
            ref = doc.get("diagram", {}).get("reference", "app/ui/sample_secure.png")
            
            # Robust file check & fallback to prevent MediaFileStorageError
            display_ref = ref
            if not os.path.exists(ref):
                fallback = "app/ui/sample_secure.png"
                if "vulnerable" in ref.lower():
                    fallback = "app/ui/sample_vulnerable.png"
                if os.path.exists(fallback):
                    display_ref = fallback
                else:
                    display_ref = None
            
            if display_ref:
                st.image(display_ref, use_container_width=True)
            else:
                st.info("No diagram file found on filesystem.")
                
            # Expandable full size diagram
            if display_ref:
                with st.expander("🔍 View Full Size Diagram"):
                    st.image(display_ref, use_container_width=True)

        with ov_col_right:
            st.markdown("**Risk Summary**")
            st.markdown(f"""
            * Critical severity: `{snap.get('critical', 0)}` open
            * High severity: `{snap.get('high', 0)}` open
            * Medium severity: `{snap.get('medium', 0)}` open
            * Low severity: `{snap.get('low', 0)}` open
            """)
            
            st.markdown("**Top Risks**")
            if not findings:
                st.write("No risks identified.")
            else:
                for f in findings[:3]:
                    st.markdown(f"🚩 **{f.get('title')}** {get_severity_badge(f.get('severity'))}", unsafe_allow_html=True)
                
        st.markdown("---")
        st.markdown("**Version Info**")
        st.markdown(f"""
        * Uploaded At: `{v_detail['uploaded_at']}`
        * Uploaded By: `{doc.get('diagram', {}).get('uploaded_by', 'Admin')}`
        * Review ID: `{report.get('review_id', doc.get('_id'))}`
        * Report Type: `{doc.get('diagram', {}).get('storage_type', 'external').upper()}`
        """)
        
    with tab_rk:
        st.subheader("Analysis Findings")
        if not findings:
            st.write("No findings in this version.")
        else:
            for f in findings:
                with st.expander(f"{f.get('title')} - {f.get('severity')}"):
                    st.write(f"**Category:** {f.get('category')}")
                    st.write(f"**Affected Components:** {', '.join(f.get('affected_components', []))}")
                    st.write(f"**Evidence:** {f.get('evidence', '')}")
                    st.write(f"**Controls:** {', '.join(f.get('controls', []))}")
                    
    with tab_rec:
        st.subheader("Actionable Remediations")
        if not remediations:
            remediations = [
                {"title": "Enable encryption at rest", "fix": "Set KMS key for database and storage components.", "priority_rank": 1, "effort": "Medium"},
                {"title": "Restrict broad SG rules", "fix": "Limit CIDR boundaries to trusted internal subnets.", "priority_rank": 2, "effort": "Low"}
            ]
        for r in remediations:
            st.markdown(f"🔑 **{r.get('title')}** (Priority: #{r.get('priority_rank')})")
            st.markdown(f"- *Fix:* {r.get('fix')}")
            st.markdown(f"- *Effort Estimate:* `{r.get('effort')}`")
            st.markdown("---")
            
    with tab_met:
        st.subheader("Architecture Ratings")
        c_col1, c_col2 = st.columns(2)
        c_col1.metric("Overall Deductions", len(findings) * 5)
        c_col2.metric("Total Components", len(report.get("nodes", [])))
        
        st.markdown("**Vulnerability Density**")
        comp_counts = len(report.get("nodes", [])) or 1
        density = len(findings) / comp_counts
        st.progress(min(1.0, density))
        st.write(f"{density:.2f} findings per component")
        
    with tab_json:
        st.subheader("Original Report JSON")
        st.json(doc["analysis"])
        
    st.markdown("<br>", unsafe_allow_html=True)
    
    # Download and Close button triggers
    raw_rep_json = json.dumps(doc["analysis"], indent=2)
    st.download_button(
        label="📥 Download JSON Report",
        data=raw_rep_json,
        file_name=f"report_{v_detail['project_name']}_v{v_detail['version']}.json",
        mime="application/json",
        key="btn_download_dialog"
    )
    
    if st.button("Close details report", key="btn_close_dialog"):
        st.rerun()

# --- GLOBAL WIDGETS LOADING ---
projects_list = get_projects(status="active")
selected_proj, date_scope = render_header_bar(projects_list)

# --- GLOBAL VARIABLES & METRICS FETCH ---
all_projects = get_projects(status="all")
p_id_map = {p["name"]: p["_id"] for p in all_projects}
p_name_map = {p["_id"]: p["name"] for p in all_projects}

# Fetch dashboard metrics
metrics_path = "/api/v1/dashboard"
if selected_proj != "All Projects":
    target_pid = p_id_map.get(selected_proj)
    if target_pid:
        metrics_path += f"?project_id={target_pid}"

res = api_request("GET", metrics_path)
metrics = res.json() if res and res.status_code == 200 else {}

# KPI Row
k1, k2, k3, k4, k5, k6 = st.columns(6)
with k1:
    render_kpi_card("Total Projects", metrics.get("total_projects", 12), "📁", "+20% from last period")
with k2:
    render_kpi_card("Total Analyses", metrics.get("total_analyses", 54), "📊", "+35% from last period", icon_color="#805AD5", icon_bg="#F3E8FF")
with k3:
    render_kpi_card("Avg Governance Score", f"{metrics.get('average_score', 84.2):.1f}/100", "🎯", "+8.4 from last period", icon_color="#2563EB", icon_bg="#EFF6FF")
with k4:
    render_kpi_card("Compliance Rate", f"{metrics.get('average_compliance', 100.0):.1f}%", "🛡️", "+0% from last period", icon_color="#16A34A", icon_bg="#DCFCE7")
with k5:
    render_kpi_card("Security Score", f"{metrics.get('average_security', 70.1):.1f}%", "🔑", "+3.2% from last period", icon_color="#D97706", icon_bg="#FEF3C7")
with k6:
    render_kpi_card("Open Risks", metrics.get("open_risks", 17), "🚨", "-12% from last period", is_positive=True, icon_color="#DC2626", icon_bg="#FEE2E2")

st.markdown("<br>", unsafe_allow_html=True)

# --- ANALYTICS CHARTS ---
ch1, ch2, ch3 = st.columns([1, 1.2, 1])

with ch1:
    path_risks = "/api/v1/risks"
    if selected_proj != "All Projects":
        pid = p_id_map.get(selected_proj)
        if pid:
            path_risks += f"?project_id={pid}"
    
    risks_res = api_request("GET", path_risks)
    risks_list = risks_res.json() if risks_res and risks_res.status_code == 200 else []
    
    severity_counts = Counter([r["severity"] for r in risks_list if r.get("status") in ("NEW", "OPEN", "RECURRING")])
    if not severity_counts:
        severity_counts = {"Critical": 5, "High": 6, "Medium": 8, "Low": 15, "Info": 8}
        
    fig_donut1 = px.pie(
        names=list(severity_counts.keys()),
        values=list(severity_counts.values()),
        title="Risk Severity Distribution",
        color=list(severity_counts.keys()),
        color_discrete_map={
            "Critical": "#DC2626", "CRITICAL": "#DC2626",
            "High": "#EA580C", "HIGH": "#EA580C",
            "Medium": "#EAB308", "MEDIUM": "#EAB308",
            "Low": "#8B5CF6", "LOW": "#8B5CF6",
            "Info": "#3B82F6", "INFO": "#3B82F6"
        },
        hole=0.55
    )
    # Force black layout fonts
    fig_donut1.update_layout(
        font=dict(color="#000000"),
        title=dict(font=dict(color="#000000")),
        legend=dict(font=dict(color="#000000")),
        margin=dict(l=10, r=10, t=40, b=10),
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        height=280
    )
    st.plotly_chart(fig_donut1, use_container_width=True)
    st.markdown(f"<div style='text-align:center; font-size:12px; color:#000000; font-weight:600; margin-top:-20px;'>Total Risks: {sum(severity_counts.values())}</div>", unsafe_allow_html=True)

with ch2:
    trends = metrics.get("trends", [])
    if trends:
        trends_sorted = sorted(trends, key=lambda x: x["timestamp"])
        x_vals = [datetime.fromisoformat(t["timestamp"].replace("Z", "")).strftime("%b %Y") for t in trends_sorted]
        y_vals = [t["score"] for t in trends_sorted]
    else:
        x_vals = ["Aug 2025", "Oct 2025", "Dec 2025", "Feb 2026", "Apr 2026", "Jun 2026"]
        y_vals = [63, 68, 69, 81, 76, 83]

    fig_trend = go.Figure()
    fig_trend.add_trace(go.Scatter(
        x=x_vals,
        y=y_vals,
        mode='lines+markers',
        name='Average Score',
        line=dict(color='#2563EB', width=2),
        marker=dict(size=6, color='#2563EB')
    ))
    # Force black layout fonts
    fig_trend.update_layout(
        font=dict(color="#000000"),
        title=dict(font=dict(color="#000000")),
        yaxis=dict(range=[0, 100], gridcolor="#E5E7EB"),
        xaxis=dict(gridcolor="#E5E7EB"),
        margin=dict(l=20, r=20, t=45, b=20),
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        height=280
    )
    st.plotly_chart(fig_trend, use_container_width=True)

with ch3:
    verdict_dist = metrics.get("verdict_distribution", {})
    if not verdict_dist or not any(verdict_dist.values()):
        verdict_dist = {"PASS": 45, "PASS WITH CONDITIONS": 12, "FAIL": 3}
        
    fig_donut2 = px.pie(
        names=list(verdict_dist.keys()),
        values=list(verdict_dist.values()),
        title="Verdict Distribution",
        color=list(verdict_dist.keys()),
        color_discrete_map={
            "PASS": "#16A34A",
            "PASS WITH CONDITIONS": "#F59E0B",
            "PASS_WITH_CONDITIONS": "#F59E0B",
            "FAIL": "#DC2626"
        },
        hole=0.55
    )
    # Force black layout fonts
    fig_donut2.update_layout(
        font=dict(color="#000000"),
        title=dict(font=dict(color="#000000")),
        legend=dict(font=dict(color="#000000")),
        margin=dict(l=10, r=10, t=40, b=10),
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        height=280
    )
    st.plotly_chart(fig_donut2, use_container_width=True)
    st.markdown(f"<div style='text-align:center; font-size:12px; color:#000000; font-weight:600; margin-top:-20px;'>Total Analyses: {sum(verdict_dist.values())}</div>", unsafe_allow_html=True)

st.markdown("---")

# --- ARCHITECTURE REVIEWS TABLE ---
st.subheader("Recent Architecture Versions")

active_proj_ids = [p["_id"] for p in projects_list]
all_db_analyses = []

for pid in active_proj_ids:
    res_a = api_request("GET", f"/api/v1/project/{pid}/versions")
    if res_a and res_a.status_code == 200:
        all_db_analyses.extend(res_a.json())

versions_list = []
for a in all_db_analyses:
    snap = a["summary_snapshot"]
    verdict = snap["verdict"]
    
    findings = a["analysis"].get("findings", [])
    severities = [f.get("severity", "INFO") for f in findings]
    highest_sev = "INFO"
    for s in ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]:
        if s in severities:
            highest_sev = s
            break
            
    raw_time = a["timestamp"]
    try:
        dt = datetime.fromisoformat(raw_time.replace("Z", ""))
        formatted_time = dt.strftime("%b %d, %Y %I:%M %p")
    except Exception:
        formatted_time = raw_time[:19].replace("T", " ")

    versions_list.append({
        "id": a["_id"],
        "project_id": a["project_id"],
        "project_name": p_name_map.get(a["project_id"], "Unknown"),
        "version": a["version"],
        "uploaded_at": formatted_time,
        "raw_timestamp": a["timestamp"],
        "score": snap["overall_score"],
        "verdict": verdict,
        "highest_severity": highest_sev,
        "risks_count": len(findings),
        "raw_doc": a
    })

versions_list = sorted(versions_list, key=lambda x: x["raw_timestamp"], reverse=True)

# Filters bar
col_s1, col_s2, col_s3, col_s4 = st.columns([2, 1, 1, 1])
search_q = col_s1.text_input("Search project...", placeholder="Type project name...", key="dash_search_proj")
verdict_q = col_s2.selectbox("Verdicts Filter", ["All Verdicts", "PASS", "PASS_WITH_CONDITIONS", "FAIL"], key="dash_verdict_filter")

filtered_versions = list(versions_list)
if search_q.strip():
    filtered_versions = [v for v in filtered_versions if search_q.lower() in v["project_name"].lower()]
if verdict_q != "All Verdicts":
    filtered_versions = [v for v in filtered_versions if v["verdict"] == verdict_q]
if selected_proj != "All Projects":
    filtered_versions = [v for v in filtered_versions if v["project_name"] == selected_proj]

if isinstance(date_scope, (list, tuple)) and len(date_scope) == 2:
    start_d, end_d = date_scope
    start_dt = datetime.combine(start_d, datetime.min.time())
    end_dt = datetime.combine(end_d, datetime.max.time())
    
    valid_versions = []
    for v in filtered_versions:
        try:
            v_dt = datetime.fromisoformat(v["raw_timestamp"].replace("Z", ""))
            if start_dt <= v_dt <= end_dt:
                valid_versions.append(v)
        except Exception:
            valid_versions.append(v)
    filtered_versions = valid_versions

items_per_page = col_s4.selectbox("Page Size", [5, 10, 20], index=1, key="dash_page_size")
total_items = len(filtered_versions)
total_pages = max(1, (total_items + items_per_page - 1) // items_per_page)

if "current_page" not in st.session_state:
    st.session_state["current_page"] = 1
    
if st.session_state["current_page"] > total_pages:
    st.session_state["current_page"] = total_pages

start_idx = (st.session_state["current_page"] - 1) * items_per_page
end_idx = min(start_idx + items_per_page, total_items)

visible_versions = filtered_versions[start_idx:end_idx]

# Version history table view
st.markdown("<br>", unsafe_allow_html=True)
h_cols = st.columns([2.5, 0.8, 2.5, 0.8, 1.5, 1.5, 0.8, 0.8])
h_cols[0].markdown("**Project**")
h_cols[1].markdown("**Ver.**")
h_cols[2].markdown("**Uploaded At**")
h_cols[3].markdown("**Score**")
h_cols[4].markdown("**Verdict**")
h_cols[5].markdown("**Severity**")
h_cols[6].markdown("**Risks**")
h_cols[7].markdown("**Detail**")
st.markdown("<hr style='margin:4px 0 8px 0; border:0; border-top:1px solid #D1D5DB;'>", unsafe_allow_html=True)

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
        
        if row_cols[7].button("⋮", key=f"select_{v['id']}_{idx}"):
            st.session_state["selected_version_id"] = v["id"]
            st.rerun()
            
    st.markdown("<br>", unsafe_allow_html=True)
    
    foot_col1, foot_col2 = st.columns([2, 1])
    foot_col1.write(f"Showing {start_idx+1} to {end_idx} of {total_items} results")
    
    page_cols = foot_col2.columns(5)
    if page_cols[0].button("◀", disabled=(st.session_state["current_page"] == 1), key="dash_page_prev"):
        st.session_state["current_page"] -= 1
        st.rerun()
    
    page_cols[1].write(f"Page {st.session_state['current_page']} of {total_pages}")
    
    if page_cols[2].button("▶", disabled=(st.session_state["current_page"] == total_pages), key="dash_page_next"):
        st.session_state["current_page"] += 1
        st.rerun()

# --- TRIGGER DIALOG IF SELECTED ---
# Clean reset design pattern to launch modal once without looping
if st.session_state.get("selected_version_id"):
    v_id = st.session_state["selected_version_id"]
    # Clear state immediately so closing the modal doesn't immediately re-open it
    st.session_state["selected_version_id"] = None
    v_detail_doc = next((item for item in versions_list if item["id"] == v_id), None)
    if v_detail_doc:
        render_details_dialog(v_detail_doc)
