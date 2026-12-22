"""Aetheria V26 — Personal Intelligence Profile, Knowledge Library, Research Workbench,
Rights & Editorial Governance, DPDP Privacy, OWASP ASVS SSRF Guard & Product Quality Scorecard.

All tables use standard SQLite/PostgreSQL-compatible DDL and parameterized queries via db_adapter.
"""
from __future__ import annotations

import csv
import hashlib
import hmac
import io
import ipaddress
import json
import os
import secrets
import socket
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse


_RUNTIME_SESSION_SECRET = secrets.token_hex(32)


def _session_secret() -> bytes:
    return (os.environ.get("AETHERIA_SESSION_SECRET") or _RUNTIME_SESSION_SECRET).encode("utf-8")


def issue_session_token(session: str) -> str:
    msg = str(session or "").strip().encode("utf-8")
    return hmac.new(_session_secret(), msg, hashlib.sha256).hexdigest()


def verify_session_token(session: str, token: str) -> bool:
    if not session or not token:
        return False
    expected = issue_session_token(session)
    return hmac.compare_digest(expected, str(token).strip())


# ---------------------------------------------------------------------------
# Module 17: OWASP ASVS 5.0 — SSRF Guard & Admin Authorisation
# ---------------------------------------------------------------------------
def is_safe_public_url(url: str, allow_private: bool = False) -> Tuple[bool, str]:
    """Validate remote HTTP/HTTPS URLs and resolved IP addresses against SSRF (loopback, private, link-local)."""
    try:
        parsed = urlparse((url or "").strip())
    except Exception:
        return (False, "invalid_url")
    if parsed.scheme not in ("http", "https"):
        return (False, "unsupported_scheme")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return (False, "missing_host")
    if host in ("localhost", "127.0.0.1", "::1", "0.0.0.0") or host.endswith(".local"):
        if allow_private:
            return (True, "allowed_private_dev")
        return (False, "blocked_loopback_host")

    # If literal IP, validate directly (unwrap IPv4-mapped IPv6 addresses like ::ffff:127.0.0.1)
    try:
        ip = ipaddress.ip_address(host)
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not allow_private and (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved):
            return (False, "blocked_private_ip")
        return (True, "ok")
    except ValueError:
        pass

    # Resolve DNS and ensure no returned address is private/loopback/link-local
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
        for info in infos:
            addr = info[4][0]
            ip = ipaddress.ip_address(addr)
            if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
                ip = ip.ipv4_mapped
            if not allow_private and (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved):
                return (False, f"blocked_resolved_private_ip:{addr}")
    except socket.gaierror:
        # DNS lookup may fail offline; do not treat temporary DNS error as private IP bypass
        return (True, "dns_unverified")
    except Exception:
        return (False, "dns_check_error")
    return (True, "ok")


def verify_admin_token(headers: Any) -> bool:
    """Protect administrative endpoints with AETHERIA_ADMIN_TOKEN when configured."""
    expected = (os.environ.get("AETHERIA_ADMIN_TOKEN") or "").strip()
    if not expected:
        # When no admin token is set in local dev, require explicit local header or deny remote mutating ops
        return False
    provided = ""
    if headers:
        provided = (headers.get("X-Aetheria-Admin-Token") or headers.get("Authorization") or "").strip()
        if provided.lower().startswith("bearer "):
            provided = provided[7:].strip()
    return bool(provided) and hashlib.sha256(provided.encode()).hexdigest() == hashlib.sha256(expected.encode()).hexdigest()


