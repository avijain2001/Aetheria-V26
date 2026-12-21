"""Aetheria V26 — Trust & Provenance, Media Authenticity, World Graph, India Regional & Multi-Perspective Engine.

Integrates directly with existing V26 SQLite / Neon PostgreSQL tables (`sources`, `articles`, `events`,
`event_articles`, `event_updates`) without duplicating news storage or schedulers.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse


# ---------------------------------------------------------------------------
# Module 3: Canonical Entity Aliases & Type Classification
# ---------------------------------------------------------------------------
CANONICAL_ENTITY_ALIASES: Dict[str, Tuple[str, str, List[str]]] = {
    "rbi": ("Reserve Bank of India", "institution", ["RBI", "Reserve Bank", "Central Bank of India (RBI)"]),
    "reserve bank of india": ("Reserve Bank of India", "institution", ["RBI", "Reserve Bank"]),
    "sebi": ("Securities and Exchange Board of India", "institution", ["SEBI"]),
    "securities and exchange board of india": ("Securities and Exchange Board of India", "institution", ["SEBI"]),
    "isro": ("Indian Space Research Organisation", "institution", ["ISRO"]),
    "indian space research organisation": ("Indian Space Research Organisation", "institution", ["ISRO"]),
    "eci": ("Election Commission of India", "institution", ["ECI", "Election Commission"]),
    "election commission of india": ("Election Commission of India", "institution", ["ECI", "Election Commission"]),
    "supreme court": ("Supreme Court of India", "court", ["SC", "Supreme Court", "Apex Court"]),
    "sc": ("Supreme Court of India", "court", ["Supreme Court", "Apex Court"]),
    "imd": ("India Meteorological Department", "institution", ["IMD", "Met Department"]),
    "mea": ("Ministry of External Affairs", "government_department", ["MEA", "External Affairs Ministry"]),
    "nse": ("National Stock Exchange", "market", ["NSE", "Nifty"]),
    "bse": ("Bombay Stock Exchange", "market", ["BSE", "Sensex"]),
    "niti aayog": ("NITI Aayog", "institution", ["NITI"]),
    "cbi": ("Central Bureau of Investigation", "institution", ["CBI"]),
    "ed": ("Enforcement Directorate", "institution", ["ED"]),
    "dgca": ("Directorate General of Civil Aviation", "institution", ["DGCA"]),
    "trai": ("Telecom Regulatory Authority of India", "institution", ["TRAI"]),
    "irdai": ("Insurance Regulatory and Development Authority of India", "institution", ["IRDAI"]),
    "un": ("United Nations", "international_org", ["UN", "U.N."]),
    "who": ("World Health Organization", "international_org", ["WHO"]),
    "imf": ("International Monetary Fund", "international_org", ["IMF"]),
    "wto": ("World Trade Organization", "international_org", ["WTO"]),
    "fed": ("US Federal Reserve", "institution", ["Fed", "Federal Reserve"]),
    "federal reserve": ("US Federal Reserve", "institution", ["Fed"]),
}


# ---------------------------------------------------------------------------
# Module 7: India States, Union Territories & Major Cities/Districts Taxonomy
# ---------------------------------------------------------------------------
INDIA_REGIONS: Dict[str, Dict[str, Any]] = {
    "Delhi": {"type": "UT", "keywords": ["delhi", "new delhi", "ncr", "dwarka", "rohini", "ndmc", "mcd"]},
    "Maharashtra": {"type": "State", "keywords": ["maharashtra", "mumbai", "pune", "nagpur", "thane", "nashik", "aurangabad", "navi mumbai"]},
    "Karnataka": {"type": "State", "keywords": ["karnataka", "bengaluru", "bangalore", "mysuru", "mysore", "mangaluru", "hubballi", "belagavi"]},
    "Tamil Nadu": {"type": "State", "keywords": ["tamil nadu", "chennai", "coimbatore", "madurai", "tiruchirappalli", "salem", "vellore"]},
    "Uttar Pradesh": {"type": "State", "keywords": ["uttar pradesh", "lucknow", "kanpur", "varanasi", "agra", "prayagraj", "noida", "ghaziabad", "meerut", "gorakhpur", "ayodhya"]},
    "Gujarat": {"type": "State", "keywords": ["gujarat", "ahmedabad", "surat", "vadodara", "rajkot", "gandhinagar", "jamnagar"]},
    "West Bengal": {"type": "State", "keywords": ["west bengal", "kolkata", "howrah", "siliguri", "durgapur", "darjeeling", "asansol"]},
    "Telangana": {"type": "State", "keywords": ["telangana", "hyderabad", "warangal", "nizamabad", "karimnagar", "secunderabad"]},
    "Andhra Pradesh": {"type": "State", "keywords": ["andhra pradesh", "visakhapatnam", "vijayawada", "amaravati", "tirupati", "guntur"]},
    "Kerala": {"type": "State", "keywords": ["kerala", "thiruvananthapuram", "kochi", "kozhikode", "thrissur", "kannur", "kollam"]},
    "Rajasthan": {"type": "State", "keywords": ["rajasthan", "jaipur", "jodhpur", "udaipur", "kota", "ajmer", "bikaner"]},
    "Punjab": {"type": "State", "keywords": ["punjab", "amritsar", "ludhiana", "jalandhar", "patiala", "bathinda", "mohali"]},
    "Haryana": {"type": "State", "keywords": ["haryana", "gurugram", "gurgaon", "faridabad", "panipat", "ambala", "hisar", "rohtak"]},
    "Bihar": {"type": "State", "keywords": ["bihar", "patna", "gaya", "muzaffarpur", "bhagalpur", "darbhanga"]},
    "Madhya Pradesh": {"type": "State", "keywords": ["madhya pradesh", "bhopal", "indore", "jabalpur", "gwalior", "ujjain"]},
    "Odisha": {"type": "State", "keywords": ["odisha", "bhubaneswar", "cuttack", "rourkela", "puri", "sambalpur"]},
    "Assam": {"type": "State", "keywords": ["assam", "guwahati", "dispur", "silchar", "dibrugarh", "jorhat"]},
    "Jharkhand": {"type": "State", "keywords": ["jharkhand", "ranchi", "jamshedpur", "dhanbad", "bokaro"]},
    "Chhattisgarh": {"type": "State", "keywords": ["chhattisgarh", "raipur", "bilaspur", "durg", "bhilai"]},
    "Uttarakhand": {"type": "State", "keywords": ["uttarakhand", "dehradun", "haridwar", "rishikesh", "nainital", "haldwani"]},
    "Himachal Pradesh": {"type": "State", "keywords": ["himachal pradesh", "shimla", "manali", "dharamshala", "kangra", "mandi"]},
    "Jammu and Kashmir": {"type": "UT", "keywords": ["jammu", "kashmir", "srinagar", "anantnag", "baramulla", "pulwama"]},
    "Ladakh": {"type": "UT", "keywords": ["ladakh", "leh", "kargil"]},
    "Goa": {"type": "State", "keywords": ["goa", "panaji", "margao", "vasco"]},
    "Chandigarh": {"type": "UT", "keywords": ["chandigarh"]},
    "Puducherry": {"type": "UT", "keywords": ["puducherry", "pondicherry", "karaikal"]},
    "Tripura": {"type": "State", "keywords": ["tripura", "agartala"]},
    "Meghalaya": {"type": "State", "keywords": ["meghalaya", "shillong"]},
    "Manipur": {"type": "State", "keywords": ["manipur", "imphal"]},
    "Nagaland": {"type": "State", "keywords": ["nagaland", "kohima", "dimapur"]},
    "Arunachal Pradesh": {"type": "State", "keywords": ["arunachal pradesh", "itanagar", "tawang"]},
    "Mizoram": {"type": "State", "keywords": ["mizoram", "aizawl"]},
    "Sikkim": {"type": "State", "keywords": ["sikkim", "gangtok"]},
    "Andaman and Nicobar Islands": {"type": "UT", "keywords": ["andaman", "nicobar", "port blair"]},
    "Lakshadweep": {"type": "UT", "keywords": ["lakshadweep", "kavaratti"]},
    "Dadra and Nagar Haveli and Daman and Diu": {"type": "UT", "keywords": ["daman", "diu", "silvassa", "dadra"]},
}

_KW_TO_STATE: Dict[str, str] = {}
for _st_name, _st_meta in INDIA_REGIONS.items():
    for _kw in _st_meta["keywords"]:
        _KW_TO_STATE[_kw] = _st_name
_INDIA_REGION_RE = re.compile(
    r"\b(" + "|".join(re.escape(k) for k in sorted(_KW_TO_STATE.keys(), key=len, reverse=True)) + r")\b",
    re.I,
)
_COVERAGE_CACHE: Dict[str, Any] = {"ts": 0.0, "data": None}


def init_graph_tables(con) -> None:
    """Create PostgreSQL/SQLite-compatible World Graph tables."""
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS world_entities(
          id TEXT PRIMARY KEY,
          canonical_name TEXT NOT NULL,
          entity_type TEXT DEFAULT 'concept',
          country TEXT DEFAULT '',
          first_seen REAL,
          last_seen REAL,
          mention_count INTEGER DEFAULT 1
        );
        CREATE INDEX IF NOT EXISTS idx_world_entities_name ON world_entities(canonical_name);
        CREATE TABLE IF NOT EXISTS world_entity_aliases(
          alias_norm TEXT PRIMARY KEY,
          entity_id TEXT NOT NULL,
          alias_display TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_world_aliases_eid ON world_entity_aliases(entity_id);
        CREATE TABLE IF NOT EXISTS world_relationships(
          id TEXT PRIMARY KEY,
          source_entity_id TEXT NOT NULL,
          relation_type TEXT NOT NULL,
          target_entity_id TEXT NOT NULL,
          evidence_event_id TEXT,
          evidence_article_id TEXT,
          established_at REAL,
          confidence REAL DEFAULT 0.65
        );
        CREATE INDEX IF NOT EXISTS idx_world_rel_src ON world_relationships(source_entity_id);
        CREATE INDEX IF NOT EXISTS idx_world_rel_tgt ON world_relationships(target_entity_id);
        CREATE INDEX IF NOT EXISTS idx_world_rel_evt ON world_relationships(evidence_event_id);
        """
    )


