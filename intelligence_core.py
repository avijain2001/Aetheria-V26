"""Aetheria V26 — Unified Intelligence Core Addendum.

Connects existing V26 tables (`sources`, `articles`, `events`, `event_articles`, `event_updates`,
`user_profiles`, `user_library`, `user_follows`) without creating duplicate databases or engines:
- Story Lifecycle & Outcome Intelligence (Section 3)
- Missed-News & Coverage Quality Evaluator (Section 4)
- Personal Intelligence Orchestrator / Briefings (Section 5)
- India Policy & Implementation Tracker (Section 6)
- Aetheria Impact & Consequence Engine (Section 8)
- Aetheria World Memory (Section 9)
- First-Party AI Model Registry & Resource Governance (Sections 10 & 15)
"""
from __future__ import annotations

import json
import re
import time
from typing import Any, Dict, List, Optional

import llm_service
import research_governance


# ---------------------------------------------------------------------------
# Section 3: Story Lifecycle & Outcome Intelligence
# ---------------------------------------------------------------------------
_STAGE_RULES = [
    ("corrected_or_amended", re.compile(r"\b(corrigendum|retract(?:ed|ion)|amended|amendment|revised\s+order|clarif(?:ied|ication))\b|संशोधन|शुद्धिपत्र", re.I)),
    ("judgment_or_outcome", re.compile(r"\b(verdict|judgment|acquitted|convicted|struck\s+down|upheld|dismissed\s+petition|deal\s+closed|merger\s+completed|elected|sworn\s+in)\b|फैसला|बरी|दोषी", re.I)),
    ("presidential_assent", re.compile(r"\b(presidential\s+assent|president\s+gives\s+assent|assent\s+to\s+bill)\b|राष्ट्रपति\s+की\s+मंजूरी", re.I)),
    ("bill_passed", re.compile(r"\b(bill\s+passed|parliament\s+passes|lok\s+sabha\s+passes|rajya\s+sabha\s+passes|assembly\s+passes)\b|विधेयक\s+पारित", re.I)),
    ("bill_introduced", re.compile(r"\b(bill\s+introduced|tabled\s+in\s+parliament|introduced\s+in\s+lok\s+sabha)\b|विधेयक\s+पेश", re.I)),
    ("gazette_notification", re.compile(r"\b(gazette\s+notification|notified\s+in\s+gazette|official\s+circular|rbi\s+circular|sebi\s+circular|notified\s+rules)\b|अधिसूचना|राजपत्र", re.I)),
    ("implemented_or_enacted", re.compile(r"\b(comes\s+into\s+effect|came\s+into\s+force|enacted|operationali[sz]ed|rolled\s+out|commissioned|launched\s+services)\b|लागू\s+हुआ|प्रभावी", re.I)),
    ("cabinet_approval", re.compile(r"\b(cabinet\s+approv(?:ed|es)|union\s+cabinet\s+clears|admit\s+card\s+released|exam\s+schedule\s+released)\b|कैबिनेट\s+मंजूरी", re.I)),
    ("court_challenge", re.compile(r"\b(challenged\s+in\s+(?:supreme|high)\s+court|writ\s+petition\s+filed|plea\s+challenges)\b", re.I)),
    ("hearing_or_review", re.compile(r"\b(hears\s+plea|listed\s+for\s+hearing|adjourned|notice\s+issued|bench\s+to\s+hear|committee\s+reviewing|panel\s+examining)\b|सुनवाई|स्थगित", re.I)),
    ("draft", re.compile(r"\b(draft\s+bill|draft\s+policy|draft\s+rules|consultation\s+paper|public\s+comments\s+invited)\b|मसौदा", re.I)),
    ("proposed_or_announced", re.compile(r"\b(announced|proposed|memorandum|mou\s+signed|plans\s+to|seeks\s+to|likely\s+to)\b|घोषणा|प्रस्ताव", re.I)),
]


