import json
import sqlite3
from pathlib import Path

import push_service

ROOT = Path(__file__).resolve().parent.parent


def _mem_db():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    push_service.init_push_tables(con)
    return con


def test_vapid_public_key_and_jwt():
    pub = push_service.get_vapid_public_key()
    assert isinstance(pub, str) and len(pub) >= 80
    priv_key, _, subject = push_service._load_or_create_vapid_keys()
    jwt_token = push_service._build_vapid_jwt("https://fcm.googleapis.com/fcm/send/abc", priv_key, subject)
    assert jwt_token.count(".") == 2


def test_aes128gcm_encryption_produces_header_and_ciphertext():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    ua_priv = ec.generate_private_key(ec.SECP256R1())
    ua_pub = ua_priv.public_key().public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
    p256dh = push_service._b64url_encode(ua_pub)
    auth = push_service._b64url_encode(b"0123456789abcdef")

    payload = json.dumps({"title": "Aetheria Test", "body": "Breaking news"}).encode("utf-8")
    encrypted = push_service._encrypt_aes128gcm(payload, p256dh, auth)
    # 16 (salt) + 4 (rs) + 1 (idlen) + 65 (keyid) + ciphertext (> len(payload))
    assert len(encrypted) > 86 + len(payload)


def test_subscription_crud_and_topics():
    con = _mem_db()
    sub = {
        "endpoint": "https://push.example.com/sub/123",
        "keys": {"p256dh": "BTestKey", "auth": "AuthSecret"},
    }
    res = push_service.save_subscription(con, "sess-1", sub, topics=["India", "Markets", "India"])
    assert res["ok"] is True
    assert res["subscribedTopics"] == ["India", "Markets"]

    topics = push_service.get_subscription_topics(con, "sess-1")
    assert topics == ["India", "Markets"]

    push_service.update_subscription_topics(con, "sess-1", ["Technology", "World"], endpoint=sub["endpoint"])
    assert push_service.get_subscription_topics(con, "sess-1") == ["Technology", "World"]

    removed = push_service.delete_subscription(con, endpoint=sub["endpoint"])
    assert removed == 1
    assert push_service.get_subscription_topics(con, "sess-1") == []
    con.close()


def test_match_event_topics_and_aliases():
    assert push_service.match_event_topics({"topic": "India"}, ["India", "Tech"]) == "India"
    assert push_service.match_event_topics({"topic": "Market"}, ["Markets"]) == "Markets"
    assert push_service.match_event_topics({"topic": "Geopolitics"}, ["Geopolitical"]) == "Geopolitical"
    assert push_service.match_event_topics({"topic": "Sports"}, ["India", "Markets"]) is None


