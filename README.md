# ArchGuard Enterprise Governance & Ingestion Suite

A single, cohesive enterprise product that integrates **AWS Architecture Reviews** (deterministic Draw.io / XML parsing and Claude vision ingestion) with **Long-term Version Tracking, Governance Dashboards, Risk Lifecycle Tracking, and Comparison Engines**.

---

## Unified System Architecture

```text
 Upload Architecture (Drawio/XML/PNG/JPG)
         │
         ▼
    Vision Ingestion (In-process Graph)
         │
         ▼
    Well-Architected Analysis
         │
         ▼
     Synthesis & Verdict JSON
         │
         ├───────────────────► Event Interface (loose coupling)
         │                           │
         │                           ▼
         │                 Asynchronous Background Persistence
         │                           │
         │                           ▼
         │                 MongoDB (Projects, Versions, Risks, Logs)
         ▼
  Results Dashboard & Modal Details
```

---

## Directory Structure

```text
EY-Agent-ArchReview/
├── backend/                  # Combined FastAPI server (Port 8000)
├── frontend/                 # Streamlit UI Entry point (Port 8501)
├── tracking/                 # Services, models, and repositories for version governance
├── parser/                   # Deterministic & Vision diagram parsers
├── agents/                   # LangGraph validation agent definitions
├── analytics/                # Analytics engine calculating KPIs and trends
├── database/                 # MongoDB database initialization & index creation
├── api/                      # Routing definitions and Pydantic schemas
├── ui/                       # UI assets and dashboard components
├── docker/                   # Dockerfiles
├── requirements.txt          # Merged python dependencies
├── docker-compose.yml        # Multi-container orchestration
├── README.md                 # System documentation
└── run.ps1 / run.sh          # Local launch helper scripts
```

---

## Core Features

1. **Upload & Ingestion Wizard:** Upload `.drawio`, `.xml`, `.png`, or `.jpg` files, specify/create a project context, run multi-agent reviews, and automatically publish reports to tracking.
2. **Offline Mode Resilience:** If the database/API goes down, reviews complete successfully, store diagrams and JSON payloads locally, and display warning notifications. When connection recovers, you can sync them with one click.
3. **Registry & Version History:** Version numbers are determined per project by the backend (`v1`, `v2`, `v3`). Click versions to open a full details modal with tabs (*Overview, Risks, Recommendations, Metrics, JSON*).
4. **Risk Registry:** Track risks from `NEW`, `OPEN`, `RESOLVED`, to `RECURRING` across iterations.
5. **Comparison Engine:** Contrast any two versions of a project to see score delta, new/resolved/recurring risks, component updates, and recommendation differences.
6. **Analytics Dashboard:** Enterprise dashboard displaying project metrics (KPIs) and trend/distribution charts using Plotly.

---

## How to Run

### Option A: Using Docker Compose (Recommended)
This runs the entire system, including MongoDB, Backend, and Frontend.
```powershell
docker-compose up --build
```
- Frontend UI: `http://localhost:8501`
- Backend API: `http://localhost:8000`
- MongoDB: `http://localhost:27017`

### Option B: Local Running
Ensure you have a MongoDB instance running locally on `localhost:27017`.
- **Windows:**
  ```powershell
  .\run.ps1
  ```
- **Linux / macOS:**
  ```bash
  chmod +x run.sh
  ./run.sh
  ```

---

## Verification & Testing

To run the unified test suites:
```powershell
pytest tests/
```
