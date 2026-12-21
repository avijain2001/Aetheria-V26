"""
Aetheria Web Push & Topic-Priority Notification Service (push_service.py)
--------------------------------------------------------------------------
Implements standards-compliant VAPID Web Push (RFC 8291 aes128gcm + RFC 8292)
using Python's `cryptography` library and stdlib `urllib.request`, with zero
heavy external dependencies.

Environment variables (optional for local dev, recommended for production):
  VAPID_PUBLIC_KEY   - URL-safe base64 uncompressed EC P-256 public key (65 bytes)
  VAPID_PRIVATE_KEY  - URL-safe base64 EC P-256 private scalar (32 bytes) or PEM
  VAPID_SUBJECT      - Contact URI, e.g. mailto:alerts@yourdomain.com
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

BASE_DIR = Path(__file__).resolve().parent
VAPID_KEY_FILE = BASE_DIR / "data" / "vapid_keys.json"
_VAPID_LOCK = threading.Lock()
_CACHED_KEYS: Optional[Tuple[ec.EllipticCurvePrivateKey, str, str]] = None


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(val: str) -> bytes:
    s = val.strip()
    pad = (-len(s)) % 4
    if pad:
        s += "=" * pad
    return base64.urlsafe_b64decode(s.encode("ascii"))


def _load_or_create_vapid_keys(con=None) -> Tuple[ec.EllipticCurvePrivateKey, str, str]:
    """Load VAPID keys from env, DB system_metrics, or data/vapid_keys.json, generating if absent."""
    global _CACHED_KEYS
    with _VAPID_LOCK:
        if _CACHED_KEYS is not None:
            return _CACHED_KEYS

        env_pub = os.environ.get("VAPID_PUBLIC_KEY", "").strip()
        env_priv = os.environ.get("VAPID_PRIVATE_KEY", "").strip()
        default_subj = "https://aetheria-v26.onrender.com"
        subject = os.environ.get("VAPID_SUBJECT", default_subj).strip() or default_subj
        if subject.endswith(".local"):
            subject = default_subj

        if env_pub and env_priv:
            if "BEGIN" in env_priv:
                priv_key = serialization.load_pem_private_key(env_priv.encode("utf-8"), password=None)
            else:
                priv_int = int.from_bytes(_b64url_decode(env_priv), "big")
                priv_key = ec.derive_private_key(priv_int, ec.SECP256R1())
            _CACHED_KEYS = (priv_key, env_pub, subject)
            return _CACHED_KEYS

        # Try DB system_metrics first (survives ephemeral cloud restarts like Render)
        if con is not None:
            try:
                r_pub = con.execute("SELECT value FROM system_metrics WHERE key='vapid_public_key'").fetchone()
                r_priv = con.execute("SELECT value FROM system_metrics WHERE key='vapid_private_key'").fetchone()
                if r_pub and r_priv and r_pub[0] and r_priv[0]:
                    priv_int = int.from_bytes(_b64url_decode(str(r_priv[0])), "big")
                    priv_key = ec.derive_private_key(priv_int, ec.SECP256R1())
                    _CACHED_KEYS = (priv_key, str(r_pub[0]), subject)
                    return _CACHED_KEYS
            except Exception:
                try:
                    con.rollback()
                except Exception:
                    pass

        if VAPID_KEY_FILE.exists():
            try:
                saved = json.loads(VAPID_KEY_FILE.read_text(encoding="utf-8"))
                priv_int = int.from_bytes(_b64url_decode(saved["private_key"]), "big")
                priv_key = ec.derive_private_key(priv_int, ec.SECP256R1())
                if con is not None:
                    _persist_vapid_to_db(con, saved["public_key"], saved["private_key"])
                _CACHED_KEYS = (priv_key, saved["public_key"], subject)
                return _CACHED_KEYS
            except Exception:
                pass

        priv_key = ec.generate_private_key(ec.SECP256R1())
        pub_bytes = priv_key.public_key().public_bytes(
            serialization.Encoding.X962,
            serialization.PublicFormat.UncompressedPoint,
        )
        priv_bytes = priv_key.private_numbers().private_value.to_bytes(32, "big")
        pub_b64 = _b64url_encode(pub_bytes)
        priv_b64 = _b64url_encode(priv_bytes)

        if con is not None:
            _persist_vapid_to_db(con, pub_b64, priv_b64)
        try:
            VAPID_KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
            VAPID_KEY_FILE.write_text(
                json.dumps({"public_key": pub_b64, "private_key": priv_b64}, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

        _CACHED_KEYS = (priv_key, pub_b64, subject)
        return _CACHED_KEYS


def _persist_vapid_to_db(con, pub_b64: str, priv_b64: str) -> None:
    now_ts = time.time()
    for k, v in (("vapid_public_key", pub_b64), ("vapid_private_key", priv_b64)):
        try:
            con.execute(
                "INSERT INTO system_metrics(key,value,updated_at) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (k, v, now_ts),
            )
        except Exception:
            try:
                con.rollback()
            except Exception:
                pass


def detect_platform(user_agent: str = "", endpoint: str = "") -> str:
    ua = (user_agent or "").lower()
    ep = (endpoint or "").lower()
    if "iphone" in ua or "ipad" in ua or "ipod" in ua or "web.push.apple.com" in ep:
        return "ios"
    if "android" in ua:
        return "android"
    return "desktop"


def device_label_from_ua(user_agent: str = "", platform: str = "") -> str:
    ua = user_agent or ""
    p = platform or detect_platform(ua)
    if p == "ios":
        if "iPad" in ua:
            return "iPad Home Screen PWA"
        return "iPhone Home Screen PWA"
    if p == "android":
        return "Android Browser / PWA"
    if "Edg/" in ua:
        return "Desktop Edge"
    if "Chrome/" in ua:
        return "Desktop Chrome"
    if "Firefox/" in ua:
        return "Desktop Firefox"
    if "Safari/" in ua:
        return "Desktop Safari"
    return "Web Browser"


def get_vapid_public_key() -> str:
    _, pub_b64, _ = _load_or_create_vapid_keys()
    return pub_b64


def init_push_tables(con) -> None:
    """Create push_subscriptions and push_dispatch_log tables if missing."""
    con.execute("""
        CREATE TABLE IF NOT EXISTS push_subscriptions(
            endpoint TEXT PRIMARY KEY,
            session TEXT,
            p256dh TEXT NOT NULL,
            auth TEXT NOT NULL,
            topics TEXT NOT NULL DEFAULT '[]',
            frequency TEXT NOT NULL DEFAULT 'frequent',
            topic_prefs TEXT NOT NULL DEFAULT '{}',
            user_agent TEXT DEFAULT '',
            created_at REAL,
            updated_at REAL,
            last_notified_at REAL DEFAULT 0
        )
    """)
    is_pg = bool(getattr(con, "is_postgres", False))
    extra_cols = (
        ("frequency", "TEXT NOT NULL DEFAULT 'frequent'"),
        ("topic_prefs", "TEXT NOT NULL DEFAULT '{}'"),
        ("device_id", "TEXT DEFAULT ''"),
        ("platform", "TEXT DEFAULT 'desktop'"),
        ("device_label", "TEXT DEFAULT ''"),
        ("last_dispatch_at", "REAL DEFAULT 0"),
        ("last_dispatch_status", "INTEGER DEFAULT 0"),
        ("last_dispatch_detail", "TEXT DEFAULT ''"),
        ("expired", "INTEGER DEFAULT 0"),
    )
    for col, ddl in extra_cols:
        try:
            if is_pg:
                con.execute(f"ALTER TABLE push_subscriptions ADD COLUMN IF NOT EXISTS {col} {ddl}")
            else:
                con.execute(f"ALTER TABLE push_subscriptions ADD COLUMN {col} {ddl}")
        except Exception:
            try:
                con.rollback()
            except Exception:
                pass
    _load_or_create_vapid_keys(con)
    con.execute("CREATE INDEX IF NOT EXISTS idx_push_sub_session ON push_subscriptions(session)")
    con.execute("""
        CREATE TABLE IF NOT EXISTS push_dispatch_log(
            endpoint TEXT NOT NULL,
            event_id TEXT NOT NULL,
            sent_at REAL,
            PRIMARY KEY(endpoint, event_id)
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS push_outbox(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            endpoint TEXT NOT NULL,
            event_id TEXT NOT NULL,
            topic TEXT NOT NULL DEFAULT 'Breaking',
            payload_json TEXT NOT NULL,
            idempotency_key TEXT UNIQUE NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            attempts INTEGER NOT NULL DEFAULT 0,
            next_retry_at REAL NOT NULL DEFAULT 0,
            http_status INTEGER DEFAULT 0,
            last_error TEXT DEFAULT '',
            created_at REAL,
            updated_at REAL
        )
    """)
    con.execute("CREATE INDEX IF NOT EXISTS idx_push_outbox_status ON push_outbox(status, next_retry_at)")
    con.execute("""
        CREATE TABLE IF NOT EXISTS push_delivery_telemetry(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id TEXT DEFAULT '',
            endpoint TEXT DEFAULT '',
            stage TEXT NOT NULL,
            created_at REAL
        )
    """)


def normalize_topics(topics: Any) -> List[str]:
    if not isinstance(topics, list):
        return []
    seen = set()
    cleaned: List[str] = []
    for t in topics:
        s = str(t or "").strip()
        if not s or len(s) > 48:
            continue
        key = s.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(s)
    return cleaned[:20]


def normalize_frequency(freq: Any) -> str:
    f = str(freq or "frequent").strip().lower()
    return f if f in ("frequent", "moderate", "less") else "frequent"


def normalize_topic_prefs(prefs: Any) -> Dict[str, Any]:
    if not isinstance(prefs, dict):
        return {}
    out: Dict[str, Any] = {}
    for k, v in list(prefs.items())[:25]:
        name = str(k or "").strip()[:48]
        if not name or not isinstance(v, dict):
            continue
        if name == "__quiet_hours":
            out[name] = {
                "enabled": bool(v.get("enabled", False)),
                "start": str(v.get("start") or "22:00")[:5],
                "end": str(v.get("end") or "07:00")[:5],
            }
            continue
        freq = str(v.get("frequency") or "inherit").strip().lower()
        if freq not in ("inherit", "frequent", "moderate", "less"):
            freq = "inherit"
        types = [str(t).strip().lower()[:24] for t in (v.get("types") or []) if str(t).strip()][:8]
        out[name] = {"enabled": bool(v.get("enabled", True)), "frequency": freq, "types": types}
    return out


def _in_quiet_hours(qh: Any, now_ts: Optional[float] = None) -> bool:
    if not isinstance(qh, dict) or not qh.get("enabled"):
        return False
    try:
        sh, sm = [int(x) for x in str(qh.get("start") or "22:00").split(":")]
        eh, em = [int(x) for x in str(qh.get("end") or "07:00").split(":")]
        lt = time.localtime(now_ts or time.time())
        cur = lt.tm_hour * 60 + lt.tm_min
        start_m = sh * 60 + sm
        end_m = eh * 60 + em
        return (start_m <= cur < end_m) if start_m <= end_m else (cur >= start_m or cur < end_m)
    except Exception:
        return False


def save_subscription(
    con,
    session: str,
    subscription: Dict[str, Any],
    topics: Optional[List[str]] = None,
    user_agent: str = "",
    frequency: str = "frequent",
    topic_prefs: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    endpoint = str(subscription.get("endpoint") or "").strip()
    keys = subscription.get("keys") or {}
    p256dh = str(keys.get("p256dh") or "").strip()
    auth = str(keys.get("auth") or "").strip()

    if not endpoint or not endpoint.startswith("https://") or not p256dh or not auth:
        raise ValueError("Valid HTTPS push subscription with p256dh and auth keys is required")

    now_ts = time.time()
    norm_topics = normalize_topics(topics if topics is not None else [])
    topics_json = json.dumps(norm_topics, ensure_ascii=False)
    norm_freq = normalize_frequency(frequency)
    norm_prefs = normalize_topic_prefs(topic_prefs or {})
    prefs_json = json.dumps(norm_prefs, ensure_ascii=False)

    existing = con.execute(
        "SELECT topics, frequency, topic_prefs FROM push_subscriptions WHERE endpoint=?",
        (endpoint,),
    ).fetchone()

    if existing and topics is None:
        try:
            norm_topics = normalize_topics(json.loads(existing["topics"] or "[]"))
            topics_json = json.dumps(norm_topics, ensure_ascii=False)
        except Exception:
            pass

    device_id = hashlib.sha256(endpoint.encode("utf-8")).hexdigest()[:12]
    platform = detect_platform(user_agent, endpoint)
    device_label = device_label_from_ua(user_agent, platform)

    if existing:
        con.execute(
            """UPDATE push_subscriptions
               SET session=?, p256dh=?, auth=?, topics=?, frequency=?, topic_prefs=?, user_agent=?, device_id=?, platform=?, device_label=?, expired=0, updated_at=?
               WHERE endpoint=?""",
            (session, p256dh, auth, topics_json, norm_freq, prefs_json, user_agent[:240], device_id, platform, device_label, now_ts, endpoint),
        )
    else:
        con.execute(
            """INSERT INTO push_subscriptions(endpoint, session, p256dh, auth, topics, frequency, topic_prefs, user_agent, device_id, platform, device_label, expired, created_at, updated_at, last_notified_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,0,?,?,0)""",
            (endpoint, session, p256dh, auth, topics_json, norm_freq, prefs_json, user_agent[:240], device_id, platform, device_label, now_ts, now_ts),
        )
    con.commit()
    return {
        "ok": True,
        "endpoint": endpoint,
        "deviceId": device_id,
        "platform": platform,
        "deviceLabel": device_label,
        "subscribedTopics": norm_topics,
        "frequency": norm_freq,
        "topicPrefs": norm_prefs,
    }


def record_dispatch_result(con, endpoint: str, ok: bool, status: int, detail: str) -> None:
    if not endpoint:
        return
    now_ts = time.time()
    is_expired = 1 if status in (404, 410) else 0
    con.execute(
        """UPDATE push_subscriptions
           SET last_dispatch_at=?, last_dispatch_status=?, last_dispatch_detail=?, expired=?,
               last_notified_at=CASE WHEN ?=1 THEN ? ELSE last_notified_at END
           WHERE endpoint=?""",
        (now_ts, int(status or 0), str(detail or "")[:180], is_expired, 1 if ok else 0, now_ts, endpoint),
    )
    con.commit()


def list_session_devices(con, session: str) -> List[Dict[str, Any]]:
    if not session:
        return []
    rows = con.execute(
        """SELECT endpoint, device_id, platform, device_label, topics, frequency, created_at, updated_at,
                  last_dispatch_at, last_dispatch_status, last_dispatch_detail, expired
           FROM push_subscriptions WHERE session=? ORDER BY updated_at DESC""",
        (session,),
    ).fetchall()
    out: List[Dict[str, Any]] = []
    for r in rows:
        ep = str(r["endpoint"] or "")
        did = str(r["device_id"] or "") or hashlib.sha256(ep.encode("utf-8")).hexdigest()[:12]
        try:
            tops = normalize_topics(json.loads(r["topics"] or "[]"))
        except Exception:
            tops = []
        out.append({
            "deviceId": did,
            "platform": r["platform"] or detect_platform("", ep),
            "deviceLabel": r["device_label"] or "Registered Device",
            "subscribedTopics": tops,
            "frequency": r["frequency"] or "frequent",
            "createdAt": r["created_at"],
            "updatedAt": r["updated_at"],
            "lastDispatchAt": r["last_dispatch_at"] or 0,
            "lastDispatchStatus": int(r["last_dispatch_status"] or 0),
            "lastDispatchDetail": r["last_dispatch_detail"] or "",
            "expired": bool(r["expired"]),
        })
    return out


def delete_device_by_id(con, session: str, device_id: str) -> int:
    if not session or not device_id:
        return 0
    rows = con.execute("SELECT endpoint, device_id FROM push_subscriptions WHERE session=?", (session,)).fetchall()
    removed = 0
    for r in rows:
        ep = str(r["endpoint"] or "")
        did = str(r["device_id"] or "") or hashlib.sha256(ep.encode("utf-8")).hexdigest()[:12]
        if did == device_id:
            removed += delete_subscription(con, endpoint=ep)
    return removed


def update_subscription_topics(
    con,
    session: str,
    topics: List[str],
    endpoint: str = "",
    frequency: Optional[str] = None,
    topic_prefs: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    norm_topics = normalize_topics(topics)
    topics_json = json.dumps(norm_topics, ensure_ascii=False)
    now_ts = time.time()
    extra_sets = []
    extra_vals: List[Any] = []
    if frequency is not None:
        extra_sets.append("frequency=?")
        extra_vals.append(normalize_frequency(frequency))
    if topic_prefs is not None:
        extra_sets.append("topic_prefs=?")
        extra_vals.append(json.dumps(normalize_topic_prefs(topic_prefs), ensure_ascii=False))
    extra_sql = (", " + ", ".join(extra_sets)) if extra_sets else ""

    if endpoint:
        con.execute(
            f"UPDATE push_subscriptions SET topics=?, session=?, updated_at=?{extra_sql} WHERE endpoint=?",
            (topics_json, session, now_ts, *extra_vals, endpoint),
        )
    elif session:
        con.execute(
            f"UPDATE push_subscriptions SET topics=?, updated_at=?{extra_sql} WHERE session=?",
            (topics_json, now_ts, *extra_vals, session),
        )
    con.commit()
    return {"ok": True, "subscribedTopics": norm_topics}


def get_subscription_topics(con, session: str, endpoint: str = "") -> List[str]:
    row = None
    if endpoint:
        row = con.execute("SELECT topics FROM push_subscriptions WHERE endpoint=?", (endpoint,)).fetchone()
    if not row and session:
        row = con.execute(
            "SELECT topics FROM push_subscriptions WHERE session=? ORDER BY updated_at DESC LIMIT 1",
            (session,),
        ).fetchone()
    if not row:
        return []
    try:
        return normalize_topics(json.loads(row["topics"] or "[]"))
    except Exception:
        return []


def delete_subscription(con, endpoint: str = "", session: str = "") -> int:
    if endpoint:
        cur = con.execute("DELETE FROM push_subscriptions WHERE endpoint=?", (endpoint,))
        con.execute("DELETE FROM push_dispatch_log WHERE endpoint=?", (endpoint,))
    elif session:
        rows = con.execute("SELECT endpoint FROM push_subscriptions WHERE session=?", (session,)).fetchall()
        for r in rows:
            con.execute("DELETE FROM push_dispatch_log WHERE endpoint=?", (r["endpoint"],))
        cur = con.execute("DELETE FROM push_subscriptions WHERE session=?", (session,))
    else:
        return 0
    con.commit()
    return cur.rowcount or 0


def _build_vapid_jwt(endpoint: str, priv_key: ec.EllipticCurvePrivateKey, subject: str) -> str:
    parsed = urllib.parse.urlsplit(endpoint)
    aud = f"{parsed.scheme}://{parsed.netloc}"
    header = _b64url_encode(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode("utf-8"))
    claims = _b64url_encode(
        json.dumps({"aud": aud, "exp": int(time.time()) + 43200, "sub": subject}, separators=(",", ":")).encode("utf-8")
    )
    signing_input = f"{header}.{claims}".encode("ascii")
    der_sig = priv_key.sign(signing_input, ec.ECDSA(hashes.SHA256()))

    # Convert DER-encoded (r, s) to raw 64-byte IEEE P1363 format for JWS ES256
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

    r, s = decode_dss_signature(der_sig)
    raw_sig = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    return f"{header}.{claims}.{_b64url_encode(raw_sig)}"


def _encrypt_aes128gcm(payload_bytes: bytes, p256dh_b64: str, auth_b64: str) -> bytes:
    """Encrypt push payload using RFC 8291 (aes128gcm)."""
    ua_pub_bytes = _b64url_decode(p256dh_b64)
    auth_secret = _b64url_decode(auth_b64)

    ua_pub_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub_bytes)
    as_priv_key = ec.generate_private_key(ec.SECP256R1())
    as_pub_bytes = as_priv_key.public_key().public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )

    shared_secret = as_priv_key.exchange(ec.ECDH(), ua_pub_key)
    salt = os.urandom(16)

    # RFC 8291 Section 3.3: IKM = HKDF-Extract(auth_secret, shared_secret) -> Expand("WebPush: info\0" || ua_pub || as_pub, 32)
    key_info = b"WebPush: info\x00" + ua_pub_bytes + as_pub_bytes
    ikm = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=auth_secret,
        info=key_info,
    ).derive(shared_secret)

    # RFC 8188 CEK & Nonce
    cek = HKDF(
        algorithm=hashes.SHA256(),
        length=16,
        salt=salt,
        info=b"Content-Encoding: aes128gcm\x00",
    ).derive(ikm)
    nonce = HKDF(
        algorithm=hashes.SHA256(),
        length=12,
        salt=salt,
        info=b"Content-Encoding: nonce\x00",
    ).derive(ikm)

    # Record plaintext + delimiter 0x02 (last record)
    padded_plaintext = payload_bytes + b"\x02"
    ciphertext = AESGCM(cek).encrypt(nonce, padded_plaintext, None)

    # Header: salt (16) || rs (4, uint32 BE) || idlen (1, uint8) || keyid (65)
    rs = 4096
    header = salt + struct.pack(">IB", rs, len(as_pub_bytes)) + as_pub_bytes
    return header + ciphertext


def send_web_push(
    subscription: Dict[str, Any],
    payload: Dict[str, Any],
    ttl: int = 3600,
    urgency: str = "high",
) -> Tuple[bool, int, str]:
    """Send a single Web Push notification. Returns (success, status_code, detail)."""
    priv_key, pub_b64, subject = _load_or_create_vapid_keys()
    endpoint = str(subscription.get("endpoint") or "")
    p256dh = str(subscription.get("p256dh") or subscription.get("keys", {}).get("p256dh") or "")
    auth = str(subscription.get("auth") or subscription.get("keys", {}).get("auth") or "")

    payload_bytes = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    encrypted = _encrypt_aes128gcm(payload_bytes, p256dh, auth)
    jwt_token = _build_vapid_jwt(endpoint, priv_key, subject)

    req = urllib.request.Request(
        endpoint,
        data=encrypted,
        method="POST",
        headers={
            "Authorization": f"vapid t={jwt_token}, k={pub_b64}",
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "TTL": str(ttl),
            "Urgency": urgency,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            return (200 <= resp.status < 300, resp.status, "sent")
    except urllib.error.HTTPError as exc:
        return (False, exc.code, exc.reason or str(exc))
    except Exception as exc:
        return (False, 0, str(exc))


def match_event_topics(event: Dict[str, Any], subscribed_topics: List[str]) -> Optional[str]:
    """Return the matching subscribed topic name if an event matches, else None."""
    if not subscribed_topics:
        return None
    sub_map = {t.lower(): t for t in subscribed_topics}

    candidates = []
    if event.get("topic"):
        candidates.append(str(event["topic"]))
    if event.get("category"):
        candidates.append(str(event["category"]))
    for c in event.get("categories") or []:
        candidates.append(str(c))

    # Map common aliases (e.g. Market <-> Markets, Geopolitics <-> Geopolitical)
    aliases = {
        "market": "markets",
        "markets": "market",
        "geopolitical": "geopolitics",
        "geopolitics": "geopolitical",
    }

    for cand in candidates:
        low = cand.strip().lower()
        if low in sub_map:
            return sub_map[low]
        alt = aliases.get(low)
        if alt and alt in sub_map:
            return sub_map[alt]

    # Election/voting keyword match when user tracks Elections
    if "elections" in sub_map:
        hay = (str(event.get("title") or "") + " " + str(event.get("description") or "")).lower()
        if any(w in hay for w in ("election", "elections", "voting", "vote count", "votes", "constituency", "polling", "ballot", "counting", "seat", "seats")):
            return sub_map["elections"]
    return None


def dispatch_topic_push_for_events(db_factory, db_lock, events: List[Dict[str, Any]], max_age_seconds: int = 1800) -> int:
    """
    Match fresh breaking/important events against subscribers' tracked topics
    and dispatch priority Web Push alerts without duplicating already-sent event_ids.
    """
    if not events:
        return 0
    now_ts = time.time()
    fresh_events = [
        ev for ev in events
        if ev.get("id") and (
            (now_ts - float(ev.get("last_seen") or ev.get("latest_published") or ev.get("published") or 0)) <= max_age_seconds
            or float(ev.get("urgency") or 0) >= 0.65
        )
    ][:25]
    if not fresh_events:
        return 0

    with db_lock:
        con = db_factory()
        try:
            subs = con.execute("SELECT endpoint, p256dh, auth, topics, frequency, topic_prefs, last_notified_at FROM push_subscriptions").fetchall()
        finally:
            con.close()

    if not subs:
        return 0

    freq_cooldowns = {"frequent": 0, "moderate": 300, "less": 3600}
    sent_count = 0
    expired_endpoints: List[str] = []
    dispatched_pairs: List[Tuple[str, str]] = []

    for sub in subs:
        endpoint = sub["endpoint"]
        try:
            topics = normalize_topics(json.loads(sub["topics"] or "[]"))
        except Exception:
            topics = []
        if not topics:
            continue

        global_freq = normalize_frequency(sub["frequency"] if "frequency" in sub.keys() else "frequent")
        try:
            tprefs = normalize_topic_prefs(json.loads(sub["topic_prefs"] or "{}")) if "topic_prefs" in sub.keys() else {}
        except Exception:
            tprefs = {}
        last_sent = float(sub["last_notified_at"] or 0)

        # Check already-sent event_ids and timestamps for material-update re-notification
        with db_lock:
            con = db_factory()
            try:
                sent_rows = con.execute(
                    "SELECT event_id, sent_at FROM push_dispatch_log WHERE endpoint=?",
                    (endpoint,),
                ).fetchall()
                already_sent = {str(r["event_id"]): float(r["sent_at"] or 0) for r in sent_rows}
            finally:
                con.close()

        in_quiet = _in_quiet_hours(tprefs.get("__quiet_hours"), now_ts)
        for ev in fresh_events:
            eid = str(ev["id"])
            last_chg = float(ev.get("last_change") or 0)
            prev_sent_at = already_sent.get(eid)
            is_material_update = prev_sent_at is not None and last_chg > (prev_sent_at + 1800)
            if prev_sent_at is not None and not is_material_update:
                continue
            matched_topic = match_event_topics(ev, topics)
            if not matched_topic:
                continue
            if in_quiet and float(ev.get("urgency") or 0) < 0.75:
                continue
            tp = tprefs.get(matched_topic) or {}
            if tp.get("enabled") is False:
                continue
            eff_freq = tp.get("frequency") if tp.get("frequency") in ("frequent", "moderate", "less") else global_freq
            if (now_ts - last_sent) < freq_cooldowns.get(eff_freq, 0):
                continue

            title_prefix = "UPDATE · " if is_material_update else ""
            payload = {
                "title": f"{title_prefix}Aetheria · {matched_topic}",
                "body": str(ev.get("title") or "Developing story in your tracked topic."),
                "icon": "/icon-192.png",
                "badge": "/icon-192.png",
                "tag": f"aetheria-{matched_topic.lower()}-{eid}",
                "data": {
                    "url": f"/#Home?event={urllib.parse.quote(eid)}",
                    "topic": matched_topic,
                    "event_id": eid,
                },
            }
            ok, status, detail = send_web_push(
                {"endpoint": endpoint, "p256dh": sub["p256dh"], "auth": sub["auth"]},
                payload,
            )
            if ok:
                sent_count += 1
                dispatched_pairs.append((endpoint, eid, status, detail))
                break  # Rate-limit to 1 priority alert per subscriber per snapshot cycle
            elif status in (404, 410):
                expired_endpoints.append((endpoint, status, detail))
                break
            else:
                dispatched_pairs.append((endpoint, "", status, detail))

    if expired_endpoints or dispatched_pairs:
        with db_lock:
            con = db_factory()
            try:
                for ep, st, det in expired_endpoints:
                    record_dispatch_result(con, ep, False, st, det)
                    delete_subscription(con, endpoint=ep)
                for ep, eid, st, det in dispatched_pairs:
                    if eid:
                        con.execute(
                            "INSERT INTO push_dispatch_log(endpoint, event_id, sent_at) VALUES(?,?,?) ON CONFLICT(endpoint, event_id) DO UPDATE SET sent_at=excluded.sent_at",
                            (ep, eid, now_ts),
                        )
                        record_dispatch_result(con, ep, True, st, det)
                    else:
                        record_dispatch_result(con, ep, False, st, det)
                con.commit()
            finally:
                con.close()

    return sent_count


def record_delivery_telemetry(con, event_id: str, stage: str, endpoint: str = "") -> None:
    allowed = {
        "permission_granted", "subscription_saved", "job_created",
        "dispatcher_attempted", "provider_accepted", "provider_rejected",
        "sw_received", "notification_shown", "notification_clicked", "story_opened",
    }
    st = str(stage or "").strip().lower()
    if st not in allowed:
        return
    con.execute(
        "INSERT INTO push_delivery_telemetry(event_id, endpoint, stage, created_at) VALUES(?,?,?,?)",
        (str(event_id or "")[:120], str(endpoint or "")[:240], st, time.time()),
    )


def enqueue_push_outbox(con, endpoint: str, event_id: str, topic: str, payload: Dict[str, Any], idempotency_key: str) -> bool:
    now_ts = time.time()
    try:
        con.execute(
            """INSERT INTO push_outbox(endpoint, event_id, topic, payload_json, idempotency_key, status, attempts, next_retry_at, created_at, updated_at)
               VALUES(?,?,?,?,?,'pending',0,?,?,?) ON CONFLICT(idempotency_key) DO NOTHING""",
            (endpoint, str(event_id), str(topic), json.dumps(payload, ensure_ascii=False), str(idempotency_key), now_ts, now_ts, now_ts),
        )
        record_delivery_telemetry(con, event_id, "job_created", endpoint)
        return True
    except Exception:
        return False


def process_push_outbox(db_factory, db_lock, max_batch: int = 20) -> int:
    now_ts = time.time()
    claimed: List[Dict[str, Any]] = []
    with db_lock:
        con = db_factory()
        try:
            rows = con.execute(
                """SELECT o.id, o.endpoint, o.event_id, o.topic, o.payload_json, o.attempts,
                          s.p256dh, s.auth
                   FROM push_outbox o
                   JOIN push_subscriptions s ON s.endpoint = o.endpoint
                   WHERE o.status IN ('pending', 'retry') AND o.next_retry_at <= ?
                   ORDER BY o.created_at ASC LIMIT ?""",
                (now_ts, max(1, int(max_batch))),
            ).fetchall()
            for r in rows:
                cur = con.execute(
                    "UPDATE push_outbox SET status='processing', updated_at=? WHERE id=? AND status IN ('pending','retry')",
                    (now_ts, r["id"]),
                )
                if getattr(cur, "rowcount", 1) > 0:
                    claimed.append(dict(r))
            con.commit()
        finally:
            con.close()

    delivered = 0
    for job in claimed:
        ep = job["endpoint"]
        eid = job["event_id"]
        try:
            payload = json.loads(job["payload_json"])
        except Exception:
            payload = {"title": "Aetheria Intelligence", "body": "New update available."}

        ok, status, detail = send_web_push(
            {"endpoint": ep, "p256dh": job["p256dh"], "auth": job["auth"]},
            payload,
        )
        attempts = int(job.get("attempts") or 0) + 1
        with db_lock:
            con = db_factory()
            try:
                record_delivery_telemetry(con, eid, "dispatcher_attempted", ep)
                if ok:
                    delivered += 1
                    con.execute(
                        "UPDATE push_outbox SET status='accepted', attempts=?, http_status=?, last_error='', updated_at=? WHERE id=?",
                        (attempts, status, time.time(), job["id"]),
                    )
                    record_delivery_telemetry(con, eid, "provider_accepted", ep)
                    record_dispatch_result(con, ep, True, status, detail)
                elif status in (404, 410):
                    con.execute(
                        "UPDATE push_outbox SET status='expired', attempts=?, http_status=?, last_error=?, updated_at=? WHERE id=?",
                        (attempts, status, detail[:240], time.time(), job["id"]),
                    )
                    record_delivery_telemetry(con, eid, "provider_rejected", ep)
                    delete_subscription(con, endpoint=ep)
                else:
                    next_status = "failed" if attempts >= 3 else "retry"
                    backoff = 60 * (2 ** min(attempts, 4))
                    con.execute(
                        "UPDATE push_outbox SET status=?, attempts=?, next_retry_at=?, http_status=?, last_error=?, updated_at=? WHERE id=?",
                        (next_status, attempts, time.time() + backoff, status, detail[:240], time.time(), job["id"]),
                    )
                    record_delivery_telemetry(con, eid, "provider_rejected", ep)
                    record_dispatch_result(con, ep, False, status, detail)
                con.commit()
            finally:
                con.close()
    return delivered