def test_pwa_manifest_and_sw_and_head():
    manifest = json.loads((ROOT / "web" / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert manifest["display"] == "standalone"
    assert manifest["orientation"] == "portrait"
    assert manifest["start_url"]
    assert manifest["scope"] == "/"
    sizes = {(i["sizes"], i.get("purpose")) for i in manifest["icons"]}
    assert ("192x192", "any") in sizes
    assert ("512x512", "any") in sizes
    assert ("512x512", "maskable") in sizes

    sw_text = (ROOT / "web" / "sw.js").read_text(encoding="utf-8")
    assert "addEventListener('push'" in sw_text
    assert "addEventListener('notificationclick'" in sw_text
    assert "networkFirstNews" in sw_text

    html_text = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert "viewport-fit=cover" in html_text
    assert 'name="apple-mobile-web-app-capable" content="yes"' in html_text
    assert 'name="apple-mobile-web-app-status-bar-style" content="black-translucent"' in html_text
    assert 'rel="apple-touch-icon"' in html_text
    assert 'rel="manifest"' in html_text
    assert 'data-theme="terracotta"' in html_text
    assert 'data-theme="slate"' in html_text
    assert 'data-theme="solarized"' in html_text
    assert 'id="settingsTopicAlertHost"' not in html_text
    assert 'id="notifSettingsView"' in html_text
    assert 'id="reducedMotionBtn"' in html_text
    assert 'data-density="compact"' in html_text
    assert 'notif-quiet-row' in html_text
    assert 'read-assistant-box' in html_text
    assert 'id="notifClearConfirm"' in html_text
    assert 'id="aetheriaAudioBar"' in html_text
    assert 'data-font="sans"' in html_text
    assert html_text.index('data-route="Markets"') < html_text.index('data-route="Business"')


def test_push_frequency_topic_prefs_and_elections_matching(tmp_path):
    db_path = tmp_path / "push_prefs.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    push_service.init_push_tables(conn)

    sub = {
        "endpoint": "https://push.example.com/sub-prefs-1",
        "keys": {"p256dh": "k1", "auth": "a1"},
    }
    topic_prefs = {
        "Elections": {"enabled": True, "frequency": "frequent", "types": ["Vote Counts", "% Swings"]},
        "Sports": {"enabled": True, "frequency": "less", "types": ["Live Scores"]},
    }
    push_service.save_subscription(
        conn,
        session="sess-prefs",
        subscription=sub,
        topics=["Elections", "Sports"],
        frequency="moderate",
        topic_prefs=topic_prefs,
    )
    rows = conn.execute("SELECT frequency, topic_prefs FROM push_subscriptions").fetchall()
    assert len(rows) == 1
    assert rows[0]["frequency"] == "moderate"
    saved_prefs = json.loads(rows[0]["topic_prefs"])
    assert saved_prefs["Elections"]["frequency"] == "frequent"
    assert saved_prefs["Sports"]["frequency"] == "less"

    push_service.update_subscription_topics(
        conn,
        session="sess-prefs",
        endpoint=sub["endpoint"],
        topics=["Elections", "Markets"],
        frequency="less",
        topic_prefs={"Markets": {"enabled": True, "frequency": "frequent"}},
    )
    row2 = conn.execute("SELECT frequency, topics, topic_prefs FROM push_subscriptions").fetchone()
    assert row2["frequency"] == "less"
    assert "Markets" in json.loads(row2["topics"])
    assert json.loads(row2["topic_prefs"])["Markets"]["frequency"] == "frequent"

    matched = push_service.match_event_topics({
        "topic": "World",
        "title": "Assembly Election vote count shows lead in 42 constituencies",
    }, ["Elections"])
    assert matched == "Elections"
    conn.close()


def test_zero_hardcoded_demo_content_in_production():
    forbidden = ("lorem ipsum", "dummy_news", "mock_news", "sample_articles", "fake_score")
    for rel in ("web/app.js", "web/index.html", "push_service.py"):
        text = (ROOT / rel).read_text(encoding="utf-8").lower()
        for token in forbidden:
            assert token not in text, f"Forbidden demo/placeholder token '{token}' found in {rel}"


def test_conflict_pairs_no_false_positives():
    import server
    neutral = [
        {"title": "Central bank holds policy meeting in Mumbai", "source_name": "Reuters"},
        {"title": "Reserve bank officials review quarterly liquidity data", "source_name": "The Hindu"},
    ]
    assert server._conflict_pairs(neutral) == []
    opposing = [
        {"title": "Ministry confirms new trade tariff talks with EU", "source_name": "Reuters"},
        {"title": "Ministry denies new trade tariff talks with EU", "source_name": "PTI"},
    ]
    conflicts = server._conflict_pairs(opposing)
    assert len(conflicts) == 1
    assert "Reuters" in conflicts[0]["sources"] and "PTI" in conflicts[0]["sources"]


def test_push_quiet_hours_helper():
    assert push_service._in_quiet_hours({"enabled": False, "start": "00:00", "end": "23:59"}) is False
    assert push_service._in_quiet_hours({"enabled": True, "start": "00:00", "end": "23:59"}) is True


def test_llm_service_honest_fallback_and_no_fabricated_templates():
    import llm_service
    res = llm_service.answer_event_question(
        "What happened?",
        {"title": "RBI keeps repo rate unchanged at 6.5%", "topic": "Markets"},
        [{"source_name": "RBI Press Releases", "title": "MPC holds policy repo rate", "description": "Unanimous decision."}],
        {"verification_state": "CONFIRMED", "independent_sources": 2},
    )
    assert res["ok"] is True
    assert res["ai_mode"] in ("local_llm", "deterministic_grounded")
    assert "RBI Press Releases" in res["sources"]

    server_text = (ROOT / "server.py").read_text(encoding="utf-8")
    assert "direct standoff between police and elected leaders in the capital" not in server_text
    assert "Police say the gathering lacked permission" not in server_text


def test_zero_external_llm_urls_allowed():
    import llm_service
    assert llm_service.is_private_or_local_url("http://127.0.0.1:11434") is True
    assert llm_service.is_private_or_local_url("https://laptop.tailnet.ts.net") is True
    assert llm_service.is_private_or_local_url("https://api.openai.com/v1") is False
    assert llm_service.is_private_or_local_url("https://generativelanguage.googleapis.com") is False
    assert llm_service.is_private_or_local_url("https://api.anthropic.com") is False


def test_push_outbox_idempotency_and_telemetry(tmp_path):
    db_path = tmp_path / "outbox.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    push_service.init_push_tables(conn)

    ok1 = push_service.enqueue_push_outbox(
        conn,
        endpoint="https://push.example.com/e1",
        event_id="evt_1",
        topic="India",
        payload={"title": "Test", "body": "Body"},
        idempotency_key="idem-1",
    )
    ok2 = push_service.enqueue_push_outbox(
        conn,
        endpoint="https://push.example.com/e1",
        event_id="evt_1",
        topic="India",
        payload={"title": "Test", "body": "Body"},
        idempotency_key="idem-1",
    )
    assert ok1 is True and ok2 is True
    cnt = conn.execute("SELECT COUNT(*) FROM push_outbox WHERE idempotency_key='idem-1'").fetchone()[0]
    assert cnt == 1

    push_service.record_delivery_telemetry(conn, "evt_1", "sw_received", "https://push.example.com/e1")
    t_cnt = conn.execute("SELECT COUNT(*) FROM push_delivery_telemetry WHERE stage='sw_received'").fetchone()[0]
    assert t_cnt == 1
    conn.close()


def test_postgres_sql_safety_and_diagnostics_fields():
    src = (ROOT / "server.py").read_text(encoding="utf-8")
    assert "MAX(0.0," not in src
    assert "strftime('%s','now')" not in src
    import server
    diag = server.diagnostics_payload()
    f = diag.get("freshness", {})
    for key in ("articles_15m", "articles_30m", "articles_1h", "overdue_sources", "failed_sources", "avg_fetch_duration_ms", "p95_fetch_duration_ms"):
        assert key in f, f"Missing freshness metric {key}"


def test_promotional_article_filtering():
    import server
    assert server._is_promotional_article("Sponsored: Best credit cards 2026", "https://example.com/news/1") is True
    assert server._is_promotional_article("Amazon Sale: Up to 60% off on laptops", "https://example.com/deals/laptop") is True
    assert server._is_promotional_article("iPhone 17 Pro Max now available under Rs 86,000", "https://example.com/tech/1") is True
    assert server._is_promotional_article("Samsung Galaxy S25 gets Rs 47,000 discount, details here", "https://example.com/tech/2") is True
    assert server._is_promotional_article("Apple unveils iPhone 17 Pro Max with next-gen neural processor", "https://example.com/tech/3") is False
    assert server._is_promotional_article("RBI holds repo rate steady at 6.5%", "https://example.com/economy/rbi-policy") is False


def test_extract_entities_filters_numbers_and_generic_starters():
    import server
    ents = server.extract_entities("Four Nepalese peacekeepers killed after Israeli military strikes UN position in the Golan")
    low = {e.lower() for e in ents}
    assert "four" not in low
    assert "four nepalese" not in low
    assert "nepalese" in low
    assert "israeli" in low
    assert "golan" in low
    assert "un" in low


def test_vapid_db_persistence_and_non_local_subject(monkeypatch, tmp_path):
    con = _mem_db()
    con.execute(
        "CREATE TABLE IF NOT EXISTS system_metrics (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )
    con.commit()

    monkeypatch.delenv("VAPID_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("VAPID_PRIVATE_KEY", raising=False)
    monkeypatch.delenv("VAPID_SUBJECT", raising=False)
    monkeypatch.setattr(push_service, "VAPID_KEY_FILE", tmp_path / "vapid_keys.json")
    monkeypatch.setattr(push_service, "_CACHED_KEYS", None)

    _, pub1, subject = push_service._load_or_create_vapid_keys(con)
    assert not subject.endswith(".local")
    assert subject.startswith("https://") or subject.startswith("mailto:")

    # Simulate ephemeral container restart: clear memory cache and delete local file
    monkeypatch.setattr(push_service, "_CACHED_KEYS", None)
    if (tmp_path / "vapid_keys.json").exists():
        (tmp_path / "vapid_keys.json").unlink()

    _, pub2, _ = push_service._load_or_create_vapid_keys(con)
    assert pub2 == pub1
    con.close()


def test_multi_device_management_and_dispatch_telemetry():
    con = _mem_db()
    sub_ios = {
        "endpoint": "https://web.push.apple.com/Q123",
        "keys": {"p256dh": "BTestIOS", "auth": "AuthIOS"},
    }
    sub_android = {
        "endpoint": "https://fcm.googleapis.com/fcm/send/A456",
        "keys": {"p256dh": "BTestAnd", "auth": "AuthAnd"},
    }
    r1 = push_service.save_subscription(
        con, "sess-multi", sub_ios, topics=["India"],
        user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15"
    )
    r2 = push_service.save_subscription(
        con, "sess-multi", sub_android, topics=["Markets"],
        user_agent="Mozilla/5.0 (Linux; Android 14; Pixel 8) Chrome/124.0.0.0 Mobile"
    )
    assert r1["deviceId"] and r2["deviceId"] and r1["deviceId"] != r2["deviceId"]

    push_service.record_dispatch_result(con, sub_ios["endpoint"], True, 201, "sent")
    push_service.record_dispatch_result(con, sub_android["endpoint"], False, 410, "Gone")

    devices = push_service.list_session_devices(con, "sess-multi")
    assert len(devices) == 2
    by_plat = {d["platform"]: d for d in devices}
    assert by_plat["ios"]["lastDispatchStatus"] == 201
    assert by_plat["ios"]["expired"] is False
    assert by_plat["android"]["lastDispatchStatus"] == 410
    assert by_plat["android"]["expired"] is True

    deleted = push_service.delete_device_by_id(con, "sess-multi", r1["deviceId"])
    assert deleted == 1
    assert len(push_service.list_session_devices(con, "sess-multi")) == 1
    con.close()


def test_mocked_send_web_push_and_material_update_dispatch(monkeypatch):
    import threading
    import time
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    con = _mem_db()
    ua_priv = ec.generate_private_key(ec.SECP256R1())
    p256dh = push_service._b64url_encode(
        ua_priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    )
    auth = push_service._b64url_encode(b"0123456789abcdef")

    sub_ok = {"endpoint": "https://fcm.googleapis.com/fcm/send/ok-1", "keys": {"p256dh": p256dh, "auth": auth}}
    sub_gone = {"endpoint": "https://web.push.apple.com/gone-2", "keys": {"p256dh": p256dh, "auth": auth}}
    push_service.save_subscription(con, "sess-disp", sub_ok, topics=["India"], frequency="frequent")
    push_service.save_subscription(con, "sess-disp", sub_gone, topics=["India"], frequency="frequent")

    class _FakeResp:
        status = 201
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def _fake_urlopen(req, timeout=8):
        if "gone-2" in req.full_url:
            raise push_service.urllib.error.HTTPError(req.full_url, 410, "Gone", {}, None)
        return _FakeResp()

    monkeypatch.setattr(push_service.urllib.request, "urlopen", _fake_urlopen)

    class _NoCloseCon:
        def __init__(self, c): self._c = c
        def __getattr__(self, name): return getattr(self._c, name)
        def close(self): pass

    lock = threading.Lock()
    now_ts = time.time()
    event = {
        "id": "evt-mat-1",
        "topic": "India",
        "title": "RBI announces liquidity framework update",
        "last_seen": now_ts,
        "last_change": now_ts,
        "urgency": 0.85,
    }
    sent1 = push_service.dispatch_topic_push_for_events(lambda: _NoCloseCon(con), lock, [event])
    assert sent1 == 1
    # Gone subscription should have been cleaned up
    rem = con.execute("SELECT endpoint FROM push_subscriptions").fetchall()
    assert [r["endpoint"] for r in rem] == [sub_ok["endpoint"]]

    row_log_1 = con.execute("SELECT sent_at FROM push_dispatch_log WHERE event_id='evt-mat-1'").fetchone()
    assert row_log_1 is not None

    # Material update (>1800s newer last_change) should re-dispatch and update sent_at without IntegrityError
    event_update = dict(event, last_change=now_ts + 2400)
    sent2 = push_service.dispatch_topic_push_for_events(lambda: _NoCloseCon(con), lock, [event_update])
    assert sent2 == 1
    con.close()


def test_sw_pushsubscriptionchange_and_clean_options():
    sw_text = (ROOT / "web" / "sw.js").read_text(encoding="utf-8")
    assert "pushsubscriptionchange" in sw_text
    assert "image: payload.image || undefined" not in sw_text


def test_truthful_push_status_and_diagnostics():
    app_js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert "Lock-screen push active" not in app_js
    assert "Priority alerts active for tracked topics" not in app_js
    assert "function getPushStatusInfo()" in app_js
    assert "async function collectPWADiagnostics()" in app_js
    server_py = (ROOT / "server.py").read_text(encoding="utf-8")
    assert "LAST_OUTBOX_DISPATCH" in server_py
    assert "aetheria-push-outbox" in server_py


def test_ios_install_guide_and_state_machine_order():
    app_js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    fn_start = app_js.index("function getPushStatusInfo()")
    fn_end = app_js.index("async function collectPWADiagnostics()")
    fn_body = app_js[fn_start:fn_end]
    assert fn_body.index("isIOS() && !isStandaloneMode()") < fn_body.index("!('Notification' in window)")
    assert "function showIOSInstallGuide()" in app_js
    assert "How to Install" in app_js
    assert "fv.classList.add('no-image')" in app_js


def test_devanagari_notification_typography_no_clipping():
    idx = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    app_js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert "Noto Serif Devanagari" in idx
    assert ".notif-card-title:lang(hi)" in idx
    assert ".aetheria-toast-title:lang(hi)" in idx
    assert "line-height: 1.65 !important;" in idx
    assert "hasDevanagari" in app_js


def test_test_notification_removed_and_electric_editorial_tokens_present():
    srv = (ROOT / "server.py").read_text(encoding="utf-8")
    app_js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    styles_css = (ROOT / "web" / "styles.css").read_text(encoding="utf-8")
    assert "/api/push/test" not in srv
    assert "_PUSH_TEST_RATE" not in srv
    assert "sendTestPriorityAlert" not in app_js
    assert "settingsTestPush" not in app_js
    assert "drawerTestPush" not in app_js
    assert "/api/push/subscribe" in srv and "process_push_outbox" in srv
    assert '[data-theme="electric-editorial"]' in styles_css
    assert '[data-theme="electric-editorial"][data-mode="light"]' in styles_css


def test_personalized_briefing_and_human_voice_enhancements():
    idx = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    app_js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert ".notif-push-bar[hidden] { display: none !important; }" in idx
    assert ".notif-briefing-intel" in idx
    assert ".notif-brief-item:last-child { border-bottom: 0; }" in idx
    assert "scoreBriefItem" in app_js
    assert "function normalizeSpeechText(" in app_js
    assert "function buildPresenterBriefingScript(" in app_js
    assert "natural|neural|online|wavenet|studio" in app_js


def test_service_worker_javascript_syntax():
    import shutil
    import subprocess
    import pytest

    sw_path = ROOT / "web" / "sw.js"
    sw_text = sw_path.read_text(encoding="utf-8")
    assert "Promise.all([" in sw_text
    assert "])\n  );" in sw_text or "])\r\n  );" in sw_text
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is not installed; structural Promise.all check passed")
    result = subprocess.run(
        [node, "--check", str(sw_path)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_fresh_database_initialization_creates_event_articles_before_index(tmp_path, monkeypatch):
    import server

    db_path = tmp_path / "fresh-aetheria.db"
    monkeypatch.setattr(server, "DB_FILE", db_path)
    server.init_db()

    con = sqlite3.connect(str(db_path))
    try:
        tables = {
            row[0]
            for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        indexes = {
            row[0]
            for row in con.execute("SELECT name FROM sqlite_master WHERE type='index'")
        }
        assert "event_articles" in tables
        assert "idx_event_articles_article" in indexes
    finally:
        con.close()


def test_source_quarantine_llm_observability_and_electric_editorial_palette():
    srv = (ROOT / "server.py").read_text(encoding="utf-8")
    llm = (ROOT / "llm_service.py").read_text(encoding="utf-8")
    idx = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    css = (ROOT / "web" / "styles.css").read_text(encoding="utf-8")
    assert '"quarantined":' in srv
    assert "prev_failures >= 15" in srv
    assert 'if source.get("tier") == "official":' in srv
    assert '"model_configured"' in llm
    assert '"corroborating_sources"' in llm
    for tok in ("--teal:", "--tangerine:", "--orchid:", "--sky:", "--magenta:", "--emerald:"):
        assert tok in idx
        assert tok in css


def test_open_story_uses_valid_response_variable():
    app_js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert "const prov = d.provenance || {};" in app_js
    assert "data.provenance" not in app_js


def test_story_stack_freshness_and_important_fluff_isolation():
    srv = (ROOT / "server.py").read_text(encoding="utf-8")
    idx = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    app_js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert 'max_age = 86400 if lane == "story_stack" else 172800' in srv
    assert 'if lane == "important":' in srv
    assert "santa tracker" in srv
    assert ".read-ai-synthesis" in idx
    assert "LEAD DOSSIER" in app_js
    assert "readRankValue" in app_js
    assert "title=\"Aetheria Score" in app_js
    assert ".impact-icon.impact-high .impact-inline-score" in idx
    assert "searchAiSummary" in app_js
    assert "DISPUTED/CONFLICTING SIGNALS" in (ROOT / "llm_service.py").read_text(encoding="utf-8")


def test_llm_service_reranking_and_deterministic_answer():
    import llm_service

    arts = [
        {"title": "Unrelated market note", "description": "Stocks closed higher.", "tier": "discovery"},
        {"title": "RBI issues new lending guidelines", "description": "RBI tightened digital lending norms.", "tier": "official", "source_name": "RBI"},
    ]
    ranked = llm_service._rerank_articles_for_question("RBI lending guidelines", arts)
    assert ranked[0]["source_name"] == "RBI"
    res = llm_service.answer_event_question(
        "What did RBI announce?",
        {"title": "RBI lending update", "topic": "Finance"},
        arts,
        {"verification_state": "CONFIRMED", "independent_sources": 2},
    )
    assert res["ok"] is True
    assert res["ai_mode"] == "deterministic_grounded"
    assert res["answer"] and "[RBI]" in res["answer"]