def _entity_id(canonical_name: str) -> str:
    norm = re.sub(r"\s+", " ", (canonical_name or "").strip().lower())
    return "ent_" + hashlib.sha1(norm.encode("utf-8")).hexdigest()[:16]


def resolve_entity_canonical(raw_name: str) -> Tuple[str, str, List[str]]:
    """Resolve an entity string to (canonical_name, entity_type, aliases)."""
    cleaned = re.sub(r"\s+", " ", (raw_name or "").strip())
    low = cleaned.lower()
    if low in CANONICAL_ENTITY_ALIASES:
        return CANONICAL_ENTITY_ALIASES[low]
    # Check India states/UTs
    for state_name, meta in INDIA_REGIONS.items():
        if low == state_name.lower() or low in meta["keywords"]:
            return (state_name, "location_india", [cleaned] if cleaned != state_name else [])
    etype = "concept"
    if any(w in low for w in ("ministry", "department", "commission", "authority", "board", "reserve bank", "parliament")):
        etype = "institution"
    elif any(w in low for w in ("court", "tribunal", "bench")):
        etype = "court"
    elif any(w in low for w in ("ltd", "limited", "inc", "corp", "motors", "bank", "infosys", "tcs", "reliance", "tata", "adani")):
        etype = "company"
    elif any(w in low for w in ("act", "bill", "policy", "scheme", "yojana", "regulation", "circular")):
        etype = "policy_law"
    return (cleaned, etype, [])


