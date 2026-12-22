import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import trust_graph
import research_governance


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
          significance REAL DEFAULT 0.5, india_relevance REAL DEFAULT 0.5, source_count INTEGER DEFAULT 2, primary_article_id TEXT, summary TEXT, entities TEXT DEFAULT '[]');
        CREATE TABLE event_articles(event_id TEXT, article_id TEXT, first_linked REAL, PRIMARY KEY(event_id, article_id));
        CREATE TABLE user_follows(session TEXT, event_id TEXT, followed_at REAL, last_seen_change REAL, last_checked REAL, PRIMARY KEY(session, event_id));
        CREATE TABLE push_subscriptions(id INTEGER PRIMARY KEY AUTOINCREMENT, session TEXT, endpoint TEXT);
        """
    )
    trust_graph.init_graph_tables(con)
    research_governance.init_governance_tables(con)
    return con


def test_provenance_syndication_and_perspective():
    now_ts = time.time()
    articles = [
        {"id": "a1", "source_name": "PIB India", "domain": "pib.gov.in", "tier": "official", "title": "RBI announces new liquidity framework", "description": "Official circular issued.", "canonical_url": "https://pib.gov.in/1", "published": now_ts - 600},
        {"id": "a2", "source_name": "The Hindu", "domain": "thehindu.com", "tier": "publisher", "title": "RBI introduces updated liquidity framework for banks", "description": "Independent report.", "canonical_url": "https://thehindu.com/1", "published": now_ts - 300},
        {"id": "a3", "source_name": "Syndicated Wire", "domain": "wirecopy.example", "tier": "publisher", "title": "RBI introduces updated liquidity framework for banks", "description": "Copy.", "canonical_url": "https://wirecopy.example/1", "published": now_ts - 200},
    ]
    metrics = {"representatives": [articles[0], articles[1]], "families": [{"title": "f1"}, {"title": "f2"}]}
    evidence = {"independent_sources": 2, "official": 1, "conflicts": []}
    prov = trust_graph.build_event_provenance(articles, [], evidence, metrics)
    assert prov["origin_source"]["source_name"] == "PIB India"
    assert prov["syndicated_count"] == 1
    assert any(c["evidence_type"] == "official_statement" for c in prov["claim_provenance"])
    assert any("not independently established truth" in c["distinction_note"] for c in prov["claim_provenance"])

    persp = trust_graph.build_perspective_comparison({"title": "RBI framework"}, articles, [], prov)
    assert persp["official_position"]["source"] == "PIB India"
    assert persp["source_a"]["source"] == "The Hindu"


def test_media_authenticity_honest_unknown_and_year_mismatch():
    now_ts = time.time()
    arts = [{"image_url": "https://example.com/uploads/2020/05/oldphoto.jpg"}]
    res = trust_graph.assess_event_media(arts, {"first_seen": now_ts})
    assert res["status"] == "suspected"
    assert any("2020" in s for s in res["signals"])
    assert trust_graph.assess_event_media([], {"first_seen": now_ts})["status"] == "unknown"


def test_world_graph_alias_resolution_and_relationships():
    con = _make_conn()
    now_ts = time.time()
    con.execute("INSERT INTO events(id, title, topic, status, first_seen, last_seen, india_relevance, entities) VALUES(?,?,?,?,?,?,?,?)",
                ("ev_1", "RBI and Supreme Court review Punjab bank circular", "Business", "DEVELOPING", now_ts, now_ts, 0.9, '["RBI", "Supreme Court", "Punjab"]'))
    trust_graph.sync_event_to_world_graph(con, {"id": "ev_1", "title": "RBI and Supreme Court review Punjab bank circular", "last_seen": now_ts, "india_relevance": 0.9, "entities": '["RBI", "Supreme Court", "Punjab"]'}, [], lambda t: [])
    res = trust_graph.query_entity_graph(con, "RBI")
    assert res["primary_entity"]["canonical_name"] == "Reserve Bank of India"
    assert len(res["relationships"]) >= 1
    ev_g = trust_graph.get_event_graph(con, "ev_1")
    assert len(ev_g["relationships"]) >= 1
    con.close()


def test_india_regional_classification_and_coverage_matrix():
    assert trust_graph.classify_india_region("Delhi Metro announces new corridor") == "Delhi"
    assert trust_graph.classify_india_region("Amritsar grain market update in Punjab") == "Punjab"
    con = _make_conn()
    now_ts = time.time()
    con.execute("INSERT INTO sources(id, name, url, tier, enabled, last_success, failures, language, country, state_name) VALUES(?,?,?,?,?,?,?,?,?,?)",
                ("s1", "Delhi Civic", "https://example.in/delhi", "publisher", 1, now_ts, 0, "en", "IN", "Delhi"))
    con.execute("INSERT INTO articles(id, source_id, title, description, published, language) VALUES(?,?,?,?,?,?)",
                ("art1", "s1", "New Delhi traffic advisory", "Details", now_ts - 100, "en"))
    mat = trust_graph.compute_india_coverage_matrix(con)
    delhi_row = next(r for r in mat["regions"] if r["region"] == "Delhi")
    assert delhi_row["source_count"] == 1
    assert delhi_row["recent_articles_7d"] == 1
    con.close()


def test_profile_library_research_and_dpdp_delete():
    con = _make_conn()
    now_ts = time.time()
    con.execute("INSERT INTO events(id, title, topic, status, first_seen, last_seen, last_change, significance) VALUES(?,?,?,?,?,?,?,?)",
                ("ev_lib", "ISRO Gaganyaan milestone", "Technology", "CONFIRMED", now_ts - 500, now_ts, now_ts, 0.85))
    prof = research_governance.save_user_profile(con, "sess_u1", {"states": ["Karnataka"], "topics": ["Technology"], "preferred_language": "hi"})
    assert prof["states"] == ["Karnataka"]
    assert prof["preferred_language"] == "hi"
    sig = research_governance.record_feedback_signal(con, "sess_u1", "ev_lib", "more_like_this")
    assert sig["ok"] is True

    research_governance.upsert_library_item(con, "sess_u1", {"event_id": "ev_lib", "title": "ISRO Gaganyaan", "last_read_version_ts": now_ts - 300})
    items = research_governance.list_library_items(con, "sess_u1")
    assert len(items) == 1
    assert items[0]["has_new_developments"] is True

    proj = research_governance.create_or_update_research_project(con, "sess_u1", {"title": "Space Policy", "event_ids": ["ev_lib"]})
    rep = research_governance.generate_research_report(con, "sess_u1", proj["id"], export_format="csv")
    assert rep["ok"] is True and "ISRO Gaganyaan milestone" in rep["csv"]

    exp = research_governance.export_user_data(con, "sess_u1")
    assert len(exp["library"]) == 1
    deleted = research_governance.delete_user_data(con, "sess_u1")
    assert deleted["ok"] is True
    assert len(research_governance.list_library_items(con, "sess_u1")) == 0
    con.close()


def test_profile_avatar_upload_and_delete():
    con = _make_conn()
    sample_img = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    saved = research_governance.save_user_profile(con, "sess_av", {"display_name": "Avinash", "avatar_data_url": sample_img})
    assert saved["display_name"] == "Avinash"
    assert saved["avatar_data_url"] == sample_img
    # Reject non-image data URL
    bad = research_governance.save_user_profile(con, "sess_av", {"avatar_data_url": "javascript:alert(1)"})
    assert bad["avatar_data_url"] == ""
    # Explicit delete clears avatar
    cleared = research_governance.save_user_profile(con, "sess_av", {"avatar_data_url": ""})
    assert cleared["avatar_data_url"] == ""
    assert cleared["display_name"] == "Avinash"
    con.close()


def test_ssrf_guard_blocks_private_and_loopback():
    ok1, _ = research_governance.is_safe_public_url("http://127.0.0.1:8000/admin")
    ok2, _ = research_governance.is_safe_public_url("http://169.254.169.254/latest/meta-data/")
    ok3, _ = research_governance.is_safe_public_url("http://10.0.0.5/internal")
    ok4, _ = research_governance.is_safe_public_url("file:///etc/passwd")
    ok5, _ = research_governance.is_safe_public_url("https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1")
    ok6, _ = research_governance.is_safe_public_url("http://[::ffff:127.0.0.1]/secret")
    ok7, _ = research_governance.is_safe_public_url("http://[::ffff:169.254.169.254]/latest/")
    assert ok1 is False and ok2 is False and ok3 is False and ok4 is False and ok6 is False and ok7 is False
    assert ok5 is True


def test_new_themes_and_truthful_deployment():
    idx = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    app_js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert 'body[data-theme="electric-editorial"]' in idx
    assert 'body[data-theme="electric-editorial"][data-mode="light"]' in idx
    assert "'electric-editorial'" in app_js
    # Removed palettes must not remain in theme selector
    assert 'data-theme="sage-mist"' not in idx
    assert 'data-theme="skyglass"' not in idx
    assert 'data-theme="rose-quartz"' not in idx
    # All 9 existing themes preserved
    for old_t in ("newspaper", "paper", "midnight", "aurora", "crimson", "amethyst", "terracotta", "slate", "solarized"):
        assert f"'{old_t}'" in app_js
    import server
    # Genuine corporate earnings disclosure on PR Newswire is retained as company_disclosure (not independent corroboration)
    corp = server.classify_content_type("Acme Corp Reports Q4 Results and Earnings", "https://www.prnewswire.com/news-releases/acme-q4.html")
    assert corp["content_type"] == "company_disclosure"
    assert corp["is_commercial_promo"] is False
    assert corp["counts_as_independent_corroboration"] is False
    # Sponsored content is flagged as commercial promo
    promo = server.classify_content_type("Sponsored: Best Deal 50% Off", "https://example.com/sponsored/deal")
    assert promo["is_commercial_promo"] is True
    srv = (ROOT / "server.py").read_text(encoding="utf-8")
    assert "production_always_on_verified" in srv
    assert "local_application_ready" in srv


def test_scorecard_and_dpdp_inventory():
    con = _make_conn()
    sc = research_governance.compute_product_scorecard(con)
    assert "source_health_ratio" in sc
    inv = research_governance.get_dpdp_data_inventory()
    assert len(inv["datasets"]) >= 4
    con.close()


def test_session_hmac_token_and_ui_routes():
    tok = research_governance.issue_session_token("sess_test_123")
    assert research_governance.verify_session_token("sess_test_123", tok) is True
    assert research_governance.verify_session_token("sess_other", tok) is False
    assert research_governance.verify_session_token("sess_test_123", "forged") is False
    app_js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    for fn in ("renderLibraryPage", "renderResearchPage", "renderGraphPage", "renderIndiaCoveragePage"):
        assert f"async function {fn}()" in app_js
    idx_html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert "Website under development." not in idx_html
