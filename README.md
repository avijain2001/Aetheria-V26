# Aetheria Core V26 — India-First Global News Intelligence

V26 is the consolidated Aetheria production platform built on the V16 visual language, Neon PostgreSQL / SQLite dual-database adapter, first-party AI direction, Trust & Provenance Centre, World Graph, and cross-platform PWA push architecture.

## Core Architecture
- **India-First, Globally Aware:** Dedicated India regional taxonomy across 36 States/UTs (`/api/india/coverage`), official Indian calendars, and balanced international coverage.
- **Trust & Provenance Centre (`trust_graph.py`):** Origin source tracking, de-syndicated independent corroboration, claim-level attribution (distinguishing official releases from independent reporting), media authenticity notices, and multi-perspective comparisons.
- **Aetheria World Graph (`trust_graph.py`):** Canonical entity alias resolution (e.g. `RBI` → `Reserve Bank of India`) and evidence-backed entity relationships (`/api/graph/entity`, `/api/graph/event/<id>`).
- **First-Party AI (`llm_service.py`):** Zero external hosted LLM API calls (no OpenAI, Gemini, or Anthropic). Supports private/local inference runtimes (`AETHERIA_LOCAL_LLM_URL` + `AETHERIA_LOCAL_LLM_MODEL`) with grounded deterministic fallback.
- **Personal Intelligence & Governance (`research_governance.py`):** User-controlled profile & avatar (`/api/profile`), Knowledge Library (`/api/library`), Research Workbench (`/api/research/projects`, `/api/research/report`), DPDP data inventory/export/delete (`/api/privacy/inventory`, `/api/profile/export`, `/api/profile/delete`), and OWASP ASVS 5.0 SSRF guard.
- **Cross-Platform PWA & Web Push (`push_service.py`):** VAPID ES256 + AES-128-GCM encryption, recurring `push_outbox` dispatch, iOS Home Screen installation guide, and device diagnostics.

## Run Locally
```bat
cd /d D:\News\Aetheria_Core_V26
python server.py
```
Open `http://127.0.0.1:8000` (or Tailscale Serve HTTPS for mobile Web Push testing).

## Production & Hosting Note
- Production URL: `https://aetheria-v26.onrender.com/`
- Repository: `avijain2001/Aetheria-V26` (`main`)
- Note: `render.yaml` currently declares `plan: free`, which sleeps after 15 minutes of inactivity. Continuous 24×7 background ingestion and outbox dispatch require an always-on compute plan or external worker.