def sync_event_to_world_graph(con, event_row: Dict[str, Any], article_rows: List[Dict[str, Any]], extract_entities_fn) -> int:
    """Populate world_entities, aliases, and evidence-backed relationships for an event."""
    if not event_row:
        return 0
    eid = str(event_row.get("id") or "")
    title = str(event_row.get("title") or "")
    ts = float(event_row.get("last_seen") or event_row.get("first_seen") or time.time())
    primary_aid = str(event_row.get("primary_article_id") or (article_rows[0].get("id") if article_rows else "") or "")

    raw_entities: List[str] = []
    try:
        stored = json.loads(event_row.get("entities") or "[]")
        if isinstance(stored, list):
            raw_entities.extend(str(x) for x in stored if x)
    except Exception:
        pass
    if not raw_entities and title:
        raw_entities = extract_entities_fn(title)

    resolved_ids: List[Tuple[str, str, str]] = []
    seen_ids = set()
    for raw in raw_entities[:12]:
        canon, etype, aliases = resolve_entity_canonical(raw)
        if not canon or len(canon) < 2:
            continue
        ent_id = _entity_id(canon)
        if ent_id in seen_ids:
            continue
        seen_ids.add(ent_id)
        resolved_ids.append((ent_id, canon, etype))
        country = "IN" if etype == "location_india" or float(event_row.get("india_relevance") or 0) >= 0.45 else ""
        con.execute(
            """INSERT INTO world_entities(id, canonical_name, entity_type, country, first_seen, last_seen, mention_count)
               VALUES(?,?,?,?,?,?,1)
               ON CONFLICT(id) DO UPDATE SET last_seen=CASE WHEN EXCLUDED.last_seen > world_entities.last_seen THEN EXCLUDED.last_seen ELSE world_entities.last_seen END,
               mention_count=world_entities.mention_count + 1""",
            (ent_id, canon, etype, country, ts, ts),
        )
        for al in set([raw, canon] + aliases):
            anorm = re.sub(r"\s+", " ", al.strip().lower())
            if anorm:
                con.execute(
                    "INSERT OR IGNORE INTO world_entity_aliases(alias_norm, entity_id, alias_display) VALUES(?,?,?)",
                    (anorm, ent_id, al.strip()),
                )

    rel_count = 0
    for i, (src_id, _, src_type) in enumerate(resolved_ids):
        for tgt_id, _, tgt_type in resolved_ids[i + 1 : i + 5]:
            if src_id == tgt_id:
                continue
            rel_type = "CO_OCCURS_WITH"
            if src_type == "company" and tgt_type in ("institution", "court", "policy_law"):
                rel_type = "REGULATED_OR_AFFECTED_BY"
            elif src_type == "court" and tgt_type == "policy_law":
                rel_type = "CONCERNS_LEGISLATION"
            elif src_type == "institution" and tgt_type == "location_india":
                rel_type = "ACTS_IN_REGION"
            elif src_type == "location_india" and tgt_type == "institution":
                rel_type = "GOVERNED_OR_SERVED_BY"
            rid = "rel_" + hashlib.sha1(f"{src_id}|{rel_type}|{tgt_id}|{eid}".encode("utf-8")).hexdigest()[:18]
            con.execute(
                """INSERT OR IGNORE INTO world_relationships(id, source_entity_id, relation_type, target_entity_id, evidence_event_id, evidence_article_id, established_at, confidence)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (rid, src_id, rel_type, tgt_id, eid, primary_aid, ts, 0.72),
            )
            rel_count += 1
    return rel_count


def query_entity_graph(con, query: str, limit: int = 20) -> Dict[str, Any]:
    """Resolve a query to a canonical entity and return aliases, relationships, and events."""
    q = re.sub(r"\s+", " ", (query or "").strip())
    if not q:
        rows = con.execute(
            "SELECT * FROM world_entities ORDER BY mention_count DESC, last_seen DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return {"query": "", "entities": [dict(r) for r in rows], "relationships": [], "events": []}

    canon, _, _ = resolve_entity_canonical(q)
    q_low = q.lower()
    alias_row = con.execute(
        "SELECT entity_id FROM world_entity_aliases WHERE alias_norm=? LIMIT 1",
        (q_low,),
    ).fetchone()
    if not alias_row:
        alias_row = con.execute(
            "SELECT entity_id FROM world_entity_aliases WHERE alias_norm=? LIMIT 1",
            (canon.lower(),),
        ).fetchone()

    entities = []
    if alias_row:
        ent = con.execute("SELECT * FROM world_entities WHERE id=?", (alias_row["entity_id"],)).fetchone()
        if ent:
            entities.append(dict(ent))
    if not entities:
        like_pat = f"%{q_low}%"
        rows = con.execute(
            "SELECT * FROM world_entities WHERE LOWER(canonical_name) LIKE ? ORDER BY mention_count DESC LIMIT ?",
            (like_pat, limit),
        ).fetchall()
        entities = [dict(r) for r in rows]

    if not entities:
        return {"query": q, "entities": [], "relationships": [], "events": []}

    primary = entities[0]
    eid = primary["id"]
    aliases = [
        r["alias_display"]
        for r in con.execute("SELECT alias_display FROM world_entity_aliases WHERE entity_id=?", (eid,)).fetchall()
    ]
    rels = con.execute(
        """SELECT r.*, se.canonical_name AS source_name, te.canonical_name AS target_name
           FROM world_relationships r
           LEFT JOIN world_entities se ON se.id = r.source_entity_id
           LEFT JOIN world_entities te ON te.id = r.target_entity_id
           WHERE r.source_entity_id=? OR r.target_entity_id=?
           ORDER BY r.established_at DESC LIMIT 25""",
        (eid, eid),
    ).fetchall()
    event_ids = list({r["evidence_event_id"] for r in rels if r["evidence_event_id"]})
    events = []
    if event_ids:
        placeholders = ",".join("?" for _ in event_ids[:15])
        ev_rows = con.execute(
            f"SELECT id, title, topic, status, last_seen, significance FROM events WHERE id IN ({placeholders}) ORDER BY last_seen DESC",
            tuple(event_ids[:15]),
        ).fetchall()
        events = [dict(r) for r in ev_rows]
    return {
        "query": q,
        "primary_entity": primary,
        "aliases": aliases,
        "entities": entities,
        "relationships": [dict(r) for r in rels],
        "events": events,
    }


def get_event_graph(con, eid: str) -> Dict[str, Any]:
    """Return all graph relationships and entities linked to a specific event."""
    rels = con.execute(
        """SELECT r.*, se.canonical_name AS source_name, se.entity_type AS source_type,
                  te.canonical_name AS target_name, te.entity_type AS target_type
           FROM world_relationships r
           LEFT JOIN world_entities se ON se.id = r.source_entity_id
           LEFT JOIN world_entities te ON te.id = r.target_entity_id
           WHERE r.evidence_event_id=?
           ORDER BY r.established_at DESC LIMIT 30""",
        (eid,),
    ).fetchall()
    return {"event_id": eid, "relationships": [dict(r) for r in rels]}


def build_in_memory_event_graph(event_row: Dict[str, Any], extract_entities_fn) -> Dict[str, Any]:
    """Compute entity relationships in memory without acquiring DB_LOCK on read requests."""
    eid = str(event_row.get("id") or "")
    title = str(event_row.get("title") or "")
    raw_entities: List[str] = []
    try:
        stored = json.loads(event_row.get("entities") or "[]")
        if isinstance(stored, list):
            raw_entities.extend(str(x) for x in stored if x)
    except Exception:
        pass
    if not raw_entities and title:
        raw_entities = extract_entities_fn(title)
    resolved: List[Tuple[str, str, str]] = []
    seen = set()
    for raw in raw_entities[:10]:
        canon, etype, _ = resolve_entity_canonical(raw)
        if canon and len(canon) >= 2 and canon.lower() not in seen:
            seen.add(canon.lower())
            resolved.append((_entity_id(canon), canon, etype))
    rels = []
    for i, (sid, sname, stype) in enumerate(resolved):
        for tid, tname, ttype in resolved[i + 1 : i + 4]:
            rel_type = "CO_OCCURS_WITH"
            if stype == "company" and ttype in ("institution", "court", "policy_law"):
                rel_type = "REGULATED_OR_AFFECTED_BY"
            elif stype == "court" and ttype == "policy_law":
                rel_type = "CONCERNS_LEGISLATION"
            elif stype == "institution" and ttype == "location_india":
                rel_type = "ACTS_IN_REGION"
            rels.append({
                "source_entity_id": sid,
                "source_name": sname,
                "source_type": stype,
                "relation_type": rel_type,
                "target_entity_id": tid,
                "target_name": tname,
                "target_type": ttype,
                "evidence_event_id": eid,
            })
    return {"event_id": eid, "relationships": rels}


# ---------------------------------------------------------------------------
# Module 1: Trust & Provenance Centre + Claim-Level Attribution
# ---------------------------------------------------------------------------
_OFFICIAL_DOMAINS = (".gov.in", ".nic.in", "pib.gov.in", "rbi.org.in", "sebi.gov.in", "eci.gov.in", "isro.gov.in", "who.int", "un.org", "bls.gov", "federalreserve.gov")
_WIRE_PATTERNS = ("reuters", "associated press", "ap news", "pti", "ani", "afp", "ians", "bloomberg")
_ANONYMOUS_RE = re.compile(r"\b(sources\s+said|officials\s+said|people\s+familiar|on\s+condition\s+of\s+anonymity|anonymous\s+source|insider\s+said)\b", re.I)
_WITNESS_RE = re.compile(r"\b(eyewitness|witnesses\s+said|locals\s+said|residents\s+recalled|onlookers)\b", re.I)
_CORRECTION_RE = re.compile(r"\b(correct(?:ed|ion)|retract(?:ed|ion)|clarif(?:ied|ication)|erratum|amended)\b", re.I)


def classify_claim_evidence_type(article: Dict[str, Any]) -> Tuple[str, str]:
    """Classify an article's claim provenance without equating official claims with independent truth."""
    tier = str(article.get("tier") or "").lower()
    domain = str(article.get("domain") or "").lower()
    text = f"{article.get('title') or ''} {article.get('description') or ''}"
    if tier == "official" or any(domain.endswith(d) or d in domain for d in _OFFICIAL_DOMAINS):
        return (
            "official_statement",
            "Official statement or institutional release — reflects the authority's stated position; not independently established truth on its own.",
        )
    if _ANONYMOUS_RE.search(text):
        return (
            "anonymous_source",
            "Cites unnamed or anonymous sources — treat as attributed reporting pending named or documentary corroboration.",
        )
    if _WITNESS_RE.search(text):
        return (
            "witness_account",
            "Includes eyewitness or local account — firsthand observation that benefits from independent verification.",
        )
    if tier == "discovery":
        return (
            "unconfirmed_report",
            "Discovery/early feed signal — requires independent editorial or primary-source corroboration.",
        )
    return (
        "independent_reporting",
        "Published newsroom report from an independent editorial outlet.",
    )


def build_event_provenance(
    article_rows: List[Dict[str, Any]],
    update_rows: List[Dict[str, Any]],
    evidence: Dict[str, Any],
    metrics: Dict[str, Any],
) -> Dict[str, Any]:
    """Build structured Trust & Provenance metadata for an event without artificial percentages."""
    sorted_arts = sorted(
        [dict(r) for r in article_rows],
        key=lambda r: float(r.get("published") or r.get("fetched") or 0),
    )
    origin = None
    if sorted_arts:
        first = sorted_arts[0]
        origin = {
            "source_name": first.get("source_name") or first.get("domain") or "Unknown source",
            "domain": first.get("domain") or "",
            "title": first.get("title") or "",
            "url": first.get("canonical_url") or "",
            "published_at": float(first.get("published") or first.get("fetched") or 0),
            "tier": first.get("tier") or "publisher",
        }

    reps = metrics.get("representatives") or []
    rep_ids = {str(r.get("id")) for r in reps if r.get("id")}
    independent_corroborators = []
    primary_evidence = []
    claim_provenance = []
    for r in reps:
        ev_type, note = classify_claim_evidence_type(r)
        item = {
            "article_id": r.get("id"),
            "source_name": r.get("source_name") or r.get("domain") or "Source",
            "domain": r.get("domain") or "",
            "tier": r.get("tier") or "publisher",
            "url": r.get("canonical_url") or "",
            "title": r.get("title") or "",
            "published_at": float(r.get("published") or r.get("fetched") or 0),
            "evidence_type": ev_type,
            "distinction_note": note,
        }
        claim_provenance.append(item)
        if ev_type == "official_statement":
            primary_evidence.append(item)
        elif str(r.get("tier") or "").lower() in ("publisher", "official"):
            independent_corroborators.append(item)

    syndicated_copies = []
    for r in sorted_arts:
        if str(r.get("id")) not in rep_ids:
            syndicated_copies.append({
                "article_id": r.get("id"),
                "source_name": r.get("source_name") or r.get("domain") or "Syndicated",
                "domain": r.get("domain") or "",
                "title": r.get("title") or "",
                "url": r.get("canonical_url") or "",
                "reason": "Grouped as same headline/wire family; excluded from independent confirmation count.",
            })

    corrections = []
    for u in update_rows or []:
        ud = dict(u)
        note = str(ud.get("note") or "")
        ctype = str(ud.get("change_type") or "")
        if _CORRECTION_RE.search(f"{ctype} {note}"):
            corrections.append({
                "observed_at": float(ud.get("observed_at") or 0),
                "change_type": ctype,
                "note": note,
            })

    unknowns = []
    ind_cnt = int(evidence.get("independent_sources") or 0)
    off_cnt = int(evidence.get("official") or 0)
    if ind_cnt < 2:
        unknowns.append("Independent multi-newsroom corroboration is still incomplete.")
    if off_cnt == 0:
        unknowns.append("No primary official or regulatory document has been linked yet.")
    if evidence.get("conflicts"):
        unknowns.append("Conflicting claims exist across reporting outlets and remain unresolved.")
    if not unknowns:
        unknowns.append("Ongoing details may still evolve; verification reflects currently linked sources without artificial percentage scores.")

    return {
        "origin_source": origin,
        "independent_corroborators": independent_corroborators[:10],
        "syndicated_copies": syndicated_copies[:10],
        "syndicated_count": len(syndicated_copies),
        "primary_evidence": primary_evidence[:6],
        "claim_provenance": claim_provenance[:10],
        "disputed_claims": evidence.get("conflicts") or [],
        "corrections": corrections[:6],
        "unknowns": unknowns,
        "verification_incomplete": ind_cnt < 2 or bool(evidence.get("conflicts")),
    }


def enrich_source_registry_row(row: Dict[str, Any]) -> Dict[str, Any]:
    """Attach auditable registry metadata to a source row."""
    d = dict(row)
    tier = str(d.get("tier") or "publisher").lower()
    url = str(d.get("url") or "").lower()
    provider = str(d.get("provider") or "").lower()
    official_primary = tier == "official" or any(dom in url for dom in _OFFICIAL_DOMAINS)
    source_type = "official_primary" if official_primary else ("discovery_aggregator" if tier == "discovery" else "editorial_publisher")
    syndication_group = next((w for w in _WIRE_PATTERNS if w in provider or w in str(d.get("name") or "").lower()), "independent")
    d["official_primary"] = official_primary
    d["source_type"] = source_type
    d["syndication_group"] = syndication_group
    d["permitted_use"] = "headline_metadata_and_link_attribution"
    return d


# ---------------------------------------------------------------------------
# Module 2: Media Authenticity & Misinformation Defence
# ---------------------------------------------------------------------------
def assess_event_media(article_rows: List[Dict[str, Any]], event_row: Dict[str, Any]) -> Dict[str, Any]:
    """Evidence-based media authenticity check — never fabricates verification."""
    urls = [str(r.get("image_url") or "").strip() for r in article_rows if str(r.get("image_url") or "").strip()]
    unique_urls = list(dict.fromkeys(urls))
    signals: List[str] = []
    status = "unknown"
    if not unique_urls:
        signals.append("No media asset attached to this event.")
    else:
        signals.append(f"{len(unique_urls)} unique image URL(s) observed across linked articles.")
        signals.append("Content Credentials (C2PA) metadata not embedded in RSS feed links; absence of Content Credentials does not prove manipulation.")
        # Check for year mismatch in image URL path vs event year
        ev_ts = float(event_row.get("first_seen") or time.time())
        ev_year = time.gmtime(ev_ts).tm_year
        for u in unique_urls[:5]:
            m = re.search(r"/(20[12]\d)/", u)
            if m and int(m.group(1)) < ev_year - 1:
                status = "suspected"
                signals.append(f"Context mismatch notice: image path references year {m.group(1)} while event is from {ev_year} (may be an archive/file photo).")
    return {
        "status": status,
        "c2pa_verified": False,
        "media_count": len(unique_urls),
        "sample_urls": unique_urls[:4],
        "signals": signals,
        "policy_note": "Authenticity distinguishes confirmed, suspected, and unknown; AI detectors are never treated as conclusive evidence.",
    }


# ---------------------------------------------------------------------------
# Module 7: India Regional & Hyperlocal Classification & Coverage Matrix
# ---------------------------------------------------------------------------
def classify_india_region(text: str) -> Optional[str]:
    """Identify the specific Indian State/UT from text without collapsing into generic North/South India."""
    if not text:
        return None
    m = _INDIA_REGION_RE.search(text)
    if not m:
        return None
    return _KW_TO_STATE.get(m.group(1).lower())


def compute_india_coverage_matrix(con) -> Dict[str, Any]:
    """Measure source count, language coverage, recent volume, and coverage gaps per Indian State/UT."""
    now_ts = time.time()
    if _COVERAGE_CACHE["data"] is not None and (now_ts - _COVERAGE_CACHE["ts"]) < 120.0:
        return _COVERAGE_CACHE["data"]
    cutoff = now_ts - 7 * 86400
    sources = [dict(r) for r in con.execute("SELECT id, name, state_name, region, city, language, country, tier, enabled, last_success, failures FROM sources WHERE enabled=1").fetchall()]
    arts = [dict(r) for r in con.execute("SELECT title, description, language, published, source_id FROM articles WHERE published >= ? ORDER BY published DESC LIMIT 1200", (cutoff,)).fetchall()]

    matrix: Dict[str, Dict[str, Any]] = {}
    for state_name, meta in INDIA_REGIONS.items():
        matrix[state_name] = {
            "region": state_name,
            "type": meta["type"],
            "source_count": 0,
            "healthy_sources": 0,
            "languages": set(),
            "recent_articles_7d": 0,
            "latest_published": 0.0,
        }

    for s in sources:
        st = str(s.get("state_name") or "").strip()
        if not st:
            st = classify_india_region(f"{s.get('name') or ''} {s.get('city') or ''} {s.get('region') or ''}") or ""
        if st in matrix:
            matrix[st]["source_count"] += 1
            if float(s.get("last_success") or 0) > 0 and int(s.get("failures") or 0) < 3:
                matrix[st]["healthy_sources"] += 1
            if s.get("language"):
                matrix[st]["languages"].add(str(s["language"]))

    for a in arts:
        st = classify_india_region(f"{a.get('title') or ''} {a.get('description') or ''}")
        if st and st in matrix:
            matrix[st]["recent_articles_7d"] += 1
            if a.get("language"):
                matrix[st]["languages"].add(str(a["language"]))
            pub = float(a.get("published") or 0)
            if pub > matrix[st]["latest_published"]:
                matrix[st]["latest_published"] = pub

    rows = []
    gaps = []
    for st, info in matrix.items():
        langs = sorted(info["languages"])
        has_gap = info["source_count"] == 0 and info["recent_articles_7d"] == 0
        if has_gap:
            gaps.append(st)
        rows.append({
            "region": st,
            "type": info["type"],
            "source_count": info["source_count"],
            "healthy_sources": info["healthy_sources"],
            "languages": langs,
            "recent_articles_7d": info["recent_articles_7d"],
            "latest_published": info["latest_published"],
            "coverage_gap": has_gap,
        })
    rows.sort(key=lambda r: (-r["recent_articles_7d"], -r["source_count"], r["region"]))
    res = {
        "total_states_uts": len(INDIA_REGIONS),
        "covered_regions": sum(1 for r in rows if not r["coverage_gap"]),
        "coverage_gaps": gaps,
        "regions": rows,
    }
    _COVERAGE_CACHE["ts"] = now_ts
    _COVERAGE_CACHE["data"] = res
    return res


# ---------------------------------------------------------------------------
# Module 9: Multi-Perspective Reporting Comparison Table
# ---------------------------------------------------------------------------
def build_perspective_comparison(
    event_row: Dict[str, Any],
    article_rows: List[Dict[str, Any]],
    update_rows: List[Dict[str, Any]],
    provenance: Dict[str, Any],
) -> Dict[str, Any]:
    """Build structured comparison table distinguishing confirmed facts, source positions, official stance, and unknowns."""
    reps = provenance.get("claim_provenance") or []
    ind_reports = [c for c in reps if c.get("evidence_type") != "official_statement"]
    official_reports = [c for c in reps if c.get("evidence_type") == "official_statement"]

    source_a = ind_reports[0] if len(ind_reports) >= 1 else None
    source_b = ind_reports[1] if len(ind_reports) >= 2 else None
    official_pos = official_reports[0] if official_reports else None

    confirmed_facts = (
        f"{event_row.get('title') or ''} — corroborated by {len(ind_reports)} independent reporting outlet(s)."
        if len(ind_reports) >= 2
        else "Single-source or early reporting; independent factual confirmation is still pending."
    )
    contradictions = provenance.get("disputed_claims") or []
    developments = [
        {"at": float(dict(u).get("observed_at") or 0), "note": str(dict(u).get("note") or "")}
        for u in (update_rows or [])[:5]
        if str(dict(u).get("note") or "").strip()
    ]

    return {
        "confirmed_facts": confirmed_facts,
        "source_a": {"source": source_a["source_name"], "position": source_a["title"], "url": source_a["url"]} if source_a else None,
        "source_b": {"source": source_b["source_name"], "position": source_b["title"], "url": source_b["url"]} if source_b else None,
        "official_position": {"source": official_pos["source_name"], "position": official_pos["title"], "url": official_pos["url"]} if official_pos else None,
        "contradictions": contradictions,
        "unknowns": provenance.get("unknowns") or [],
        "developments": developments,
    }
