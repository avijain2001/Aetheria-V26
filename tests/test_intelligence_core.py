import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import intelligence_core
import push_service
import research_governance
import trust_graph


def _make_conn():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(
        """
        CREATE TABLE sources(id TEXT PRIMARY KEY, name TEXT, provider TEXT, url TEXT, topic TEXT, tier TEXT, format TEXT,
          interval_sec INTEGER DEFAULT 300, enabled INTEGER DEFAULT 1, last_success REAL, failures INTEGER DEFAULT 0,
          language TEXT DEFAULT 'en', country TEXT DEFAULT 'IN', region TEXT DEFAULT '', city TEXT DEFAULT '', state_name TEXT DEFAULT '');
        CREATE TABLE articles(id TEXT PRIMARY KEY, source_id TEXT, canonical_url TEXT, title TEXT, description TEXT,
          published REAL, fetched REAL, language TEXT, country TEXT, topic TEXT, tier TEXT, domain TEXT, fingerprint TEXT, image_url TEXT);
        CREATE TABLE events(id TEXT PRIMARY KEY, title TEXT, topic TEXT, status TEXT, first_seen REAL, last_seen REAL, last_change REAL,
          significance REAL DEFAULT 0.5, india_relevance REAL DEFAULT 0.5, official_count INTEGER DEFAULT 0, source_count INTEGER DEFAULT 2,
          primary_article_id TEXT, summary TEXT, entities TEXT DEFAULT '[]');
        CREATE TABLE event_articles(event_id TEXT, article_id TEXT, first_linked REAL, PRIMARY KEY(event_id, article_id));
        CREATE TABLE event_updates(id INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT, article_id TEXT, observed_at REAL, change_type TEXT, note TEXT);
        CREATE TABLE user_follows(session TEXT, event_id TEXT, followed_at REAL, last_seen_change REAL, last_checked REAL, PRIMARY KEY(session, event_id));
        """
    )
    trust_graph.init_graph_tables(con)
    research_governance.init_governance_tables(con)
    push_service.init_push_tables(con)
    return con


def test_lifecycle_guardrails_announcement_vs_hearing_vs_enacted():
    ann = intelligence_core.classify_lifecycle_outcome({"title": "Ministry announced proposed telecom bill draft"}, [])
    assert ann["stage"] == "proposed_or_announced"
    assert ann["is_announcement_only"] is True
    assert "not yet enacted or implemented" in ann["guardrail_note"].lower()

    hear = intelligence_core.classify_lifecycle_outcome({"title": "Supreme Court hears plea on digital privacy rules"}, [])
    assert hear["stage"] == "hearing_or_review"
    assert hear["is_hearing_only"] is True
    assert "not a final judgment" in hear["guardrail_note"].lower()

    enacted = intelligence_core.classify_lifecycle_outcome({"title": "New RBI liquidity circular comes into effect today", "official_count": 1}, [])
    assert enacted["stage"] == "implemented_or_enacted"
    assert enacted["official_verified"] is True
    assert enacted["is_announcement_only"] is False
    unverified = intelligence_core.classify_lifecycle_outcome({"title": "New scheme comes into effect today", "official_count": 0}, [])
    assert unverified["stage_confidence"] == "unverified_claim"

    # Version diff across updates
    updates = [
        {"observed_at": 200.0, "note": "Cabinet approved amended framework"},
        {"observed_at": 100.0, "note": "Draft proposal released for consultation"},
    ]
    diff_res = intelligence_core.classify_lifecycle_outcome({"title": "Cabinet approved amended framework"}, updates)
    assert diff_res["version_diff"] is not None
    assert "Draft proposal" in diff_res["version_diff"]["earlier_version"]


def test_structured_impact_separates_observed_and_future():
    lc = {"stage": "proposed_or_announced", "is_announcement_only": True, "is_hearing_only": False}
    imp = intelligence_core.build_structured_impact(
        {"title": "RBI proposes new MSME and railway infrastructure credit rules", "india_relevance": 0.9},
        [],
        lc,
    )
    dims = {d["dimension"] for d in imp["affected_dimensions"]}
    assert "businesses" in dims and "infrastructure" in dims
    assert len(imp["observed_impact"]) >= 1
    assert len(imp["potential_future_impact"]) == 1
    assert "what_would_change_assessment" in imp["potential_future_impact"][0]