# ---------------------------------------------------------------------------
# Database Schema Initialization (Modules 5, 6, 10, 14, 15, 16)
# ---------------------------------------------------------------------------
def init_governance_tables(con) -> None:
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS user_profiles(
          session TEXT PRIMARY KEY,
          display_name TEXT DEFAULT '',
          avatar_data_url TEXT DEFAULT '',
          countries_json TEXT DEFAULT '["IN"]',
          states_json TEXT DEFAULT '[]',
          cities_json TEXT DEFAULT '[]',
          topics_json TEXT DEFAULT '[]',
          entities_json TEXT DEFAULT '[]',
          companies_json TEXT DEFAULT '[]',
          industries_json TEXT DEFAULT '[]',
          preferred_language TEXT DEFAULT 'en',
          reading_depth TEXT DEFAULT 'balanced',
          audio_prefs_json TEXT DEFAULT '{"rate":1.0}',
          briefing_schedule TEXT DEFAULT 'daily_morning',
          tracking_enabled INTEGER DEFAULT 1,
          updated_at REAL
        );
        CREATE TABLE IF NOT EXISTS user_feedback_signals(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          session TEXT NOT NULL,
          event_id TEXT NOT NULL,
          signal TEXT NOT NULL,
          note TEXT DEFAULT '',
          created_at REAL
        );
        CREATE INDEX IF NOT EXISTS idx_user_signals_sess ON user_feedback_signals(session, created_at);
        CREATE TABLE IF NOT EXISTS user_library(
          id TEXT PRIMARY KEY,
          session TEXT NOT NULL,
          event_id TEXT DEFAULT '',
          article_id TEXT DEFAULT '',
          collection_name TEXT DEFAULT 'General',
          title TEXT NOT NULL,
          url TEXT DEFAULT '',
          notes TEXT DEFAULT '',
          highlights_json TEXT DEFAULT '[]',
          reading_progress REAL DEFAULT 0.0,
          last_read_version_ts REAL DEFAULT 0.0,
          created_at REAL,
          updated_at REAL
        );
        CREATE INDEX IF NOT EXISTS idx_user_library_sess ON user_library(session, updated_at);
        CREATE TABLE IF NOT EXISTS research_projects(
          id TEXT PRIMARY KEY,
          session TEXT NOT NULL,
          title TEXT NOT NULL,
          scope TEXT DEFAULT '',
          event_ids_json TEXT DEFAULT '[]',
          entities_json TEXT DEFAULT '[]',
          notes TEXT DEFAULT '',
          created_at REAL,
          updated_at REAL
        );
        CREATE INDEX IF NOT EXISTS idx_research_proj_sess ON research_projects(session, updated_at);
        CREATE TABLE IF NOT EXISTS content_rights_register(
          source_id TEXT PRIMARY KEY,
          publisher_name TEXT NOT NULL,
          terms_url TEXT DEFAULT '',
          api_licence TEXT DEFAULT 'public_rss_metadata',
          permitted_excerpt_chars INTEGER DEFAULT 280,
          image_usage_basis TEXT DEFAULT 'attribution_only',
          video_embed_allowed INTEGER DEFAULT 0,
          takedown_status TEXT DEFAULT 'none',
          dispute_notes TEXT DEFAULT '',
          updated_at REAL
        );
        CREATE TABLE IF NOT EXISTS editorial_reviews(
          id TEXT PRIMARY KEY,
          event_id TEXT NOT NULL,
          category TEXT NOT NULL,
          reason TEXT NOT NULL,
          status TEXT DEFAULT 'pending',
          reviewer TEXT DEFAULT '',
          reviewer_notes TEXT DEFAULT '',
          evidence_links_json TEXT DEFAULT '[]',
          created_at REAL,
          updated_at REAL
        );
        CREATE INDEX IF NOT EXISTS idx_editorial_status ON editorial_reviews(status, updated_at);
        CREATE TABLE IF NOT EXISTS governance_audit_logs(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          actor TEXT NOT NULL,
          action TEXT NOT NULL,
          target_type TEXT NOT NULL,
          target_id TEXT NOT NULL,
          detail TEXT DEFAULT '',
          created_at REAL
        );
        """
    )


# ---------------------------------------------------------------------------
# Module 5: Advanced Personal Intelligence Profile
# ---------------------------------------------------------------------------
def get_user_profile(con, session: str) -> Dict[str, Any]:
    row = con.execute("SELECT * FROM user_profiles WHERE session=?", (session,)).fetchone()
    if not row:
        return {
            "session": session,
            "display_name": "",
            "avatar_data_url": "",
            "countries": ["IN"],
            "states": [],
            "cities": [],
            "topics": [],
            "entities": [],
            "companies": [],
            "industries": [],
            "preferred_language": "en",
            "reading_depth": "balanced",
            "audio_prefs": {"rate": 1.0},
            "briefing_schedule": "daily_morning",
            "tracking_enabled": True,
            "updated_at": 0.0,
        }
    d = dict(row)
    return {
        "session": session,
        "display_name": str(d.get("display_name") or ""),
        "avatar_data_url": str(d.get("avatar_data_url") or ""),
        "countries": json.loads(d.get("countries_json") or '["IN"]'),
        "states": json.loads(d.get("states_json") or "[]"),
        "cities": json.loads(d.get("cities_json") or "[]"),
        "topics": json.loads(d.get("topics_json") or "[]"),
        "entities": json.loads(d.get("entities_json") or "[]"),
        "companies": json.loads(d.get("companies_json") or "[]"),
        "industries": json.loads(d.get("industries_json") or "[]"),
        "preferred_language": d.get("preferred_language") or "en",
        "reading_depth": d.get("reading_depth") or "balanced",
        "audio_prefs": json.loads(d.get("audio_prefs_json") or '{"rate":1.0}'),
        "briefing_schedule": d.get("briefing_schedule") or "daily_morning",
        "tracking_enabled": bool(d.get("tracking_enabled", 1)),
        "updated_at": float(d.get("updated_at") or 0.0),
    }


def _sanitize_avatar_data_url(val: Any) -> str:
    s = str(val or "").strip()
    if not s:
        return ""
    if not s.startswith("data:image/"):
        return ""
    head, _, b64 = s.partition(";base64,")
    fmt = head[len("data:image/"):].lower()
    if fmt not in ("png", "jpeg", "jpg", "webp", "gif"):
        return ""
    if not b64 or len(s) > 260000:
        return ""
    return s


def save_user_profile(con, session: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    ts = time.time()
    cur = get_user_profile(con, session)
    avatar_val = _sanitize_avatar_data_url(payload["avatar_data_url"]) if "avatar_data_url" in payload else cur["avatar_data_url"]
    display_name = str(payload.get("display_name", cur["display_name"]) or "").strip()[:60]
    merged = {
        "display_name": display_name,
        "avatar_data_url": avatar_val,
        "countries": payload.get("countries", cur["countries"]),
        "states": payload.get("states", cur["states"]),
        "cities": payload.get("cities", cur["cities"]),
        "topics": payload.get("topics", cur["topics"]),
        "entities": payload.get("entities", cur["entities"]),
        "companies": payload.get("companies", cur["companies"]),
        "industries": payload.get("industries", cur["industries"]),
        "preferred_language": str(payload.get("preferred_language", cur["preferred_language"]))[:12],
        "reading_depth": str(payload.get("reading_depth", cur["reading_depth"]))[:24],
        "audio_prefs": payload.get("audio_prefs", cur["audio_prefs"]),
        "briefing_schedule": str(payload.get("briefing_schedule", cur["briefing_schedule"]))[:32],
        "tracking_enabled": 1 if payload.get("tracking_enabled", cur["tracking_enabled"]) else 0,
    }
    con.execute(
        """INSERT INTO user_profiles(session, display_name, avatar_data_url, countries_json, states_json, cities_json, topics_json, entities_json,
             companies_json, industries_json, preferred_language, reading_depth, audio_prefs_json, briefing_schedule, tracking_enabled, updated_at)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(session) DO UPDATE SET
             display_name=EXCLUDED.display_name, avatar_data_url=EXCLUDED.avatar_data_url,
             countries_json=EXCLUDED.countries_json, states_json=EXCLUDED.states_json, cities_json=EXCLUDED.cities_json,
             topics_json=EXCLUDED.topics_json, entities_json=EXCLUDED.entities_json, companies_json=EXCLUDED.companies_json,
             industries_json=EXCLUDED.industries_json, preferred_language=EXCLUDED.preferred_language,
             reading_depth=EXCLUDED.reading_depth, audio_prefs_json=EXCLUDED.audio_prefs_json,
             briefing_schedule=EXCLUDED.briefing_schedule, tracking_enabled=EXCLUDED.tracking_enabled, updated_at=EXCLUDED.updated_at""",
        (
            session,
            merged["display_name"],
            merged["avatar_data_url"],
            json.dumps(merged["countries"]),
            json.dumps(merged["states"]),
            json.dumps(merged["cities"]),
            json.dumps(merged["topics"]),
            json.dumps(merged["entities"]),
            json.dumps(merged["companies"]),
            json.dumps(merged["industries"]),
            merged["preferred_language"],
            merged["reading_depth"],
            json.dumps(merged["audio_prefs"]),
            merged["briefing_schedule"],
            merged["tracking_enabled"],
            ts,
        ),
    )
    return get_user_profile(con, session)


def record_feedback_signal(con, session: str, event_id: str, signal: str, note: str = "") -> Dict[str, Any]:
    allowed = {"more_like_this", "less_like_this", "not_relevant", "already_know", "save_for_later"}
    sig = (signal or "").strip().lower()
    if sig not in allowed:
        return {"ok": False, "error": "invalid_signal"}
    ts = time.time()
    con.execute(
        "INSERT INTO user_feedback_signals(session, event_id, signal, note, created_at) VALUES(?,?,?,?,?)",
        (session, event_id, sig, (note or "")[:500], ts),
    )
    return {"ok": True, "event_id": event_id, "signal": sig, "created_at": ts}


# ---------------------------------------------------------------------------
# Module 6: Personal Knowledge Library
# ---------------------------------------------------------------------------
def list_library_items(con, session: str, collection: str = "") -> List[Dict[str, Any]]:
    if collection:
        rows = con.execute(
            """SELECT l.*, e.last_change AS current_event_change, e.title AS current_event_title
               FROM user_library l LEFT JOIN events e ON e.id = l.event_id
               WHERE l.session=? AND l.collection_name=? ORDER BY l.updated_at DESC""",
            (session, collection),
        ).fetchall()
    else:
        rows = con.execute(
            """SELECT l.*, e.last_change AS current_event_change, e.title AS current_event_title
               FROM user_library l LEFT JOIN events e ON e.id = l.event_id
               WHERE l.session=? ORDER BY l.updated_at DESC""",
            (session,),
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["highlights"] = json.loads(d.pop("highlights_json", "[]") or "[]")
        cur_chg = float(d.get("current_event_change") or 0)
        last_read = float(d.get("last_read_version_ts") or 0)
        d["has_new_developments"] = bool(cur_chg > last_read + 60)
        out.append(d)
    return out


def upsert_library_item(con, session: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    ts = time.time()
    eid = str(payload.get("event_id") or "")
    aid = str(payload.get("article_id") or "")
    item_id = str(payload.get("id") or ("lib_" + hashlib.sha1(f"{session}|{eid}|{aid}|{payload.get('title','')}".encode()).hexdigest()[:16]))
    con.execute(
        """INSERT INTO user_library(id, session, event_id, article_id, collection_name, title, url, notes, highlights_json, reading_progress, last_read_version_ts, created_at, updated_at)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(id) DO UPDATE SET
             collection_name=EXCLUDED.collection_name, notes=EXCLUDED.notes, highlights_json=EXCLUDED.highlights_json,
             reading_progress=EXCLUDED.reading_progress, last_read_version_ts=EXCLUDED.last_read_version_ts, updated_at=EXCLUDED.updated_at""",
        (
            item_id,
            session,
            eid,
            aid,
            str(payload.get("collection_name") or "General")[:80],
            str(payload.get("title") or "Saved Item")[:300],
            str(payload.get("url") or "")[:500],
            str(payload.get("notes") or "")[:4000],
            json.dumps(payload.get("highlights") or []),
            float(payload.get("reading_progress") or 0.0),
            float(payload.get("last_read_version_ts") or ts),
            ts,
            ts,
        ),
    )
    return {"ok": True, "id": item_id, "updated_at": ts}


def delete_library_item(con, session: str, item_id: str) -> int:
    cur = con.execute("DELETE FROM user_library WHERE id=? AND session=?", (item_id, session))
    return getattr(cur, "rowcount", 0) or 0


# ---------------------------------------------------------------------------
# Module 10: Aetheria Research Workbench
# ---------------------------------------------------------------------------
def create_or_update_research_project(con, session: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    ts = time.time()
    title = str(payload.get("title") or "Untitled Research Project")[:200]
    pid = str(payload.get("id") or ("proj_" + hashlib.sha1(f"{session}|{title}|{ts}".encode()).hexdigest()[:14]))
    con.execute(
        """INSERT INTO research_projects(id, session, title, scope, event_ids_json, entities_json, notes, created_at, updated_at)
           VALUES(?,?,?,?,?,?,?,?,?)
           ON CONFLICT(id) DO UPDATE SET
             title=EXCLUDED.title, scope=EXCLUDED.scope, event_ids_json=EXCLUDED.event_ids_json,
             entities_json=EXCLUDED.entities_json, notes=EXCLUDED.notes, updated_at=EXCLUDED.updated_at""",
        (
            pid,
            session,
            title,
            str(payload.get("scope") or "")[:500],
            json.dumps(payload.get("event_ids") or []),
            json.dumps(payload.get("entities") or []),
            str(payload.get("notes") or "")[:8000],
            ts,
            ts,
        ),
    )
    return {"ok": True, "id": pid, "updated_at": ts}


def generate_research_report(con, session: str, project_id: str, export_format: str = "json") -> Dict[str, Any]:
    row = con.execute("SELECT * FROM research_projects WHERE id=? AND session=?", (project_id, session)).fetchone()
    if not row:
        return {"ok": False, "error": "project_not_found"}
    d = dict(row)
    event_ids = json.loads(d.get("event_ids_json") or "[]")
    events = []
    citations = []
    if event_ids:
        placeholders = ",".join("?" for _ in event_ids[:25])
        ev_rows = con.execute(
            f"SELECT id, title, topic, status, first_seen, last_seen, significance, summary FROM events WHERE id IN ({placeholders}) ORDER BY first_seen ASC",
            tuple(event_ids[:25]),
        ).fetchall()
        events = [dict(r) for r in ev_rows]
        art_rows = con.execute(
            f"""SELECT DISTINCT a.id, a.title, a.canonical_url, a.published, s.name AS source_name, a.domain
                FROM event_articles ea JOIN articles a ON a.id = ea.article_id
                LEFT JOIN sources s ON s.id = a.source_id
                WHERE ea.event_id IN ({placeholders}) ORDER BY a.published DESC LIMIT 50""",
            tuple(event_ids[:25]),
        ).fetchall()
        citations = [dict(r) for r in art_rows]

    report = {
        "ok": True,
        "project_id": project_id,
        "title": d["title"],
        "scope": d["scope"],
        "generated_at": time.time(),
        "information_cutoff": max((float(e.get("last_seen") or 0) for e in events), default=time.time()),
        "events_timeline": events,
        "sources_reviewed_count": len({c.get("source_name") or c.get("domain") for c in citations}),
        "citations": citations,
        "notes": d["notes"],
        "uncertainties": "Findings reflect linked primary and editorial sources up to the information cutoff; no fabricated citations are included.",
        "methodological_limitations": "Chronological reconstruction depends on available RSS/official feed timestamps and linked event clusters.",
    }
    if export_format == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Event ID", "Title", "Topic", "Status", "First Seen", "Last Seen", "Significance"])
        for e in events:
            w.writerow([e["id"], e["title"], e["topic"], e["status"], e["first_seen"], e["last_seen"], e["significance"]])
        report["csv"] = buf.getvalue()
    return report


# ---------------------------------------------------------------------------
# Module 16: DPDP Privacy Governance (Inventory, Export, Deletion)
# ---------------------------------------------------------------------------
def get_dpdp_data_inventory() -> Dict[str, Any]:
    return {
        "framework": "Digital Personal Data Protection Act, 2023 & DPDP Rules 2025 (preparedness inventory)",
        "note": "Commencement dates vary by provision; legal review applies before commercial launch.",
        "datasets": [
            {
                "dataset": "user_profiles",
                "purpose": "User-configured news regions, topics, language, and reading preferences",
                "location": "Primary V26 Database (SQLite local / Neon PostgreSQL)",
                "retention": "Until user reset or deletion request",
                "deletion_mechanism": "POST /api/profile/delete",
            },
            {
                "dataset": "user_library",
                "purpose": "Explicitly saved stories, notes, and collections",
                "location": "Primary V26 Database",
                "retention": "Until user deletion",
                "deletion_mechanism": "DELETE /api/library or POST /api/profile/delete",
            },
            {
                "dataset": "push_subscriptions",
                "purpose": "Web Push delivery for explicitly subscribed topics",
                "location": "Primary V26 Database",
                "retention": "Until unsubscribed or expired (410 Gone auto-cleanup)",
                "deletion_mechanism": "POST /api/push/unsubscribe or POST /api/profile/delete",
            },
            {
                "dataset": "governance_audit_logs",
                "purpose": "Operational security & editorial audit trail (separated from user content)",
                "location": "Primary V26 Database",
                "retention": "180-day rolling operational retention target (CERT-In alignment)",
                "deletion_mechanism": "Rolling retention purge",
            },
        ],
    }


def export_user_data(con, session: str) -> Dict[str, Any]:
    return {
        "exported_at": time.time(),
        "session": session,
        "profile": get_user_profile(con, session),
        "library": list_library_items(con, session),
        "follows": [dict(r) for r in con.execute("SELECT * FROM user_follows WHERE session=?", (session,)).fetchall()],
        "feedback_signals": [dict(r) for r in con.execute("SELECT event_id, signal, note, created_at FROM user_feedback_signals WHERE session=?", (session,)).fetchall()],
        "research_projects": [dict(r) for r in con.execute("SELECT id, title, scope, notes, created_at, updated_at FROM research_projects WHERE session=?", (session,)).fetchall()],
    }


def delete_user_data(con, session: str) -> Dict[str, Any]:
    counts = {}
    for tbl in ("user_profiles", "user_library", "user_feedback_signals", "user_follows", "research_projects", "push_subscriptions"):
        cur = con.execute(f"DELETE FROM {tbl} WHERE session=?", (session,))
        counts[tbl] = getattr(cur, "rowcount", 0) or 0
    con.execute(
        "INSERT INTO governance_audit_logs(actor, action, target_type, target_id, detail, created_at) VALUES(?,?,?,?,?,?)",
        ("user", "dpdp_delete", "session", session, json.dumps(counts), time.time()),
    )
    return {"ok": True, "deleted": counts}


# ---------------------------------------------------------------------------
# Module 18 & 21: Observability & Product Quality Scorecard
# ---------------------------------------------------------------------------
def compute_product_scorecard(con) -> Dict[str, Any]:
    now_ts = time.time()
    src_total = con.execute("SELECT COUNT(*) FROM sources WHERE enabled=1").fetchone()[0]
    src_healthy = con.execute("SELECT COUNT(*) FROM sources WHERE enabled=1 AND last_success IS NOT NULL AND failures < 3").fetchone()[0]
    art_24h = con.execute("SELECT COUNT(*) FROM articles WHERE published >= ?", (now_ts - 86400,)).fetchone()[0]
    evt_24h = con.execute("SELECT COUNT(*) FROM events WHERE last_seen >= ?", (now_ts - 86400,)).fetchone()[0]
    multi_src_evts = con.execute("SELECT COUNT(*) FROM events WHERE last_seen >= ? AND source_count >= 2", (now_ts - 86400,)).fetchone()[0]
    india_evts = con.execute("SELECT COUNT(*) FROM events WHERE last_seen >= ? AND india_relevance >= 0.45", (now_ts - 86400,)).fetchone()[0]
    langs = con.execute("SELECT COUNT(DISTINCT language) FROM articles WHERE published >= ? AND language IS NOT NULL AND language != ''", (now_ts - 86400,)).fetchone()[0]
    fb_pos = con.execute("SELECT COUNT(*) FROM user_feedback_signals WHERE signal IN ('more_like_this','save_for_later')").fetchone()[0]
    fb_neg = con.execute("SELECT COUNT(*) FROM user_feedback_signals WHERE signal IN ('less_like_this','not_relevant')").fetchone()[0]

    return {
        "generated_at": now_ts,
        "source_health_ratio": round(src_healthy / max(1, src_total), 3),
        "enabled_sources": src_total,
        "healthy_sources": src_healthy,
        "articles_24h": art_24h,
        "events_24h": evt_24h,
        "corroborated_events_24h": multi_src_evts,
        "india_events_24h": india_evts,
        "active_languages_24h": langs,
        "explicit_positive_signals": fb_pos,
        "explicit_negative_signals": fb_neg,
    }