def classify_lifecycle_outcome(event_row: Dict[str, Any], update_rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Classify an event's real-world outcome stage without conflating announcements or hearings with completion."""
    title = str(event_row.get("title") or "")
    summary = str(event_row.get("summary") or event_row.get("primary_description") or "")
    latest_note = str(update_rows[0].get("note") or "") if update_rows else ""
    combined = f"{title} {summary} {latest_note}"

    stage = "developing_report"
    for label, pattern in _STAGE_RULES:
        if pattern.search(combined):
            stage = label
            break

    is_announcement_only = stage in ("proposed_or_announced", "draft", "bill_introduced")
    is_hearing_only = stage in ("hearing_or_review", "court_challenge")
    is_proposed_date = bool(re.search(r"\b(tentative|proposed\s+date|expected\s+by|likely\s+in)\b", combined, re.I))
    official_verified = int(event_row.get("official_count") or 0) > 0
    if stage == "implemented_or_enacted" and not official_verified:
        stage_confidence = "unverified_claim"
        guardrail_note = "Implementation mentioned in reporting, but not yet backed by an official document or notification."
    elif is_announcement_only:
        stage_confidence = "source_reported"
        guardrail_note = "Announcement/draft/proposal stage — not yet enacted or implemented."
    elif is_hearing_only:
        stage_confidence = "source_reported"
        guardrail_note = "Court hearing/challenge stage — not a final judgment or order."
    elif stage in ("cabinet_approval", "bill_passed", "presidential_assent", "gazette_notification"):
        stage_confidence = "official_backed" if official_verified else "source_reported"
        guardrail_note = "Approved/notified stage; monitor separately for on-ground implementation."
    else:
        stage_confidence = "official_backed" if official_verified else "developing"
        guardrail_note = ""

    earliest_note = str(update_rows[-1].get("note") or "") if update_rows else ""
    version_diff = None
    if len(update_rows) >= 2 and earliest_note and latest_note and earliest_note != latest_note:
        version_diff = {
            "earlier_version": earliest_note[:240],
            "earlier_at": float(update_rows[-1].get("observed_at") or 0),
            "latest_version": latest_note[:240],
            "latest_at": float(update_rows[0].get("observed_at") or 0),
        }

    return {
        "stage": stage,
        "stage_confidence": stage_confidence,
        "official_verified": official_verified,
        "is_announcement_only": is_announcement_only,
        "is_hearing_only": is_hearing_only,
        "is_proposed_date": is_proposed_date,
        "guardrail_note": guardrail_note,
        "version_diff": version_diff,
        "update_count": len(update_rows),
    }


# ---------------------------------------------------------------------------
# Section 8: Aetheria Impact & Consequence Engine
# ---------------------------------------------------------------------------
_IMPACT_DIMENSIONS = [
    ("citizens", re.compile(r"\b(tax|fare|toll|ration|pension|welfare|health|citizen|consumer|household|electricity|water|price)\b", re.I), "Indian citizens & households"),
    ("businesses", re.compile(r"\b(company|corporate|msme|startup|gst|compliance|tax|profit|merger|acquisition|bank)\b", re.I), "Businesses & MSMEs"),
    ("government", re.compile(r"\b(ministry|parliament|cabinet|state\s+government|policy|legislation|ordinance|budget)\b", re.I), "Government & public administration"),
    ("industries", re.compile(r"\b(manufacturing|telecom|pharma|auto|energy|steel|semiconductor|aviation|banking|it\s+sector)\b", re.I), "Sectoral industries"),
    ("employment", re.compile(r"\b(jobs|hiring|layoff|recruitment|upsc|ssc|employment|wages|labour|skill)\b", re.I), "Employment & workforce"),
    ("trade", re.compile(r"\b(export|import|tariff|customs|trade|fta|rupee|forex|supply\s+chain)\b", re.I), "Trade & external sector"),
    ("education", re.compile(r"\b(exam|ugc|neet|jee|cbse|university|admission|scholarship|education|school)\b", re.I), "Education & examinations"),
    ("infrastructure", re.compile(r"\b(railway|highway|metro|airport|port|power\s+grid|bridge|broadband|5g)\b", re.I), "Infrastructure & connectivity"),
    ("environment", re.compile(r"\b(climate|pollution|aqi|flood|cyclone|heatwave|monsoon|forest|emissions|solar)\b", re.I), "Environment & climate"),
    ("international_relations", re.compile(r"\b(bilateral|diplomat|mea|embassy|summit|treaty|sanction|border|un|g20)\b", re.I), "International relations"),
]


def build_structured_impact(event_row: Dict[str, Any], article_rows: List[Dict[str, Any]], lifecycle: Dict[str, Any]) -> Dict[str, Any]:
    """Separate directly observed impact from explicitly qualified potential future implications."""
    title = str(event_row.get("title") or "")
    summary = str(event_row.get("summary") or event_row.get("primary_description") or "")
    corpus = f"{title} {summary} " + " ".join(str(a.get("title") or "") for a in (article_rows or [])[:6])

    affected_sectors = []
    for key, pat, label in _IMPACT_DIMENSIONS:
        if pat.search(corpus):
            affected_sectors.append({"dimension": key, "label": label})

    observed = []
    if affected_sectors:
        observed.append(f"Reported coverage indicates direct relevance to {', '.join(s['label'] for s in affected_sectors[:3])}.")
    if float(event_row.get("india_relevance") or 0) >= 0.45:
        observed.append("Direct Indian institutional, regulatory, or public-interest context identified in linked reports.")

    potential_future = []
    if lifecycle.get("is_announcement_only") or lifecycle.get("is_hearing_only"):
        potential_future.append({
            "assessment": "Downstream impact depends on formal notification, final order, or implementation guidelines.",
            "supporting_evidence": f"Current lifecycle stage is {lifecycle.get('stage')}.",
            "assumptions": "Assumes the announced/reviewed measure proceeds without major modification.",
            "confidence_limitations": "Speculative until official implementation text or court order is issued.",
            "what_would_change_assessment": "Release of an official Gazette notification, circular, or final court verdict.",
        })

    observed = []
    officially_stated = []
    independently_reported = []
    for a in (article_rows or [])[:8]:
        src = str(a.get("source_name") or a.get("domain") or "Source")
        if str(a.get("tier") or "").lower() == "official":
            officially_stated.append({"source": src, "claim": str(a.get("title") or "")})
        else:
            independently_reported.append({"source": src, "claim": str(a.get("title") or "")})
    if affected_sectors:
        observed.append(f"Reported coverage indicates direct relevance to {', '.join(s['label'] for s in affected_sectors[:3])}.")
    if float(event_row.get("india_relevance") or 0) >= 0.45:
        observed.append("Direct Indian institutional, regulatory, or public-interest context identified in linked reports.")

    unknown_impact = []
    if not officially_stated:
        unknown_impact.append("No official impact statement or primary document linked yet.")
    if len(independently_reported) < 2:
        unknown_impact.append("Independent newsroom verification of real-world impact remains incomplete.")

    return {
        "affected_dimensions": affected_sectors,
        "observed_impact": observed or ["Impact remains limited to currently reported developments."],
        "officially_stated_impact": officially_stated[:4],
        "independently_reported_impact": independently_reported[:4],
        "potential_future_impact": potential_future,
        "unknown_impact": unknown_impact,
        "separation_policy": "Directly observed, officially stated, independently reported, future, and unknown impacts are strictly separated with supporting source attribution.",
    }


# ---------------------------------------------------------------------------
# Section 6: India Policy & Implementation Tracker
# ---------------------------------------------------------------------------
_POLICY_RE = re.compile(
    r"\b(bill|act|policy|scheme|yojana|cabinet|parliament|gazette|rbi|sebi|ministry|supreme\s+court|notification|regulation|circular|budget)\b",
    re.I,
)


def build_india_policy_tracker(con, limit: int = 25) -> Dict[str, Any]:
    """Connect Indian policy, regulatory, and legislative events to their current implementation stage."""
    cutoff = time.time() - 14 * 86400
    rows = con.execute(
        """SELECT e.id, e.title, e.topic, e.status, e.first_seen, e.last_seen, e.last_change, e.india_relevance,
                  e.official_count, e.source_count, e.summary, a.canonical_url AS primary_url, s.name AS primary_source
           FROM events e
           LEFT JOIN articles a ON a.id = e.primary_article_id
           LEFT JOIN sources s ON s.id = a.source_id
           WHERE e.last_seen >= ? AND (e.india_relevance >= 0.35 OR lower(e.topic) = 'india')
           ORDER BY e.last_seen DESC LIMIT 120""",
        (cutoff,),
    ).fetchall()

    tracked = []
    for raw in rows:
        d = dict(raw)
        text = f"{d.get('title') or ''} {d.get('summary') or ''}"
        if not _POLICY_RE.search(text):
            continue
        updates = [
            dict(u)
            for u in con.execute(
                "SELECT observed_at, change_type, note FROM event_updates WHERE event_id=? ORDER BY observed_at DESC LIMIT 10",
                (d["id"],),
            ).fetchall()
        ]
        lc = classify_lifecycle_outcome(d, updates)
        tracked.append({
            "event_id": d["id"],
            "title": d["title"],
            "topic": d["topic"],
            "stage": lc["stage"],
            "guardrail_note": lc["guardrail_note"],
            "official_count": int(d.get("official_count") or 0),
            "source_count": int(d.get("source_count") or 0),
            "primary_source": d.get("primary_source") or "",
            "primary_url": d.get("primary_url") or "",
            "last_seen": float(d.get("last_seen") or 0),
        })
        if len(tracked) >= limit:
            break
    return {"count": len(tracked), "policies": tracked}


# ---------------------------------------------------------------------------
# Section 9: Aetheria World Memory (Historical Event Versions)
# ---------------------------------------------------------------------------
def query_world_memory(con, event_id: str) -> Dict[str, Any]:
    """Return chronological historical versions of an event without overwriting earlier records."""
    ev = con.execute("SELECT id, title, topic, status, first_seen, last_seen, last_change FROM events WHERE id=?", (event_id,)).fetchone()
    if not ev:
        return {"ok": False, "error": "event_not_found"}
    updates = con.execute(
        """SELECT eu.observed_at, eu.change_type, eu.note, a.title AS article_title, a.canonical_url, s.name AS source_name, a.published
           FROM event_updates eu
           LEFT JOIN articles a ON a.id = eu.article_id
           LEFT JOIN sources s ON s.id = a.source_id
           WHERE eu.event_id=? ORDER BY eu.observed_at ASC""",
        (event_id,),
    ).fetchall()
    versions = [dict(u) for u in updates]
    return {
        "ok": True,
        "event": dict(ev),
        "version_count": len(versions),
        "versions": versions,
        "memory_policy": "Earlier reports and timestamps are preserved alongside subsequent updates.",
    }


# ---------------------------------------------------------------------------
# Section 4: Missed-News & Coverage Quality Evaluator
# ---------------------------------------------------------------------------
def evaluate_coverage_quality(con, snapshot_event_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Evaluate official-source articles against clustered events and snapshot visibility."""
    cutoff = time.time() - 48 * 3600
    off_sources = {
        r["id"]: r["name"]
        for r in con.execute("SELECT id, name FROM sources WHERE tier = 'official' AND enabled = 1").fetchall()
    }
    official_arts = []
    if off_sources:
        marks = ",".join("?" for _ in off_sources)
        official_arts = [
            dict(r)
            for r in con.execute(
                f"""SELECT a.id, a.title, a.published, a.fetched, a.source_id, ea.event_id
                    FROM articles a
                    LEFT JOIN event_articles ea ON ea.article_id = a.id
                    WHERE a.source_id IN ({marks}) AND COALESCE(a.published, a.fetched) >= ?
                    ORDER BY COALESCE(a.published, a.fetched) DESC LIMIT 80""",
                (*off_sources.keys(), cutoff),
            ).fetchall()
        ]
        for a in official_arts:
            a["source_name"] = off_sources.get(a.get("source_id"), "")
    snap_set = set(snapshot_event_ids or [])
    unlinked = [a for a in official_arts if not a.get("event_id")]
    not_in_snap = [a for a in official_arts if a.get("event_id") and snap_set and a["event_id"] not in snap_set]
    delays = [max(0.0, float(a.get("fetched") or 0) - float(a.get("published") or 0)) for a in official_arts if a.get("published") and a.get("fetched")]
    avg_delay = round(sum(delays) / len(delays), 1) if delays else 0.0

    # Classify unlinked official articles into duplicate / already_covered / not_an_event / genuine_clustering_failure
    def _toks(s: str) -> set[str]:
        return {w for w in re.findall(r"[a-zA-Z0-9\u0900-\u097F]{3,}", (s or "").lower())}

    existing_events = [
        (r["id"], _toks(r["title"] or ""))
        for r in con.execute("SELECT id, title FROM events WHERE last_seen >= ?", (cutoff,)).fetchall()
    ]
    seen_titles = set()
    cls_counts = {"not_an_event": 0, "duplicate": 0, "already_covered_by_existing_event": 0, "genuine_clustering_failure": 0}
    classified_samples = []
    _non_event_re = re.compile(r"\b(tender|vacancy|holiday\s+list|daily\s+bulletin|press\s+kit|corrigendum\s+notice|index\s+of)\b", re.I)

    for a in unlinked:
        t_norm = re.sub(r"\W+", " ", str(a.get("title") or "").lower()).strip()
        a_toks = _toks(t_norm)
        if not t_norm or _non_event_re.search(t_norm) or len(a_toks) < 3:
            reason = "not_an_event"
        elif t_norm in seen_titles:
            reason = "duplicate"
        elif any(len(a_toks & et) / max(1, len(a_toks | et)) >= 0.45 for _, et in existing_events if et):
            reason = "already_covered_by_existing_event"
        else:
            reason = "genuine_clustering_failure"
        seen_titles.add(t_norm)
        cls_counts[reason] += 1
        if len(classified_samples) < 8:
            classified_samples.append({"title": a["title"], "source": a["source_name"], "published": a["published"], "classification": reason})

    root_causes = []
    if cls_counts["genuine_clustering_failure"]:
        root_causes.append({"cause": "genuine_clustering_failure", "count": cls_counts["genuine_clustering_failure"], "detail": "Unique, event-worthy official articles not linked to any event."})
    if cls_counts["already_covered_by_existing_event"]:
        root_causes.append({"cause": "already_covered_by_existing_event", "count": cls_counts["already_covered_by_existing_event"], "detail": "Official articles matching an existing active event headline."})
    if cls_counts["duplicate"]:
        root_causes.append({"cause": "duplicate", "count": cls_counts["duplicate"], "detail": "Duplicate official titles within the same window."})
    if cls_counts["not_an_event"]:
        root_causes.append({"cause": "not_an_event", "count": cls_counts["not_an_event"], "detail": "Routine notices/tenders/bulletins excluded from missed-event counts."})
    if not_in_snap:
        root_causes.append({"cause": "ranking_or_snapshot_window", "count": len(not_in_snap), "detail": "Linked official events outside the top snapshot slice."})

    return {
        "window_hours": 48,
        "official_articles_checked": len(official_arts),
        "unlinked_official_articles": len(unlinked),
        "classification_breakdown": cls_counts,
        "outside_snapshot_count": len(not_in_snap),
        "avg_publication_to_ingestion_seconds": avg_delay,
        "avg_discovery_delay_seconds": avg_delay,
        "root_causes": root_causes,
        "sample_missed": classified_samples,
    }


# ---------------------------------------------------------------------------
# Section 5: Personal Intelligence Orchestrator (Briefings)
# ---------------------------------------------------------------------------
def build_personal_briefing(con, session: str, mode: str = "morning", read_event_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Generate a non-duplicated briefing grounded in explicit user preferences and reading state."""
    profile = research_governance.get_user_profile(con, session)
    read_set = set(read_event_ids or [])
    followed_rows = con.execute("SELECT event_id, last_seen_change FROM user_follows WHERE session=?", (session,)).fetchall()
    followed_map = {r["event_id"]: float(r["last_seen_change"] or 0) for r in followed_rows}

    cutoff = time.time() - (7 * 86400 if mode == "weekly_review" else 36 * 3600)
    rows = [
        dict(r)
        for r in con.execute(
            "SELECT id, title, topic, status, last_seen, last_change, significance, india_relevance, source_count FROM events WHERE last_seen >= ? ORDER BY significance DESC, last_seen DESC LIMIT 120",
            (cutoff,),
        ).fetchall()
    ]

    pref_topics = {t.lower() for t in (profile.get("topics") or [])}
    seen_ids = set()
    new_devs, materially_changed, already_read, still_developing = [], [], [], []

    for ev in rows:
        eid = ev["id"]
        if eid in seen_ids:
            continue
        topic_l = str(ev.get("topic") or "").lower()
        if mode == "india" and float(ev.get("india_relevance") or 0) < 0.35 and topic_l != "india":
            continue
        if mode == "followed" and eid not in followed_map:
            continue

        reasons = []
        if eid in followed_map:
            reasons.append("Followed story")
        if topic_l in pref_topics:
            reasons.append(f"Matches tracked topic: {ev['topic']}")
        if float(ev.get("india_relevance") or 0) >= 0.45:
            reasons.append("High India relevance")
        if not reasons:
            reasons.append("High multi-source significance")

        item = {**ev, "selection_reason": " · ".join(reasons)}
        seen_ids.add(eid)

        if eid in followed_map and float(ev.get("last_change") or 0) > followed_map[eid] + 60:
            materially_changed.append(item)
        elif eid in read_set:
            already_read.append(item)
        elif str(ev.get("status") or "").upper() in ("DEVELOPING", "DISPUTED", "NEW"):
            still_developing.append(item)
        else:
            new_devs.append(item)

    return {
        "ok": True,
        "mode": mode,
        "generated_at": time.time(),
        "new_developments": new_devs[:8],
        "materially_changed": materially_changed[:6],
        "still_developing": still_developing[:8],
        "already_read": already_read[:5],
    }


# ---------------------------------------------------------------------------
# Sections 10 & 15: First-Party AI Registry & Resource Governance
# ---------------------------------------------------------------------------
def get_model_registry_and_resources(con) -> Dict[str, Any]:
    """Return honest self-hosted AI runtime status, TTS status, and real DB/workload measurements."""
    cfg = llm_service.get_local_llm_config()
    configured = llm_service.is_local_llm_configured()
    src_cnt = con.execute("SELECT COUNT(*) FROM sources WHERE enabled=1").fetchone()[0]
    art_cnt = con.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
    evt_cnt = con.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    outbox_pending = con.execute("SELECT COUNT(*) FROM push_outbox WHERE status='pending'").fetchone()[0]
    return {
        "ai_registry": {
            "external_llm_apis_allowed": False,
            "local_runtime_configured": configured,
            "local_runtime_url": cfg["url"] or None,
            "local_model_name": cfg["model"] or None,
            "active_fallback_mode": "deterministic_grounded",
            "note": "No external GPT/OpenAI/Gemini/Anthropic APIs. Configure AETHERIA_LOCAL_LLM_URL and AETHERIA_LOCAL_LLM_MODEL for self-hosted inference.",
        },
        "tts_status": {
            "neural_tts_server_configured": False,
            "active_client_mode": "browser_speechSynthesis",
            "note": "Self-hosted neural TTS (e.g., Piper/Kokoro) is not installed on Render free tier; client uses browser speechSynthesis honestly without claiming neural voice.",
        },
        "workload_measurements": {
            "enabled_sources": src_cnt,
            "stored_articles": art_cnt,
            "stored_events": evt_cnt,
            "push_outbox_pending": outbox_pending,
            "note": "Measured live from the active V26 database; no fabricated cost estimates.",
        },
    }