def test_policy_tracker_world_memory_missed_news_and_briefing():
    con = _make_conn()
    now_ts = time.time()
    con.execute("INSERT INTO sources(id, name, url, tier, enabled) VALUES(?,?,?,?,?)",
                ("s_pib", "PIB India", "https://pib.gov.in/rss", "official", 1))
    con.execute("INSERT INTO articles(id, source_id, canonical_url, title, published, fetched, tier) VALUES(?,?,?,?,?,?,?)",
                ("a_pol", "s_pib", "https://pib.gov.in/1", "Cabinet approves new semiconductor policy bill", now_ts - 300, now_ts - 200, "official"))
    con.execute("INSERT INTO articles(id, source_id, canonical_url, title, published, fetched, tier) VALUES(?,?,?,?,?,?,?)",
                ("a_unlinked", "s_pib", "https://pib.gov.in/2", "Ministry issues urgent flood advisory", now_ts - 150, now_ts - 100, "official"))
    con.execute("INSERT INTO events(id, title, topic, status, first_seen, last_seen, last_change, india_relevance, official_count, primary_article_id) VALUES(?,?,?,?,?,?,?,?,?,?)",
                ("ev_pol", "Cabinet approves new semiconductor policy bill", "India", "CONFIRMED", now_ts - 300, now_ts - 200, now_ts - 200, 0.95, 1, "a_pol"))
    con.execute("INSERT INTO event_articles(event_id, article_id, first_linked) VALUES(?,?,?)", ("ev_pol", "a_pol", now_ts - 200))
    con.execute("INSERT INTO event_updates(event_id, article_id, observed_at, change_type, note) VALUES(?,?,?,?,?)",
                ("ev_pol", "a_pol", now_ts - 200, "OFFICIAL", "Cabinet approved semiconductor policy bill."))
    con.execute("INSERT INTO user_follows(session, event_id, followed_at, last_seen_change) VALUES(?,?,?,?)",
                ("sess_b", "ev_pol", now_ts - 400, now_ts - 400))

    pol = intelligence_core.build_india_policy_tracker(con)
    assert pol["count"] == 1
    assert pol["policies"][0]["stage"] == "cabinet_approval"

    mem = intelligence_core.query_world_memory(con, "ev_pol")
    assert mem["ok"] is True and mem["version_count"] == 1

    missed = intelligence_core.evaluate_coverage_quality(con, ["ev_pol"])
    assert missed["unlinked_official_articles"] == 1
    assert missed["classification_breakdown"]["genuine_clustering_failure"] == 1
    assert any(rc["cause"] == "genuine_clustering_failure" for rc in missed["root_causes"])

    brief = intelligence_core.build_personal_briefing(con, "sess_b", mode="india")
    assert brief["ok"] is True
    assert len(brief["materially_changed"]) == 1

    reg = intelligence_core.get_model_registry_and_resources(con)
    assert reg["ai_registry"]["external_llm_apis_allowed"] is False
    assert reg["workload_measurements"]["stored_articles"] == 2
    con.close()


def test_scheduler_uses_o1_sets_without_quality_degradation():
    src = (Path(__file__).resolve().parent.parent / "server.py").read_text(encoding="utf-8")
    assert "discovery_ids={s[\"id\"] for s in src" in src
    assert "src_by_id={s[\"id\"]: s for s in src}" in src
    assert "any(ss[\"id\"]==x and ss.get(\"tier\")==\"discovery\" for ss in src)" not in src
    assert "interval = max(15, min(45, raw_interval // 2))" in src


def test_hidden_curl_prevents_console_windows_and_pipe_errors():
    src = (Path(__file__).resolve().parent.parent / "server.py").read_text(encoding="utf-8")
    assert "CREATE_NO_WINDOW" in src
    assert "STARTF_USESHOWWINDOW" in src
    assert "subprocess.DEVNULL" in src
    assert "_CURL_SEMAPHORE" in src
    assert "def _run_hidden_curl(" in src
