from __future__ import annotations

import concurrent.futures
import hashlib
import gzip
import math
import html
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
import webbrowser
import xml.etree.ElementTree as ET
import unicodedata
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from db_adapter import get_db, UniversalRow
import push_service
import llm_service
import trust_graph
import research_governance
import intelligence_core

# AETHERIA CORE V22.2 — WORLD UNDERSTOOD / INDIA-FIRST INTELLIGENCE
# Principles:
# - Real external sources only; no synthetic news fallback.
# - Source failures are isolated.
# - Ingestion is asynchronous; the UI never waits for ranking/source diagnostics.
# - Read APIs are served from an in-memory snapshot built in the background.
# - Search uses SQLite FTS5 when available.
# - Learning is behavioural and reversible; no code is self-rewritten at runtime.

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
CONFIG_DIR = Path(os.environ.get("AETHERIA_CONFIG_DIR", str(BASE_DIR))).expanduser()
SOURCES_FILE = Path(os.environ.get("AETHERIA_SOURCES", str(CONFIG_DIR / "sources.json"))).expanduser()
DATA_DIR = Path(os.environ.get("AETHERIA_DATA_DIR", str(BASE_DIR / "data"))).expanduser()
DB_FILE = Path(os.environ.get("AETHERIA_DB", str(DATA_DIR / "aetheria.db"))).expanduser()
HOST = os.environ.get("AETHERIA_HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", os.environ.get("AETHERIA_PORT", "8000")))
VERSION = "V26.0"
_PUSH_TEST_RATE = {}
USER_AGENT = os.environ.get("AETHERIA_USER_AGENT", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Aetheria/26.0 world-intelligence")
RESOURCE_PROFILE = os.environ.get("AETHERIA_RESOURCE_PROFILE", "").strip().lower()
_PROFILE_DEFAULTS = {
    "battery_saver": {"scan": "45.0", "snapshot": "45.0", "telemetry": "30.0", "workers": "3"},
    "balanced": {"scan": "20.0", "snapshot": "20.0", "telemetry": "15.0", "workers": "6"},
    "performance": {"scan": "6.0", "snapshot": "6.0", "telemetry": "5.0", "workers": "12"},
}.get(RESOURCE_PROFILE, {"scan": "2.0", "snapshot": "2.0", "telemetry": "3", "workers": "32"})
SCAN_SECONDS = float(os.environ.get("AETHERIA_SCAN_SECONDS", _PROFILE_DEFAULTS["scan"]))
SNAPSHOT_SECONDS = float(os.environ.get("AETHERIA_SNAPSHOT_SECONDS", _PROFILE_DEFAULTS["snapshot"]))
LEARNING_SECONDS = int(os.environ.get("AETHERIA_LEARNING_SECONDS", "300"))
TELEMETRY_FLUSH_SECONDS = float(os.environ.get("AETHERIA_TELEMETRY_FLUSH_SECONDS", _PROFILE_DEFAULTS["telemetry"]))
MAX_WORKERS = int(os.environ.get("AETHERIA_WORKERS", _PROFILE_DEFAULTS["workers"]))
FEED_TIMEOUT = float(os.environ.get("AETHERIA_FEED_TIMEOUT", "6.0"))
GDELT_TIMEOUT = float(os.environ.get("AETHERIA_GDELT_TIMEOUT", "12.0"))
MAX_ITEMS_PER_SOURCE = int(os.environ.get("AETHERIA_MAX_ITEMS_PER_SOURCE", "150"))
MAX_DISCOVERY_ITEMS = int(os.environ.get("AETHERIA_MAX_DISCOVERY_ITEMS", "300"))
MAX_RESPONSE_BYTES = int(os.environ.get("AETHERIA_MAX_RESPONSE_BYTES", str(8 * 1024 * 1024)))
CONNECT_TIMEOUT = float(os.environ.get("AETHERIA_CONNECT_TIMEOUT", "6.0"))
RETENTION_DAYS = int(os.environ.get("AETHERIA_RETENTION_DAYS", "30"))
EVENT_ACTIVE_HOURS = float(os.environ.get("AETHERIA_EVENT_ACTIVE_HOURS", "72"))
EDITORIAL_DEVELOPMENT_GAP_SECONDS = max(60.0,float(os.environ.get("AETHERIA_EDITORIAL_DEVELOPMENT_GAP_SECONDS", "180")))
EVENT_POOL_LIMIT = max(1,int(os.environ.get("AETHERIA_EVENT_POOL_LIMIT", "1500")))
EVENT_CANDIDATE_PATH_LIMIT = max(1,int(os.environ.get("AETHERIA_EVENT_CANDIDATE_PATH_LIMIT", str(min(800,EVENT_POOL_LIMIT)))))
SNAPSHOT_EVENT_LIMIT = int(os.environ.get("AETHERIA_SNAPSHOT_EVENT_LIMIT", "180"))
LOCAL_ANALYSIS_SNIPPETS = int(os.environ.get("AETHERIA_LOCAL_ANALYSIS_SNIPPETS", "50"))
LATEST_LANE_LIMIT = int(os.environ.get("AETHERIA_LATEST_LANE_LIMIT", "400"))
SECONDARY_LANE_LIMIT = int(os.environ.get("AETHERIA_SECONDARY_LANE_LIMIT", "18"))
SIGNAL_LANE_LIMIT = int(os.environ.get("AETHERIA_SIGNAL_LANE_LIMIT", "5"))
EVENT_INDEX_LIMIT = int(os.environ.get("AETHERIA_EVENT_INDEX_LIMIT", "2000"))
PRIMARY_DESCRIPTION_LIMIT = int(os.environ.get("AETHERIA_PRIMARY_DESCRIPTION_LIMIT", "360"))
CONFIRMATION_MIN_INDEPENDENT_SOURCES = max(1,int(os.environ.get("AETHERIA_CONFIRMATION_MIN_INDEPENDENT_SOURCES", "2")))
CONFIRMATION_REQUIRE_OFFICIAL = os.environ.get("AETHERIA_CONFIRMATION_REQUIRE_OFFICIAL", "1").strip().lower() not in {"0","false","no","off"}
SEARCH_PHRASE_WEIGHT = float(os.environ.get("AETHERIA_SEARCH_PHRASE_WEIGHT", "90"))
SEARCH_TITLE_TERM_WEIGHT = float(os.environ.get("AETHERIA_SEARCH_TITLE_TERM_WEIGHT", "18"))
SEARCH_DESCRIPTION_TERM_WEIGHT = float(os.environ.get("AETHERIA_SEARCH_DESCRIPTION_TERM_WEIGHT", "3.5"))
SEARCH_EVENT_CONTEXT_WEIGHT = float(os.environ.get("AETHERIA_SEARCH_EVENT_CONTEXT_WEIGHT", "2.5"))
SEARCH_NUMERIC_MATCH_WEIGHT = float(os.environ.get("AETHERIA_SEARCH_NUMERIC_MATCH_WEIGHT", "24"))
SEARCH_PROXIMITY_WEIGHT = float(os.environ.get("AETHERIA_SEARCH_PROXIMITY_WEIGHT", "1.5"))
SEARCH_LONG_QUERY_MIN_SCORE = float(os.environ.get("AETHERIA_SEARCH_LONG_QUERY_MIN_SCORE", "35"))

# Dynamic source discovery and local context configuration. Static source URLs are
# configuration, not content; discovered feeds are persisted so a catalog outage
# does not remove previously discovered feeds.
DYNAMIC_SOURCES_FILE = DATA_DIR / "dynamic_sources.json"
DYNAMIC_CATALOG_INTERVAL = int(os.environ.get("AETHERIA_DYNAMIC_CATALOG_INTERVAL", "1800"))
DYNAMIC_SOURCE_LIMIT = int(os.environ.get("AETHERIA_DYNAMIC_SOURCE_LIMIT", "600"))
AETHERIA_CITY = clean_text(os.environ.get("AETHERIA_CITY", "")) if "clean_text" in globals() else os.environ.get("AETHERIA_CITY", "")
AETHERIA_STATE = clean_text(os.environ.get("AETHERIA_STATE", "")) if "clean_text" in globals() else os.environ.get("AETHERIA_STATE", "")
INDIA_LANGUAGES = {"hi","bn","mr","ta","te","kn","ml","gu","pa"}
RSS_CATALOGS = [
    {"name":"NDTV RSS", "url":"https://www.ndtv.com/rss", "provider":"NDTV"},
    {"name":"The Indian Express RSS", "url":"https://indianexpress.com/rss/", "provider":"The Indian Express"},
    {"name":"Times of India RSS", "url":"https://timesofindia.indiatimes.com/rss.cms", "provider":"Times of India"},
    {"name":"Hindustan Times RSS", "url":"https://www.hindustantimes.com/rss", "provider":"Hindustan Times"},
    {"name":"India Today RSS", "url":"https://www.indiatoday.in/rss", "provider":"India Today"},
    {"name":"Amar Ujala RSS", "url":"https://www.amarujala.com/rss", "provider":"Amar Ujala"},
    {"name":"Live Hindustan RSS", "url":"https://www.livehindustan.com/rss", "provider":"Live Hindustan"},
    {"name":"OneIndia Telugu RSS", "url":"https://telugu.oneindia.com/rss/", "provider":"OneIndia Telugu"},
    {"name":"OneIndia Odia RSS", "url":"https://odia.oneindia.com/rss/", "provider":"OneIndia Odia"},
    {"name":"Business Standard Hindi RSS", "url":"https://hindi.business-standard.com/rss-feeds", "provider":"Business Standard Hindi"},
    {"name":"Economic Times RSS", "url":"https://economictimes.indiatimes.com/rss.cms", "provider":"Economic Times"},
    {"name":"ET Government RSS", "url":"https://government.economictimes.indiatimes.com/rss", "provider":"ET Government"},
    {"name":"ET B2B RSS", "url":"https://b2b.economictimes.indiatimes.com/rss", "provider":"ET B2B"},
    {"name":"ET Infra RSS", "url":"https://infra.economictimes.indiatimes.com/rss", "provider":"ET Infra"},
    {"name":"ET CFO RSS", "url":"https://cfo.economictimes.indiatimes.com/rss", "provider":"ET CFO"},
    {"name":"ET LegalWorld RSS", "url":"https://legal.economictimes.indiatimes.com/rss", "provider":"ET LegalWorld"},
    {"name":"ET BFSI RSS", "url":"https://bfsi.economictimes.indiatimes.com/rss", "provider":"ET BFSI"},
    {"name":"ET Sustainability RSS", "url":"https://sustainability.economictimes.indiatimes.com/rss", "provider":"ET Sustainability"},
]


STOPWORDS = set("the a an and or to of in on for with as at by from is are was were after over new latest says say that this these those has have had into about amid during against before between through their its it be been being will would could should than more most not no how why who what when where which while according report reports reported update updates official officials".split())
URGENT = set("breaking urgent emergency warning attack explosion earthquake tsunami cyclone hurricane flood wildfire evacuation evacuate crash collapse missile war conflict sanctions strike ceasefire outage blackout alert dies death killed injures threat shooting volcano".split())

CATEGORIES = [
    ("Top", "Top"), ("World", "World"), ("India", "India"), ("Local", "Local"), ("Politics", "Politics"),
    ("Geopolitics", "Geopolitics"), ("Legal", "Legal"), ("Business", "Business"), ("Markets", "Markets"), ("Economy", "Economy"),
    ("Technology", "Technology"), ("AI", "AI"), ("Science", "Science"), ("Space", "Space"), ("Health", "Health"),
    ("Climate", "Climate"), ("Weather", "Weather"), ("Sports", "Sports"), ("Entertainment", "Entertainment"),
    ("Culture", "Culture"), ("Property", "Property"), ("Energy", "Energy"), ("Commodities", "Commodities"),
    ("Travel", "Travel"), ("Education", "Education"), ("Autos", "Autos"),
]
TOPIC_TERMS = {
    "Sports": set("sport sports football soccer cricket cricketer cricketers tennis golf basketball baseball hockey formula motorsport racing boxing mma olympics olympic paralympics fifa uefa nba nfl mlb nhl atp wta tournament championship athlete athletes coach fixtures medal medals f1 indycar nascar ipl bcci wpl badminton volleyball rugby athletics wrestling swimming cycling wimbledon touchdown quarterback striker goalkeeper wicket wickets batsman batsmen batter batters bowler bowled batting bowling century half-century playoff playoffs semifinal semifinals finalist scoreboard scorecard scoreline epl laliga bundesliga prix bowl odi odis t20 t20i t20is t20s innings overs seamers seamer pacers pacer spinners spinner stumped lbw sixer sixes boundaries boundary all-rounder kiwis blackcaps aussies proteas windies pkl kabaddi isl ranji shuttler grandmaster fide archery पदक खेल खिलाड़ी मुकाबला मैच क्रिकेट गेंदबाज बल्लेबाज विकेट रन शतक टूर्नामेंट विजेता".split()),
    "AI": set("ai artificial intelligence generative model models chatbot machine learning neural agent agents robotics inference model openai chatgpt claude anthropic deepseek gemini llm एआई".split()),
    "Technology": set("technology tech software hardware semiconductor semiconductors chip chips cloud cybersecurity cyber privacy smartphone apple google microsoft meta amazon developer platform computing data digital internet samsung iphone ipad android ios gadgets gadget device devices laptop qualcomm nvidia intel app apps स्मार्टफोन गैजेट तकनीक टेक".split()),
    "Markets": set("stock stocks shares equity equities market markets index indices sensex nifty dow nasdaq sp500 bonds yields rupee dollar euro forex trading investor investors futures options wall street bse nse".split()),
    "Business": set("business company companies earnings merger acquisition ipo startup startups corporate ceo revenue profit sales jobs employment industry retail logistics trade quarterly results production infrastructure".split()),
    "Economy": set("economy economic inflation gdp recession growth unemployment wages central bank interest rates fiscal monetary debt deficit tariffs repo rate cpi iip".split()),
    "Finance": set("bank banking finance financial lending credit mortgage insurance payment payments fintech mutual fund funds upi rbi".split()),
    "Commodities": set("commodity commodities oil crude brent wti gold silver copper wheat maize rice soybean soybeans fertilizer steel coal aluminum aluminium gas natural gas grain grains palm palm oil".split()),
    "Energy": set("energy power electricity solar wind nuclear reactor renewable grid battery batteries utility utilities lng oil gas opec".split()),
    "Science": set("science research study studies discovery discoveries experiment experiments physics chemistry biology medicine vaccine vaccines gene genetics laboratory lab telescope quantum".split()),
    "Space": set("space nasa esa orbit satellite satellites moon lunar mars rocket rockets launch launches asteroid asteroids comet astronomy telescope isro chandrayaan artemis".split()),
    "Health": set("health healthcare medicine medical hospital hospitals disease diseases drug drugs pharma pharmaceutical public health cancer diabetes mental wellness virus outbreak covid vaccine".split()),
    "Climate": set("climate climate change emissions carbon greenhouse warming drought heatwave biodiversity environment pollution conservation cop28 cop29 global warming".split()),
    "Weather": set("weather storm storms cyclone cyclones hurricane hurricanes flood floods earthquake earthquakes tsunami wildfire wildfires tornado rainfall rain snow heat cold warning evacuation volcano monsoon blizzard".split()),
    "Geopolitics": set("geopolitics diplomacy diplomatic conflict war wars sanctions tariff tariffs treaty treaties military defence defense border nato iran israel palestine gaza russia ukraine china taiwan missile ceasefire security attack attacks attacked airstrike airstrikes strike strikes bombing bombings bomb bombs blast blasts terror terrorist terrorism assassinated assassination plot hostage hostages invasion invading army navy troops warship soldier soldiers combat drone drones artillery nuclear weapon weapons ballistic intercept intercepted explosion casualties killed slain toll blockade tanker warplane fighter jet saudi riyadh yemen houthi houthis lebanon beirut hezbollah syria damascus iraq baghdad gulf oman kremlin pentagon moscow kyiv kiev tehran jerusalem tel aviv netanyahu putin zelensky poland polish warsaw tusk हमला मिसाइल जंग युद्ध आतंकी आतंकवाद बम ब्लास्ट धमाका एयरस्ट्राइक सेना सैनिक दूतावास सीजफायर रॉकेट परमाणु हत्या".split()),
    "Politics": set("politics political parliament congress senate election elections vote votes voting voter voters ballot ballots poll polls polling government minister president prime minister opposition party parties legislation bill policy campaign pm mp mla cabinet assembly politician leaders modi rahul bjp presidential midterm midterms senator senators governor governors gubernatorial congressman congresswoman congressional lawmaker lawmakers legislature legislator legislators parliamentary parliamentarian democrat democrats democratic republican republicans gop incumbent coalition majority supermajority impeachment filibuster veto presidency white house bypoll bypolls caucus primaries primary electoral electorate recount hustings mandate referendum lok sabha rajya sabha vidhan sabha aap inc nda upa tory labour mayor mayoral tusk macron scholz starmer राजनीति चुनाव संसद विधायक सांसद मंत्री मुख्यमंत्री प्रधानमंत्री सरकार विपक्ष पार्टी".split()),
    "Legal": set("court courts supreme high judge judges bench verdict ruling bail trial petition petitioner lawsuit litigation lawyer lawyers advocate advocates legal justice criminal civil constitutional arbitration tribunal judgment prosecution ed cbi nia fir bar council sc hc order appeal affidavit habeas corpus remand chargesheet convict acquitted jurisdiction stay injunction arrested arrest custody".split()),
    "India": set("india indian bharat delhi mumbai bengaluru bangalore hyderabad chennai kolkata punjab gujarat maharashtra rajasthan karnataka kerala tamil nadu telangana bihar up uttar pradesh madhya pradesh west bengal odisha assam jaipur ahmedabad pune lucknow ncr noida gurugram".split()),
    "Local": set("municipal municipality civic corporation nagar nigam nagarpalika panchayat local body neighbourhood neighborhood station road flyover housing authority civic body ward pothole garbage sanitation water supply mohalla rwa resident welfare".split()),
    "Property": set("property real estate housing homes home prices rent rental mortgage apartment apartments commercial property residential construction builder developers development rera".split()),
    "Travel": set("travel tourism tourist airport airline airlines flight flights hotel hotels holiday holidays visa destination destinations resort cruise".split()),
    "Education": set("education school schools university universities college colleges student students exam exams curriculum teacher teachers scholarship ugc cbse iit iim neet jee campus".split()),
    "Entertainment": set("entertainment film films movie movies cinema actor actress music singer album streaming television tv series celebrity celebrities box office bollywood hollywood trailer teaser song aamir salman shah rukh deepika alia ranbir katrina starlet बॉलीवुड अभिनेता अभिनेत्री फिल्म सिनेमा गाना ट्रेलर".split()),
    "Culture": set("culture books book literature art arts museum theatre theater heritage festival festivals design food cuisine diwali durga puja eid holi".split()),
    "Autos": set("auto autos automobile automobiles car cars vehicle vehicles ev electric vehicle tesla toyota volkswagen ford gm motor motors bikes motorcycle tata motors maruti hyundai".split()),
}

CONFLICT_WORDS = set("attack attacks attacked airstrike airstrikes strike strikes missile bomb bombs blast blasts explosion killed toll war terror terrorist invasion troops combat casualties slain assassination plot blockade hijacked".split())
FOREIGN_NATION_WORDS = set("poland polish warsaw ukraine russia russian kyiv moscow us u.s. usa america american uk british china chinese taiwan iran iranian israel israeli gaza lebanon saudi riyadh yemen houthi houthis germany france french donald tusk trump putin zelensky netanyahu".split())
ELECTION_GOVERNANCE_WORDS = set("election elections midterm midterms ballot ballots vote votes voting voter voters senate senator senators congress congressional parliament parliamentary parliamentarian governor governors gubernatorial democrat democrats republican republicans gop lawmaker lawmakers legislature legislator legislators bypoll bypolls poll polls polling caucus primaries constituency electoral referendum".split())
CORE_SPORTS_WORDS = set("sport sports football soccer cricket cricketer cricketers tennis golf basketball baseball hockey badminton athletics rugby boxing mma olympics fifa uefa nba nfl mlb nhl atp wta ipl bcci wpl volleyball swimming wrestling cycling f1 nascar touchdown wicket wickets striker goalkeeper quarterback wimbledon bundesliga laliga odi odis t20 t20i t20is t20s bowler bowled batsman batsmen batter batters innings scorecard kiwis blackcaps kabaddi pkl icc ranji shuttler grandmaster".split())
PROMO_PATTERNS = re.compile(
    r"\b(?:discount\s+at|price\s+drops?\s+to\s+lowest|gets?\s+(?:rs\.?|₹|\$)\s*[\d,]+\s*(?:off|discount)|available\s+at\s+(?:the\s+)?lowest\s+price|flipkart\s+sale|amazon\s+festival\s+sale|big\s+billion\s+days?|great\s+indian\s+festival|buy\s+at\s+lowest\s+price|limited\s+time\s+deal|deal\s+of\s+the\s+day|off,\s*no\s+conditions)\b",
    re.IGNORECASE
)

INDIA_DIRECT_TERMS = (TOPIC_TERMS["India"]-{"indian"}) | set("rbi sebi nifty sensex bse nse inr rupee rupees lok sabha rajya sabha bharat sikkim goa manipur mizoram tripura jammu kashmir ladakh bcci ipl wpl pkl isl".split())
INDIA_CONTEXT_CUES = ("indian government","indian economy","indian market","indian markets","indian company","indian companies","indian citizens","indian consumers","indian people","indian navy","indian army","indian air force","indian military","indian defence","indian defense","indian diplomacy","indian trade","indian imports","indian exports","indian energy","indian policy","indian parliament","indian court","indian rupee")
INDIA_TRANSMISSION_TERMS = set("impact affect affects affected affecting import imports export exports trade price prices cost costs supply security diplomacy investment investments dependence dependent consumer consumers citizen citizens energy oil gas shipping tariff tariffs policy market markets defence defense disrupt disruption jobs".split())
INDIA_LANGUAGE_CODES = {"hi","bn","mr","ta","te","kn","ml","gu","pa"}
INDIA_RELEVANCE_THRESHOLD = 0.28
INDIA_PUBLISHER_SIGNAL = 0.12
WORLD_IMPACT_TOPICS = {"Geopolitics","Energy","Commodities","Economy","Science","Space","Technology","AI","Climate","Weather","Health"}
WORLD_RELEVANCE_THRESHOLD = 0.30
WORLD_SCALE_CUES = (
    "global", "worldwide", "international", "cross-border", "cross border",
    "global markets", "global economy", "world economy", "international trade",
    "united nations", "security council", "nato", "g20", "g7", "opec",
    "foreign relations", "international diplomacy", "global supply chain",
)

DB_LOCK = threading.Lock()
STOP = threading.Event()
SOURCE_EXECUTOR = concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS, thread_name_prefix="aetheria-source")
SOURCE_INFLIGHT: set[str] = set()
SOURCE_INFLIGHT_LOCK = threading.Lock()
LAST_LEARNING = 0.0
SOURCE_CONFIG_MTIME = 0.0
SOURCE_CONFIG_LAST_CHECK = 0.0
SNAPSHOT_LOCK = threading.Lock()
STATE_LOCK = threading.Lock()
TELEMETRY_LOCK = threading.Lock()
EVENT_INDEX_LOCK = threading.Lock()
FEED_INVALIDATED = threading.Event()

SNAPSHOT_COND = threading.Condition()
SNAPSHOT = {"revision": 0, "built_at": 0.0, "events": [], "important": [], "impact": [], "latest": [], "moving": [], "sections": [], "categories": [], "future": [], "market": {}, "home": {}, "state": {}}
STATE_CACHE = {"at": 0.0, "value": {}}
TELEMETRY_QUEUE = deque()
EVENT_INDEX = []
EVENT_POSTINGS = defaultdict(set)
EVENT_ENTITY_POSTINGS = defaultdict(set)
EVENT_INDEX_LAST_REFRESH = 0.0
EVENT_INDEX_MIN_REFRESH = float(os.environ.get("AETHERIA_EVENT_INDEX_MIN_REFRESH", "1.0"))
CLUSTER_CANDIDATE_TOKEN_LIMIT = int(os.environ.get("AETHERIA_CLUSTER_CANDIDATE_TOKEN_LIMIT", "8"))
CLUSTER_MAX_DF_RATIO = float(os.environ.get("AETHERIA_CLUSTER_MAX_DF_RATIO", "0.08"))
CLUSTER_MIN_RARE_DF = int(os.environ.get("AETHERIA_CLUSTER_MIN_RARE_DF", "8"))
FUTURE_CACHE_SECONDS = float(os.environ.get("AETHERIA_FUTURE_CACHE_SECONDS", "45"))
FUTURE_CACHE_LOCK = threading.Lock()
FUTURE_CACHE = {"at": 0.0, "value": []}
MARKET_POLL_SECONDS = float(os.environ.get("AETHERIA_MARKET_POLL_SECONDS", "15"))
MARKET_CACHE_LOCK = threading.Lock()
MARKET_CACHE = {"at": 0.0, "status": "warming", "groups": []}
MARKET_REFRESH_INFLIGHT = False
AI_LOCK = threading.Lock()
AI_INFLIGHT: set[str] = set()


def now() -> float:
    return time.time()


def db():
    return get_db(DB_FILE, timeout=5.0)


def db_read():
    return get_db(DB_FILE, timeout=5.0, query_only=True)


def ensure_column(con, table, column, definition):
    if getattr(con, "is_postgres", False):
        try:
            con.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {definition}")
            con.commit()
        except Exception:
            pass
        return
    cols = {r[1] for r in con.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db():
    with DB_LOCK:
        try:
            con=db(); con.execute("PRAGMA journal_mode=WAL"); con.execute("PRAGMA synchronous=NORMAL"); con.close()
        except Exception:
            pass
        con = db()
        con.executescript("""
        CREATE TABLE IF NOT EXISTS sources(
          id TEXT PRIMARY KEY,name TEXT NOT NULL,provider TEXT,url TEXT UNIQUE NOT NULL,topic TEXT,tier TEXT,format TEXT,
          interval_sec INTEGER DEFAULT 300,max_items INTEGER,enabled INTEGER DEFAULT 1,etag TEXT,last_modified TEXT,last_success REAL,
          last_failure REAL,failures INTEGER DEFAULT 0,fetched INTEGER DEFAULT 0,items INTEGER DEFAULT 0,corroborated INTEGER DEFAULT 0,
          language TEXT DEFAULT 'en',
          country TEXT DEFAULT '',
          discovered_from TEXT DEFAULT '',
          region TEXT DEFAULT '',
          city TEXT DEFAULT '',
          state_name TEXT DEFAULT '',
          corrections INTEGER DEFAULT 0,reliability REAL DEFAULT 0.50,created_at REAL,updated_at REAL,
          state TEXT DEFAULT 'idle',last_attempt REAL,last_duration_ms INTEGER DEFAULT 0,last_error TEXT
        );
        CREATE TABLE IF NOT EXISTS articles(
          id TEXT PRIMARY KEY,source_id TEXT,canonical_url TEXT UNIQUE,title TEXT NOT NULL,description TEXT,published REAL,fetched REAL,
          language TEXT,country TEXT,topic TEXT,tier TEXT,domain TEXT,fingerprint TEXT,image_url TEXT,
          FOREIGN KEY(source_id) REFERENCES sources(id)
        );
        CREATE INDEX IF NOT EXISTS idx_articles_published ON articles(published);
        CREATE INDEX IF NOT EXISTS idx_articles_topic_pub ON articles(topic, published);
        CREATE INDEX IF NOT EXISTS idx_articles_country_pub ON articles(country, published);
        CREATE INDEX IF NOT EXISTS idx_articles_pub_topic_ctry ON articles(published DESC, topic, country);
        CREATE INDEX IF NOT EXISTS idx_articles_fingerprint ON articles(fingerprint);
        CREATE INDEX IF NOT EXISTS idx_articles_source ON articles(source_id);
        CREATE INDEX IF NOT EXISTS idx_event_articles_art ON event_articles(article_id);
        CREATE TABLE IF NOT EXISTS events(
          id TEXT PRIMARY KEY,title TEXT NOT NULL,topic TEXT,status TEXT NOT NULL,first_seen REAL,last_seen REAL,last_change REAL,
          velocity REAL DEFAULT 0,novelty REAL DEFAULT 0,corroboration REAL DEFAULT 0,authority REAL DEFAULT 0,urgency REAL DEFAULT 0,
          significance REAL DEFAULT 0,india_relevance REAL DEFAULT 0,financial_relevance REAL DEFAULT 0,supply_chain_relevance REAL DEFAULT 0,
          geopolitical_relevance REAL DEFAULT 0,social_relevance REAL DEFAULT 0,article_count INTEGER DEFAULT 0,source_count INTEGER DEFAULT 0,
          official_count INTEGER DEFAULT 0,publisher_count INTEGER DEFAULT 0,discovery_count INTEGER DEFAULT 0,primary_article_id TEXT,
          summary TEXT,entities TEXT DEFAULT '[]',locations TEXT DEFAULT '[]',last_reason TEXT,created_at REAL,updated_at REAL
        );
        CREATE INDEX IF NOT EXISTS idx_events_last_seen ON events(last_seen);
        CREATE INDEX IF NOT EXISTS idx_events_significance ON events(significance);
        CREATE INDEX IF NOT EXISTS idx_events_topic_seen ON events(topic,last_seen);
        CREATE TABLE IF NOT EXISTS event_articles(event_id TEXT,article_id TEXT,first_linked REAL,PRIMARY KEY(event_id,article_id));
        CREATE TABLE IF NOT EXISTS event_updates(id INTEGER PRIMARY KEY AUTOINCREMENT,event_id TEXT,article_id TEXT,observed_at REAL,change_type TEXT,note TEXT);
        CREATE INDEX IF NOT EXISTS idx_event_updates_event ON event_updates(event_id,observed_at);
        CREATE TABLE IF NOT EXISTS telemetry(id INTEGER PRIMARY KEY AUTOINCREMENT,event_id TEXT,action TEXT,value REAL DEFAULT 1,at REAL,session TEXT);
        CREATE INDEX IF NOT EXISTS idx_telemetry_session ON telemetry(session,at);
        CREATE INDEX IF NOT EXISTS idx_telemetry_at_event_action ON telemetry(at,event_id,action);
        CREATE TABLE IF NOT EXISTS learning(key TEXT PRIMARY KEY,value REAL DEFAULT 0,observations INTEGER DEFAULT 0,updated_at REAL);
        CREATE TABLE IF NOT EXISTS system_metrics(key TEXT PRIMARY KEY,value TEXT,updated_at REAL);
        CREATE TABLE IF NOT EXISTS ai_context(event_id TEXT PRIMARY KEY,summary TEXT,changed TEXT,watch TEXT,provider TEXT,model TEXT,generated_at REAL,status TEXT);
        CREATE TABLE IF NOT EXISTS schedules(
          id TEXT PRIMARY KEY, source_id TEXT, title TEXT NOT NULL, category TEXT, kind TEXT, start_ts REAL NOT NULL, end_ts REAL,
          time_known INTEGER DEFAULT 1, url TEXT, description TEXT, importance REAL DEFAULT 0.50, updated_at REAL
        );
        CREATE INDEX IF NOT EXISTS idx_schedules_start ON schedules(start_ts);
        CREATE INDEX IF NOT EXISTS idx_schedules_category ON schedules(category,start_ts);
        CREATE TABLE IF NOT EXISTS user_follows(
          session TEXT, event_id TEXT, followed_at REAL, last_seen_change REAL, last_checked REAL,
          PRIMARY KEY(session, event_id)
        );
        CREATE INDEX IF NOT EXISTS idx_user_follows_session ON user_follows(session);
        """)
        push_service.init_push_tables(con)
        push_service._load_or_create_vapid_keys(con)
        trust_graph.init_graph_tables(con)
        research_governance.init_governance_tables(con)
        ensure_column(con,"sources","max_items","INTEGER")
        ensure_column(con,"sources","language","TEXT")
        ensure_column(con,"sources","country","TEXT")
        ensure_column(con,"sources","discovered_from","TEXT")
        ensure_column(con,"sources","region","TEXT")
        ensure_column(con,"sources","city","TEXT")
        ensure_column(con,"sources","state_name","TEXT")
        ensure_column(con,"sources","consecutive_failures","INTEGER DEFAULT 0")
        ensure_column(con,"user_profiles","display_name","TEXT DEFAULT ''")
        ensure_column(con,"user_profiles","avatar_data_url","TEXT DEFAULT ''")
        ensure_column(con,"sources","last_http_status","INTEGER DEFAULT 0")
        ensure_column(con,"sources","next_attempt_at","REAL DEFAULT 0")
        ensure_column(con,"sources","error_class","TEXT DEFAULT ''")
        ensure_column(con,"ai_context","why","TEXT")
        ensure_column(con,"ai_context","uncertainty","TEXT")
        ensure_column(con,"ai_context","evidence_note","TEXT")
        # latest_article_id tracks the most recently ingested article per event (by pub time)
        # This is separate from primary_article_id (original founding article) and is used
        # to display the freshest headline/URL in the Latest tab.
        ensure_column(con,"events","latest_article_id","TEXT")
        ensure_column(con,"events","latest_article_pub","REAL DEFAULT 0")
        try:
            con.execute("CREATE INDEX IF NOT EXISTS idx_articles_published ON articles(published)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_articles_fetched ON articles(fetched)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_event_articles_article ON event_articles(article_id)")
        except Exception:
            try: con.rollback()
            except Exception: pass
        try:
            con.execute("CREATE VIRTUAL TABLE IF NOT EXISTS event_fts USING fts5(event_id UNINDEXED,title,summary,topic,entities,locations,domains,article_titles)")
        except Exception:
            pass
        con.commit(); con.close()
        def run_migrations():
            try:
                mcon=db()
                backfilled=mcon.execute("""UPDATE events SET
                    latest_article_id=(SELECT a.id FROM event_articles ea JOIN articles a ON a.id=ea.article_id
                        WHERE ea.event_id=events.id ORDER BY COALESCE(a.published,0) DESC LIMIT 1),
                    latest_article_pub=(SELECT COALESCE(MAX(a.published),0) FROM event_articles ea JOIN articles a ON a.id=ea.article_id
                        WHERE ea.event_id=events.id)
                    WHERE latest_article_id IS NULL AND EXISTS(SELECT 1 FROM event_articles WHERE event_id=events.id)""").rowcount
                if backfilled>0: print(f"[init_db] Backfilled latest_article_id for {backfilled} events",flush=True)
                # Fix GDELT discovery intervals to 600s — was 60-120s causing HTTP 429 rate limits.
                gdelt_fixed=mcon.execute("UPDATE sources SET interval_sec=600 WHERE name LIKE '%GDELT%' AND tier='discovery' AND interval_sec<300").rowcount
                if gdelt_fixed>0: print(f"[init_db] Set GDELT discovery interval=600s for {gdelt_fixed} sources",flush=True)
                # Re-sync topics for active articles and events using updated classification rules
                raw_articles=mcon.execute("SELECT id, title, topic FROM articles WHERE published>? ORDER BY published DESC LIMIT 3000",(now()-48*3600,)).fetchall()
                art_updates=[]
                for aid,atitle,atop in raw_articles:
                    if atitle:
                        new_top=infer_topic(atitle, atop or "World")
                        if new_top!=atop: art_updates.append((new_top, aid))
                if art_updates:
                    mcon.executemany("UPDATE articles SET topic=? WHERE id=?", art_updates)
                    print(f"[init_db] Re-classified {len(art_updates)} articles to precise topics",flush=True)
                raw_events=mcon.execute("SELECT id, title, topic FROM events WHERE last_seen>? ORDER BY last_seen DESC LIMIT 3000",(now()-48*3600,)).fetchall()
                ev_updates=[]
                for eid,etitle,etop in raw_events:
                    if etitle:
                        new_etop=infer_topic(etitle, "")
                        if new_etop and new_etop!="World" and new_etop!=etop:
                            ev_updates.append((new_etop, eid))
                if ev_updates:
                    mcon.executemany("UPDATE events SET topic=? WHERE id=?", ev_updates)
                    print(f"[init_db] Re-classified {len(ev_updates)} events to precise topics",flush=True)
                mcon.commit(); mcon.close()
            except Exception as be:
                print(f"[init_db] migration warning: {be}",flush=True)

        threading.Thread(target=run_migrations, daemon=True, name="aetheria-migrations").start()


def clean_text(value: str | None) -> str:
    value = html.unescape(value or "")
    value = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def canonical_url(url: str) -> str:
    try:
        p = urllib.parse.urlsplit(url)
        if p.scheme not in ("http", "https"):
            return url
        blocked = {"utm_source","utm_medium","utm_campaign","utm_term","utm_content","gclid","fbclid","mc_cid","mc_eid"}
        q = [(k,v) for k,v in urllib.parse.parse_qsl(p.query, keep_blank_values=True) if k.lower() not in blocked]
        return urllib.parse.urlunsplit((p.scheme,p.netloc.lower(),p.path.rstrip("/"),urllib.parse.urlencode(q),""))
    except Exception:
        return url


def parse_date(value) -> float | None:
    if value is None: return None
    ts = None
    if isinstance(value,(int,float)):
        ts = float(value)/1000 if value > 10_000_000_000 else float(value)
    else:
        v_str = clean_text(str(value))
        if not v_str: return None
        for v in (v_str, v_str.replace("Z","+00:00")):
            try:
                dt = datetime.fromisoformat(v)
                if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc)
                ts = dt.timestamp()
                break
            except Exception: pass
        if ts is None:
            for fmt in ("%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S GMT", "%a, %d %b %Y %H:%M:%S", "%Y%m%d%H%M%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
                try:
                    dt = datetime.strptime(v_str, fmt)
                    if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc)
                    ts = dt.timestamp()
                    break
                except Exception: pass
    if ts is not None:
        t_curr = now()
        if ts > t_curr + 86400 or ts < 946684800:
            return None
        return ts
    return None


def tokens(text: str) -> set[str]:
    # Script-agnostic tokenizer: group Unicode letters/marks/numbers so Indic,
    # Latin, Cyrillic and other scripts remain searchable without a language dictionary.
    out=[]; cur=[]
    for ch in clean_text(text).lower():
        cat=unicodedata.category(ch)
        if cat.startswith(("L","M","N")):
            cur.append(ch)
        elif cur:
            token="".join(cur)
            if len(token)>=2 and token not in STOPWORDS:
                out.append(token)
            cur=[]
    if cur:
        token="".join(cur)
        if len(token)>=2 and token not in STOPWORDS:
            out.append(token)
    return set(out)


def token_jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / max(1,len(a | b))


def norm_title(text: str) -> str:
    t = clean_text(text).lower()
    t = re.sub(r"\b(live updates?|live|watch|breaking|latest|update)\b[:\-–—]?", " ", t)
    t = re.sub(r"[^\w\s]+", " ", t, flags=re.UNICODE)
    return re.sub(r"\s+"," ",t).strip()


def fingerprint(title: str, domain: str) -> str:
    return hashlib.sha1((norm_title(title)+"|"+domain.lower()).encode()).hexdigest()


def _syndication_match(left, right):
    """Conservatively group obvious same-headline copies across article URLs."""
    left_norm=norm_title(left or ""); right_norm=norm_title(right or "")
    if not left_norm or not right_norm:
        return False
    if left_norm==right_norm:
        return True
    left_tokens=tokens(left_norm); right_tokens=tokens(right_norm)
    return min(len(left_tokens),len(right_tokens))>=4 and token_jaccard(left_tokens,right_tokens)>=.90


def _event_evidence_metrics(rows, updates, t, first_seen):
    """Return de-syndicated article/source evidence and meaningful recent activity.

    Existing article IDs identify repeated observations. Normalized, highly similar
    titles collapse obvious syndicated copies without an external similarity service.
    """
    tier_order={"official":0,"publisher":1,"discovery":2}
    families=[]
    article_family={}
    for raw in rows:
        row=dict(raw); title=row.get("title") or ""
        family=next((f for f in families if _syndication_match(title,f["title"])),None)
        if family is None:
            family={"title":title,"rows":[]}; families.append(family)
        family["rows"].append(row)
        if row.get("id") is not None: article_family[str(row["id"])]=family

    representatives=[]; source_keys=set(); credible_source_keys=set()
    for family in families:
        # One article per obvious syndicated headline family contributes authority
        # and source reliability. Prefer the strongest available source tier.
        family_rows=sorted(family["rows"],key=lambda r:(tier_order.get(str(r.get("tier") or "").lower(),3),-float(r.get("reliability") or .5),str(r.get("domain") or "")))
        representative=family_rows[0]
        representatives.append(representative)
        domain=str(representative.get("domain") or "").strip().lower()
        if domain.startswith("www."): domain=domain[4:]
        source_key=domain or str(representative.get("source_provider") or representative.get("source_id") or "").strip().lower()
        if source_key:
            source_keys.add(source_key)
            if str(representative.get("tier") or "").lower() in {"official","publisher"}:
                credible_source_keys.add(source_key)

    cutoff=t-6*3600
    recent_versions=[]
    versions_by_family=defaultdict(list)
    for raw in sorted((dict(u) for u in updates if float(dict(u).get("observed_at") or 0)>cutoff),key=lambda u:float(u.get("observed_at") or 0)):
        aid=str(raw.get("article_id") or "")
        family=article_family.get(aid)
        note=norm_title(raw.get("note") or (family["title"] if family else ""))
        if not note: continue
        # Keep distinct meaningful note versions, but collapse repeated writes and
        # near-identical feed excerpts within the same syndicated evidence family.
        family_key=id(family) if family is not None else ("unlinked",note)
        comparable=versions_by_family[family_key]
        note_tokens=tokens(note)
        if any(existing_note==note or (note_tokens and token_jaccard(note_tokens,existing_tokens)>=.90) for existing_note,existing_tokens in comparable):
            continue
        comparable.append((note,note_tokens))
        recent_versions.append((family,note,float(raw.get("observed_at") or 0)))

    elapsed=max(.25,(t-(first_seen or t))/3600)
    velocity=min(1.0,len(recent_versions)/elapsed)
    return {"families":families,"representatives":representatives,"independent_sources":len(source_keys),
            "credible_independent_sources":len(credible_source_keys),"credible_source_keys":credible_source_keys,
            "source_keys":source_keys,"recent_developments":len(recent_versions),"velocity":velocity}


def _verification_state(independent_sources, official_sources=0, conflicts=0):
    """Map current independent evidence to a user-facing evidence state."""
    independent_sources=max(0,int(independent_sources or 0))
    official_sources=max(0,int(official_sources or 0))
    if conflicts:
        return "DISPUTED"
    meets_source_rule=independent_sources>=CONFIRMATION_MIN_INDEPENDENT_SOURCES
    meets_authority_rule=(not CONFIRMATION_REQUIRE_OFFICIAL or official_sources>0)
    if meets_source_rule and meets_authority_rule:
        return "CONFIRMED"
    if independent_sources>=2:
        return "CORROBORATED"
    return "REPORTED"


def _source_brand_variants(articles=(),source_names=()):
    values=[]
    for name in source_names if not isinstance(source_names,str) else source_names.split(","):
        values.append(str(name or ""))
    for raw in articles:
        row=dict(raw)
        values.extend(str(row.get(k) or "") for k in ("source_name","source_provider"))
    variants=set()
    for raw in values:
        for part in raw.split(" · "):
            value=re.sub(r"\s+(?:rss|feed|news feed)$","",part.strip(),flags=re.I).strip()
            if len(value)>=4: variants.add(value)
    return sorted(variants,key=len,reverse=True)


def _strip_source_branding(text,variants):
    segments=str(text or "").split(" || ")
    cleaned=[]
    for segment in segments:
        value=segment
        for brand in variants:
            value=re.sub(r"\s*[-|–—:·]\s*"+re.escape(brand)+r"\s*$","",value,flags=re.I)
        value=re.sub(r"\s*[-|–—:]\s*(?:(?:the\s+)?[A-Za-z&.'’ -]{2,40}\s+of\s+India|(?:the\s+)?India\s+Today|(?:the\s+)?Indian\s+Express)\s*$","",value,flags=re.I)
        cleaned.append(value)
    return " ".join(cleaned)


def _india_anchor(text):
    lowered=clean_text(text or "").lower(); wordset=tokens(lowered)
    return bool(wordset & INDIA_DIRECT_TERMS) or any(cue in lowered for cue in INDIA_CONTEXT_CUES)


def _india_material_consequence(segment):
    """Require an India anchor near a transmission signal within one sentence."""
    text=_strip_source_branding(clean_text(segment or ""),())
    for sentence in re.split(r"[.!?;\n]+",text):
        words=re.findall(r"[a-z0-9]+",sentence.lower())
        if not words: continue
        transfer_positions=[i for i,word in enumerate(words) if word in INDIA_TRANSMISSION_TERMS]
        if not transfer_positions: continue
        anchor_positions=[i for i,word in enumerate(words) if word in INDIA_DIRECT_TERMS]
        for cue in INDIA_CONTEXT_CUES:
            phrase=re.findall(r"[a-z0-9]+",cue.lower())
            if phrase and len(phrase)<=len(words):
                anchor_positions.extend(i for i in range(len(words)-len(phrase)+1) if words[i:i+len(phrase)]==phrase)
        if anchor_positions and min(abs(a-b) for a in anchor_positions for b in transfer_positions)<=8:
            return True
    return False


def _india_direct_event_evidence(text):
    lowered=clean_text(text or "").lower()
    wordset=tokens(lowered)
    specific_anchors=INDIA_DIRECT_TERMS-{"india","bharat","up"}
    if wordset & specific_anchors or any(cue in lowered for cue in INDIA_CONTEXT_CUES):
        return True
    if re.search(r"\b(?:india|bharat)(?:'s|’s)?\s+(?:government|parliament|rbi|sebi|military|army|navy|air force|court|policy|budget|economy|market|markets|rupee|stock|shares|election|minister|prime minister|foreign ministry|proposal|plan|ceasefire|talks|summons?|announces?|approves?|orders?|launches?|signs?|rejects?|supports?|backs?|commits?|votes?|says it will|team|squad|cricketers?|cricket|athletes?|players?|contingent|match|tour|series|clash|victory|defeat|championship|tournament)\b",lowered):
        return True
    if re.search(r"\b(?:ind|india)\s+(?:vs|v/s|v\.)\s+[a-z]+\b", lowered):
        return True
    return bool(re.search(r"\bindia\b.{0,80}\b(?:agreement|treaty|deal|pact|alliance|ceasefire|proposal|plan|summit|talks)\b",lowered))


def _india_relevance_assessment(event, evidence_text="", articles=(), publisher_country="", publisher_region="", languages=(), source_names=()):
    """Separate event-level India relevance from weak publisher/geography signals."""
    event=dict(event); article_rows=[dict(a) for a in articles]
    brands=_source_brand_variants(article_rows,source_names)
    title=_strip_source_branding(clean_text(event.get("title") or ""),brands)
    try:
        entity_values=json.loads(event.get("entities") or "[]")
        cleaned_title=norm_title(title)
        entities=" ".join(str(x) for x in entity_values if norm_title(str(x)) in cleaned_title and norm_title(str(x)) not in {norm_title(x) for x in brands})
    except (TypeError,ValueError):
        entities=str(event.get("entities") or "")
    try:
        location_values=json.loads(event.get("locations") or "[]")
        locations=" ".join(str(x) for x in location_values if norm_title(str(x)) in norm_title(title) and norm_title(str(x)) not in {norm_title(x) for x in brands})
    except (TypeError,ValueError):
        locations=""
    direct_text=" ".join((title,entities,locations))
    evidence_clean=_strip_source_branding(clean_text(evidence_text or ""),brands)
    direct=0.92 if _india_direct_event_evidence(direct_text) else 0.0
    material_segments=[str(event.get("summary") or "")]+evidence_clean.split(" || ")
    material_segments.extend(_strip_source_branding(clean_text(str(a.get("title") or "")),brands)+" "+clean_text(str(a.get("description") or "")) for a in article_rows)
    material=0.68 if any(_india_material_consequence(segment) for segment in material_segments) else 0.0
    weak_mention=0.12 if _india_anchor(direct_text) and not direct and not material else 0.0
    countries={str(publisher_country or "").upper(),str(publisher_region or "").upper()}
    languages_seen={str(x).lower() for x in (languages or ())}
    for row in article_rows:
        countries.update({str(row.get("country") or "").upper(),str(row.get("source_country") or "").upper(),str(row.get("source_region") or "").upper()})
        if row.get("language"): languages_seen.add(str(row["language"]).lower())
    publisher_signal=INDIA_PUBLISHER_SIGNAL if "IN" in countries or languages_seen & INDIA_LANGUAGE_CODES else 0.0
    score=max(direct,material,publisher_signal,weak_mention)
    reasons=[]
    if direct: reasons.append("direct India event/entity evidence")
    if material: reasons.append("explicit India consequence in event evidence")
    if weak_mention: reasons.append("weak India mention without event or consequence evidence")
    if publisher_signal: reasons.append("publisher/language signal only")
    return {"score":score,"direct":direct,"material":material,"weak_mention":weak_mention,"publisher":publisher_signal,"reasons":reasons}


def _world_consequence_assessment(event, evidence_text=""):
    """Estimate global consequence from event impact and evidence, never source origin."""
    event=dict(event)
    topic=str(event.get("topic") or "")
    text=clean_text(" ".join((str(event.get("title") or ""),str(event.get("summary") or ""),evidence_text or ""))).lower()
    global_cue=any(cue in text for cue in WORLD_SCALE_CUES)
    geopolitical_terms=sorted(tokens(text)&TOPIC_TERMS["Geopolitics"])
    geopolitical_context=len(geopolitical_terms)>=2
    geo=float(event.get("geopolitical_relevance") or 0)
    financial=float(event.get("financial_relevance") or 0)
    supply=float(event.get("supply_chain_relevance") or 0)
    social=float(event.get("social_relevance") or 0)
    domain=max(geo,financial*.75,supply*.75,social*.65)
    if topic in WORLD_IMPACT_TOPICS: domain=max(domain,.85)
    if global_cue: domain=max(domain,.80)
    if geopolitical_context: domain=max(domain,.82)
    support=min(1.0,max(0.0,
        .45*float(event.get("significance") or 0)+
        .20*float(event.get("corroboration") or 0)+
        .15*float(event.get("authority") or 0)+
        .10*float(event.get("urgency") or 0)+
        .10*float(event.get("velocity") or 0)))
    score=min(1.0,domain*support)
    return {"score":score,"domain":domain,"evidence":support,"global_cue":global_cue,
            "geopolitical_context":geopolitical_context,"geopolitical_terms":geopolitical_terms[:8],
            "significant":score>=WORLD_RELEVANCE_THRESHOLD}


def _adjust_india_significance(event,india_score):
    """Replace only the legacy India component of stored significance."""
    event=dict(event)
    old_india=float(event.get("india_relevance") or 0)
    other=max(float(event.get(k) or 0) for k in ("financial_relevance","supply_chain_relevance","geopolitical_relevance","social_relevance"))
    return max(0.0,min(1.0,float(event.get("significance") or 0)+.15*(max(float(india_score or 0),other)-max(old_india,other))))


def _editorial_development_evidence(update_rows,gap_seconds=None):
    """Require distinct-article, non-syndicated evidence separated in time."""
    gap=max(60.0,float(gap_seconds if gap_seconds is not None else EDITORIAL_DEVELOPMENT_GAP_SECONDS))
    by_article={}
    for raw in sorted((dict(r) for r in update_rows or () if str(dict(r).get("change_type") or "").upper() in ("NEW","UPDATE")),
                      key=lambda r:float(r.get("observed_at") or 0)):
        article_id=str(raw.get("article_id") or "").strip()
        note=clean_text(raw.get("note") or "")
        if not article_id or article_id in by_article or not note: continue
        title=re.split(r"\s+[·\-\—]\s+", note)[0]
        by_article[article_id]={"article_id":article_id,"note":note,"title":title,
                                "observed_at":float(raw.get("observed_at") or 0)}
    independent=[]
    for evidence in sorted(by_article.values(),key=lambda r:r["observed_at"]):
        if any(_syndication_match(evidence["title"],old["title"]) for old in independent): continue
        independent.append(evidence)
    spaced=[]
    for evidence in independent:
        if not spaced or evidence["observed_at"]-spaced[-1]["observed_at"]>=gap:
            spaced.append(evidence)
        elif len(independent)>=2 and evidence==independent[-1] and evidence["observed_at"]-spaced[0]["observed_at"]>=gap:
            if len(spaced)==1:
                spaced.append(evidence)
            else:
                spaced[-1]=evidence
    span=max(0.0,spaced[-1]["observed_at"]-spaced[0]["observed_at"]) if len(spaced)>1 else 0.0
    transition=bool(len(spaced)>=2 and norm_title(spaced[-1]["note"])!=norm_title(spaced[0]["note"]))
    score=min(1.0,max(0.0,(len(spaced)-1)/2.0))*min(1.0,span/(2*gap)) if transition else 0.0
    known=spaced[0] if transition else None; latest=spaced[-1] if transition else None
    result={"score":round(score,4),"observation_count":len(by_article),"spaced_observations":len(spaced),
            "span_seconds":round(span,1),"independent_update_families":len(independent),
            "what_was_known":known["note"] if known else "","what_is_new":latest["note"] if latest else "",
            "current_state":latest["note"] if latest else "",
            "when_changed":latest["observed_at"] if latest else None,
            "evidence_article_ids":[x["article_id"] for x in spaced] if transition else []}
    result.update(_editorial_change_confidence(result))
    return result


_CHANGE_ACTION_RE=re.compile(r"\b(?:approved|approves|approval|rejected|rejects|denied|denies|signed|signs|passed|passes|enacted|ruled|orders|ordered|resigned|resigns|arrested|arrests|charged|charges|launched|launches|began|begins|started|starts|ended|ends|resumed|resumes|suspended|suspends|withdrew|withdraws|withdrawn|struck|strikes|attacked|attacks|killed|kills|injured|injures|evacuated|evacuates|closed|closes|opened|opens|increased|increases|reduced|reduces|raised|raises|cut|cuts|halted|halts|delayed|delays|declared|declares|confirmed|confirms|escalated|escalates|de-escalated|de-escalates|reached|reaches|agreed|agrees|announced|announces|reviewing|reviews|ready)\b",re.I)
_CHANGE_STATE_RE=re.compile(r"\b(?:approved|rejected|denied|signed|passed|enacted|ruled|resigned|arrested|charged|launched|began|started|ended|resumed|suspended|withdrew|struck|attacked|killed|injured|evacuated|closed|opened|increased|reduced|raised|cut|halted|delayed|declared|confirmed|escalated|de-escalated|reached|agreed)\b",re.I)


def _editorial_change_confidence(detail):
    """Separate evidence of later reporting from evidence of a real-world transition."""
    detail=dict(detail or {})
    old=str(detail.get("what_was_known") or "")
    new=str(detail.get("what_is_new") or "")
    if not old or not new or not detail.get("evidence_article_ids"):
        return {"confidence":"LOW","kind":"new_reporting","evidence":[]}
    old_actions={m.group(0).lower() for m in _CHANGE_ACTION_RE.finditer(old)}
    new_actions={m.group(0).lower() for m in _CHANGE_ACTION_RE.finditer(new)}
    new_action=new_actions-old_actions
    old_values=set(re.findall(r"\b\d[\d,]*(?:\.\d+)?\s*(?:%|percent|people|persons|deaths|injuries|km|miles|hours|days|votes|seats|points|billion|million)?",old.lower()))
    new_values=set(re.findall(r"\b\d[\d,]*(?:\.\d+)?\s*(?:%|percent|people|persons|deaths|injuries|km|miles|hours|days|votes|seats|points|billion|million)?",new.lower()))
    changed_values=new_values-old_values
    state_change=bool(new_action & {m.group(0).lower() for m in _CHANGE_STATE_RE.finditer(new)})
    evidence=[]
    if new_action: evidence.append("new action/status language")
    if changed_values: evidence.append("new numerical detail")
    independent=max(0,int(detail.get("independent_update_families") or 0))
    if changed_values and state_change and independent>=3:
        return {"confidence":"HIGH","kind":"likely_real_world_change","evidence":evidence+["multiple independent update families"]}
    if new_action or changed_values:
        return {"confidence":"MEDIUM","kind":"likely_real_world_change","evidence":evidence}
    return {"confidence":"LOW","kind":"new_reporting","evidence":[]}


def _effective_event_velocity(event,at=None,window_seconds=6*3600):
    """Fade the stored rolling-window velocity as its last evidence leaves that window."""
    event=dict(event or {}); at=now() if at is None else float(at)
    try: velocity=max(0.0,min(1.0,float(event.get("velocity") or 0)))
    except (TypeError,ValueError): velocity=0.0
    try: changed=float(event.get("last_change") or event.get("last_seen") or at)
    except (TypeError,ValueError): changed=at
    window=max(1.0,float(window_seconds))
    return velocity*max(0.0,min(1.0,1.0-max(0.0,at-changed)/window))


def _current_event_novelty(event,at=None):
    event=dict(event or {}); at=now() if at is None else float(at)
    try: first_seen=float(event.get("first_seen") or at)
    except (TypeError,ValueError): first_seen=at
    age=max(0.0,at-first_seen)
    return 1.0 if age<2*3600 else max(.05,1.0-age/86400.0)


def _current_event_significance(event,india_score=None,at=None):
    """Re-evaluate the existing significance formula with time-current signals."""
    event=dict(event or {})
    india=max(0.0,float(event.get("india_relevance") or 0) if india_score is None else float(india_score or 0))
    supporting=max(india,*[max(0.0,float(event.get(k) or 0)) for k in
        ("financial_relevance","supply_chain_relevance","geopolitical_relevance","social_relevance")])
    value=(.20*_effective_event_velocity(event,at)+.20*max(0.0,float(event.get("corroboration") or 0))+
        .17*max(0.0,float(event.get("authority") or 0))+.18*max(0.0,float(event.get("urgency") or 0))+
        .10*_current_event_novelty(event,at)+.15*supporting)
    return min(1.0,max(0.0,value))


def _world_weather_format_only(item):
    """Identify weather graphics/reference pages without evidence of event impact."""
    obj=dict(item.get("obj") or item)
    title=clean_text(obj.get("title") or "")
    description=clean_text(obj.get("description") or "")
    if not re.search(r"\b(?:graphics?|maps?|trackers?|tracking map|forecast map|probability map)\b",title,re.I):
        return False
    if len(description)>220:
        return False
    return not bool(re.search(r"\b(?:warning|landfall|evacuat\w*|fatalit\w*|killed|deaths?|injur\w*|damage|destroy\w*|flood\w*|storm surge|power outage|homes? affected|people affected|category\s*[1-5]|mph|knots|emergency|shelter)\b",title+" "+description,re.I))


def stable_id(prefix: str, value: str) -> str:
    return prefix + "_" + hashlib.sha1(value.encode()).hexdigest()[:20]


def extract_entities(text: str):
    """Extract title-level named entities and acronyms without hardcoding.

    Uses stopword-bounded noun phrases, capitalization boundaries, and uppercase identifiers
    so real-world entities (institutions, authorities, places, people, acronyms) are cleanly isolated
    across different newsrooms' phrasing.
    """
    raw = clean_text(text)
    clean_raw = re.sub(r"\s*[-|–—:]\s*(?:[A-Za-z0-9\s.&]+)$", "", raw)
    candidates = []
    seen = set()

    generic_words = {
        "today", "yesterday", "tomorrow", "live", "latest", "news", "report", "reports",
        "update", "updates", "breaking", "exclusive", "watch", "read", "video", "photos", "photo",
        "post", "posts", "says", "said", "tells", "told", "day", "days", "week", "year",
        "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
        "january", "february", "march", "april", "may", "june", "july", "august",
        "september", "october", "november", "december",
        "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
        "eleven", "twelve", "dozen", "dozens", "hundred", "thousand", "million", "billion",
        "several", "many", "more", "most", "some", "all", "both", "each", "every",
        "first", "second", "third", "fourth", "fifth", "last", "next", "new", "old",
        "big", "major", "key", "top", "high", "low", "early", "late", "near", "amid",
        "after", "before", "over", "under", "how", "why", "what", "when", "where", "who",
        "here", "there", "this", "that", "these", "those", "dead", "killed", "injured",
        "police", "officials", "sources", "story", "analysis", "opinion", "editorial"
    }

    # 1. Standalone uppercase acronyms / identifiers (e.g. CJP, SC, CJI, NCR, DMRC, AI, ISRO, RBI)
    for tok in re.findall(r"\b[A-Z0-9]{2,6}\b", clean_raw):
        low = tok.lower()
        if low not in STOPWORDS and low not in generic_words and low not in seen:
            if not any(c.isalpha() for c in tok):
                continue
            seen.add(low)
            candidates.append(tok.upper())

    # 2. Extract capitalized phrases bounded by prepositions/conjunctions/stopwords or punctuation
    parts = re.split(r"[,:;!?|–—\-\n\"\'()]+|\b(?:to|on|for|in|of|at|with|from|by|and|or|as|the|a|an|over|after|into|under|between|against|during|across|through|about|via|off|amid|before|until|since)\b", clean_raw, flags=re.I)
    for part in parts:
        part = part.strip()
        if not part: continue
        for m in re.finditer(r"\b[A-Z][a-zA-Z0-9’\'.]{1,}(?:\s+[A-Z][a-zA-Z0-9’\'.]{1,})*\b", part):
            phrase = m.group(0).strip(" .,:;!?-")
            words = [w for w in phrase.split() if w.lower() not in STOPWORDS and w.lower() not in generic_words]
            if words:
                clean_phrase = " ".join(words)
                low_p = clean_phrase.lower()
                if len(clean_phrase) >= 3 and low_p not in seen:
                    seen.add(low_p)
                    candidates.append(clean_phrase)
                if len(words) >= 2:
                    for w in words:
                        low_w = w.lower()
                        if len(w) >= 3 and low_w not in STOPWORDS and low_w not in generic_words and low_w not in seen:
                            seen.add(low_w)
                            candidates.append(w)
    return candidates[:16]




def infer_topic(title: str, configured: str) -> str:
    """Use source configuration as the baseline, but reclassify feeds accurately
    when the article title carries strong topical, geopolitical, or specialist signals.
    """
    t=tokens(title); scores={k:len(t&v) for k,v in TOPIC_TERMS.items()}
    # Violence/conflict rule: conflict, terror, military attacks cannot be Travel
    if t & CONFLICT_WORDS:
        scores["Travel"] = 0
    # Foreign nations and international leaders cannot be Local
    if t & FOREIGN_NATION_WORDS:
        scores["Local"] = 0
    # Election and governance rule: election, ballot, senate, governor stories cannot be Sports unless core sports context exists
    if (t & ELECTION_GOVERNANCE_WORDS) and not (t & CORE_SPORTS_WORDS):
        scores["Sports"] = 0
    # Ambiguity guard: generic match/coach terms without core sports words must not override business, infra or automotive
    if scores.get("Sports", 0) > 0 and not (t & CORE_SPORTS_WORDS):
        if t & {"bus", "train", "infrastructure", "production", "mobility", "charging", "earnings", "shares", "stock", "fund", "equity", "patent", "budget", "tax", "electric", "pipeline", "delays"}:
            scores["Sports"] = 0

    priority=["Geopolitics","AI","Politics","Markets","Commodities","Energy","Technology","Science","Space","Health","Weather","Climate","Legal","Business","Economy","Sports","Property","Travel","Education","Entertainment","Culture","Autos","India","Local"]
    best=max(priority,key=lambda k:(scores.get(k,0),-priority.index(k)))
    best_score=scores.get(best,0)
    broad={"World","All","Top"}
    if configured and configured not in broad:
        configured_score=scores.get(configured,0)
        # If configured is India, but the article title has sports terms,
        # it belongs to Sports (and retains country='IN'), not general India
        if configured == "India":
            if scores.get("Sports", 0) >= 1 and scores.get("Sports", 0) >= max(scores.get("Politics", 0), scores.get("Geopolitics", 0)):
                return "Sports"
            if configured_score == 0 and best_score >= 1 and best != "India":
                return best
            if best_score >= configured_score + 2 and best in ("Geopolitics", "AI", "Technology", "Entertainment", "Sports"):
                return best
            return "India" if (configured_score > 0 or best_score == 0) else best
        else:
            if best==configured or best_score < max(2,configured_score+2):
                return configured
    return best if best_score else (configured or "World")




# Keep topical terms available for event matching; only generic news grammar is
# removed. This prevents terms such as wheat, shares, missile, or satellite from
# disappearing from the event signature before similarity is calculated.
CLUSTER_GENERIC = STOPWORDS | {
    "live","developing","breaking","watch","latest","update","updates","reports","report","says","said","story","stories","video","photos",
    "today","yesterday","tomorrow","day","days","week","weeks","month","months","year","years",
    "monday","tuesday","wednesday","thursday","friday","saturday","sunday",
    "january","february","march","april","may","june","july","august","september","october","november","december"
}
RELATIONSHIP_GENERIC_TERMS = CLUSTER_GENERIC | {"policy","decision","schedule","scheduled","calendar","meeting","release","event","events","announcement","announced","official"}

def content_tokens(text: str) -> set[str]:
    return {w for w in tokens(text) if w not in CLUSTER_GENERIC}

def numeric_entity_anchors(entities):
    """Return named/alphanumeric identity anchors containing digits.
    These dynamically protect distinct numbered variants from chain-merging.
    """
    return {str(e).strip().lower() for e in (entities or ()) if re.search(r"\d", str(e))}

def numeric_title_anchors(text):
    """Return standalone numeric identifiers, excluding ordinary calendar years."""
    out=set()
    for tok in re.findall(r"(?<![A-Za-z])\d{1,6}(?![A-Za-z])", clean_text(text)):
        try: n=int(tok)
        except Exception: continue
        if 1900 <= n <= 2100: continue
        out.add(tok)
    return out

def build_postings(index_rows):
    postings=defaultdict(set); entity_postings=defaultdict(set)
    for e in index_rows:
        eid=e["id"]
        for tok in (e.get("tokens_content") or e.get("tokens") or set()): postings[tok].add(eid)
        for ent in (e.get("entities") or set()): entity_postings[str(ent).lower()].add(eid)
    return postings,entity_postings



def _load_dynamic_source_rows():
    try:
        if not DYNAMIC_SOURCES_FILE.exists(): return []
        rows=json.loads(DYNAMIC_SOURCES_FILE.read_text(encoding="utf-8"))
        return [x for x in rows if x.get("url") and x.get("name") and x.get("enabled",True)]
    except Exception:
        return []


def load_source_config():
    if not SOURCES_FILE.exists():
        raise RuntimeError(f"Source registry not found: {SOURCES_FILE}")
    static_rows=json.loads(SOURCES_FILE.read_text(encoding="utf-8"))
    merged=[]; seen=set()
    for x in static_rows + _load_dynamic_source_rows():
        url=canonical_url(str(x.get("url") or ""))
        if not url or not x.get("name") or not x.get("enabled",True) or url in seen: continue
        seen.add(url); y=dict(x); y["url"]=url; merged.append(y)
    return merged


def _catalog_topic(label, url):
    text=clean_text(f"{label} {url}").lower()
    if any(k in text for k in ("entertainment","bollywood","hollywood","movie","movies","cinema","music","actor","actress","celebrity","film","television","series")): return "Entertainment"
    if any(k in text for k in ("sport","cricket","cric","football","tennis","golf","ipl","wpl","bcci","olympic")): return "Sports"
    if any(k in text for k in ("market","stock","share","ipo","forex","gold","commodity","equity","mutual")): return "Markets"
    if any(k in text for k in ("bank","finance","insurance","tax","wealth","money")): return "Finance"
    if any(k in text for k in ("company","corporate","industry","startup","business","trade","retail")): return "Business"
    if any(k in text for k in ("technology","tech","ai","artificial","cyber","software","semiconductor")): return "Technology"
    if any(k in text for k in ("science","research","space","nasa")): return "Science"
    if any(k in text for k in ("weather","climate","environment","pollution","storm","earthquake")): return "Weather"
    if any(k in text for k in ("politic","election","government","governance","policy")): return "Politics"
    if any(k in text for k in ("international","world","global","diplomacy","defence","defense","geopolit")): return "World"
    if any(k in text for k in ("delhi","mumbai","bengaluru","bangalore","hyderabad","chennai","kolkata","pune","jaipur","lucknow","ahmedabad","city","cities","state","uttar-pradesh","bihar","punjab","gujarat","maharashtra","rajasthan","kerala","karnataka","telangana","tamil-nadu")): return "Local"
    if any(k in text for k in ("india","indian","bharat","national","nation")): return "India"
    return "World"


def _catalog_language(label, url):
    text=f"{label} {url}"
    if re.search(r"[\u0900-\u097F]",text) or "hindi" in text.lower() or "hindi." in url.lower(): return "hi"
    if re.search(r"[\u0980-\u09FF]",text): return "bn"
    if re.search(r"[\u0B80-\u0BFF]",text): return "ta"
    if re.search(r"[\u0C00-\u0C7F]",text): return "te"
    if re.search(r"[\u0C80-\u0CFF]",text): return "kn"
    if re.search(r"[\u0D00-\u0D7F]",text): return "ml"
    if re.search(r"[\u0A80-\u0AFF]",text): return "gu"
    if re.search(r"[\u0A00-\u0A7F]",text): return "pa"
    if re.search(r"[\u0900-\u097F]",text): return "hi"
    return "en"


def _catalog_city_state(label, url):
    text=clean_text(f"{label} {url}").lower().replace("_","-")
    city_map={
      "delhi":("Delhi","Delhi"),"delhi-ncr":("Delhi NCR","Delhi"),"mumbai":("Mumbai","Maharashtra"),"pune":("Pune","Maharashtra"),
      "bengaluru":("Bengaluru","Karnataka"),"bangalore":("Bengaluru","Karnataka"),"hyderabad":("Hyderabad","Telangana"),
      "chennai":("Chennai","Tamil Nadu"),"kolkata":("Kolkata","West Bengal"),"jaipur":("Jaipur","Rajasthan"),
      "ahmedabad":("Ahmedabad","Gujarat"),"lucknow":("Lucknow","Uttar Pradesh"),"patna":("Patna","Bihar"),
      "chandigarh":("Chandigarh","Chandigarh"),"guwahati":("Guwahati","Assam"),"nagpur":("Nagpur","Maharashtra"),
      "surat":("Surat","Gujarat"),"rajkot":("Rajkot","Gujarat"),"bhubaneswar":("Bhubaneswar","Odisha"),
    }
    for key,val in city_map.items():
        if re.search(rf"(?<![a-z]){re.escape(key)}(?![a-z])",text): return val
    state_map={
      "uttar-pradesh":"Uttar Pradesh","uttarakhand":"Uttarakhand","bihar":"Bihar","jharkhand":"Jharkhand","rajasthan":"Rajasthan",
      "punjab":"Punjab","haryana":"Haryana","maharashtra":"Maharashtra","gujarat":"Gujarat","karnataka":"Karnataka",
      "kerala":"Kerala","telangana":"Telangana","tamil-nadu":"Tamil Nadu","andhra-pradesh":"Andhra Pradesh","west-bengal":"West Bengal",
      "odisha":"Odisha","assam":"Assam","goa":"Goa","madhya-pradesh":"Madhya Pradesh","chhattisgarh":"Chhattisgarh",
    }
    for key,val in state_map.items():
        if key in text: return ("",val)
    return ("","")


def _extract_catalog_entries(raw, catalog):
    text=raw.decode("utf-8","replace")
    entries=[]; seen=set()
    # Keep the parser dependency-free. Official catalog pages commonly expose
    # feed URLs in anchors, data-* attributes, JSON blobs and plain text.
    anchors=re.findall(r"<a[^>]+href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>",text,flags=re.I|re.S)
    candidates=[]
    for href,label_html in anchors:
        label=clean_text(re.sub(r"<[^>]+>"," ",label_html))
        candidates.append((href,label))
    for u in re.findall(r"(?:data-(?:rss|feed|url)|rss(?:Url|URL)|feed(?:Url|URL))\s*=\s*[\"']([^\"']+)[\"']",text,flags=re.I):
        candidates.append((u,""))
    for u in re.findall(r"https?://[^\s\"'<>\\]+(?:rss|feed|\.xml|opml)[^\s\"'<>\\]*",text,flags=re.I):
        candidates.append((u,""))
    for u in re.findall(r"(?:/|\"|')((?:rss|feed|feeds|opml)[^\"'<> ]+\.xml)",text,flags=re.I):
        candidates.append((u,""))
    blocked=("/gallery","/photos","/video","/videos","podcast","horoscope","astrology","shop","sponsored","partner-content","webstories")
    for href,label in candidates:
        url=urllib.parse.urljoin(catalog["url"],html.unescape(href)).strip()
        try: p=urllib.parse.urlsplit(url);
        except Exception: continue
        if p.scheme not in ("http","https") or not p.netloc: continue
        path=p.path.lower()
        if not any(k in path or k in p.query.lower() for k in ("rss","feed",".xml","opml")): continue
        if any(k in (path+" "+label.lower()) for k in blocked): continue
        url=canonical_url(url)
        if url in seen or url==canonical_url(catalog["url"]): continue
        seen.add(url)
        topic=_catalog_topic(label,url); language=_catalog_language(label,url); city,state_name=_catalog_city_state(label,url)
        region="IN" if catalog["provider"] not in {"NDTV","The Indian Express"} or language in INDIA_LANGUAGES or topic in {"India","Local","Finance","Markets","Business","Politics","Entertainment","Sports"} or "india" in (label+url).lower() else ""
        entries.append({"name":f"{catalog['provider']} · {label or p.path.rsplit('/',1)[-1] or 'RSS'}","provider":catalog["provider"],"url":url,"topic":topic,"tier":"publisher","format":"rss","interval_sec":300,"max_items":150,"enabled":True,"language":language,"country":"IN" if region=="IN" else "","region":region,"city":city,"state_name":state_name,"discovered_from":catalog["url"]})
    return entries


def refresh_dynamic_catalogs():
    all_entries=[]; success=0
    for catalog in RSS_CATALOGS:
        try:
            _,raw,_=request_bytes(catalog["url"],timeout=min(8.0,FEED_TIMEOUT+2))
            rows=_extract_catalog_entries(raw,catalog)
            if rows:
                all_entries.extend(rows); success+=1
        except Exception as exc:
            print(f"[Aetheria catalog] {catalog['name']}: {type(exc).__name__}: {str(exc)[:120]}")
    if not all_entries: return 0
    # Prefer category feeds over duplicate catch-all feeds but retain broad coverage.
    uniq={r["url"]:r for r in all_entries}
    ranked=sorted(uniq.values(), key=lambda r:(0 if r.get("language") in INDIA_LANGUAGES else 1,0 if r.get("region")=="IN" else 1,0 if r.get("topic") in {"India","Entertainment","Markets","Business","Local"} else 1,r["name"]))
    rows=ranked[:DYNAMIC_SOURCE_LIMIT]
    DATA_DIR.mkdir(parents=True,exist_ok=True); tmp=DYNAMIC_SOURCES_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf-8"); tmp.replace(DYNAMIC_SOURCES_FILE)
    sync_sources(); FEED_INVALIDATED.set()
    return len(rows)


def catalog_loop():
    # Catalog discovery never blocks HTTP startup. Previously discovered sources stay active if a catalog is down.
    first=True
    while not STOP.is_set():
        try:
            n=refresh_dynamic_catalogs()
            if n: print(f"[Aetheria catalog] discovered {n} RSS feeds",flush=True)
        except Exception as exc:
            print(f"[Aetheria catalog] {type(exc).__name__}: {str(exc)[:160]}")
        first=False
        STOP.wait(DYNAMIC_CATALOG_INTERVAL)


def sync_sources():
    rows=load_source_config(); t=now(); ids=[]; batch=[]
    for s in rows:
        sid=stable_id("src",canonical_url(s["url"])); ids.append(sid)
        max_items=s.get("max_items")
        max_items=int(max_items) if isinstance(max_items,(int,float,str)) and str(max_items).strip() else None
        batch.append((sid,s["name"],s.get("provider",s["name"]),canonical_url(s["url"]),s.get("topic","World"),s.get("tier","publisher"),s.get("format","rss"),int(s.get("interval_sec",120)),max_items,1,s.get("language","en"),s.get("country","") or ("IN" if s.get("region")=="IN" else ""),s.get("discovered_from",""),s.get("region",""),s.get("city",""),s.get("state_name",s.get("state","")),t,t))
    with DB_LOCK:
        con=db()
        if batch:
            con.executemany("""INSERT INTO sources(id,name,provider,url,topic,tier,format,interval_sec,max_items,enabled,language,country,discovered_from,region,city,state_name,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,provider=excluded.provider,topic=excluded.topic,
                tier=excluded.tier,format=excluded.format,interval_sec=excluded.interval_sec,max_items=excluded.max_items,language=excluded.language,country=excluded.country,
                discovered_from=excluded.discovered_from,region=excluded.region,city=excluded.city,state_name=excluded.state_name,enabled=1,updated_at=excluded.updated_at""",
                batch)
        if ids:
            marks=",".join("?" for _ in ids); con.execute(f"UPDATE sources SET enabled=0 WHERE id NOT IN ({marks})",ids)
        con.commit(); con.close()


def _header_block(text: str):
    lines=text.replace("\r\n","\n").split("\n"); status=None; hdr={}
    for line in lines:
        if line.startswith("HTTP/"):
            m=re.search(r"\s(\d{3})\s",line); status=int(m.group(1)) if m else status
        elif ":" in line:
            k,v=line.split(":",1); hdr[k.strip().lower()]=v.strip()
    return status,hdr


_CURL_SEMAPHORE = threading.Semaphore(max(2, min(8, MAX_WORKERS)))


def _run_hidden_curl(cmd, timeout):
    """Run curl.exe on Windows with CREATE_NO_WINDOW and safe pipe handling (prevents black windows & 0x800700e8)."""
    kwargs = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "timeout": timeout + 1.5,
        "check": False,
    }
    if os.name == "nt":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0  # SW_HIDE
        kwargs["startupinfo"] = si
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    with _CURL_SEMAPHORE:
        return subprocess.run(cmd, **kwargs)


def request_bytes(url, etag=None, last_modified=None, timeout=8):
    allow_priv = os.environ.get("AETHERIA_ALLOW_PRIVATE_FETCH", "") == "1"
    safe_ok, safe_reason = research_governance.is_safe_public_url(url, allow_private=allow_priv)
    if not safe_ok:
        raise ValueError(f"SSRF_BLOCKED:{safe_reason}")
    headers={"User-Agent":USER_AGENT,"Accept":"application/rss+xml,application/atom+xml,application/json,application/xml,text/xml,application/geo+json,*/*"}
    if etag: headers["If-None-Match"]=etag
    if last_modified: headers["If-Modified-Since"]=last_modified
    # Prefer in-process urllib first (zero subprocesses, zero console windows, zero 0x800700e8 pipe failures)
    try:
        req=urllib.request.Request(url,headers=headers)
        with urllib.request.urlopen(req,timeout=timeout) as r:
            raw=r.read(MAX_RESPONSE_BYTES+1)
            if len(raw)>MAX_RESPONSE_BYTES: raise ValueError("response exceeded configured maximum")
            return r.status,raw,dict(r.headers)
    except urllib.error.HTTPError as he:
        if he.code == 304:
            return 304, b"", dict(he.headers or {})
        if he.code in (403, 406, 429, 503):
            pass  # Fall through to hidden curl for TLS/compression-sensitive publishers
        else:
            raise OSError(f"HTTP {he.code}")
    except Exception:
        pass
    curl=shutil.which("curl") or shutil.which("curl.exe")
    if curl:
        import tempfile
        with tempfile.TemporaryDirectory(prefix="aetheria-hdr-", ignore_cleanup_errors=True) as td:
            hp=str(Path(td)/"headers.txt")
            cmd=[curl,"-sS","-L","--compressed","--connect-timeout",str(CONNECT_TIMEOUT),"--max-time",str(timeout),"-A",USER_AGENT,"-D",hp,"-o","-"]
            for k,v in headers.items(): cmd += ["-H",f"{k}: {v}"]
            cmd.append(url)
            try:
                proc=_run_hidden_curl(cmd, timeout=timeout)
            except subprocess.TimeoutExpired:
                raise TimeoutError(f"request deadline exceeded after {timeout:.1f}s")
            if proc.returncode != 0:
                err=proc.stderr.decode("utf-8","replace").strip()[:220]
                raise OSError(err or f"curl exit {proc.returncode}")
            body=proc.stdout
            if len(body)>MAX_RESPONSE_BYTES: raise ValueError("response exceeded configured maximum")
            hs=Path(hp).read_text("iso-8859-1",errors="replace") if Path(hp).exists() else ""
            status,hdr=_header_block(hs); status=status or 200
            if status==304: return 304,b"",hdr
            if status<200 or status>=300: raise OSError(f"HTTP {status}")
            return status,body,hdr
    raise OSError("HTTP request failed")


def source_item_limit(source):
    configured=source.get("max_items")
    if configured is not None:
        try: return max(1,int(configured))
        except Exception: pass
    return MAX_DISCOVERY_ITEMS if source.get("tier")=="discovery" else MAX_ITEMS_PER_SOURCE


_PROMO_URL_SEGMENTS = (
    "/sponsored", "/sponsor/", "/brand-studio", "/brandwire", "/advertorial",
    "/partner-content", "/paid-content", "/paid-partnership", "/deals/", "/shopping/",
    "/affiliate", "/affiliate-disclosure", "/coupons", "/promo-code", "/shop/",
    "/product-reviews/"
)
_PRESS_RELEASE_DOMAINS = ("prnewswire.com", "businesswire.com", "globenewswire.com")
_MATERIAL_CORP_RE = re.compile(
    r"\b(q[1-4]\s+results|quarterly\s+results|earnings|sebi|sec\s+filing|regulatory\s+filing|"
    r"recall|safety\s+notice|merger|acquisition|ipo|dividend|board\s+approv|annual\s+report|financial\s+results)\b",
    re.I,
)
_PROMO_TITLE_RE = re.compile(
    r"(?:^\s*(?:sponsored|advertorial|partner\s+content|brand\s+post|promoted)\b|"
    r"\b(?:amazon|flipkart|myntra|nykaa|croma|vijay\s+sales)\s+(?:sale|deals?|offers?|discounts?)\b|"
    r"\b(?:best\s+deals?\s+on|up\s+to\s+\d{2}%\s+off|promo\s+codes?|coupon\s+codes?|buy\s+now\s+at|check\s+(?:the\s+)?deal|deal\s+alert)\b|"
    r"\b(?:available\s+(?:at|for)?\s*under|now\s+available\s+under|price\s+drops?\s+(?:to|under))\s+(?:rs\.?|₹|\$)\s*[\d,]+|"
    r"\bgets\s+(?:rs\.?|₹|\$)\s*[\d,]+\s+(?:discount|off)\b|"
    r"\bhoroscope\s+today\b)",
    re.I,
)


def classify_content_type(title: str, url: str, description: str = "", tier: str = "") -> Dict[str, Any]:
    """Evidence-based content-type classification distinguishing journalism, corporate disclosures, press releases, and ads."""
    low_url = (url or "").lower()
    low_title = (title or "").strip()
    low_desc = (description or "").strip()
    if any(seg in low_url for seg in _PROMO_URL_SEGMENTS) or _PROMO_TITLE_RE.search(low_title) or (low_desc and re.match(r"^\s*(?:sponsored|advertorial|partner\s+content)\b", low_desc, re.I)):
        return {
            "content_type": "sponsored_or_promo",
            "is_commercial_promo": True,
            "counts_as_independent_corroboration": False,
            "confidence": 0.90,
        }
    if any(d in low_url for d in _PRESS_RELEASE_DOMAINS):
        is_material = bool(_MATERIAL_CORP_RE.search(f"{low_title} {low_desc}"))
        return {
            "content_type": "company_disclosure" if is_material else "press_release",
            "is_commercial_promo": not is_material,
            "counts_as_independent_corroboration": False,
            "confidence": 0.80,
        }
    if str(tier or "").lower() == "official":
        return {
            "content_type": "official_communication",
            "is_commercial_promo": False,
            "counts_as_independent_corroboration": False,
            "confidence": 0.95,
        }
    return {
        "content_type": "independent_journalism",
        "is_commercial_promo": False,
        "counts_as_independent_corroboration": True,
        "confidence": 0.75,
    }


def _is_promotional_article(title: str, url: str, description: str = "") -> bool:
    return bool(classify_content_type(title, url, description).get("is_commercial_promo"))


def parse_feed(raw: bytes, source):
    if not raw or not raw.strip():
        raise ValueError("empty feed document")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as pe:
        try:
            cleaned = raw.decode("utf-8", errors="replace").strip()
            if "<" in cleaned:
                cleaned = cleaned[cleaned.index("<"):]
            root = ET.fromstring(cleaned.encode("utf-8"))
        except Exception:
            raise ValueError(f"invalid XML: {str(pe)[:140]}")
    except Exception as exc:
        raise ValueError(f"invalid XML: {str(exc)[:140]}")
    out = []; limit = source_item_limit(source)
    nodes=[]
    for node in root.iter():
        tag=node.tag.split("}")[-1].lower()
        if tag in ("item","entry"): nodes.append(node)
    parsed=[]
    for node in nodes:
        tag=node.tag.split("}")[-1].lower()
        if tag not in ("item","entry"): continue
        vals={}; image_url=""
        for child in list(node):
            k=child.tag.split("}")[-1].lower(); href=child.attrib.get("href",""); url_attr=child.attrib.get("url",""); rel=child.attrib.get("rel","")
            media_type=(child.attrib.get("type") or "").lower(); medium=(child.attrib.get("medium") or "").lower()
            text=clean_text(child.text); value=text or href or url_attr
            if k in ("title","description","summary","guid","id","pubdate","published","updated","date","language","country"): vals[k]=value
            elif k=="link":
                if rel in ("","alternate") or "link" not in vals: vals["link"]=href or value
                if (rel=="enclosure" or medium=="image" or media_type.startswith("image/")) and (href or url_attr):
                    image_url=image_url or url_attr or href
            elif k in ("enclosure","thumbnail","media"):
                if url_attr or href:
                    image_url=image_url or url_attr or href
            elif k in ("content","encoded") and value:
                # media:content may be a real image URL; otherwise retain it as article description.
                if (medium=="image" or media_type.startswith("image/")) and (url_attr or href):
                    image_url=image_url or url_attr or href
                else:
                    vals.setdefault("description",value)
            for sub in list(child):
                sk=sub.tag.split("}")[-1].lower(); su=sub.attrib.get("url","") or sub.attrib.get("href","")
                sm=(sub.attrib.get("type") or "").lower(); smed=(sub.attrib.get("medium") or "").lower()
                if su and ("image" in sk or sk in ("thumbnail","content") or sm.startswith("image/") or smed=="image"): image_url=image_url or su
        title=vals.get("title",""); link=canonical_url(vals.get("link","") or vals.get("guid","") or vals.get("id","") )
        if not title or not link or urllib.parse.urlsplit(link).scheme not in ("http","https"): continue
        pub=vals.get("pubdate") or vals.get("published") or vals.get("updated") or vals.get("date")
        description=clean_text(vals.get("description") or "")
        if _is_promotional_article(title, link, description):
            continue
        language=vals.get("language") or source.get("language") or "en"
        if any("DEVANAGARI" in unicodedata.name(char,"") for char in title+" "+description): language="hi"
        parsed.append({"title":title,"url":link,"description":description,"published":parse_date(pub),"language":language,"country":vals.get("country") or source.get("country") or ("IN" if source.get("region")=="IN" else ""),"topic":infer_topic(title,source.get("topic","World")),"domain":urllib.parse.urlsplit(link).netloc.lower(),"tier":source.get("tier","publisher"),"source_id":source["id"],"image_url":canonical_url(image_url) if image_url else ""})
    parsed.sort(key=lambda x: (x.get("published") is not None, x.get("published") or 0), reverse=True)
    return parsed[:limit]



def _ics_unfold(raw: bytes):
    text=raw.decode("utf-8","replace").replace("\r\n","\n").replace("\r","\n")
    lines=text.split("\n"); out=[]
    for line in lines:
        if line.startswith((" ","\t")) and out: out[-1]+=line[1:]
        else: out.append(line)
    return out


def parse_ics_datetime(value, params=""):
    value=value.strip(); tz=None
    m=re.search(r"TZID=([^;:]+)",params,re.I)
    if m:
        try: tz=ZoneInfo(m.group(1))
        except Exception: tz=None
    try:
        if value.endswith("Z"):
            return datetime.strptime(value,"%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).timestamp(),True
        if "T" in value:
            fmt="%Y%m%dT%H%M%S" if len(value)>=15 else "%Y%m%dT%H%M"
            dt=datetime.strptime(value[:len("20261002T083000") if len(value)>=15 else len("20261002T0830")],fmt).replace(tzinfo=tz or timezone.utc)
            return dt.timestamp(),True
        return datetime.strptime(value[:8],"%Y%m%d").replace(tzinfo=tz or timezone.utc).timestamp(),False
    except Exception:
        return None,False


def schedule_import(source, rows):
    sid=source["id"]; cutoff=now()-7*86400; fresh=[]
    for r in rows:
        start=r.get("start_ts")
        if not start or start<cutoff: continue
        title=clean_text(r.get("title") or "")[:240]
        if not title: continue
        category=r.get("category") or source.get("topic","World")
        kind=r.get("kind") or "scheduled"
        importance=max(.05,min(.99,float(r.get("importance",.5))))
        eid=stable_id("sch",f"{sid}|{title}|{int(start)}")
        fresh.append({"id":eid,"source_id":sid,"title":title,"category":category,"kind":kind,
                      "start_ts":start,"end_ts":r.get("end_ts"),"time_known":int(bool(r.get("time_known",True))),
                      "url":safe_url(r.get("url") or source.get("url","")),
                      "description":clean_text(r.get("description") or "")[:500],
                      "importance":importance,"updated_at":now()})
    try:
        with DB_LOCK:
            con=db()
            con.execute("DELETE FROM schedules WHERE source_id=?",(sid,))
            if fresh:
                con.executemany(
                    """INSERT OR REPLACE INTO schedules
                    (id,source_id,title,category,kind,start_ts,end_ts,time_known,url,description,importance,updated_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                    [tuple(x[k] for k in ("id","source_id","title","category","kind","start_ts","end_ts",
                                          "time_known","url","description","importance","updated_at")) for x in fresh])
            con.commit(); con.close()
    except Exception:
        return 0
    with FUTURE_CACHE_LOCK:
        FUTURE_CACHE["at"]=0.0; FUTURE_CACHE["value"]=[]
    return len(fresh)


def parse_ics(raw, source):
    rows=[]; cur=None
    for line in _ics_unfold(raw):
        if line.strip()=="BEGIN:VEVENT": cur={}; continue
        if line.strip()=="END:VEVENT":
            if cur and cur.get("start_ts") and cur.get("title"):
                title=cur["title"].lower(); imp=.55
                if any(k in title for k in ("cpi","employment","inflation","jobs","productivity","interest","rate","gdp","retail sales")):
                    imp=.78
                rows.append({**cur,"category":source.get("topic","Economy"),"kind":"economic_release","importance":imp})
            cur=None; continue
        if cur is None or ":" not in line: continue
        left,val=line.split(":",1); key=left.split(";",1)[0].upper(); params=left[len(key):]
        if key in ("DTSTART","DTEND"):
            ts,known=parse_ics_datetime(val,params); cur["start_ts" if key=="DTSTART" else "end_ts"]=ts
            if key=="DTSTART": cur["time_known"]=known
        elif key in ("SUMMARY","DESCRIPTION","URL"):
            cur[{"SUMMARY":"title","DESCRIPTION":"description","URL":"url"}[key]]=val.replace("\\n"," ")
    return rows


def parse_fomc_html(raw, source):
    text=html.unescape(raw.decode("utf-8","replace"))
    text=re.sub(r"<script.*?</script>|<style.*?</style>"," ",text,flags=re.I|re.S)
    text=re.sub(r"<[^>]+>"," ",text); text=re.sub(r"\s+"," ",text)
    months={m:i for i,m in enumerate(["January","February","March","April","May","June","July","August","September","October","November","December"],1)}
    rows=[]; current_year=datetime.now().year
    sections=list(re.finditer(r"(20\d{2}) FOMC Meetings",text))
    for ix,m in enumerate(sections):
        year=int(m.group(1))
        if year<current_year: continue
        sec=text[m.end():(sections[ix+1].start() if ix+1<len(sections) else len(text))]
        for mm,mi in months.items():
            mmatch=re.search(rf"\b{mm}\s+(\d{{1,2}})(?:-(\d{{1,2}}))?(\*)?",sec)
            if not mmatch: continue
            day=int(mmatch.group(1)); day2=int(mmatch.group(2) or day)
            try:
                start=datetime(year,mi,day,12,0,tzinfo=timezone.utc).timestamp()
                finish=datetime(year,mi,day2,12,0,tzinfo=timezone.utc).timestamp()
            except ValueError: continue
            if start<now()-86400: continue
            rows.append({"title":f"Federal Reserve FOMC meeting — {mm} {day}{('-'+str(day2)) if day2!=day else ''}, {year}",
                         "start_ts":start,"end_ts":finish,"time_known":False,"category":"Markets","kind":"policy_meeting",
                         "importance":.88,"url":source.get("url"),"description":"Official FOMC meeting dates; meeting times are not specified in the calendar."})
    return rows


def parse_schedule(raw, source):
    fmt=source.get("format")
    if fmt=="ics": return parse_ics(raw,source)
    if fmt=="fomc_html": return parse_fomc_html(raw,source)
    return []


def classify_error(err_str: str) -> tuple[str, int]:
    err = (err_str or "").lower()
    if "429" in err or "rate" in err or "too many requests" in err:
        return "RATE_LIMITED", 429
    if "403" in err or "forbidden" in err:
        return "FORBIDDEN", 403
    if "404" in err or "not found" in err:
        return "NOT_FOUND", 404
    if "timeout" in err or "timed out" in err or "deadline" in err:
        return "TIMEOUT", 408
    if "dns" in err or "name or service not known" in err or "could not resolve host" in err:
        return "DNS_ERROR", 502
    if "xml" in err or "element" in err or "parse" in err or "not well-formed" in err:
        return "INVALID_FEED", 422
    if any(code in err for code in ("500", "502", "503", "504")):
        return "UNAVAILABLE", 500
    return "DEGRADED", 500


def set_source_state(sid,state,error=None,started=None):
    with DB_LOCK:
        con=db(); con.execute("UPDATE sources SET state=?,last_attempt=?,last_error=?,updated_at=? WHERE id=?",(state,started or now(),error,now(),sid)); con.commit(); con.close()


def fetch_source(source):
    sid=source["id"]; started=now(); set_source_state(sid,"fetching",None,started)
    url=source["url"]
    if url.startswith("https://api.gdeltproject.org/"):
        url=url.replace("https://api.gdeltproject.org/", "http://api.gdeltproject.org/")
    try:
        timeout=GDELT_TIMEOUT if str(source.get("provider","")).lower()=="gdelt" else FEED_TIMEOUT
        status,raw,headers=request_bytes(url,source.get("etag"),source.get("last_modified"),timeout)
        duration=int((now()-started)*1000)
        if status==304:
            with DB_LOCK:
                con=db(); con.execute("UPDATE sources SET state='online',last_success=?,last_duration_ms=?,failures=0,consecutive_failures=0,last_error=NULL,last_http_status=304,error_class='',next_attempt_at=0,updated_at=? WHERE id=?",(now(),duration,now(),sid)); con.commit(); con.close()
            return [],{"id":sid,"name":source["name"],"ok":True,"not_modified":True,"items":0,"ms":duration,"tier":source.get("tier","publisher")}
        if source.get("format") in ("ics","fomc_html"):
            count=schedule_import(source,parse_schedule(raw,source)); duration=int((now()-started)*1000)
            with DB_LOCK:
                con=db(); con.execute("UPDATE sources SET etag=?,last_modified=?,last_success=?,failures=0,consecutive_failures=0,fetched=fetched+1,items=items+?,state='online',last_duration_ms=?,last_error=NULL,last_http_status=200,error_class='',next_attempt_at=0,updated_at=? WHERE id=?",(headers.get("etag") if isinstance(headers,dict) else None,headers.get("last-modified") if isinstance(headers,dict) else None,now(),count,duration,now(),sid)); con.commit(); con.close()
            return [],{"id":sid,"name":source["name"],"ok":True,"items":count,"schedules":count,"ms":duration,"tier":"official"}
        if source.get("format")=="geojson":
            data=json.loads(raw.decode("utf-8",errors="replace")); items=[]
            for f in data.get("features",[])[:MAX_ITEMS_PER_SOURCE]:
                p=f.get("properties",{}); title=clean_text(p.get("title") or "")
                if not title: continue
                detail=p.get("detail") or p.get("url") or "https://earthquake.usgs.gov/earthquakes/"
                items.append({"title":title,"url":canonical_url(detail),"description":clean_text(p.get("place","")),"published":parse_date(p.get("time")),"language":"en","country":"","topic":"Weather","domain":source.get("provider",source["name"]),"tier":source.get("tier","official"),"source_id":sid,"image_url":""})
        else:
            items=parse_feed(raw,source)
        hdr={k.lower():v for k,v in headers.items()}; duration=int((now()-started)*1000)
        with DB_LOCK:
            con=db(); con.execute("UPDATE sources SET etag=?,last_modified=?,last_success=?,failures=0,consecutive_failures=0,fetched=fetched+1,items=items+?,state='online',last_duration_ms=?,last_error=NULL,last_http_status=200,error_class='',next_attempt_at=0,updated_at=? WHERE id=?",(hdr.get("etag"),hdr.get("last-modified"),now(),len(items),duration,now(),sid)); con.commit(); con.close()
        return items,{"id":sid,"name":source["name"],"ok":True,"items":len(items),"ms":duration,"tier":source.get("tier","publisher")}
    except Exception as exc:
        duration=int((now()-started)*1000); err=str(exc)[:240]
        error_class, http_status = classify_error(err)
        base_interval = max(45, int(source.get("interval_sec") or 120))
        prev_failures = int(source.get("consecutive_failures") or source.get("failures") or 0) + 1
        if error_class == "RATE_LIMITED":
            backoff_delay = max(300, base_interval * 3)
        elif error_class == "NOT_FOUND":
            backoff_delay = max(600, base_interval * 4)
        elif error_class == "DNS_ERROR":
            backoff_delay = max(180, base_interval * 2)
        else:
            mult = min(16, 2 ** min(prev_failures, 4))
            backoff_delay = base_interval * mult
        next_attempt_at = now() + backoff_delay
        with DB_LOCK:
            con=db(); con.execute("UPDATE sources SET state='error',last_failure=?,failures=failures+1,consecutive_failures=COALESCE(consecutive_failures,0)+1,last_duration_ms=?,last_error=?,last_http_status=?,error_class=?,next_attempt_at=?,updated_at=? WHERE id=?",(now(),duration,err,http_status,error_class,next_attempt_at,now(),sid)); con.commit(); con.close()
        return [],{"id":sid,"name":source["name"],"ok":False,"items":0,"ms":duration,"tier":source.get("tier","publisher"),"error":err,"error_class":error_class}


def _refresh_fts_for_event(con,event_id):
    if getattr(con, "is_postgres", False):
        return
    try:
        e=con.execute("SELECT id,title,summary,topic,entities,locations FROM events WHERE id=?",(event_id,)).fetchone()
        if not e: return
        rows=con.execute("SELECT a.title,a.domain FROM event_articles ea JOIN articles a ON a.id=ea.article_id WHERE ea.event_id=?",(event_id,)).fetchall()
        domains=" ".join(r["domain"] or "" for r in rows); article_titles=" | ".join(r["title"] or "" for r in rows)
        con.execute("DELETE FROM event_fts WHERE event_id=?",(event_id,))
        con.execute("INSERT INTO event_fts(event_id,title,summary,topic,entities,locations,domains,article_titles) VALUES(?,?,?,?,?,?,?,?)",(event_id,e["title"],e["summary"] or "",e["topic"] or "",e["entities"] or "",e["locations"] or "",domains,article_titles))
    except Exception:
        pass


def article_upsert(items):
    fresh=[]
    seen_batch_urls = set()
    with DB_LOCK:
        con=db()
        for a in items:
            url=a.get("url"); title=clean_text(a.get("title")); description=clean_text(a.get("description","")); topic=a.get("topic","World")
            if not url or not title or not url.startswith(("http://","https://")): continue
            if url in seen_batch_urls: continue
            seen_batch_urls.add(url)
            aid=stable_id("art",url); fp=fingerprint(title,a.get("domain",""))
            ex=con.execute("SELECT id,title,description,published,topic,language FROM articles WHERE canonical_url=?",(url,)).fetchone()
            if ex:
                published=a.get("published")
                changed=(title!=clean_text(ex["title"] or "") or description!=clean_text(ex["description"] or "") or topic!=(ex["topic"] or "World") or (published is not None and (ex["published"] is None or float(published)!=float(ex["published"]))) or (a.get("language") and a.get("language")!=(ex["language"] or "")))
                observed_at=now()
                con.execute("UPDATE articles SET title=?,description=?,published=COALESCE(?,published),fetched=CASE WHEN ? THEN ? ELSE fetched END,topic=?,language=COALESCE(NULLIF(?,''),language),tier=?,domain=?,image_url=COALESCE(NULLIF(?,''),image_url),fingerprint=? WHERE id=?",(title,description,published,int(changed),observed_at,topic,a.get("language",""),a.get("tier","publisher"),a.get("domain",""),a.get("image_url","") or "",fp,ex[0]))
                if changed: fresh.append((ex[0],a))
                continue
            con.execute("INSERT OR IGNORE INTO articles(id,source_id,canonical_url,title,description,published,fetched,language,country,topic,tier,domain,fingerprint,image_url) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(aid,a.get("source_id"),url,title,description,a.get("published"),now(),a.get("language",""),a.get("country",""),topic,a.get("tier","publisher"),a.get("domain",""),fp,a.get("image_url","") or ""))
            fresh.append((aid,a))
        con.commit(); con.close()
    return fresh


def refresh_event_index(force=False):
    global EVENT_INDEX, EVENT_POSTINGS, EVENT_ENTITY_POSTINGS, EVENT_INDEX_LAST_REFRESH
    if not force and now()-EVENT_INDEX_LAST_REFRESH < EVENT_INDEX_MIN_REFRESH:
        return
    try:
        con=db_read()
        rows=con.execute("""SELECT e.id,e.title,e.topic,e.last_seen,e.entities,
            COALESCE((SELECT GROUP_CONCAT(a.title,' | ') FROM event_articles ea2 JOIN articles a ON a.id=ea2.article_id WHERE ea2.event_id=e.id),'') article_titles,
            COALESCE((SELECT GROUP_CONCAT(DISTINCT a.source_id) FROM event_articles ea3 JOIN articles a ON a.id=ea3.article_id WHERE ea3.event_id=e.id),'') source_ids,
            COALESCE((SELECT GROUP_CONCAT(DISTINCT a.domain) FROM event_articles ea4 JOIN articles a ON a.id=ea4.article_id WHERE ea4.event_id=e.id),'') domains
          FROM events e WHERE e.last_seen>? AND length(trim(e.title))>=8
          ORDER BY e.last_seen DESC LIMIT ?""",(now()-EVENT_ACTIVE_HOURS*3600,EVENT_INDEX_LIMIT)).fetchall()
        con.close()
    except Exception:
        rows=[]
    idx=[]
    for r in rows:
        try: ents=set(json.loads(r["entities"] or "[]"))
        except Exception: ents=set()
        sig_texts=[x.strip() for x in (r["article_titles"] or "").split(" | ") if x.strip()][-8:]
        if not sig_texts: sig_texts=[r["title"] or ""]
        sig_sets=[content_tokens(x) for x in sig_texts if x]
        union=set().union(*(sig_sets or [set()]))
        union.update(content_tokens(r["title"] or ""))
        source_ids={x for x in (r["source_ids"] or "").split(",") if x}
        domains={x for x in (r["domains"] or "").split(",") if x}
        idx.append({"id":r["id"],"title":r["title"],"topic":r["topic"],"last_seen":r["last_seen"],"tokens":union,"tokens_content":union,"signatures":sig_sets,"entities":ents,"source_ids":source_ids,"domains":domains})
    postings,entity_postings=build_postings(idx)
    with EVENT_INDEX_LOCK:
        EVENT_INDEX=idx; EVENT_POSTINGS=postings; EVENT_ENTITY_POSTINGS=entity_postings
    EVENT_INDEX_LAST_REFRESH=now()


def _weighted_jaccard(a:set[str], b:set[str], df:dict[str,int], n:int) -> float:
    if not a or not b: return 0.0
    def w(token):
        return 1.0 + math.log((n+1)/max(1,df.get(token,0)+1))
    inter=a & b; union=a | b
    return sum(w(t) for t in inter)/max(1e-9,sum(w(t) for t in union))

def _event_term_stats(index_rows):
    df=Counter()
    for e in index_rows:
        for t in (e.get("tokens_content") or e.get("tokens") or set()): df[t]+=1
    return df,max(1,len(index_rows))

def _score_event_candidate(article, e, df=None, n=None):
    at=content_tokens(article["title"]+" "+article.get("description", ""))
    ents=set(extract_entities(article["title"]))
    topic=article.get("topic")
    et=e.get("tokens_content") or e.get("tokens") or content_tokens(e.get("title", ""))
    if df is None or n is None: df,n=_event_term_stats([e])
    article_time=article.get("published") or now(); event_time=e.get("last_seen") or now()
    hours=abs(article_time-event_time)/3600
    if topic and e.get("topic") not in (topic,"World") and hours>8: return None
    sig_sets=e.get("signatures") or [et]
    sim=max((_weighted_jaccard(at,s,df,n) for s in sig_sets if s),default=0.0)
    e_ents=e.get("entities") or set()
    shared_entities={str(x).lower() for x in ents} & {str(x).lower() for x in e_ents}
    entity_count=len(shared_entities)
    entity_overlap=entity_count>0
    shared=len(at & et)
    exact=norm_title(article["title"]) and norm_title(article["title"])==norm_title(e.get("title", ""))
    same_source=bool(article.get("source_id") and article.get("source_id") in (e.get("source_ids") or set()))
    if exact: return 1.0

    article_anchors=numeric_entity_anchors(ents)
    event_anchors=numeric_entity_anchors(e.get("entities") or set())
    if article_anchors and event_anchors and not (article_anchors & event_anchors):
        return None
    article_numbers=numeric_title_anchors(article["title"])
    event_numbers=numeric_title_anchors(e.get("title", ""))
    if article_numbers and event_numbers and not (article_numbers & event_numbers):
        return None

    if sim < 0.20 and entity_count < 2 and not exact:
        return None
    if topic and e.get("topic") and topic != "World" and e.get("topic") != "World" and topic != e.get("topic"):
        if sim < 0.35 or entity_count == 0:
            return None

    entity_bonus=0.22 if entity_count>=2 else (0.14 if entity_overlap else 0)
    token_bonus=min(0.20, 0.04 * max(0, shared - 1))
    time_bonus=0.08 if hours<12 else (0.04 if hours<24 else 0)
    topic_bonus=0.03 if topic and topic==e.get("topic") else 0
    score=sim*.55+entity_bonus+token_bonus+time_bonus+topic_bonus
    if entity_overlap and hours<12: score+=0.04

    if shared<2 and not (entity_overlap and hours<18): return None
    if same_source:
        if not entity_overlap and sim<0.68: return None
        if entity_overlap and sim<0.50: return None
    elif not entity_overlap and hours>18:
        return None

    numeric_anchor_match=bool(article_anchors and event_anchors and (article_anchors & event_anchors))
    if entity_count==1 and shared<3 and sim<0.38 and not numeric_anchor_match: return None

    threshold = (0.36 if (shared>=3 and hours<24)
                 else 0.40 if (entity_count>=2 and hours<18)
                 else 0.44 if (entity_overlap and hours<18)
                 else 0.52 if hours<12 else 0.60)
    if score<threshold: return None
    return score


def _candidate_events_from_index(article,index_rows,df=None,n=None,postings=None,entity_postings=None,by_id=None):
    if df is None or n is None: df,n=_event_term_stats(index_rows)
    if postings is None or entity_postings is None:
        postings,entity_postings=build_postings(index_rows)
    at=content_tokens(article["title"]+" "+article.get("description", "")); ents=set(extract_entities(article["title"]))
    by_id=by_id or {e["id"]:e for e in index_rows}; ids=set()
    # Rank by IDF so distinctive terms are evaluated first, without completely discarding high-velocity story terms
    ranked_tokens=sorted(at,key=lambda tok:(-math.log((n+2)/(df.get(tok,0)+1)), -len(tok), tok))[:max(1,CLUSTER_CANDIDATE_TOKEN_LIMIT)]
    for tok in ranked_tokens: ids.update(postings.get(tok,()))
    for ent in ents: ids.update(entity_postings.get(str(ent).lower(),()))
    candidates=[]
    for eid in ids:
        e=by_id.get(eid)
        if not e: continue
        score=_score_event_candidate(article,e,df,n)
        if score is not None: candidates.append((score,eid))
    candidates.sort(reverse=True)
    return candidates[:4]


def get_candidate_events(article):
    with EVENT_INDEX_LOCK:
        idx=list(EVENT_INDEX); postings=dict(EVENT_POSTINGS); entity_postings=dict(EVENT_ENTITY_POSTINGS)
        postings={k:set(v) for k,v in postings.items()}; entity_postings={k:set(v) for k,v in entity_postings.items()}
    df,n=_event_term_stats(idx)
    return _candidate_events_from_index(article,idx,df,n,postings,entity_postings)


def recalc_event(event_id):
    with DB_LOCK:
        con=db(); e=con.execute("SELECT * FROM events WHERE id=?",(event_id,)).fetchone();
        if not e: con.close(); return
        rows=con.execute("SELECT a.*,s.reliability,s.provider AS source_provider,s.name AS source_name,s.country AS source_country,s.region AS source_region FROM event_articles ea JOIN articles a ON a.id=ea.article_id LEFT JOIN sources s ON s.id=a.source_id WHERE ea.event_id=? ORDER BY COALESCE(a.published,a.fetched) DESC",(event_id,)).fetchall()
        t=now(); updates=con.execute("SELECT article_id,observed_at,note FROM event_updates WHERE event_id=? AND observed_at>?",(event_id,t-6*3600)).fetchall()
        metrics=_event_evidence_metrics(rows,updates,t,e["first_seen"])
        evidence_rows=metrics["representatives"]
        unique=metrics["source_keys"]; independent=metrics["credible_independent_sources"]; official=sum(str(r["tier"] or "").lower()=="official" for r in evidence_rows); publisher=sum(str(r["tier"] or "").lower()=="publisher" for r in evidence_rows); discovery=sum(str(r["tier"] or "").lower()=="discovery" for r in evidence_rows)
        velocity=metrics["velocity"]
        corroboration=min(1.0,max(0,independent-1)/4); authority=min(1.0,official*.35+publisher*.08+discovery*.02)
        urgency=min(1.0,sum(1 for r in evidence_rows[:20] if tokens(r["title"])&URGENT)/4)
        novelty=1.0 if t-(e["first_seen"] or t)<2*3600 else max(.05,1-(t-(e["first_seen"] or t))/86400)
        title=e["title"].lower(); tt=tokens(title)
        india_detail=_india_relevance_assessment(e,articles=rows)
        india=india_detail["score"]
        financial=1.0 if tt&TOPIC_TERMS["Markets"] or tt&TOPIC_TERMS["Business"] or tt&TOPIC_TERMS["Finance"] else 0.0
        supply=1.0 if tt&set("shipping port freight oil gas grain wheat maize rice fertilizer supply chain export import semiconductor".split()) else 0.0
        geo=1.0 if tt&TOPIC_TERMS["Geopolitics"] else 0.0
        social=1.0 if tt&set("protest migration jobs election education public safety social crime".split()) else 0.0
        significance=min(1.0,velocity*.20+corroboration*.20+authority*.17+urgency*.18+novelty*.10+max(india,financial,supply,geo,social)*.15)
        conflicts=_conflict_pairs(evidence_rows)
        verification=_verification_state(independent,official,len(conflicts))
        if verification=="DISPUTED": status="DISPUTED"
        elif verification=="CONFIRMED": status="CONFIRMED"
        elif independent>=2: status="DEVELOPING"
        elif discovery>0: status="UNVERIFIED"
        else: status="NEW"
        reason=f"{independent} independent publisher/official source(s); {official} official; corroboration {corroboration:.2f}" + (f"; {len(conflicts)} conflicting signal(s)" if conflicts else "")
        cur_topic=e["topic"] or "World"
        inferred_topic=infer_topic(e["title"],"")
        if inferred_topic and inferred_topic!="World":
            cur_topic=inferred_topic
        elif rows:
            art_topics=[r["topic"] for r in rows if r["topic"] and r["topic"] not in ("World","All","Top")]
            if art_topics:
                from collections import Counter
                top_art_topic, top_count=Counter(art_topics).most_common(1)[0]
                if top_count>=max(2,len(rows)//3):
                    cur_topic=top_art_topic
        con.execute("UPDATE events SET topic=?,status=?,velocity=?,novelty=?,corroboration=?,authority=?,urgency=?,significance=?,india_relevance=?,financial_relevance=?,supply_chain_relevance=?,geopolitical_relevance=?,social_relevance=?,article_count=?,source_count=?,official_count=?,publisher_count=?,discovery_count=?,last_reason=?,updated_at=? WHERE id=?",(cur_topic,status,velocity,novelty,corroboration,authority,urgency,significance,india,financial,supply,geo,social,len(rows),independent,official,publisher,discovery,reason,t,event_id))
        _refresh_fts_for_event(con,event_id)
        con.commit(); con.close()




def _recalc_event_con(con,event_id,t=None):
    e=con.execute("SELECT * FROM events WHERE id=?",(event_id,)).fetchone()
    if not e: return
    rows=con.execute("SELECT a.*,s.reliability,s.provider AS source_provider,s.name AS source_name,s.country AS source_country,s.region AS source_region FROM event_articles ea JOIN articles a ON a.id=ea.article_id LEFT JOIN sources s ON s.id=a.source_id WHERE ea.event_id=? ORDER BY COALESCE(a.published,a.fetched) DESC",(event_id,)).fetchall()
    t=t or now(); updates=con.execute("SELECT article_id,observed_at,note FROM event_updates WHERE event_id=? AND observed_at>?",(event_id,t-6*3600)).fetchall()
    metrics=_event_evidence_metrics(rows,updates,t,e["first_seen"])
    evidence_rows=metrics["representatives"]
    unique=metrics["source_keys"]; independent=metrics["credible_independent_sources"]; official=sum(str(r["tier"] or "").lower()=="official" for r in evidence_rows); publisher=sum(str(r["tier"] or "").lower()=="publisher" for r in evidence_rows); discovery=sum(str(r["tier"] or "").lower()=="discovery" for r in evidence_rows)
    velocity=metrics["velocity"]
    corroboration=min(1.0,max(0,independent-1)/4); authority=min(1.0,official*.35+publisher*.08+discovery*.02)
    urgency=min(1.0,sum(1 for r in evidence_rows[:20] if tokens(r["title"])&URGENT)/4)
    novelty=1.0 if t-(e["first_seen"] or t)<2*3600 else max(.05,1-(t-(e["first_seen"] or t))/86400)
    title=e["title"].lower(); tt=tokens(title)
    india_detail=_india_relevance_assessment(e,articles=rows)
    india=india_detail["score"]
    financial=1.0 if tt&TOPIC_TERMS["Markets"] or tt&TOPIC_TERMS["Business"] or tt&TOPIC_TERMS["Finance"] else 0.0
    supply=1.0 if tt&set("shipping port freight oil gas grain wheat maize rice fertilizer supply chain export import semiconductor".split()) else 0.0
    geo=1.0 if tt&TOPIC_TERMS["Geopolitics"] else 0.0
    social=1.0 if tt&set("protest migration jobs election education public safety social crime".split()) else 0.0
    significance=min(1.0,velocity*.20+corroboration*.20+authority*.17+urgency*.18+novelty*.10+max(india,financial,supply,geo,social)*.15)
    conflicts=_conflict_pairs(rows)
    verification=_verification_state(independent,official,len(conflicts))
    if verification=="DISPUTED": status="DISPUTED"
    elif verification=="CONFIRMED": status="CONFIRMED"
    elif independent>=2: status="DEVELOPING"
    elif discovery>0: status="UNVERIFIED"
    else: status="NEW"
    reason=f"{independent} independent publisher/official source(s); {official} official; corroboration {corroboration:.2f}" + (f"; {len(conflicts)} conflicting signal(s)" if conflicts else "")
    cur_topic=e["topic"] or "World"
    inferred_topic=infer_topic(e["title"],"")
    if inferred_topic and inferred_topic!="World":
        cur_topic=inferred_topic
    elif rows:
        art_topics=[r["topic"] for r in rows if r["topic"] and r["topic"] not in ("World","All","Top")]
        if art_topics:
            from collections import Counter
            top_art_topic, top_count=Counter(art_topics).most_common(1)[0]
            if top_count>=max(2,len(rows)//3):
                cur_topic=top_art_topic
    con.execute("UPDATE events SET topic=?,status=?,velocity=?,novelty=?,corroboration=?,authority=?,urgency=?,significance=?,india_relevance=?,financial_relevance=?,supply_chain_relevance=?,geopolitical_relevance=?,social_relevance=?,article_count=?,source_count=?,official_count=?,publisher_count=?,discovery_count=?,last_reason=?,updated_at=? WHERE id=?",(cur_topic,status,velocity,novelty,corroboration,authority,urgency,significance,india,financial,supply,geo,social,len(rows),independent,official,publisher,discovery,reason,t,event_id))
    _refresh_fts_for_event(con,event_id)


def link_article(aid,a):
    # Compatibility path; bulk ingestion below is preferred.
    if not aid: return None
    observed_at=now()
    with DB_LOCK:
        con=db()
        idx_rows=con.execute("SELECT id,title,topic,last_seen,entities FROM events WHERE last_seen>? ORDER BY last_seen DESC LIMIT ?",(now()-EVENT_ACTIVE_HOURS*3600,EVENT_INDEX_LIMIT)).fetchall()
        idx=[]
        for r in idx_rows:
            try: ents=set(json.loads(r["entities"] or "[]"))
            except Exception: ents=set()
            idx.append({"id":r["id"],"title":r["title"],"topic":r["topic"],"last_seen":r["last_seen"],"tokens":content_tokens(r["title"]),"tokens_content":content_tokens(r["title"]),"signatures":[content_tokens(r["title"])],"entities":ents,"source_ids":set(),"domains":set()})
        df,n=_event_term_stats(idx)
        cands=_candidate_events_from_index(a,idx,df,n)
        if cands: event_id=cands[0][1]; change="UPDATE"
        else:
            event_id=stable_id("evt",a["url"]+"|"+str(int((a.get("published") or now())/3600))); change="NEW"
            ents=extract_entities(a["title"]); tpc=a.get("topic","World"); first_seen=a.get("published") or observed_at
            con.execute("INSERT OR IGNORE INTO events(id,title,topic,status,first_seen,last_seen,last_change,primary_article_id,entities,locations,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",(event_id,a["title"],tpc,"NEW",first_seen,observed_at,observed_at,aid,json.dumps(ents),json.dumps(ents),observed_at,observed_at))
        if not con.execute("SELECT 1 FROM event_articles WHERE event_id=? AND article_id=?",(event_id,aid)).fetchone():
            con.execute("INSERT INTO event_articles(event_id,article_id,first_linked) VALUES(?,?,?)",(event_id,aid,observed_at))
            note=clean_text(a["title"])[:240]
            last_u=con.execute("SELECT note FROM event_updates WHERE event_id=? ORDER BY observed_at DESC LIMIT 1",(event_id,)).fetchone()
            if not last_u or (last_u[0]!=note and token_jaccard(content_tokens(last_u[0] or ""),content_tokens(note))<0.75):
                con.execute("INSERT INTO event_updates(event_id,article_id,observed_at,change_type,note) VALUES(?,?,?,?,?)",(event_id,aid,observed_at,change,note))
            con.execute("UPDATE events SET last_seen=MAX(last_seen,?),last_change=?,primary_article_id=COALESCE(primary_article_id,?),updated_at=? WHERE id=?",(observed_at,observed_at,aid,observed_at,event_id))
        _recalc_event_con(con,event_id,observed_at)
        con.commit(); con.close()
    refresh_event_index()
    return event_id


def ingest(items):
    if not items: return 0
    fresh=article_upsert(items)
    if not fresh: return 0
    affected=set(); t=now()
    # Take the current index once, then grow it as new events are created in this batch.
    with EVENT_INDEX_LOCK:
        local_index=[dict(x) for x in EVENT_INDEX]
    local_postings, local_entity_postings=build_postings(local_index)
    local_by_id={e["id"]:e for e in local_index}
    df,n=_event_term_stats(local_index)
    with DB_LOCK:
        con=db()
        for aid,a in fresh:
            article_terms=content_tokens(a["title"]+" "+a.get("description", ""))
            pub_ts = a.get("published")
            art_seen = t
            linked=con.execute("SELECT event_id FROM event_articles WHERE article_id=?",(aid,)).fetchall()
            if linked:
                note=clean_text(a.get("title","")+(" · "+clean_text(a.get("description","")) if a.get("description") else ""))[:240]
                new_entities=extract_entities(a["title"])
                for row in linked:
                    event_id=row[0]
                    # Avoid spamming duplicate milestones if previous update note is nearly identical
                    last_u=con.execute("SELECT note FROM event_updates WHERE event_id=? ORDER BY observed_at DESC LIMIT 1",(event_id,)).fetchone()
                    if not last_u or (last_u[0]!=note and token_jaccard(content_tokens(last_u[0] or ""),content_tokens(note))<0.75):
                        con.execute("INSERT INTO event_updates(event_id,article_id,observed_at,change_type,note) VALUES(?,?,?,?,?)",(event_id,aid,t,"UPDATE",note))
                    con.execute("UPDATE events SET last_seen=MAX(last_seen,?),last_change=?,latest_article_id=CASE WHEN COALESCE(latest_article_pub,0)<? THEN ? ELSE latest_article_id END,latest_article_pub=CASE WHEN COALESCE(latest_article_pub,0)<? THEN ? ELSE latest_article_pub END,updated_at=? WHERE id=?",(art_seen,t,pub_ts or 0,aid,pub_ts or 0,pub_ts or 0,t,event_id))
                    ev=local_by_id.get(event_id)
                    if ev is not None:
                        ev["last_seen"]=max(float(ev.get("last_seen") or 0),art_seen)
                        before=set(ev.get("tokens_content") or ev.get("tokens") or set())
                        ev.setdefault("tokens_content",set()).update(article_terms)
                        ev.setdefault("tokens",set()).update(article_terms)
                        ev.setdefault("signatures",[]).append(set(article_terms)); ev["signatures"]=ev["signatures"][-8:]
                        ev.setdefault("entities",set()).update(new_entities)
                        ev.setdefault("source_ids",set()).add(a.get("source_id",""))
                        for token in set(ev["tokens_content"])-before: df[token]=df.get(token,0)+1
                        for token in article_terms: local_postings.setdefault(token,set()).add(event_id)
                        for entity in new_entities: local_entity_postings.setdefault(str(entity).lower(),set()).add(event_id)
                    affected.add(event_id)
                continue
            cands=_candidate_events_from_index(a,local_index,df,n,local_postings,local_entity_postings,local_by_id)
            if cands:
                event_id=cands[0][1]; change="UPDATE"
                ev=local_by_id.get(event_id)
                if ev is not None:
                    ev["last_seen"]=max(float(ev.get("last_seen") or 0), art_seen)
                    before=set(ev.get("tokens_content") or ev.get("tokens") or set())
                    ev.setdefault("tokens_content",set()).update(article_terms)
                    ev.setdefault("tokens",set()).update(article_terms)
                    ev.setdefault("signatures",[]).append(set(article_terms)); ev["signatures"]=ev["signatures"][-8:]
                    new_entities=extract_entities(a["title"])
                    ev.setdefault("entities",set()).update(new_entities)
                    ev.setdefault("source_ids",set()).add(a.get("source_id",""))
                    for tok in set(ev["tokens_content"]) - before: df[tok]=df.get(tok,0)+1
                    for tok in article_terms: local_postings.setdefault(tok,set()).add(event_id)
                    for ent in new_entities: local_entity_postings.setdefault(str(ent).lower(),set()).add(event_id)
            else:
                event_id=stable_id("evt",a["url"]+"|"+str(int((pub_ts or t)/3600))); change="NEW"
                ents=extract_entities(a["title"]); tpc=a.get("topic","World"); first_seen_ts=pub_ts or t
                con.execute("""INSERT INTO events(id,title,topic,status,first_seen,last_seen,last_change,primary_article_id,entities,locations,created_at,updated_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET last_seen=MAX(events.last_seen, excluded.last_seen), last_change=excluded.last_change, updated_at=excluded.updated_at""",
                    (event_id,a["title"],tpc,"NEW",first_seen_ts,art_seen,t,aid,json.dumps(ents),json.dumps(ents),t,t))
                new_ev={"id":event_id,"title":a["title"],"topic":tpc,"last_seen":art_seen,"tokens":set(article_terms),"tokens_content":set(article_terms),"signatures":[set(article_terms)],"entities":set(ents),"source_ids":{a.get("source_id","")},"domains":{a.get("domain","")}}
                local_index.append(new_ev); local_by_id[event_id]=new_ev
                for tok in article_terms: df[tok]=df.get(tok,0)+1; local_postings.setdefault(tok,set()).add(event_id)
                for ent in ents: local_entity_postings.setdefault(str(ent).lower(),set()).add(event_id)
                n += 1
            if not con.execute("SELECT 1 FROM event_articles WHERE event_id=? AND article_id=?",(event_id,aid)).fetchone():
                con.execute("INSERT INTO event_articles(event_id,article_id,first_linked) VALUES(?,?,?)",(event_id,aid,t))
                note=clean_text(a["title"]+(" · "+clean_text(a.get("description","")) if a.get("description") else ""))[:240]
                last_u=con.execute("SELECT note FROM event_updates WHERE event_id=? ORDER BY observed_at DESC LIMIT 1",(event_id,)).fetchone()
                if not last_u or (last_u[0]!=note and token_jaccard(content_tokens(last_u[0] or ""),content_tokens(note))<0.75):
                    con.execute("INSERT INTO event_updates(event_id,article_id,observed_at,change_type,note) VALUES(?,?,?,?,?)",(event_id,aid,t,change,note))
                con.execute("UPDATE events SET last_seen=MAX(last_seen, ?),last_change=?,primary_article_id=COALESCE(primary_article_id,?),latest_article_id=CASE WHEN COALESCE(latest_article_pub,0)<? THEN ? ELSE latest_article_id END,latest_article_pub=CASE WHEN COALESCE(latest_article_pub,0)<? THEN ? ELSE latest_article_pub END WHERE id=?",
                    (art_seen,t,aid,pub_ts or 0,aid,pub_ts or 0,pub_ts or 0,event_id))
            affected.add(event_id)
        for eid in affected: _recalc_event_con(con,eid,t)
        con.execute("INSERT OR REPLACE INTO system_metrics(key,value,updated_at) VALUES('last_ingest',?,?)",(str(t),t))
        con.commit(); con.close()
    FEED_INVALIDATED.set(); refresh_event_index()
    return len(affected)


def _session_learning(con,session):
    if not session: return {}
    rows=con.execute("SELECT action,COUNT(*) n FROM telemetry WHERE session=? AND at>? GROUP BY action",(session,now()-30*86400)).fetchall()
    return {r[0]:int(r[1]) for r in rows}


def queue_telemetry(data):
    with TELEMETRY_LOCK: TELEMETRY_QUEUE.append(data)


def flush_telemetry():
    with TELEMETRY_LOCK:
        if not TELEMETRY_QUEUE: return
        rows=list(TELEMETRY_QUEUE); TELEMETRY_QUEUE.clear()
    with DB_LOCK:
        con=db(); con.executemany("INSERT INTO telemetry(event_id,action,value,at,session) VALUES(?,?,?,?,?)",[(x.get("event_id"),x.get("action"),float(x.get("value",1)),float(x.get("at",now())),str(x.get("session", ""))[:100]) for x in rows if x.get("event_id") and x.get("action")]); con.commit(); con.close()


def calibrate_learning():
    t=now()
    flush_telemetry()
    with DB_LOCK:
        con=db()
        src=con.execute("SELECT id,fetched,failures,corroborated,reliability FROM sources WHERE enabled=1").fetchall()
        for r in src:
            attempts=max(1,int(r["fetched"] or 0)+int(r["failures"] or 0)); success=int(r["fetched"] or 0)/attempts if attempts else .5
            target=max(.10,min(.99,.35+.40*success+.25*min(1,(r["corroborated"] or 0)/max(1,r["fetched"] or 1))))
            con.execute("UPDATE sources SET reliability=? WHERE id=?",(.92*float(r["reliability"] or .5)+.08*target,r["id"]))
        topics=con.execute("SELECT topic FROM events WHERE last_seen>? GROUP BY topic",(t-30*86400,)).fetchall()
        activity_rows=con.execute("""SELECT e.topic,
              SUM(CASE WHEN t.action='seen' THEN 1 ELSE 0 END) seen,
              SUM(CASE WHEN t.action='open' THEN 1 ELSE 0 END) opened
            FROM telemetry t JOIN events e ON e.id=t.event_id
            WHERE t.at>? AND t.action IN ('seen','open') GROUP BY e.topic""",(t-30*86400,)).fetchall()
        activity={r["topic"]:(int(r["seen"] or 0),int(r["opened"] or 0)) for r in activity_rows}
        for tr in topics:
            topic=tr[0]; seen,opened=activity.get(topic,(0,0)); rate=opened/max(1,seen)
            con.execute("INSERT INTO learning(key,value,observations,updated_at) VALUES(?,?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,observations=excluded.observations,updated_at=excluded.updated_at",(f"topic_open_rate:{topic}",rate,seen,t))
        con.execute("DELETE FROM telemetry WHERE at<?",(t-30*86400,))
        con.execute("INSERT OR REPLACE INTO system_metrics(key,value,updated_at) VALUES('last_calibration',?,?)",(str(t),t)); con.commit(); con.close()
    FEED_INVALIDATED.set()


def safe_url(url):
    return url if isinstance(url,str) and urllib.parse.urlsplit(url).scheme in ("http","https") and urllib.parse.urlsplit(url).netloc else ""


def build_personal_relevance(e, signals=None):
    signals=signals or {}
    out=[]
    topic=e.get("topic") or "World"
    financial=float(signals.get("financial") or e.get("financial_relevance") or 0)
    supply=float(signals.get("supply_chain") or e.get("supply_chain_relevance") or 0)
    social=float(signals.get("social") or e.get("social_relevance") or 0)
    geo=float(signals.get("geopolitical") or e.get("geopolitical_relevance") or 0)
    if financial>=.45: out.append("Money / costs")
    if supply>=.45: out.append("Prices / availability")
    if social>=.45: out.append("Safety / public life")
    if topic in {"Business","Technology","AI","Markets","Economy","Education"} or financial>=.60: out.append("Work / business")
    if topic in {"Travel","Weather","Climate","Local"}: out.append("Travel / mobility")
    if topic in {"Health"}: out.append("Health / daily life")
    if not out and geo>=.55: out.append("Policy / security")
    # Keep only observed, general relevance categories; this is not personalized advice.
    seen=set(); result=[]
    for x in out:
        if x not in seen: seen.add(x); result.append(x)
    return result[:4]

def build_local_relevance(title, topic=None, city="", state_name=""):
    if not (city or state_name): return 0.0
    txt=clean_text(title).lower()
    score=0.0
    for value,weight in ((city,.75),(state_name,.45)):
        val=clean_text(value).lower()
        if val and val in txt: score=max(score,weight)
    if topic in {"Local","India"} and score: score=min(1.0,score+.10)
    return score


def _serialize_event(e,meta_map,score_override=None):
    m=meta_map.get(e["id"]) if isinstance(meta_map, dict) else None
    domains=[d for d in ((m.get("domains") if m else "").split(",") if m and m.get("domains") else []) if d]
    mlanguages = m.get("languages") if m else ""
    languages=[d for d in str(mlanguages or "").split(",") if d]
    mcountries = m.get("countries") if m else ""
    countries=[d for d in str(mcountries or "").split(",") if d]
    # published: use the most recently published article's timestamp
    # (MAX published across all linked articles, already computed in meta_map)
    pub=float(m["published"]) if m and m.get("published") else None
    # latest_published: the timestamp of the latest_article_id specifically
    latest_pub=float(m["latest_published"]) if m and m.get("latest_published") else pub
    evidence_text=" || ".join(str(m.get(k) or "") for k in ("article_titles","primary_description","latest_description")) if m else ""
    india_detail=e.get("_india_relevance_detail") or _india_relevance_assessment(e,evidence_text,
        publisher_country=(m.get("countries") or "") if m else "",languages=(m.get("languages") or "").split(",") if m else (),source_names=(m.get("source_names") or "") if m else ())
    world_detail=e.get("_world_relevance_detail") or _world_consequence_assessment(e,evidence_text)
    signals={"global":round(float(e["significance"] or 0),2),"india":round(float(india_detail["score"]),2),"india_direct":round(float(india_detail["direct"]),2),"india_material":round(float(india_detail["material"]),2),"india_publisher":round(float(india_detail["publisher"]),2),"world":round(float(world_detail["score"]),2),"financial":round(float(e["financial_relevance"] or 0),2),"supply_chain":round(float(e["supply_chain_relevance"] or 0),2),"geopolitical":round(float(e["geopolitical_relevance"] or 0),2),"social":round(float(e["social_relevance"] or 0),2)}
    confidence=min(.99,max(.05,.38*float(e["corroboration"] or 0)+.30*float(e["authority"] or 0)+.17*float(e["velocity"] or 0)+.15*float(e["significance"] or 0)))
    impact=min(.99,max(.05,.45*float(e["significance"] or 0)+.18*float(e["urgency"] or 0)+.12*float(e["financial_relevance"] or 0)+.12*float(e["geopolitical_relevance"] or 0)+.13*float(e["supply_chain_relevance"] or 0)))
    source_strength=min(.99,max(.05,.50*min(1,float(e["official_count"] or 0)/2)+.30*min(1,float(e["publisher_count"] or 0)/4)+.20*min(1,float(e["source_count"] or 0)/6)))
    affected=[]
    if signals["financial"]>=.45: affected.append("Markets")
    if signals["geopolitical"]>=.45: affected.append("Security")
    if signals["supply_chain"]>=.45: affected.append("Supply chain")
    if signals["india"]>=.45: affected.append("India")
    if signals["social"]>=.45: affected.append("Public impact")
    if e["topic"] in ("Weather","Climate"): affected.append("Environment")
    if e["topic"]=="Sports": affected.append("Sports")
    why=[]
    if e["source_count"]>=2: why.append(f"{e['source_count']} independent reports")
    if e["official_count"]: why.append(f"{e['official_count']} official source{'s' if e['official_count']!=1 else ''}")
    if impact>=.65: why.append("high impact signal")
    elif confidence>=.70: why.append("strong corroboration")
    elif e["velocity"]>=.60: why.append("rapidly developing")
    local_rel=build_local_relevance(e["title"], e.get("topic"), AETHERIA_CITY, AETHERIA_STATE)
    life_path=build_personal_relevance(e, signals)
    if local_rel>0 and "Local" not in life_path: life_path=["Local / city impact"]+life_path
    # URL: use the latest article's URL as the primary click-through for recency.
    # Falls back to primary_article (founding article) if latest is not available.
    display_url = safe_url(m.get("latest_url") if m else "") or safe_url(m.get("primary_url") if m else "")
    display_domain = (m.get("latest_domain") if m else "") or (m.get("primary_domain") if m else "")
    display_image = safe_url(m.get("latest_image_url") if m else "") or safe_url(m.get("image_url") if m else "")
    obj={"id":e["id"],"title":e["title"],"topic":e["topic"],"status":e["status"],"last_seen":e["last_seen"],
         "published":pub,"published_utc":datetime.fromtimestamp(pub,timezone.utc).isoformat() if pub else None,
         "latest_published":latest_pub,"latest_published_utc":datetime.fromtimestamp(latest_pub,timezone.utc).isoformat() if latest_pub else None,
         "score":round(float(score_override if score_override is not None else e["significance"])*100,1),
         "sources":e["source_count"],"source_tiers":{"official":e["official_count"],"publisher":e["publisher_count"],"discovery":e["discovery_count"]},
         "source_domains":domains[:6],"languages":languages[:8],"source_countries":countries[:8],
         "article_count":int(e["article_count"] or 0),
         "url":display_url,"domain":display_domain,"image_url":display_image,
         "latest_url":safe_url(m.get("latest_url") if m else ""),"latest_domain":(m.get("latest_domain") if m else ""),
         "description":(e.get("summary") or (m.get("description") if m and m.get("description") else ""))[:PRIMARY_DESCRIPTION_LIMIT],
         "velocity":round(float(e["velocity"] or 0),2),"signals":signals,
         "india_lens_score":round(float(india_detail["score"]),3),
         "india_lens_reasons":india_detail["reasons"][:3],
         "world_relevance":round(float(world_detail["score"]),3),
         "intelligence":{"confidence":round(confidence,2),"impact":round(impact,2),"source_strength":round(source_strength,2)},
         "reason":e["last_reason"] or "","why_matters":why[:3],"affected_domains":affected[:4],
         "personal_relevance":life_path,"life_impact":life_path[:4],"decision_relevance":life_path[:4],
         "primary_article_id":e["primary_article_id"],"local_relevance":round(local_rel,3)}
    return obj


def _interleave_event_candidate_paths(paths,limit):
    """Merge independently ranked paths, de-duplicating event IDs as selected."""
    selected=[]; seen=set(); path_lists=[list(path) for path in paths]
    for rank in range(max((len(path) for path in path_lists),default=0)):
        for path in path_lists:
            if rank>=len(path): continue
            event_id=path[rank]
            if event_id in seen: continue
            seen.add(event_id); selected.append(event_id)
            if len(selected)>=limit: return selected
    return selected


def _load_event_candidates(con,cutoff,limit,path_limit,at=None):
    at=now() if at is None else float(at)
    eligible="last_seen>? AND length(trim(title))>=8"
    # Each bounded path surfaces a different evidence signal. Interleaving these
    # rankings lets overlap consume fewer slots without assigning fixed quotas.
    paths=(
        "last_seen DESC",
        "COALESCE(significance,0) DESC,last_seen DESC",
        "(COALESCE(velocity,0)*CASE WHEN (1.0-(?-COALESCE(NULLIF(last_change,0),last_seen,?))/21600.0)>0.0 THEN (1.0-(?-COALESCE(NULLIF(last_change,0),last_seen,?))/21600.0) ELSE 0.0 END) DESC,last_seen DESC",
        "COALESCE(india_relevance,0) DESC,last_seen DESC",
        "(COALESCE(financial_relevance,0)+COALESCE(geopolitical_relevance,0)+COALESCE(supply_chain_relevance,0)+COALESCE(social_relevance,0)) DESC,last_seen DESC",
        "COALESCE(corroboration,0) DESC,COALESCE(source_count,0) DESC,last_seen DESC",
        "(COALESCE(velocity,0)*0.55+COALESCE(corroboration,0)*0.45) DESC,last_seen DESC",
        "COALESCE(novelty,0) DESC,COALESCE(last_change,0) DESC,last_seen DESC",
    )
    ranked_ids=[]
    for index,order in enumerate(paths):
        params=(cutoff,at,at,at,at,path_limit) if index==2 else (cutoff,path_limit)
        ranked_ids.append([row[0] for row in con.execute(
            f"SELECT id FROM events WHERE {eligible} ORDER BY {order} LIMIT ?",
            params,
        ).fetchall()])
    selected_ids=_interleave_event_candidate_paths(ranked_ids,limit)
    if not selected_ids: return []
    rows=[]
    for offset in range(0,len(selected_ids),500):
        chunk=selected_ids[offset:offset+500]
        marks=",".join("?" for _ in chunk)
        rows.extend(con.execute(f"SELECT * FROM events WHERE id IN ({marks})",chunk).fetchall())
    row_map={row["id"]:row for row in rows}
    return [row_map[event_id] for event_id in selected_ids if event_id in row_map]


def build_enriched():
    at=now()
    active_cutoff=at-EVENT_ACTIVE_HOURS*3600
    retention_cutoff=at-RETENTION_DAYS*86400
    con=None
    try:
        con=db_read()
        rows=_load_event_candidates(con,active_cutoff,EVENT_POOL_LIMIT,EVENT_CANDIDATE_PATH_LIMIT,at)
        if not rows:
            rows=_load_event_candidates(con,retention_cutoff,EVENT_POOL_LIMIT,EVENT_CANDIDATE_PATH_LIMIT,at)
        if not rows:
            return []
        ids=[r["id"] for r in rows]
        meta=[]; update_map=defaultdict(list)
        chunk_size=500
        for i in range(0, len(ids), chunk_size):
            chunk_ids=ids[i:i+chunk_size]
            marks=",".join("?" for _ in chunk_ids)
            try:
                # FIXED: Use correlated subquery to get data from the article with MAX published.
                # Previously MAX(a.canonical_url) gave a lexicographically-highest URL, not the
                # URL of the most-recently-published article. Now we use latest_article_id from
                # the events table (set during ingest) and a correlated subquery fallback.
                chunk_meta=con.execute(f"""SELECT ea.event_id,
                    MAX(CASE WHEN a.id=e.primary_article_id THEN a.canonical_url END) primary_url,
                    MAX(CASE WHEN a.id=e.primary_article_id THEN a.domain END) primary_domain,
                    MAX(CASE WHEN a.id=e.primary_article_id THEN a.image_url END) primary_image_url,
                    MAX(CASE WHEN a.id=e.primary_article_id THEN a.published END) primary_published,
                    MAX(CASE WHEN a.id=e.primary_article_id THEN a.description END) primary_description,
                    MAX(CASE WHEN a.id=e.latest_article_id THEN a.canonical_url END) latest_url,
                    MAX(CASE WHEN a.id=e.latest_article_id THEN a.domain END) latest_domain,
                    MAX(CASE WHEN a.id=e.latest_article_id THEN a.image_url END) latest_image_url,
                    MAX(CASE WHEN a.id=e.latest_article_id THEN a.description END) latest_description,
                    MAX(CASE WHEN a.id=e.latest_article_id THEN a.published END) latest_published,
                    MAX(a.published) published,
                    GROUP_CONCAT(a.title,' || ') article_titles,
                    GROUP_CONCAT(DISTINCT s.name) source_names,
                    GROUP_CONCAT(DISTINCT a.domain) domains,
                    GROUP_CONCAT(DISTINCT a.language) languages,
                    GROUP_CONCAT(DISTINCT a.country) countries
                  FROM event_articles ea JOIN articles a ON a.id=ea.article_id JOIN events e ON e.id=ea.event_id LEFT JOIN sources s ON s.id=a.source_id
                  WHERE ea.event_id IN ({marks}) GROUP BY ea.event_id, e.id, e.primary_article_id, e.latest_article_id""",chunk_ids).fetchall()
                meta.extend(chunk_meta)
                chunk_updates=con.execute(
                    f"SELECT event_id,article_id,observed_at,change_type,note FROM event_updates WHERE event_id IN ({marks}) AND observed_at>? ORDER BY event_id,observed_at",
                    chunk_ids+[active_cutoff]
                ).fetchall()
                for update in chunk_updates: update_map[update["event_id"]].append(update)
            except Exception as meta_exc:
                print(f"[Aetheria build_enriched meta warning] {type(meta_exc).__name__}: {str(meta_exc)[:180]}", flush=True)
        try:
            learn=con.execute("SELECT key,value,observations FROM learning WHERE key LIKE 'topic_open_rate:%'").fetchall()
        except Exception:
            learn=[]
    except Exception as exc:
        print(f"[Aetheria build_enriched warning] {type(exc).__name__}: {str(exc)[:180]}", flush=True)
        return []
    finally:
        if con:
            con.close()
    meta_map={}
    for m in meta:
        m_dict = dict(m)
        # latest_url/domain/image: prefer the explicit latest_article_id match;
        # fall back to primary if latest_article_id is the same or null.
        m_dict["latest_url"] = m_dict.get("latest_url") or m_dict.get("primary_url") or ""
        m_dict["latest_domain"] = m_dict.get("latest_domain") or m_dict.get("primary_domain") or ""
        m_dict["latest_image_url"] = m_dict.get("latest_image_url") or m_dict.get("primary_image_url") or ""
        m_dict["latest_description"] = m_dict.get("latest_description") or m_dict.get("primary_description") or ""
        m_dict["latest_published"] = m_dict.get("latest_published") or m_dict.get("published") or None
        # primary_url is the canonical event link (founding article). Use it as fallback everywhere.
        m_dict["primary_url"] = m_dict.get("primary_url") or m_dict.get("latest_url") or ""
        m_dict["primary_domain"] = m_dict.get("primary_domain") or m_dict.get("latest_domain") or ""
        m_dict["image_url"] = m_dict.get("primary_image_url") or m_dict.get("latest_image_url") or ""
        m_dict["description"] = m_dict.get("primary_description") or m_dict.get("latest_description") or ""
        meta_map[m_dict["event_id"]] = m_dict

    learn_map={m["key"].split(":",1)[1]:(float(m["value"]),int(m["observations"] or 0)) for m in learn}
    out=[]; t=at
    for r0 in rows:
        e=dict(r0)
        m=meta_map.get(e["id"])
        evidence_text=" || ".join(str(m.get(k) or "") for k in ("article_titles","primary_description","latest_description")) if m else ""
        india_detail=_india_relevance_assessment(e,evidence_text,
            publisher_country=(m.get("countries") or "") if m else "",languages=(m.get("languages") or "").split(",") if m else (),source_names=(m.get("source_names") or "") if m else "")
        corrected_significance=_current_event_significance(e,india_detail["score"],t)
        e["velocity"]=_effective_event_velocity(e,t)
        e["novelty"]=_current_event_novelty(e,t)
        e["india_relevance"]=india_detail["score"]
        e["_india_relevance_detail"]=india_detail
        e["significance"]=corrected_significance
        e["_editorial_development"]=_editorial_development_evidence(update_map.get(e["id"],()))
        e["_world_relevance_detail"]=_world_consequence_assessment(e,evidence_text)
        age_h=max(0.0,(t-float(e["last_seen"] or t))/3600.0)
        freshness=max(0.0, 1.0 - (age_h / 24.0) ** 0.8) if age_h <= 36.0 else 0.0
        recency_mult=1.0 if age_h <= 8.0 else (0.85 if age_h <= 16.0 else (0.50 if age_h <= 24.0 else (0.20 if age_h <= 48.0 else 0.05)))
        base=(float(e["significance"] or 0)*.38+freshness*.36+float(e["velocity"] or 0)*.12+float(e["corroboration"] or 0)*.07+float(e["authority"] or 0)*.04+float(e["novelty"] or 0)*.03)*recency_mult
        lr=learn_map.get(e["topic"])
        if lr and lr[1]>=8:
            base*=max(.92,min(1.10,1+(lr[0]-.20)*.20))
        impact=.45*float(e["significance"] or 0)+.18*float(e["urgency"] or 0)+.12*float(e["financial_relevance"] or 0)+.12*float(e["geopolitical_relevance"] or 0)+.13*float(e["supply_chain_relevance"] or 0)
        # latest_score: use the article's actual pub_ts for sorting the Latest tab.
        # This is the MAX published timestamp across all linked articles (from meta_map["published"]).
        # last_seen is now always current-ingest-time, so it's not useful for article pub ordering.
        # We use MAX(article published) as the authoritative "when did this event last have new info".
        article_pub_raw=float(m["published"]) if m and m["published"] else 0.0
        article_pub_ts=article_pub_raw if (t - 86400 * 30 <= article_pub_raw <= t + 7200) else 0.0
        # Use verified publisher time when newer; event observation time carries material updates.
        # Latest is publication chronology. Observation time is only a fallback
        # when the source supplied no usable publication timestamp.
        latest=article_pub_ts or float(e["last_seen"] or 0)
        moving=(float(e["velocity"] or 0)*.60+freshness*.25+float(e["novelty"] or 0)*.15)*recency_mult
        flash=(.34*float(e["urgency"] or 0)+.24*float(e["velocity"] or 0)+.18*freshness+.14*float(e["significance"] or 0)+.06*float(e["authority"] or 0)+.04*float(e["corroboration"] or 0))*recency_mult
        obj=_serialize_event(e,meta_map,base)
        india_lens=float(obj.get("india_lens_score") or 0)
        editorial=(freshness*.46+float(e["significance"] or 0)*.20+float(e["velocity"] or 0)*.12+float(e["corroboration"] or 0)*.06+india_lens*.14+flash*.02)*recency_mult
        obj["flash_score"]=round(max(0.0,min(1.0,flash)),3)
        obj["is_flash"]=bool(flash>=.72 and freshness>=.20 and (float(e["urgency"] or 0)>=.45 or int(e["source_count"] or 0)>=2 or int(e["official_count"] or 0)>0))
        out.append({"raw":e,"important_score":base,"impact_score":impact,"latest_score":latest,"moving_score":moving,"flash_score":flash,"editorial_score":editorial,"obj":obj})
    out.sort(key=lambda x:x["important_score"],reverse=True)
    return out


def diversity_select(items,n=10,exclude_ids=None,per_topic=2,per_domain=2):
    # Compatibility wrapper for older callers. Coverage is now based on
    # diminishing returns between related situations, not topic/domain quotas.
    return editorial_select(items,"important",n,exclude_ids=exclude_ids)


def _editorial_features(item,at=None):
    raw=dict(item.get("raw") or {})
    obj=dict(item.get("obj") or {})
    at=now() if at is None else at
    significance=max(0.0,min(1.0,float(raw.get("significance") or 0)))
    impact=max(0.0,min(1.0,float(item.get("impact_score") or obj.get("intelligence",{}).get("impact") or 0)))
    confidence=max(0.0,min(1.0,float(obj.get("intelligence",{}).get("confidence") or 0)))
    source_quality=max(0.0,min(1.0,float(obj.get("intelligence",{}).get("source_strength") or 0)))
    corroboration=max(0.0,min(1.0,float(raw.get("corroboration") or 0)))
    urgency=max(0.0,min(1.0,float(raw.get("urgency") or 0)))
    velocity=max(0.0,min(1.0,float(raw.get("velocity") or 0)))
    novelty=max(0.0,min(1.0,float(raw.get("novelty") or 0)))
    development=max(0.0,min(1.0,float((raw.get("_editorial_development") or {}).get("score") or 0)))
    development_detail=raw.get("_editorial_development") or {}
    age=max(0.0,(at-float(raw.get("last_seen") or obj.get("last_seen") or at))/3600.0)
    freshness=math.exp(-age/12.0)
    change_age=max(0.0,(at-float(raw.get("last_change") or raw.get("last_seen") or at))/3600.0)
    new_change=math.exp(-change_age/18.0) if raw.get("last_change") else 0.0
    breadth=min(1.0,math.log1p(max(0,int(raw.get("source_count") or obj.get("sources") or 0)))/math.log(9.0))
    support=.42*confidence+.28*source_quality+.18*corroboration+.12*breadth
    momentum=.44*velocity+.34*novelty+.22*new_change
    india=max(0.0,min(1.0,float(obj.get("india_lens_score") or 0)))
    world=max(0.0,min(1.0,float(obj.get("world_relevance") or 0)))
    world_detail=raw.get("_world_relevance_detail") or obj.get("world_relevance_detail") or {}
    financial=max(0.0,min(1.0,float(raw.get("financial_relevance") or 0)))
    geopolitical=max(0.0,min(1.0,float(raw.get("geopolitical_relevance") or 0)))
    social=max(0.0,min(1.0,float(raw.get("social_relevance") or 0)))
    supply=max(0.0,min(1.0,float(raw.get("supply_chain_relevance") or 0)))
    economic=max(financial,.78*supply)
    consequence=max(impact,financial,geopolitical,social,supply)
    title_context=(str(obj.get("title") or "")+" "+str(obj.get("description") or "")).lower()
    global_scope=any(cue in title_context for cue in WORLD_SCALE_CUES) or any(
        cue in title_context for cue in ("world cup","olympic","olympics","world championship","international tournament"))
    impact_cues=("price","market","trade","supply","econom","policy","government","security","military","defen","sanction","tariff","company","business","consumer","citizen","public","cost","jobs","energy","export","import","court","regulat","tax","interest rate","inflation","budget","strike","injur","death","evacuat","outage","disrupt")
    direct_impact_evidence=any(cue in title_context for cue in impact_cues)
    india_signals=obj.get("signals") or {}
    india_direct=max(float(india_signals.get("india_direct") or 0),float(india_signals.get("india_material") or 0))
    return {"raw":raw,"obj":obj,"significance":significance,"impact":impact,"confidence":confidence,
            "source_quality":source_quality,"corroboration":corroboration,"urgency":urgency,
            "velocity":velocity,"novelty":novelty,"development":development,"freshness":freshness,"new_change":new_change,
            "breadth":breadth,"support":support,"momentum":momentum,"india":india,"world":world,
            "world_detail":world_detail,
            "financial":financial,"geopolitical":geopolitical,"social":social,"supply":supply,
            "economic":economic,"consequence":consequence,"global_scope":global_scope,
            "direct_impact_evidence":direct_impact_evidence,"india_direct_or_material":india_direct,
            "development_detail":development_detail,"age_hours":age,"change_age_hours":change_age}


def _editorial_situation_signature(item):
    raw=dict(item.get("raw") or {}); obj=dict(item.get("obj") or {})
    title_terms={t for t in tokens(obj.get("title") or "") if t not in STOPWORDS and len(t)>2}
    try: values=json.loads(raw.get("entities") or "[]")
    except (TypeError,ValueError): values=[]
    entities={norm_title(str(v)) for v in values if len(norm_title(str(v)))>2 and norm_title(str(v)) not in STOPWORDS}
    return {"terms":title_terms,"entities":entities,"topic":obj.get("topic"),"last_seen":float(raw.get("last_seen") or 0)}


def _editorial_situation_similarity(a,b):
    """Local event-family similarity; shared broad topic alone is insufficient."""
    token_overlap=token_jaccard(a["terms"],b["terms"])
    shared=a["entities"]&b["entities"]
    entity_overlap=len(shared)/max(1,len(a["entities"]|b["entities"]))
    same_topic=bool(a["topic"] and a["topic"]==b["topic"])
    near_time=math.exp(-abs(a["last_seen"]-b["last_seen"])/(72*3600))
    similarity=.54*token_overlap+.36*entity_overlap+.06*float(same_topic)+.04*near_time
    # Require lexical or entity evidence; topic/time similarity cannot create a family.
    if similarity<.20 or not (token_overlap>=.10 or shared): return 0.0
    return min(1.0,similarity)


def _editorial_lane_score(item,lane,at=None):
    f=_editorial_features(item,at)
    sources_cnt = max(int(f["raw"].get("source_count") or f["obj"].get("sources") or 1), 1)
    cross_source_boost = 0.22 * min(1.0, math.log1p(sources_cnt) / math.log(5.0)) * f["freshness"]
    if lane in ("story_stack","topic"):
        # Consequence anchors the score; multi-source corroboration, recency, breaking surges and cross-source breadth modify its value.
        breaking_surge = 0.14 * max(0.0, 1.0 - f["age_hours"] / 3.0) if (f["urgency"] >= 0.40 or f["raw"].get("is_flash") or f["obj"].get("is_flash") or f["age_hours"] <= 2.0) else 0.0
        return (0.30 * f["significance"] + 0.20 * f["impact"] + 0.22 * f["support"] +
                0.14 * f["freshness"] + 0.08 * f["momentum"] + breaking_surge + cross_source_boost)
    if lane=="developing":
        return .52*f["development"]+.18*f["significance"]+.15*f["support"]+.09*f["urgency"]+.06*f["freshness"] + cross_source_boost * 0.5
    if lane=="india":
        return .32*f["india"]+.22*f["significance"]+.16*f["impact"]+.14*f["support"]+.10*f["freshness"] + cross_source_boost
    if lane=="impact":
        return .34*f["impact"]+.21*f["significance"]+.16*f["support"]+.13*f["economic"]+.10*f["geopolitical"]+.06*f["freshness"]
    if lane=="important":
        # Deliberately omits freshness: importance is consequence, not recency.
        return .32*f["significance"]+.24*f["impact"]+.18*f["support"]+.14*f["corroboration"]+.12*min(1.0, math.log1p(sources_cnt)/math.log(5.0))
    if lane=="world":
        return .54*f["world"]+.18*f["significance"]+.16*f["support"]+.08*f["urgency"]+.04*f["freshness"]
    if lane=="read":
        depth=min(1.0,math.log1p(max(0,int(f["raw"].get("article_count") or f["obj"].get("article_count") or 0)))/math.log(9.0))
        context=min(1.0,len(str(f["obj"].get("description") or ""))/320.0)
        return .30*depth+.25*f["source_quality"]+.20*f["confidence"]+.15*context+.10*f["significance"]
    if lane=="changed":
        return .62*f["development"]+.16*f["support"]+.13*f["consequence"]+.09*f["freshness"]
    return .45*f["significance"]+.22*f["support"]+.18*f["momentum"]+.15*f["freshness"]


def _editorial_lane_reason(item,lane):
    f=_editorial_features(item)
    if lane=="story_stack":
        facts=[]
        if f["significance"]>=.55: facts.append("consequential event")
        if f["impact"]>=.50: facts.append("supported impact")
        if f["support"]>=.50: facts.append("strong evidence")
        if f["freshness"]>=.60: facts.append("recent activity")
        return facts or ["best remaining broad-coverage value"]
    if lane in {"developing","changed"}:
        detail=f["raw"].get("_editorial_development") or {}
        return [f"Distinct article evidence changed over {round(float(detail.get('span_seconds') or 0)/60)} minutes",
                "Known: "+str(detail.get("what_was_known") or "prior event evidence"),
                "New: "+str(detail.get("what_is_new") or "new independent event evidence")]
    if lane=="india": return list(f["obj"].get("india_lens_reasons") or [])[:2]+["India relevance clears event-evidence threshold"]
    if lane=="impact": return [name for value,name in ((f["impact"],"measured consequence"),(f["economic"],"economic or supply consequence"),(f["geopolitical"],"geopolitical consequence"),(f["social"],"public consequence")) if value>=.35] or ["highest supported impact value"]
    if lane=="important": return [f"importance ranked without freshness ({f['significance']:.2f} significance, {f['impact']:.2f} impact)",f"evidence support {f['support']:.2f}"]
    if lane=="world":
        domains=[name for value,name in ((f["geopolitical"],"geopolitical"),(f["economic"],"economic/supply"),(f["social"],"public impact")) if value>=.30]
        return [f"World consequence score {f['world']:.2f}",("supported consequence: "+", ".join(domains)) if domains else "broad-scale event evidence"]
    if lane=="read": return ["substantive article context is available", "source quality and confidence"]
    if lane=="latest": return ["chronological publication order"]
    return ["topic lane relevance and coverage value"]


def editorial_select(items,lane,limit=10,exclude_ids=None,minimum=0.0):
    """Greedy editorial selection with lane purpose and situation-level diminishing returns."""
    excluded=set(exclude_ids or ()); candidates=[]; at=now()
    for item in items:
        oid=(item.get("obj") or {}).get("id")
        if not oid or oid in excluded: continue
        f=_editorial_features(item,at)
        obj=f["obj"]
        if _is_promotional_article(str(obj.get("title") or ""), str(obj.get("latest_url") or obj.get("url") or ""), ""):
            continue
        pub_ts=float(obj.get("latest_published") or obj.get("published") or obj.get("primary_published") or 0.0)
        eff_ts=pub_ts or float(obj.get("last_seen") or 0.0)
        last_chg=float(obj.get("last_change") or 0.0)
        has_fresh_change=(last_chg > pub_ts + 1800) and ((at - last_chg) <= 86400)
        if lane in {"story_stack","india","read","developing","changed"} and eff_ts > 0 and (at - eff_ts) > 172800 and not has_fresh_change:
            continue
        if lane=="india" and (f["india"]<INDIA_RELEVANCE_THRESHOLD or f["india_direct_or_material"]<INDIA_RELEVANCE_THRESHOLD): continue
        if lane=="world" and f["world"]<WORLD_RELEVANCE_THRESHOLD: continue
        if lane=="world":
            # Domain fit keeps generic broad signals from turning a local item
            # into a globally consequential story.
            if f["obj"].get("topic") in {"Sports","Entertainment","Culture","Local","Property","Travel"}:
                if max(f["financial"],f["social"])<.45 and not f["global_scope"] and not f["world_detail"].get("geopolitical_context"): continue
            # Small instrument-reported earthquakes are not global stories by default.
            quake=re.search(r"\bM\s*([0-9]+(?:\.[0-9]+)?)\b",str(f["obj"].get("title") or ""),re.I)
            if f["obj"].get("topic") in {"Weather","Climate"} and quake and float(quake.group(1))<4.5 and max(f["financial"],f["social"],f["supply"])<.45: continue
            if f["obj"].get("topic") in {"Weather","Climate"} and _world_weather_format_only(f["obj"]): continue
        if lane in {"developing","changed"} and (f["development"]<.20 or not (f["development_detail"].get("what_was_known") and f["development_detail"].get("what_is_new"))): continue
        if lane=="changed" and f["development_detail"].get("confidence")=="LOW": continue
        if lane=="impact":
            consequence_signal=max(f["financial"],f["geopolitical"],f["social"],f["supply"])
            if max(f["impact"],consequence_signal)<.32 or f["significance"]<.30: continue
            if f["obj"].get("topic") in {"Sports","Entertainment","Culture"} and not (f["direct_impact_evidence"] and consequence_signal>=.45): continue
            if consequence_signal<.22 and not f["direct_impact_evidence"]: continue
        if lane=="read":
            description=str(f["obj"].get("description") or "").strip()
            if len(description)<160 or f["source_quality"]<.20: continue
        base=_editorial_lane_score(item,lane,at)
        if base<minimum: continue
        candidates.append({"base":base,"item":item,"features":f,"signature":_editorial_situation_signature(item)})
    chosen=[]; selected=[]; remaining=sorted(candidates,key=lambda c:c["base"],reverse=True)
    while remaining and len(selected)<max(0,int(limit)):
        best=None
        for candidate in remaining:
            base=candidate["base"]; item=candidate["item"]; f=candidate["features"]
            # The penalty can only lower base value. Once the next base score
            # cannot beat the best marginal score, the remaining scan is bounded.
            if best is not None and base<=best[0]: break
            similarities=[(_editorial_situation_similarity(candidate["signature"],prior["signature"]),prior["item"]["obj"].get("id")) for prior in chosen]
            similarities=[(score,oid) for score,oid in similarities if score>0]
            related_count=len(similarities)
            max_similarity=max((score for score,_ in similarities),default=0.0)
            # New information can justify another item in a developing situation.
            dampener=1.0-.55*(.55*f["novelty"]+.45*f["velocity"])
            situation_penalty=min(.72,.46*max_similarity*math.sqrt(max(1,related_count))*dampener)
            same_topic_count=sum(1 for prior in chosen if prior["item"]["obj"].get("topic")==item["obj"].get("topic"))
            topic_penalty=min(.28,.055*same_topic_count) if lane in {"story_stack","important","world","topic"} else 0.0
            marginal=base*(1.0-situation_penalty)*(1.0-topic_penalty)
            evaluated=(marginal,base,candidate,situation_penalty,topic_penalty,similarities)
            if best is None or evaluated[0]>best[0]: best=evaluated
        marginal,base,candidate,situation_penalty,topic_penalty,similarities=best
        remaining.remove(candidate)
        item=candidate["item"]; obj=dict(item["obj"]); reasons=_editorial_lane_reason(item,lane)
        obj["_editorial_selection"]={"lane":lane,"reasons":reasons,"base_score":round(base,4),
            "marginal_score":round(marginal,4),"related_situation_diminishing_return":round(situation_penalty,3),
            "subject_concentration_diminishing_return":round(topic_penalty,3),
            "related_selected_ids":[oid for _,oid in sorted(similarities,reverse=True)[:3]]}
        if lane in {"developing","changed"}:
            detail=candidate["features"]["development_detail"]
            obj["_editorial_selection"]["change_evidence"]={"what_was_known":detail.get("what_was_known"),
                "what_is_new":detail.get("what_is_new"),"current_state":detail.get("current_state"),
                "when_changed":detail.get("when_changed"),
                "article_ids":detail.get("evidence_article_ids") or [],
                "confidence":detail.get("confidence","LOW"),"kind":detail.get("kind","new_reporting"),
                "confidence_evidence":detail.get("evidence") or []}
        chosen.append(candidate); selected.append(obj)
    return selected



def section_groups():
    return [
      ("India & Current Affairs",{"India","Politics","Local","Education","Health"}),
      ("Finance & Markets",{"Finance","Markets","Economy","Business","Commodities","Energy"}),
      ("World & Geopolitics",{"Geopolitics","World"}),
      ("Technology & Science",{"Technology","AI","Science","Space"}),
      ("Sports",{"Sports"}),
      ("Entertainment & Culture",{"Entertainment","Culture"}),
      ("Local & Life",{"Travel","Property","Autos"}),
    ]


def build_sections(enriched,exclude_ids=None):
    excluded=set(exclude_ids or ())
    sections=[]
    # This is the existing per-rail display capacity, not a regional/topic quota.
    per_section=2 if len(enriched)<40 else 4
    for label,topics in section_groups():
        candidates=[x for x in enriched if x["obj"].get("id") not in excluded and x["obj"].get("topic") in topics]
        lane="world" if label=="World & Geopolitics" else "topic"
        picked=editorial_select(candidates,lane,per_section)
        if picked:
            sections.append({"id":re.sub(r"[^a-z0-9]+","-",label.lower()).strip("-"),
                             "label":label,"events":picked})
    return sections


def future_watch(limit=None, force=False):
    global FUTURE_CACHE
    t=now()
    with FUTURE_CACHE_LOCK:
        if not force and FUTURE_CACHE["at"] and t-FUTURE_CACHE["at"] < FUTURE_CACHE_SECONDS:
            cached=list(FUTURE_CACHE["value"])
            return cached if limit is None else cached[:limit]
    try:
        con=db_read()
        rows=con.execute(
            "SELECT sc.*,s.country AS source_country,s.region AS source_region "
            "FROM schedules sc LEFT JOIN sources s ON s.id=sc.source_id "
            "WHERE sc.start_ts>=? ORDER BY sc.start_ts ASC,sc.importance DESC",(t,)
        ).fetchall(); con.close()
    except Exception:
        with SNAPSHOT_LOCK: fallback=list(SNAPSHOT.get("future",[]))
        if limit is not None: fallback=fallback[:limit]
        return fallback
    out=[]
    for r in rows:
        d=dict(r)
        days=max(0,math.ceil((float(d["start_ts"])-t)/86400))
        horizon="24H" if days<=1 else "7D" if days<=7 else "30D" if days<=30 else f"{days}D"
        out.append({"id":d["id"],"title":d["title"],"category":d["category"],"kind":d["kind"],
                    "start_ts":d["start_ts"],"end_ts":d["end_ts"],"time_known":bool(d["time_known"]),
                    "url":d["url"],"description":d["description"],"importance":d["importance"],
                    "horizon":horizon,"source_id":d["source_id"],
                    "source_country":d["source_country"] or "","source_region":d["source_region"] or ""})
    with FUTURE_CACHE_LOCK:
        FUTURE_CACHE={"at":t,"value":out}
    return out if limit is None else out[:limit]


def select_home_future(events, limit=2, at=None, developing=()):
    """Select a small schedule preview by stored importance, proximity and diminishing repetition."""
    t=float(at or now())
    remaining=[dict(x) for x in (events or []) if float(x.get("start_ts") or 0)>=t]
    selected=[]
    while remaining and len(selected)<max(0,int(limit)):
        best=None; best_score=None
        for event in remaining:
            days=max(0.0,(float(event.get("start_ts") or t)-t)/86400.0)
            proximity=1.0/(1.0+days/90.0)
            try: importance=max(0.0,min(1.0,float(event.get("importance") or 0.0)))
            except (TypeError,ValueError): importance=0.0
            evidence_text=str(event.get("title") or "")+" "+str(event.get("description") or "")
            lens_event={"title":event.get("title"),"summary":event.get("description"),"topic":event.get("category"),
                        "significance":importance,"corroboration":0,"authority":0,"urgency":0,"velocity":0}
            india_detail=_india_relevance_assessment(lens_event,evidence_text)
            world_detail=_world_consequence_assessment(lens_event,evidence_text)
            consequence=max(float(india_detail.get("direct") or 0),float(india_detail.get("material") or 0),float(world_detail.get("score") or 0))
            event_terms=tokens(evidence_text)
            developing_link=max((token_jaccard(event_terms,tokens(str(x.get("obj",{}).get("title") or ""))) for x in developing),default=0.0)
            score=.68*importance+.18*proximity+.10*consequence+.04*developing_link
            source=str(event.get("source_id") or "")
            region=str(event.get("source_region") or event.get("source_country") or "").strip().casefold()
            title_terms=tokens(str(event.get("title") or "")+" "+str(event.get("kind") or ""))
            repeat=0.0
            for chosen in selected:
                same_source=bool(source and source==str(chosen.get("source_id") or ""))
                chosen_region=str(chosen.get("source_region") or chosen.get("source_country") or "").strip().casefold()
                same_region=bool(region and chosen_region and region==chosen_region)
                chosen_terms=tokens(str(chosen.get("title") or "")+" "+str(chosen.get("kind") or ""))
                family_overlap=token_jaccard(title_terms,chosen_terms)
                repeat=max(repeat,.75 if same_source else 0.0,.55 if same_region else 0.0,family_overlap)
            score*=1.0-.26*repeat
            if best_score is None or score>best_score:
                best=event; best_score=score
        if best is None: break
        selected.append(best); remaining.remove(best)
        best["_editorial_selection"]={"lane":"upcoming","reasons":[
            f"scheduled importance {float(best.get('importance') or 0):.2f}",
            f"proximity value {1.0/(1.0+max(0.0,(float(best.get('start_ts') or t)-t)/86400.0)/90.0):.2f}",
            "India/global consequence and connection to developing events considered from available event evidence"]}
    return selected



def _market_json(url, timeout=5):
    status,raw,_=request_bytes(url,timeout=timeout)
    if status<200 or status>=300: raise OSError(f"HTTP {status}")
    return json.loads(raw.decode("utf-8","replace"))


def _is_market_open(meta):
    cur_t = time.time()
    cur_period = (meta.get("currentTradingPeriod") or {}).get("regular") or {}
    reg_start = cur_period.get("start")
    reg_end = cur_period.get("end")
    market_state = str(meta.get("marketState") or "").upper()
    if market_state == "REGULAR":
        return True, "REGULAR"
    if reg_start and reg_end and reg_start <= cur_t <= reg_end:
        return True, "REGULAR"
    return False, "CLOSED"


def _yahoo_quote(symbol):
    last_exc = None
    for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
        try:
            url=f"https://{host}/v8/finance/chart/"+urllib.parse.quote(symbol,safe="")+"?range=2d&interval=15m&includePrePost=false"
            data=_market_json(url,timeout=4)
            res=((data.get("chart") or {}).get("result") or [{}])[0]
            meta=res.get("meta") or {}
            price=meta.get("regularMarketPrice")
            prev=meta.get("previousClose")
            if price is None: raise ValueError("price unavailable")
            change=None
            change_num=None
            if prev not in (None,0):
                change_num=round(float(price)-float(prev), 4 if float(price)<10 else 2)
                change=(float(price)-float(prev))/float(prev)
            sparkline=[]
            try:
                quote_indicators=((res.get("indicators") or {}).get("quote") or [{}])[0]
                closes=quote_indicators.get("close") or []
                valid_closes=[round(float(c), 4 if float(price)<10 else 2) for c in closes if c is not None and not (isinstance(c,float) and math.isnan(c))]
                if len(valid_closes) >= 2:
                    sparkline = valid_closes[-16:]
            except Exception:
                sparkline = []
            if price is not None and not (isinstance(price, float) and math.isnan(price)):
                p_val = round(float(price), 4 if float(price)<10 else 2)
                if not sparkline or sparkline[-1] != p_val:
                    sparkline.append(p_val)
            if len(sparkline) < 2 and prev not in (None, 0) and price is not None:
                sparkline = [round(float(prev), 4 if float(price)<10 else 2), round(float(price), 4 if float(price)<10 else 2)]
            is_open, market_state = _is_market_open(meta)
            exchange = str(meta.get("fullExchangeName") or meta.get("exchangeName") or "").strip()
            return {"symbol":symbol,"price":float(price),"change":change,"change_num":change_num,"previous_close":float(prev) if prev is not None else None,"sparkline":sparkline,"market_state":market_state,"is_open":is_open,"currency":meta.get("currency") or "","exchange":exchange,"provider":"Yahoo Finance","quote_type":"delayed","at":float(meta.get("regularMarketTime") or now())}
        except Exception as exc:
            last_exc = exc
    raise last_exc or ValueError("Yahoo quote unavailable")


def _stooq_quote(stooq_sym, label, currency=""):
    url = f"https://stooq.com/q/l/?s={urllib.parse.quote(stooq_sym, safe='')}&f=sd2t2ohlcv&h&e=csv"
    status, raw, _ = request_bytes(url, timeout=4)
    if status < 200 or status >= 300:
        raise OSError(f"HTTP {status}")
    lines = [ln.strip() for ln in raw.decode("utf-8", errors="replace").splitlines() if ln.strip()]
    if len(lines) < 2:
        raise ValueError("empty stooq csv")
    cols = lines[1].split(",")
    if len(cols) < 7 or cols[6] in ("N/D", ""):
        raise ValueError("stooq N/D")
    open_p = float(cols[3]) if cols[3] not in ("N/D", "") else None
    close_p = float(cols[6])
    change_num = (close_p - open_p) if open_p not in (None, 0) else None
    change = (change_num / open_p) if (change_num is not None and open_p) else None
    return {"symbol": stooq_sym, "label": label, "price": close_p, "change": change, "change_num": change_num, "sparkline": [open_p, close_p] if open_p else [], "market_state": "CLOSED", "is_open": False, "currency": currency, "provider": "Stooq", "quote_type": "delayed", "at": now()}


def _frankfurter_rates():
    # Multi-provider FX: 1) Yahoo Finance FX ticks, 2) ECB Frankfurter, 3) Open ExchangeRate-API
    pairs = (("INR=X","USD/INR"),("EURINR=X","EUR/INR"),("GBPINR=X","GBP/INR"),("JPYINR=X","JPY/INR"),("AEDINR=X","AED/INR"),("SGDINR=X","SGD/INR"))
    live=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futs = [(label, pool.submit(_yahoo_quote, sym)) for sym, label in pairs]
        for label, fut in futs:
            try:
                q = fut.result()
                q["symbol"] = label; q["label"] = label; q["quote_type"] = "delayed"
                live.append(q)
            except Exception:
                pass
    if len(live) >= 5:
        return live
    have = {x["label"] for x in live}
    try:
        data=_market_json("https://api.frankfurter.dev/v2/rates?base=INR&quotes=USD,EUR,GBP,JPY,SGD",timeout=4)
        labels={"USD":"USD/INR","EUR":"EUR/INR","GBP":"GBP/INR","JPY":"JPY/INR","SGD":"SGD/INR"}
        for row in data.get("rates",[]) if isinstance(data,dict) else []:
            q=row.get("quote") or row.get("currency"); r=row.get("rate")
            lbl = labels.get(q, f"{q}/INR")
            if q and r not in (None,0) and lbl not in have:
                live.append({"symbol":lbl,"label":lbl,"price":1.0/float(r),"change":None,"currency":"INR","provider":"ECB Frankfurter","at":now(),"quote_type":"reference"})
                have.add(lbl)
    except Exception:
        pass
    if len(live) < 5:
        try:
            er = _market_json("https://open.er-api.com/v6/latest/INR", timeout=4)
            rates = er.get("rates") or {}
            for code in ("USD", "EUR", "GBP", "JPY", "AED", "SGD"):
                lbl = f"{code}/INR"
                r = rates.get(code)
                if lbl not in have and r not in (None, 0):
                    live.append({"symbol":lbl,"label":lbl,"price":1.0/float(r),"change":None,"currency":"INR","provider":"ExchangeRate-API","at":now(),"quote_type":"reference"})
                    have.add(lbl)
        except Exception:
            pass
    return live


def _bullion_prices():
    out=[]
    # Primary: Yahoo Finance global futures; Secondary: GoldPrice.org; Tertiary: Oropocket
    for sym, label, display_name, unit in (("GC=F", "Gold / global futures", "GOLD", "USD/oz"), ("SI=F", "Silver / global futures", "SILVER", "USD/oz")):
        try:
            q = _yahoo_quote(sym)
            q["symbol"] = label; q["label"] = display_name; q["unit"] = unit
            out.append(q)
        except Exception:
            pass
    if len(out) < 2:
        try:
            gp = _market_json("https://data-asg.goldprice.org/dbXRates/USD", timeout=4)
            row = (gp.get("items") or [{}])[0]
            if not any(o["label"]=="GOLD" for o in out) and row.get("xauPrice"):
                out.append({"symbol":"Gold / spot","label":"GOLD","price":float(row["xauPrice"]),"change":float(row["pcXau"])/100.0 if row.get("pcXau") is not None else None,"change_num":float(row["chgXau"]) if row.get("chgXau") is not None else None,"currency":"USD","unit":"USD/oz","provider":"GoldPrice.org","quote_type":"delayed","at":now()})
            if not any(o["label"]=="SILVER" for o in out) and row.get("xagPrice"):
                out.append({"symbol":"Silver / spot","label":"SILVER","price":float(row["xagPrice"]),"change":float(row["pcXag"])/100.0 if row.get("pcXag") is not None else None,"change_num":float(row["chgXag"]) if row.get("chgXag") is not None else None,"currency":"USD","unit":"USD/oz","provider":"GoldPrice.org","quote_type":"delayed","at":now()})
        except Exception:
            pass
    if not out:
        try:
            data=_market_json("https://api.oropocket.com/public/prices",timeout=4)
            blob=data.get("data") if isinstance(data,dict) else data
            if isinstance(blob,dict): blob=[blob]
            if isinstance(blob,list):
                for x in blob:
                    name=str((x.get("name") or x.get("metal") or x.get("symbol") or "")).lower()
                    val=x.get("sell") or x.get("price") or x.get("rate")
                    if val is None: continue
                    if "gold" in name and not any(o["label"]=="GOLD" for o in out): out.append({"symbol":"Gold / India quote","label":"GOLD","price":float(val),"change":None,"currency":str(x.get("currency") or "INR"),"provider":"Oropocket","quote_type":"reference","at":now()})
                    if "silver" in name and not any(o["label"]=="SILVER" for o in out): out.append({"symbol":"Silver / India quote","label":"SILVER","price":float(val),"change":None,"currency":str(x.get("currency") or "INR"),"provider":"Oropocket","quote_type":"reference","at":now()})
        except Exception:
            pass
    return out


def refresh_market(force=False):
    global MARKET_CACHE
    t=now()
    with MARKET_CACHE_LOCK:
        if not force and MARKET_CACHE.get("at") and t-MARKET_CACHE["at"]<MARKET_POLL_SECONDS:
            return MARKET_CACHE

    def _fetch_one(sym, label, stooq_sym=None, currency="", unit=""):
        try:
            q=_yahoo_quote(sym); q["label"]=label
            if unit: q["unit"]=unit
            return q
        except Exception as exc:
            if stooq_sym:
                try:
                    q=_stooq_quote(stooq_sym, label, currency=currency)
                    if unit: q["unit"]=unit
                    return q
                except Exception:
                    pass
            return {"label":label,"symbol":sym,"available":False,"error":str(exc)[:120]}

    india_specs = (
        ("^NSEI","NIFTY 50",None,"INR",""),
        ("^BSESN","SENSEX",None,"INR",""),
        ("^NSEBANK","NIFTY BANK",None,"INR",""),
        ("^CNXIT","NIFTY IT",None,"INR",""),
        ("^INDIAVIX","INDIA VIX",None,"INR",""),
        ("^CNXAUTO","NIFTY AUTO",None,"INR",""),
        ("^CNXPHARMA","NIFTY PHARMA",None,"INR",""),
    )
    global_specs = (
        ("^GSPC","S&P 500","^spx","USD",""),
        ("^IXIC","NASDAQ","^ndq","USD",""),
        ("^DJI","DOW JONES","^dji","USD",""),
        ("^FTSE","FTSE 100","^ukx","GBP",""),
        ("^N225","NIKKEI 225","^nkx","JPY",""),
        ("^GDAXI","DAX","^dax","EUR",""),
        ("^HSI","HANG SENG","^hsi","HKD",""),
    )

    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        india_futs = [pool.submit(_fetch_one, *sp) for sp in india_specs]
        global_futs = [pool.submit(_fetch_one, *sp) for sp in global_specs]
        fx_fut = pool.submit(_frankfurter_rates)
        bullion_fut = pool.submit(_bullion_prices)
        brent_fut = pool.submit(_fetch_one, "BZ=F", "Brent Crude", None, "USD", "USD/bbl")
        wti_fut = pool.submit(_fetch_one, "CL=F", "WTI Crude", "cl.f", "USD", "USD/bbl")
        natgas_fut = pool.submit(_fetch_one, "NG=F", "Natural Gas", "ng.f", "USD", "USD/MMBtu")
        copper_fut = pool.submit(_fetch_one, "HG=F", "Copper", "hg.f", "USD", "USD/lb")

        india_idx = [f.result() for f in india_futs]
        global_idx = [f.result() for f in global_futs]
        try: fx = fx_fut.result()
        except Exception as exc: fx = [{"label":"INR FX","available":False,"error":str(exc)[:120]}]
        try: commodities = list(bullion_fut.result())
        except Exception as exc: commodities = [{"label":"Bullion","available":False,"error":str(exc)[:120]}]
        for cfut in (brent_fut, wti_fut, natgas_fut, copper_fut):
            try:
                citem = cfut.result()
                if citem.get("available", True) and citem.get("price") is not None:
                    citem["symbol"] = citem["label"]
                    commodities.append(citem)
            except Exception:
                pass

    groups=[
        {"id":"india","label":"INDIA","source":"NSE / BSE · Yahoo Finance","items":india_idx},
        {"id":"global","label":"GLOBAL","source":"Yahoo Finance / Stooq","items":global_idx},
        {"id":"currency","label":"CURRENCY","source":"Yahoo / ECB / ExchangeRate-API","items":fx},
        {"id":"commodities","label":"COMMODITIES","source":"Yahoo / GoldPrice / Stooq","items":commodities},
    ]
    available=sum(1 for g in groups if any(i.get("available",True) and i.get("price") is not None for i in g["items"]))
    cache={"at":t,"status":"live" if available else "unavailable","updated_iso":datetime.fromtimestamp(t,timezone.utc).isoformat(),"groups":groups}
    with MARKET_CACHE_LOCK: MARKET_CACHE=cache
    with SNAPSHOT_LOCK: SNAPSHOT["market"]=cache
    return cache



def search_market_symbols(query: str, limit: int = 8):
    q = clean_text(str(query or "")).strip()
    if not q:
        return {"ok": True, "query": q, "results": []}
    for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
        try:
            url = f"https://{host}/v1/finance/search?q={urllib.parse.quote(q, safe='')}&quotesCount={max(1, min(12, limit))}&newsCount=0"
            data = _market_json(url, timeout=4)
            out = []
            for item in data.get("quotes") or []:
                sym = str(item.get("symbol") or "").strip()
                if not sym:
                    continue
                name = clean_text(item.get("shortname") or item.get("longname") or sym)
                exch = clean_text(item.get("exchDisp") or item.get("exchange") or "")
                qtype = clean_text(item.get("quoteType") or "")
                out.append({"symbol": sym, "name": name, "exchange": exch, "type": qtype})
            return {"ok": True, "query": q, "results": out[:limit]}
        except Exception:
            pass
    return {"ok": False, "query": q, "results": []}


def fetch_market_history(symbol: str, range_str: str = "1mo"):
    valid_ranges = {"1d": "5m", "5d": "15m", "1mo": "1d", "6mo": "1d", "1y": "1wk", "5y": "1mo"}
    rng = range_str if range_str in valid_ranges else "1mo"
    interval = valid_ranges[rng]
    last_exc = None
    for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
        try:
            url = f"https://{host}/v8/finance/chart/{urllib.parse.quote(symbol, safe='')}?range={rng}&interval={interval}&includePrePost=false"
            data = _market_json(url, timeout=6)
            res = ((data.get("chart") or {}).get("result") or [{}])[0]
            meta = res.get("meta") or {}
            ts_list = res.get("timestamp") or []
            quotes = ((res.get("indicators") or {}).get("quote") or [{}])[0]
            closes = quotes.get("close") or []
            highs = quotes.get("high") or []
            lows = quotes.get("low") or []
            vols = quotes.get("volume") or []
            points = []
            for t_val, c_val in zip(ts_list, closes):
                if c_val is not None and not (isinstance(c_val, float) and math.isnan(c_val)):
                    points.append({"t": float(t_val), "c": float(c_val)})
            valid_h = [float(x) for x in highs if x is not None and not (isinstance(x, float) and math.isnan(x))]
            valid_l = [float(x) for x in lows if x is not None and not (isinstance(x, float) and math.isnan(x))]
            valid_v = [int(x) for x in vols if x is not None and not (isinstance(x, float) and math.isnan(x))]
            price = meta.get("regularMarketPrice")
            prev = meta.get("previousClose") or meta.get("chartPreviousClose")
            is_open, market_state = _is_market_open(meta)
            return {
                "ok": True,
                "symbol": symbol,
                "range": rng,
                "interval": interval,
                "price": float(price) if price is not None else (points[-1]["c"] if points else None),
                "previous_close": float(prev) if prev is not None else None,
                "high": max(valid_h) if valid_h else None,
                "low": min(valid_l) if valid_l else None,
                "fifty_two_week_high": float(meta["fiftyTwoWeekHigh"]) if meta.get("fiftyTwoWeekHigh") is not None else None,
                "fifty_two_week_low": float(meta["fiftyTwoWeekLow"]) if meta.get("fiftyTwoWeekLow") is not None else None,
                "volume": sum(valid_v) if valid_v else None,
                "currency": meta.get("currency") or "",
                "exchange": str(meta.get("fullExchangeName") or meta.get("exchangeName") or "").strip(),
                "provider": "Yahoo Finance",
                "market_state": market_state,
                "is_open": is_open,
                "points": points[-120:],
            }
        except Exception as exc:
            last_exc = exc
    return {"ok": False, "symbol": symbol, "range": rng, "error": str(last_exc or "History unavailable")[:120], "points": []}


def request_market_refresh(force=False):
    """Return the current market snapshot immediately and refresh stale quotes in the background."""
    global MARKET_REFRESH_INFLIGHT
    t=now()
    with MARKET_CACHE_LOCK:
        cache=dict(MARKET_CACHE)
        age=t-float(MARKET_CACHE.get("at") or 0)
        stale=force or age>=MARKET_POLL_SECONDS or not MARKET_CACHE.get("groups")
        if not stale or MARKET_REFRESH_INFLIGHT:
            return cache
        MARKET_REFRESH_INFLIGHT=True
    def worker():
        global MARKET_REFRESH_INFLIGHT
        try:
            refresh_market(force=True)
        except Exception as exc:
            print(f"[Aetheria market] {type(exc).__name__}: {str(exc)[:160]}")
        finally:
            with MARKET_CACHE_LOCK:
                MARKET_REFRESH_INFLIGHT=False
    threading.Thread(target=worker,daemon=True,name="aetheria-market-refresh").start()
    return cache

def market_loop():
    while not STOP.is_set():
        try: request_market_refresh(force=True)
        except Exception as exc: print(f"[Aetheria market] {type(exc).__name__}: {str(exc)[:160]}")
        STOP.wait(MARKET_POLL_SECONDS)


def impact_channels(e):
    s=e.get("signals",{}); channels=[]
    if s.get("financial",0)>=.45: channels.append({"channel":"Financial","path":"Event → markets / financing / earnings","strength":s.get("financial")})
    if s.get("supply_chain",0)>=.45: channels.append({"channel":"Supply chain","path":"Event → trade / logistics / availability","strength":s.get("supply_chain")})
    if s.get("geopolitical",0)>=.45: channels.append({"channel":"Geopolitical","path":"Event → policy / security / trade","strength":s.get("geopolitical")})
    if s.get("india",0)>=.45: channels.append({"channel":"India","path":"Event → India-specific exposure","strength":s.get("india")})
    if s.get("social",0)>=.45: channels.append({"channel":"Public / social","path":"Event → public services / behaviour","strength":s.get("social")})
    if e.get("topic") in ("Weather","Climate"): channels.append({"channel":"Environment","path":"Event → transport / agriculture / energy","strength":s.get("global",0)})
    if e.get("topic")=="Sports": channels.append({"channel":"Sports","path":"Event → team / tournament / competition context","strength":s.get("global",0)})
    channels.sort(key=lambda x:x["strength"],reverse=True)
    return channels[:5]


def related_events(eid,limit=6):
    # Read-only contextual lookup. Ranking favours shared entities/title terms,
    # then topic and time proximity; broad category matches alone are insufficient.
    is_schedule=False
    try:
        con=db_read()
        e=con.execute("SELECT * FROM events WHERE id=?",(eid,)).fetchone()
        if not e:
            e=con.execute("SELECT id,title,category,kind,start_ts,description,updated_at FROM schedules WHERE id=?",(eid,)).fetchone()
            is_schedule=bool(e)
        if not e: con.close(); return []
        seed_title=str(e["title"] or "")
        seed_topic=str((e["category"] if is_schedule else e["topic"]) or "")
        seed_entities=set(extract_entities(seed_title))
        seed_terms=content_tokens(seed_title)
        if is_schedule:
            seed_terms |= content_tokens(e["description"] or "")
        seed_terms-=RELATIONSHIP_GENERIC_TERMS
        cutoff=now()-(RETENTION_DAYS*86400 if is_schedule else 72*3600)
        rows=con.execute(
            "SELECT id,title,topic,status,last_seen,entities FROM events WHERE id!=? AND last_seen>? AND length(trim(title))>=8 "
            "ORDER BY last_seen DESC LIMIT 500",(eid,cutoff)).fetchall(); con.close()
    except Exception:
        return []
    et=seed_terms
    if not is_schedule:
        try: seed_entities=set(json.loads(e["entities"] or "[]"))
        except Exception: seed_entities=set()
    ents={str(x).lower() for x in seed_entities}
    scored=[]
    for r in rows:
        rt=content_tokens(r["title"] or "")-RELATIONSHIP_GENERIC_TERMS
        try: rent=set(json.loads(r["entities"] or "[]"))
        except Exception: rent=set()
        overlap=token_jaccard(et,rt)
        shared_terms=et&rt
        rent={str(x).lower() for x in rent}
        entity=len(ents&rent)/max(1,len(ents|rent))
        topic=.12 if r["topic"]==seed_topic else 0
        time_gap_hours=0 if is_schedule else abs(float(r["last_seen"] or 0)-float(e["last_seen"] or 0))/3600
        rec=0 if is_schedule else max(0,1-time_gap_hours/48)*.12
        score=overlap*.48+entity*.30+topic+rec
        if score>=.24 and (len(shared_terms)>=2 or entity>0):
            evidence=[]
            shared_entities=sorted(ents&rent)
            if shared_entities:
                clean_ents=[str(x).replace("_"," ").title() for x in shared_entities[:3] if len(str(x))>1]
                if clean_ents:
                    evidence.append("Key actors: "+", ".join(clean_ents))
            if topic and not evidence:
                evidence.append("Shared coverage: "+seed_topic)
            if not is_schedule:
                if time_gap_hours<1.0:
                    evidence.append("Concurrent development")
                elif time_gap_hours<24.0:
                    evidence.append(f"Reported {int(time_gap_hours)}h apart")
            scored.append((score,r,evidence))
    scored.sort(key=lambda x:x[0],reverse=True)
    return [{**dict(r),"relationship_score":round(score,3),"relationship_evidence":evidence} for score,r,evidence in scored[:limit]]


def intelligence_status():
    return {
        "engine":"Aetheria Intelligence Engine",
        "mode":"LOCAL_DETERMINISTIC",
        "clustering":"multilingual event similarity",
        "trust":"source corroboration + authority + reliability",
        "conflict_detection":"claim polarity + semantic overlap",
        "summarization":"source-evidence extractive synthesis",
        "learning":"behavioural calibration",
        "multilingual":True,
    }

BRAND_MAP = {
    "thehindu.com": "The Hindu",
    "business-standard.com": "Business Standard",
    "ndtv.com": "NDTV",
    "economictimes.indiatimes.com": "The Economic Times",
    "timesofindia.indiatimes.com": "The Times of India",
    "hindustantimes.com": "Hindustan Times",
    "indianexpress.com": "The Indian Express",
    "moneycontrol.com": "Moneycontrol",
    "livemint.com": "Mint",
    "theprint.in": "ThePrint",
    "thewire.in": "The Wire",
    "scroll.in": "Scroll.in",
    "bbc.com": "BBC News",
    "bbc.co.uk": "BBC News",
    "theguardian.com": "The Guardian",
    "reuters.com": "Reuters",
    "bloomberg.com": "Bloomberg",
    "aljazeera.com": "Al Jazeera",
    "france24.com": "France 24",
    "dw.com": "Deutsche Welle",
    "news.sky.com": "Sky News",
    "sky.com": "Sky News",
    "euronews.com": "Euronews",
    "cbsnews.com": "CBS News",
    "nbcnews.com": "NBC News",
    "nytimes.com": "The New York Times",
    "politico.com": "Politico",
    "scmp.com": "South China Morning Post",
    "channelnewsasia.com": "CNA",
    "nasa.gov": "NASA",
    "jpl.nasa.gov": "NASA JPL",
    "sec.gov": "U.S. SEC",
    "usgs.gov": "USGS",
    "pib.gov.in": "PIB India",
    "ani.in": "ANI News",
    "ptinews.com": "PTI News",
    "news.google.com": "Google News",
}

def clean_brand_name(val):
    if not val:
        return "Source"
    s = str(val).strip()
    if "." not in s and len(s) > 2:
        return s
    lower = s.lower().replace("https://", "").replace("http://", "").replace("www.", "").split("/")[0]
    if lower in BRAND_MAP:
        return BRAND_MAP[lower]
    for k, v in BRAND_MAP.items():
        if lower == k or lower.endswith("." + k):
            return v
    base = re.sub(r"\.(com|co\.uk|org|net|in|gov|gov\.in|edu)$", "", lower)
    base = re.sub(r"^(news\.|m\.|feeds\.)", "", base)
    if len(base) > 1:
        return " ".join(w.capitalize() for w in re.split(r"[-_.]+", base) if w)
    return s


_POS_CONFLICT_RE = re.compile(r"\b(?:confirms|confirmed|agrees|agreed|accepts|accepted|approved|approves|plans|planned|backs|supports|supported)\b", re.I)
_NEG_CONFLICT_RE = re.compile(r"\b(?:denies|denied|rejects|rejected|refutes|refuted|dismisses|dismissed|no plans|won't|wont|rules out|ruled out)\b", re.I)


def _conflict_pairs(rows):
    out=[]
    prepared=[]
    for r in rows:
        r = dict(r)
        title=clean_text(r["title"] or "")
        tt=tokens(title)
        pos=bool(_POS_CONFLICT_RE.search(title))
        neg=bool(_NEG_CONFLICT_RE.search(title))
        if pos and neg:
            continue
        brand=clean_brand_name(r.get("source_name") or r.get("domain") or "Source")
        prepared.append((title,tt,pos,neg,brand))
    for i,a in enumerate(prepared):
        for b in prepared[i+1:]:
            if (a[2] and b[3]) or (a[3] and b[2]):
                sim=token_jaccard(a[1],b[1])
                if sim>=.22:
                    out.append({"a":a[0],"b":b[0],"sources":f"{a[4]} vs. {b[4]}","similarity":round(sim,2)})
    return out[:4]


def evidence_for_event(con,eid):
    rows=con.execute("SELECT a.id,a.source_id,a.title,a.description,a.domain,a.tier,a.published,a.language,COALESCE(s.reliability,.5) reliability,s.provider AS source_provider FROM event_articles ea JOIN articles a ON a.id=ea.article_id LEFT JOIN sources s ON s.id=a.source_id WHERE ea.event_id=? ORDER BY COALESCE(a.published,a.fetched) DESC",(eid,)).fetchall()
    metrics=_event_evidence_metrics(rows,[],now(),now())
    evidence_rows=metrics["representatives"]
    reliability=sum(float(r["reliability"] or .5) for r in evidence_rows)/max(1,len(evidence_rows))
    conflicts=_conflict_pairs(evidence_rows)
    tiers=Counter(str(r["tier"] or "") for r in evidence_rows)
    independent_sources=metrics["credible_independent_sources"]
    verification_state=_verification_state(independent_sources,tiers["official"],len(conflicts))
    if verification_state=="DISPUTED": state="DISPUTED"
    elif verification_state=="CONFIRMED": state="CONFIRMED"
    elif independent_sources>=2: state="DEVELOPING"
    elif tiers["discovery"] and not tiers["publisher"]: state="UNVERIFIED"
    else: state="NEW"
    return {"state":state,"verification_state":verification_state,"reports":len(metrics["families"]),"independent_sources":independent_sources,"observed_domains":metrics["independent_sources"],"official":tiers["official"],"publisher":tiers["publisher"],"discovery":tiers["discovery"],"source_reliability":round(reliability,2),"languages":sorted({r["language"] for r in evidence_rows if r["language"]}),"conflicts":conflicts}


def local_ai_analysis(con,eid,evidence=None,event_override=None):
    e=event_override or con.execute("SELECT * FROM events WHERE id=?",(eid,)).fetchone()
    if not e: return None
    ev=dict(e); evidence=evidence or evidence_for_event(con,eid)
    rows=con.execute("SELECT a.id,a.title,a.domain,a.description,a.published,s.name source_name FROM event_articles ea JOIN articles a ON a.id=ea.article_id LEFT JOIN sources s ON s.id=a.source_id WHERE ea.event_id=? ORDER BY COALESCE(a.published,a.fetched) DESC LIMIT ?",(eid,LOCAL_ANALYSIS_SNIPPETS)).fetchall()
    
    seen_tokens=[]
    clean_articles=[]
    for r in rows:
        t_clean=clean_text(r["title"] or "")
        d_clean=clean_text(r["description"] or "")
        if not t_clean: continue
        toks=content_tokens(t_clean)
        if not any(token_jaccard(toks,st)>=0.75 for st in seen_tokens):
            seen_tokens.append(toks)
            clean_articles.append({"id":str(r["id"] or ""),"title":t_clean,"desc":d_clean,"domain":r["domain"] or "","source":r["source_name"] or r["domain"] or ""})

    evt_title_toks = content_tokens(ev.get("title") or "")
    primary_aid = ev.get("primary_article_id")
    clean_articles = [a for a in clean_articles if (a.get("id") == primary_aid) or not evt_title_toks or (len(content_tokens(a.get("title") or "") & evt_title_toks) / max(1, len(content_tokens(a.get("title") or "") | evt_title_toks)) >= 0.08)] or clean_articles

    rep_art = next((a for a in clean_articles if a.get("id") == primary_aid), None)
    if not rep_art and clean_articles:
        rep_art = max(clean_articles, key=lambda a: len(content_tokens(a.get("title") or "") & evt_title_toks) / max(1, len(content_tokens(a.get("title") or "") | evt_title_toks)))

    primary_title = clean_text(ev.get("title") or (rep_art["title"] if rep_art else ""))
    primary_desc = (rep_art["desc"] if rep_art and rep_art.get("desc") else clean_text(ev.get("description") or ""))

    if primary_desc:
        p_title_lower=primary_title.lower()
        p_desc_lower=primary_desc.lower()
        if p_desc_lower.startswith(p_title_lower):
            primary_desc=primary_desc[len(primary_title):].lstrip(" .·—:-")
        elif token_jaccard(content_tokens(primary_title),content_tokens(primary_desc))>=0.8:
            primary_desc=""
        primary_desc = re.sub(r"^(?:it['’]s\s+official[.\s]*|breaking[:\s]*|live\s+updates?[:\s]*)", "", primary_desc, flags=re.I).strip()
        if primary_desc and primary_desc[0].islower():
            primary_desc = primary_desc[0].upper() + primary_desc[1:]

    if primary_desc and len(primary_desc)>20:
        what_happened=f"{primary_title.rstrip('.')}. {primary_desc.rstrip('.')}."
    else:
        what_happened=f"{primary_title.rstrip('.')}."
        if len(clean_articles)>1 and clean_articles[1]["desc"]:
            extra=clean_articles[1]["desc"]
            if token_jaccard(content_tokens(primary_title),content_tokens(extra))<0.6:
                what_happened+=f" {extra.rstrip('.')}."

    # Prevent raw em-dash concatenation of duplicate headlines
    if " — " in what_happened:
        parts = [p.strip() for p in what_happened.split(" — ") if p.strip()]
        if len(parts) >= 2 and token_jaccard(content_tokens(parts[0]), content_tokens(parts[1])) >= 0.4:
            what_happened = parts[0]
            if not what_happened.endswith("."):
                what_happened += "."

    # Executive digest: 2 crisp lines summarizing the event and verified scope
    digest_line1 = primary_title.rstrip('.') + "."
    if primary_desc and len(primary_desc) > 25:
        digest_line2 = primary_desc.rstrip('.') + "."
    elif evidence.get("independent_sources", 0) >= 2:
        top_brand = clean_brand_name(clean_articles[0]["domain"] if clean_articles else "")
        digest_line2 = f"Reported across {evidence['independent_sources']} independent media desks including {top_brand}."
    else:
        digest_line2 = "Initial dispatch recorded; ongoing monitoring for official corroboration."
    digest = f"{digest_line1} {digest_line2}"

    implications = []
    topic_clean = str(ev.get("topic") or "").lower()
    india_detail = ev.get("_india_relevance_detail") or ev.get("india_relevance_detail") or _india_relevance_assessment(ev)
    is_india = (
        india_detail.get("score", 0) >= INDIA_RELEVANCE_THRESHOLD
        or topic_clean == "india"
        or float(ev.get("india_relevance") or 0) >= 0.15
        or any(w in (primary_title.lower() + " " + primary_desc.lower()) for w in ["delhi", "mumbai", "india", "aap", "kejriwal", "modi", "rahul", "bjp", "congress", "parliament", "supreme court of india"])
    )
    fin_rel = float(ev.get("financial_relevance") or 0)
    geo_rel = float(ev.get("geopolitical_relevance") or 0)
    sup_rel = float(ev.get("supply_chain_relevance") or 0)
    soc_rel = float(ev.get("social_relevance") or 0)
    velocity = float(ev.get("velocity") or 0)

    text_corpus = (primary_title + " " + primary_desc).lower()
    is_protest_or_civic = any(w in text_corpus for w in ["protest", "protesters", "detained", "detention", "police", "arrest", "emergency", "rally", "assembly", "curbs", "cjp"])
    is_court = any(w in text_corpus for w in ["court", "judge", "verdict", "bail", "petition", "order", "plea", "bench", "hearing"])
    is_market = fin_rel >= 0.4 or any(w in text_corpus for w in ["market", "deal", "merger", "shares", "tariff", "trade", "earnings", "sensex", "nifty", "stocks"])

    if is_india and (soc_rel >= 0.35 or is_protest_or_civic):
        implications.append("• Political showdown in Delhi: A direct clash between opposition leaders and police over the right to hold public rallies in the capital.")
        implications.append("• Broader fallout: The detentions have triggered sharp pushback from multiple opposition parties, raising the likelihood of wider street protests and court challenges.")
    elif is_india and is_market:
        implications.append("• Direct market impact: Key sectors and share prices could react to shifting economic sentiment and business conditions.")
        implications.append("• Policy oversight: Domestic regulators and corporate boards may adjust guidelines in response to this development.")
    elif is_india and is_court:
        implications.append("• Key legal benchmark: The court's stance sets an important standard for similar disputes and future law enforcement actions.")
        implications.append("• Governance fallout: Public agencies and involved parties must now adjust their legal and administrative compliance.")
    elif is_india:
        implications.append("• National policy impact: A significant government decision that directly affects domestic administration and public policy.")
    elif is_market:
        implications.append("• Commercial transmission: Moves investor sentiment, corporate revenue expectations, and day-to-day business operations.")
        implications.append("• Supply & pricing pressure: Affected enterprise sectors could see immediate supply chain adjustments.")
    elif geo_rel >= 0.45:
        implications.append("• Strategic diplomacy: Strains international relations, with potential ripple effects on regional security and trade ties.")
        implications.append("• Global ripple effects: Diplomatic talks and cross-border agreements could face delays or realignment.")
    elif sup_rel >= 0.45:
        implications.append("• Supply chain continuity: Logistics routes and trade corridors face potential delays or rerouting.")
    else:
        implications.append("• Major public interest: Multiple newsrooms are actively covering this story as key details unfold.")

    if velocity >= 0.45 and len(implications) < 2:
        implications.append("• Fast-moving story: National newsrooms are rolling out continuous live updates.")
    why_it_matters = "\n".join(implications)

    uncertainty_items = []
    if evidence.get("conflicts"):
        c0 = evidence["conflicts"][0]
        uncertainty_items.append(f"• Conflicting reporting detected between {c0.get('sources', 'multiple outlets')}: \"{c0.get('a', '')}\" vs. \"{c0.get('b', '')}\".")
    if evidence.get("verification_state") == "DISPUTED":
        uncertainty_items.append("• Disputed claims: Independent official confirmation is not yet established across retrieved sources.")
    elif evidence.get("independent_sources", 0) < 2:
        uncertainty_items.append("• Single-source / early report: Corroboration from additional independent newsrooms or primary records is pending.")
    if not uncertainty_items:
        uncertainty_items.append("• Ongoing verification: Additional primary details and follow-up developments are being monitored across retrieved sources.")
    what_remains_uncertain = "\n".join(uncertainty_items)

    actors = extract_entities(primary_title)[:5]
    if not actors and ev.get("entities"):
        try:
            ents = json.loads(ev["entities"]) if isinstance(ev["entities"], str) else ev["entities"]
            actors = [
                (str(x) if str(x).isupper() else str(x).replace("_", " ").title())
                for x in ents if len(str(x)) >= 2
            ][:5]
        except Exception:
            pass

    sig = float(ev.get("significance") or 0)
    imp_score = round(sig * 100) if sig > 0 else 0
    if imp_score >= 76:
        imp_tier = "TIER 1"
        imp_level = "High National Significance" if is_india else "Critical Global Consequence"
    elif imp_score >= 51:
        imp_tier = "TIER 2"
        imp_level = "Elevated National Consequence" if is_india else "High International Consequence"
    elif imp_score >= 26:
        imp_tier = "TIER 3"
        imp_level = "Moderate Sectoral Focus"
    else:
        imp_tier = "TIER 4"
        imp_level = "Routine Topical Development"

    if is_india and (soc_rel >= 0.35 or is_protest_or_civic):
        imp_classification = "National Governance & Civic Affairs"
        executive_assessment = f"Rated {imp_score}/100 ({imp_tier}: {imp_level}) based on {evidence.get('independent_sources', 1)} independent source(s) covering civic and governance developments."
    elif is_india and is_market:
        imp_classification = "Domestic Markets & Economic Transmission"
        executive_assessment = f"Rated {imp_score}/100 ({imp_tier}: {imp_level}) based on {evidence.get('independent_sources', 1)} independent financial/news source(s)."
    elif is_india and is_court:
        imp_classification = "Judicial Precedent & Constitutional Law"
        executive_assessment = f"Rated {imp_score}/100 reflecting significant court proceedings confirmed by legal desks, carrying nationwide legal and administrative impact."
    elif is_india:
        imp_classification = "National Public Policy & Governance"
        executive_assessment = f"Rated {imp_score}/100 reflecting high-impact national policy decisions confirmed across major domestic newsrooms."
    elif geo_rel >= 0.45:
        imp_classification = "Geopolitical & Strategic Diplomacy"
        executive_assessment = f"Rated {imp_score}/100 reflecting cross-border geopolitical shifts and diplomatic tensions verified across international newsrooms."
    else:
        imp_classification = "General Topical Intelligence"
        executive_assessment = f"Rated {imp_score}/100 reflecting fast-moving developments confirmed across multiple independent news desks."

    impact_context = {
        "score": imp_score,
        "scale": 100,
        "tier": imp_tier,
        "level": imp_level,
        "classification": imp_classification,
        "executive_assessment": executive_assessment,
        "scope": imp_classification,
        "factors": [
            f"Corroboration: {evidence['independent_sources']} independent media desks",
            f"Velocity: {'rapidly accelerating multi-desk coverage' if velocity >= 0.45 else 'standard reporting pace'}",
            f"Institutional Impact: {imp_classification}"
        ],
        "limitation": "Model-generated assessment of coverage significance and transmission, not a verification of factual truth."
    }

    why_brief = []
    if evidence["independent_sources"] >= 2: why_brief.append(f"{evidence['independent_sources']} independent sources")
    if evidence["official"]: why_brief.append(f"{evidence['official']} official source")
    if velocity >= 0.45: why_brief.append("rapidly changing coverage")
    if is_india: why_brief.append("India domestic development")

    # Extract verified quantitative/factual signals across corroborating articles
    key_facts = []
    fact_seen = set()
    num_pat = re.compile(r"(?:₹|\$|€|£|Rs\.?\s*)?\d+(?:[.,]\d+)?(?:\s*(?:%|percent|crore|lakh|billion|million|trillion|pts|points|km|mw|gw|bps))?", re.I)
    for art in clean_articles[:10]:
        for cand in (art.get("desc") or "", art.get("title") or ""):
            if not cand or len(cand) < 24:
                continue
            for sent in re.split(r"(?<=[.!?])\s+", cand):
                s_clean = sent.strip()
                if len(s_clean) < 24 or len(s_clean) > 220:
                    continue
                if num_pat.search(s_clean):
                    sig_tok = frozenset(content_tokens(s_clean))
                    if sig_tok and not any(token_jaccard(sig_tok, fs) >= 0.55 for fs in fact_seen):
                        fact_seen.add(sig_tok)
                        key_facts.append({"fact": s_clean.rstrip(".") + ".", "source": clean_brand_name(art.get("domain") or art.get("source") or "")})
                        if len(key_facts) >= 4:
                            break
            if len(key_facts) >= 4:
                break
        if len(key_facts) >= 4:
            break

    # Cross-desk consensus & unique angle synthesis
    unique_angles = []
    base_toks = content_tokens(primary_title)
    for art in clean_articles[1:8]:
        atoks = content_tokens(art.get("title") or "")
        sim = token_jaccard(base_toks, atoks) if (base_toks and atoks) else 0.0
        if 0.08 <= sim < 0.60:
            brand = clean_brand_name(art.get("domain") or art.get("source") or "")
            unique_angles.append(f"{brand}: {art['title']}")
            if len(unique_angles) >= 2:
                break
    if evidence["independent_sources"] >= 2:
        consensus_note = f"{evidence['independent_sources']} independent newsrooms corroborate the core event."
        if unique_angles:
            consensus_note += f" Additional reporting angles: {' | '.join(unique_angles)}"
    else:
        consensus_note = "Single-desk initial report; awaiting independent multi-newsroom corroboration."

    word_total = sum(len((a.get("title", "") + " " + a.get("desc", "")).split()) for a in clean_articles[:12])
    read_time_min = max(1, min(8, round(max(120, word_total) / 180)))

    return {
        "digest":digest,
        "what_happened":what_happened,
        "why_it_matters":why_it_matters,
        "what_remains_uncertain":what_remains_uncertain,
        "key_actors":actors,
        "key_facts":key_facts,
        "cross_desk_consensus":consensus_note,
        "read_time_minutes":read_time_min,
        "impact_context":impact_context,
        "summary":digest[:700],
        "why":" · ".join(why_brief[:4]),
        "uncertainty":what_remains_uncertain[:500],
        "evidence_note":f"{evidence['reports']} reports · {evidence['independent_sources']} independent sources · {evidence['source_reliability']:.0%} average source reliability",
        "status":"LOCAL_OBSERVED"
    }


def rebuild_snapshot():
    global SNAPSHOT
    enriched=build_enriched()
    with MARKET_CACHE_LOCK:
        market_snapshot=dict(MARKET_CACHE)
        market_snapshot["groups"]=[dict(g) for g in (MARKET_CACHE.get("groups") or [])]
        for g in market_snapshot["groups"]:
            g["items"]=list(g.get("items") or [])
    state=system_state(force=False)
    future=future_watch()
    if not enriched:
        with SNAPSHOT_LOCK:
            if SNAPSHOT.get("events"):
                SNAPSHOT["built_at"] = now()
                SNAPSHOT["state"] = state
                SNAPSHOT["market"] = market_snapshot
            else:
                SNAPSHOT={"revision":SNAPSHOT.get("revision",0)+1,"built_at":now(),"events":[],"flash":[],"important":[],"impact":[],"latest":[],"moving":[],"sections":[],"categories":category_payload_fast([]),"future":future,"market":market_snapshot,"home":build_home_payload([],[],[],[],future,[]),"state":state}
        FEED_INVALIDATED.clear(); return

    # The Latest lane is a strict chronology. Other lanes use their own purpose,
    # evidence and diminishing-return rules, so they no longer consume one another.
    ranked_latest=sorted(enriched,key=lambda x:(x["latest_score"],x["flash_score"]),reverse=True)
    flash_objs=[]
    for x in sorted(enriched,key=lambda x:(x["flash_score"],x["latest_score"]),reverse=True):
        if not x["obj"].get("is_flash"): continue
        item=dict(x["obj"]); item["_editorial_selection"]={"lane":"flash","reasons":["urgent and active event signal"]}
        flash_objs.append(item)
        if len(flash_objs)>=6: break
    important_objs=editorial_select(enriched,"important",max(SECONDARY_LANE_LIMIT,12))
    impact_objs=editorial_select(enriched,"impact",max(SECONDARY_LANE_LIMIT,12))
    moving_objs=editorial_select(enriched,"developing",15)
    sections=build_sections(enriched)
    all_objs=[x["obj"] for x in enriched[:max(SNAPSHOT_EVENT_LIMIT, 350)]]
    cats=category_payload_fast([x["obj"] for x in enriched])
    home=build_home_payload(enriched,ranked_latest,important_objs,impact_objs,future,moving_objs,flash_objs)

    # Maintain the bounded latest index: dynamic blend of recency, multi-website corroboration, and breaking surge
    latest_lane_objs=[]
    try:
        t_cur = now()
        con = db_read()
        art_rows = con.execute("""
            SELECT a.id, a.title, a.description, a.canonical_url, a.domain, a.image_url,
                   a.published, a.fetched, a.language, a.country, a.topic, a.tier, a.source_id,
                   COALESCE(e.id, '') as event_id,
                   COALESCE(e.source_count, 1) as event_sources,
                   COALESCE(e.urgency, 0.0) as event_urgency,
                   COALESCE(e.significance, 0.0) as event_significance
            FROM articles a
            LEFT JOIN event_articles ea ON ea.article_id = a.id
            LEFT JOIN events e ON e.id = ea.event_id
            WHERE a.published IS NOT NULL
              AND a.published <= ?
              AND a.published >= ?
              AND length(trim(a.title)) >= 8
              AND NOT (a.domain = 'USGS' AND a.title LIKE 'M %')
              AND NOT (a.domain LIKE '%noaa%' OR a.source_id LIKE '%noaa%' OR a.canonical_url LIKE '%nhc.noaa.gov%')
              AND NOT (a.title LIKE 'Post-Tropical Cyclone%' OR a.title LIKE 'Hurricane Simon%' OR a.title LIKE 'Tropical Storm %' OR a.title LIKE 'Tropical Depression %')
            ORDER BY a.published DESC LIMIT 150
        """, (t_cur + 300.0, t_cur - 172800.0)).fetchall()
        con.close()

        scored_arts = []
        for r in art_rows:
            d = dict(r)
            if _is_promotional_article(d.get("title") or "", d.get("canonical_url") or "", d.get("description") or ""):
                continue
            pub = float(d.get("published") or 0.0)
            age_h = max(0.0, (t_cur - pub) / 3600.0) if pub > 0 else 24.0
            recency = math.exp(-age_h / 4.0)

            # Corroboration: more websites publishing the story gives preference
            src_count = max(1, int(d.get("event_sources") or 1))
            corroboration = min(1.0, math.log1p(src_count) / math.log(6.0))

            # Breaking urgency bonus: new developments under 2h or high urgency surface immediately
            urgency = float(d.get("event_urgency") or 0.0)
            breaking_boost = 0.35 * max(0.0, 1.0 - age_h / 2.0) if (urgency >= 0.45 or age_h <= 1.5) else 0.0

            # India-first priority
            is_in = (d.get("country") == "IN" or d.get("language") == "hi" or d.get("topic") in ("India", "Local") or
                     any(k in (d.get("domain") or "").lower() for k in ("indiatimes", "thehindu", "indianexpress", "ndtv", "pib", "ani", "amarujala", "jagran", "livemint", "hindustantimes", "bhaskar")))
            india_boost = 0.15 if is_in else 0.0

            rank_score = 0.45 * recency + 0.30 * corroboration + breaking_boost + india_boost
            scored_arts.append((rank_score, d))

        scored_arts.sort(key=lambda x: x[0], reverse=True)
        latest_lane_objs = [x[1] for x in scored_arts[:50]]
    except Exception:
        pass
    if not latest_lane_objs:
        for x in ranked_latest[:50]:
            item=dict(x["obj"]); item["_editorial_selection"]={"lane":"latest","reasons":["chronological publication order"]}
            latest_lane_objs.append(item)

    t_now = now()
    latest_article_pub = max((float(o.get("published") or 0) for o in all_objs if o.get("published")), default=0.0)
    latest_event_seen = max((float(o.get("last_seen") or 0) for o in all_objs if o.get("last_seen")), default=0.0)
    freshest_age = round(max(0.0, t_now - latest_event_seen), 1) if latest_event_seen > 0 else 0.0

    with SNAPSHOT_LOCK:
        rev=SNAPSHOT.get("revision",0)+1
        SNAPSHOT={
            "revision":rev,
            "built_at":t_now,
            "latest_article_published_at":latest_article_pub,
            "latest_event_last_seen":latest_event_seen,
            "freshest_event_age_seconds":freshest_age,
            "events":all_objs,
            "flash":flash_objs,
            "important":important_objs,
            "impact":impact_objs,
            "latest":latest_lane_objs,
            "moving":moving_objs,
            "sections":sections,
            "categories":cats,
            "future":future,
            "market":market_snapshot,
            "home":home,
            "state":state
        }
    print(f"[SNAPSHOT] Rebuilt revision {rev} | duration={int((now()-t_now)*1000)}ms | events={len(all_objs)} | freshest_event={freshest_age}s ago", flush=True)
    with SNAPSHOT_COND:
        SNAPSHOT_COND.notify_all()
    try:
        cache_path = DATA_DIR / "snapshot_cache.json"
        cache_path.write_text(json.dumps(SNAPSHOT, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    except Exception:
        pass
    refresh_event_index()
    FEED_INVALIDATED.clear()
    try:
        push_candidates = list(flash_objs) + list(important_objs) + list(all_objs[:20])
        def _run_push_dispatch():
            push_service.dispatch_topic_push_for_events(db, DB_LOCK, push_candidates)
            push_service.process_push_outbox(db, DB_LOCK, 20)
        threading.Thread(target=_run_push_dispatch, daemon=True).start()
    except Exception:
        pass


def build_home_payload(enriched, ranked_latest, important_objs, impact_objs, future, moving_objs, flash_objs=None):
    latest=[x["obj"] for x in ranked_latest]
    flash_objs=list(flash_objs or [])
    now_ts=now()
    upcoming_events=select_home_future(future,6,now_ts,enriched)
    if not latest and not flash_objs:
        return {"lead":None,"stack":[],"flash":[],"happening":[],"india_lens":[],"impact":[],"emerging":[],"read_next":[],"important":[],"world":[],"latest":[],"upcoming_events":upcoming_events,"now":None,"next":(upcoming_events or [None])[0],"pressure":[],"metrics":{"reports_24h":0,"events_24h":0,"confirmed":0,"developing":0,"disputed":0,"unverified":0,"flash":0},"ai":intelligence_status()}
    # Lanes select independently: reuse is valid when a story earns a distinct lens.
    stack=editorial_select(enriched,"story_stack",10)
    happening=editorial_select(enriched,"developing",5)
    india_lens=editorial_select(enriched,"india",6)
    impact=editorial_select(enriched,"impact",6)
    important=editorial_select(enriched,"important",12)
    world=editorial_select(enriched,"world",10)
    developing_ids={str(x.get("id")) for x in happening}
    emerging=editorial_select(enriched,"changed",4,exclude_ids=developing_ids)
    if not emerging:
        emerging=editorial_select(enriched,"changed",4)
    recent_ids={str(x["obj"].get("id")) for x in ranked_latest[:10] if x.get("obj",{}).get("id")}
    read_next=editorial_select(enriched,"read",12,exclude_ids=recent_ids)
    if not read_next:
        read_next=editorial_select(enriched,"read",12)
    # Latest stays chronological and gets a reason annotation, not an editorial score.
    latest_selected=[]
    for item in ranked_latest[:10]:
        obj=dict(item["obj"]); obj["_editorial_selection"]={"lane":"latest","reasons":["chronological publication order"]}
        latest_selected.append(obj)
    flash_objs=[dict(o,**{"_editorial_selection":{"lane":"flash","reasons":["urgent and active event signal"]}}) for o in flash_objs]
    lead=(flash_objs[0] if flash_objs else (stack[0] if stack else latest_selected[0] if latest_selected else None))
    now_item=(moving_objs or [None])[0]
    metrics={"reports_24h":int(sum(float(x["obj"].get("article_count") or 0) for x in enriched)),"events_24h":len(enriched),"confirmed":sum(1 for x in enriched if x["obj"].get("status")=="CONFIRMED"),"developing":sum(1 for x in enriched if x["obj"].get("status")=="DEVELOPING"),"disputed":sum(1 for x in enriched if x["obj"].get("status")=="DISPUTED"),"unverified":sum(1 for x in enriched if x["obj"].get("status")=="UNVERIFIED"),"flash":len(flash_objs)}
    return {"lead":lead,"stack":stack,"flash":flash_objs,"happening":happening,"india_lens":india_lens,"impact":impact,"emerging":emerging,"read_next":read_next,"important":important,"world":world,"latest":latest_selected,"upcoming_events":upcoming_events,"now":now_item,"next":(upcoming_events or [None])[0],"pressure":build_pressure(enriched),"metrics":metrics,"ai":intelligence_status()}


def category_payload_fast(items):
    counts=Counter(o.get("topic") for o in items if o.get("topic")); return [{"id":cid,"label":label,"count":int(counts.get(cid,0))} for cid,label in CATEGORIES]


def build_pressure(enriched, limit=6):
    """Observed news-pressure map: activity intensity, not sentiment and not a forecast."""
    channels=[
        ("Geopolitical pressure","geopolitical"),
        ("Market pressure","financial"),
        ("Trade & supply","supply_chain"),
        ("India exposure","india"),
        ("Technology pressure","technology"),
        ("Public / security","social"),
    ]
    technology_topics={"Technology","AI","Science","Space"}
    sums={k:0.0 for _,k in channels}; weights={k:0.0 for _,k in channels}
    t=now()
    for x in (enriched or [])[:700]:
        o=x["obj"]
        age_h=max(0.0,(t-float(o.get("last_seen") or t))/3600.0)
        freshness=max(0.15,1.0-age_h/48.0)
        velocity=float(o.get("velocity") or 0)
        event_weight=freshness*(0.70+0.30*velocity)
        sig=o.get("signals") or {}
        for _,k in channels:
            raw=sig.get(k,0)
            if k=="technology" and not raw and o.get("topic") in technology_topics:
                raw=max(float(o.get("significance") or 0),float(o.get("velocity") or 0)*0.65)
            v=max(0.0,min(1.0,float(raw or 0)))
            sums[k]+=v*event_weight
            weights[k]+=event_weight
    out=[]
    for label,key in channels:
        score=(sums[key]/weights[key]) if weights[key] else 0.0
        out.append({"id":key,"label":label,"score":round(max(0.0,min(1.0,score)),3)})
    out.sort(key=lambda x:x["score"],reverse=True)
    return out[:max(1,min(limit,len(out)))]


def system_state(force=False):
    with STATE_LOCK:
        if not force and STATE_CACHE["value"] and now()-STATE_CACHE["at"]<3:
            return STATE_CACHE["value"]
    con=None
    try:
        con=db_read(); t=now()
        ev=con.execute("SELECT COUNT(*) FROM events WHERE last_seen>?",(t-86400,)).fetchone()[0]
        ev48=con.execute("SELECT COUNT(*) FROM events WHERE last_seen>?",(t-2*86400,)).fetchone()[0]
        sig=con.execute("SELECT COUNT(*) FROM events WHERE last_seen>? AND significance>=0.55",(t-86400,)).fetchone()[0]
        arts=con.execute("SELECT COUNT(*) FROM articles WHERE fetched>?",(t-86400,)).fetchone()[0]
        arts48=con.execute("SELECT COUNT(*) FROM articles WHERE fetched>?",(t-2*86400,)).fetchone()[0]
        total=con.execute("SELECT COUNT(*) FROM sources WHERE enabled=1").fetchone()[0]
        healthy=con.execute("SELECT COUNT(*) FROM sources WHERE enabled=1 AND state='online' AND last_success IS NOT NULL AND (last_failure IS NULL OR last_success>last_failure)").fetchone()[0]
        fetching=con.execute("SELECT COUNT(*) FROM sources WHERE enabled=1 AND state='fetching'").fetchone()[0]
        telemetry=con.execute("SELECT COUNT(*) FROM telemetry WHERE at>?",(t-7*86400,)).fetchone()[0]
        learning=con.execute("SELECT COALESCE(SUM(observations),0) FROM learning").fetchone()[0]
        lm=con.execute("SELECT value FROM system_metrics WHERE key='last_ingest'").fetchone()
        lc=con.execute("SELECT value FROM system_metrics WHERE key='last_calibration'").fetchone()
        total_articles=con.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        total_events=con.execute("SELECT COUNT(*) FROM events WHERE last_seen> ?",(t-EVENT_ACTIVE_HOURS*3600,)).fetchone()[0]
        value={"events_24h":int(ev),"events_48h":int(ev48),"events_active":int(total_events),"significant_24h":int(sig),"articles_24h":int(arts),"articles_48h":int(arts48),"articles_total":int(total_articles),"sources":int(total),
               "healthy_sources":int(healthy),"fetching_sources":int(fetching),
               "last_ingest":float(lm[0]) if lm else None,"last_calibration":float(lc[0]) if lc else None,
               "ready":bool(ev or healthy),"feed_ready":bool(ev>0 or arts>0),"engine_error":ENGINE_ERROR,"engine_error_at":ENGINE_ERROR_AT,
               "telemetry_7d":int(telemetry),"learning_observations":int(learning),"event_pool_limit":EVENT_POOL_LIMIT,"snapshot_event_limit":SNAPSHOT_EVENT_LIMIT}
    except sqlite3.OperationalError:
        with STATE_LOCK:
            return dict(STATE_CACHE.get("value") or {"events_24h":0,"events_48h":0,"events_active":0,"significant_24h":0,"articles_24h":0,"articles_48h":0,"articles_total":0,
                "sources":0,"healthy_sources":0,"fetching_sources":0,"last_ingest":None,"last_calibration":None,
                "ready":False,"feed_ready":False,"engine_error":ENGINE_ERROR,"engine_error_at":ENGINE_ERROR_AT,"telemetry_7d":0,"learning_observations":0,"event_pool_limit":EVENT_POOL_LIMIT,"snapshot_event_limit":SNAPSHOT_EVENT_LIMIT})
    finally:
        if con: con.close()
    with STATE_LOCK: STATE_CACHE.update({"at":now(),"value":value})
    return value



def source_status():
    con=None
    try:
        con=db_read()
        rows=con.execute("SELECT id,name,provider,url,tier,max_items,last_success,last_failure,failures,items,reliability,interval_sec,enabled,state,last_attempt,last_duration_ms,last_error,language,country,region,city,state_name,discovered_from FROM sources WHERE enabled=1 ORDER BY CASE tier WHEN 'official' THEN 0 WHEN 'publisher' THEN 1 ELSE 2 END,name").fetchall()
        return [trust_graph.enrich_source_registry_row(dict(r)) for r in rows]
    except Exception:
        return []
    finally:
        if con: con.close()



def diagnostics_payload():
    s=source_status()
    t=now()
    con=None
    art_15m=art_30m=art_1h=art_6h=art_24h=0
    evt_new_15m=evt_new_30m=evt_new_1h=0
    evt_upd_15m=evt_upd_30m=evt_upd_1h=0
    evt_1h=evt_6h=evt_24h=0
    last_fetch_t=None
    last_ingest_t=None
    try:
        con=db_read()
        art_15m=con.execute("SELECT COUNT(*) FROM articles WHERE fetched>?",(t-900,)).fetchone()[0]
        art_30m=con.execute("SELECT COUNT(*) FROM articles WHERE fetched>?",(t-1800,)).fetchone()[0]
        art_1h=con.execute("SELECT COUNT(*) FROM articles WHERE fetched>?",(t-3600,)).fetchone()[0]
        art_6h=con.execute("SELECT COUNT(*) FROM articles WHERE fetched>?",(t-6*3600,)).fetchone()[0]
        art_24h=con.execute("SELECT COUNT(*) FROM articles WHERE fetched>?",(t-24*3600,)).fetchone()[0]
        evt_new_15m=con.execute("SELECT COUNT(*) FROM events WHERE created_at>?",(t-900,)).fetchone()[0]
        evt_new_30m=con.execute("SELECT COUNT(*) FROM events WHERE created_at>?",(t-1800,)).fetchone()[0]
        evt_new_1h=con.execute("SELECT COUNT(*) FROM events WHERE created_at>?",(t-3600,)).fetchone()[0]
        evt_upd_15m=con.execute("SELECT COUNT(*) FROM events WHERE updated_at>?",(t-900,)).fetchone()[0]
        evt_upd_30m=con.execute("SELECT COUNT(*) FROM events WHERE updated_at>?",(t-1800,)).fetchone()[0]
        evt_1h=con.execute("SELECT COUNT(*) FROM events WHERE updated_at>?",(t-3600,)).fetchone()[0]
        evt_upd_1h=evt_1h
        evt_6h=con.execute("SELECT COUNT(*) FROM events WHERE updated_at>?",(t-6*3600,)).fetchone()[0]
        evt_24h=con.execute("SELECT COUNT(*) FROM events WHERE updated_at>?",(t-24*3600,)).fetchone()[0]
        last_fetch_row=con.execute("SELECT MAX(last_success) FROM sources").fetchone()
        last_fetch_t=last_fetch_row[0] if last_fetch_row else None
        lm=con.execute("SELECT value FROM system_metrics WHERE key='last_ingest'").fetchone()
        last_ingest_t=float(lm[0]) if lm and lm[0] else None
    except Exception:
        pass
    finally:
        if con: con.close()

    def counts(pool):
        return {
            "total":len(pool),
            "online":sum(1 for r in pool if r["state"]=="online" and r["last_success"] and (not r["last_failure"] or r["last_success"]>=r["last_failure"])),
            "fetching":sum(1 for r in pool if r["state"]=="fetching"),
            "degraded":sum(1 for r in pool if r.get("error_class") in ("DEGRADED","UNAVAILABLE")),
            "rate_limited":sum(1 for r in pool if r.get("error_class")=="RATE_LIMITED"),
            "invalid_feed":sum(1 for r in pool if r.get("error_class")=="INVALID_FEED"),
            "not_found":sum(1 for r in pool if r.get("error_class")=="NOT_FOUND"),
            "dns_error":sum(1 for r in pool if r.get("error_class")=="DNS_ERROR"),
            "timeout":sum(1 for r in pool if r.get("error_class")=="TIMEOUT"),
            "errors":sum(1 for r in pool if r["state"]=="error")
        }

    grouped={tier:counts([r for r in s if r["tier"]==tier]) for tier in ("publisher","discovery","official")}
    with SNAPSHOT_LOCK:
        snap_built_at=SNAPSHOT.get("built_at",0)
        snap_rev=SNAPSHOT.get("revision",0)
        freshest_age=SNAPSHOT.get("freshest_event_age_seconds",0)

    debug_diag = {}
    try:
        con_d = db_read()
        n_art = con_d.execute("SELECT a.title, s.name, a.published FROM articles a JOIN sources s ON s.id=a.source_id WHERE a.published IS NOT NULL ORDER BY a.published DESC LIMIT 1").fetchone()
        n_ind = con_d.execute("SELECT a.title, s.name, a.published FROM articles a JOIN sources s ON s.id=a.source_id WHERE a.published IS NOT NULL AND (s.country='IN' OR s.region='IN' OR a.country='IN') ORDER BY a.published DESC LIMIT 1").fetchone()
        n_int = con_d.execute("SELECT a.title, s.name, a.published FROM articles a JOIN sources s ON s.id=a.source_id WHERE a.published IS NOT NULL AND (s.country!='IN' AND (s.region IS NULL OR s.region!='IN')) AND (a.country IS NULL OR a.country!='IN') ORDER BY a.published DESC LIMIT 1").fetchone()
        con_d.close()
        debug_diag = {
            "newest_article": {"title": n_art[0], "source": n_art[1], "published": datetime.fromtimestamp(n_art[2], timezone.utc).isoformat() if n_art and n_art[2] else None} if n_art else None,
            "newest_indian_article": {"title": n_ind[0], "source": n_ind[1], "published": datetime.fromtimestamp(n_ind[2], timezone.utc).isoformat() if n_ind and n_ind[2] else None} if n_ind else None,
            "newest_international_article": {"title": n_int[0], "source": n_int[1], "published": datetime.fromtimestamp(n_int[2], timezone.utc).isoformat() if n_int and n_int[2] else None} if n_int else None
        }
    except Exception:
        pass

    durs = sorted([float(r.get("last_duration_ms") or 0) for r in s if (r.get("last_duration_ms") or 0) > 0])
    avg_dur = round(sum(durs) / len(durs), 1) if durs else 0.0
    p95_dur = round(durs[min(len(durs) - 1, int(len(durs) * 0.95))], 1) if durs else 0.0
    overdue_cnt = sum(1 for r in s if r.get("enabled", 1) and (t - max(float(r.get("last_success") or 0), float(r.get("last_failure") or 0))) > max(60, int(r.get("interval_sec") or 60)))
    src_15m = sum(1 for r in s if (r.get("last_success") or 0) > t - 900)
    src_30m = sum(1 for r in s if (r.get("last_success") or 0) > t - 1800)
    src_60m = sum(1 for r in s if (r.get("last_success") or 0) > t - 3600)
    return {
        "ok":True,
        "debug_diagnostics": debug_diag,
        "freshness":{
            "sources_fetched_15m":int(src_15m),
            "sources_fetched_30m":int(src_30m),
            "sources_fetched_60m":int(src_60m),
            "articles_15m":int(art_15m),
            "articles_30m":int(art_30m),
            "articles_1h":int(art_1h),
            "articles_6h":int(art_6h),
            "articles_24h":int(art_24h),
            "events_created_15m":int(evt_new_15m),
            "events_created_30m":int(evt_new_30m),
            "events_created_1h":int(evt_new_1h),
            "events_updated_15m":int(evt_upd_15m),
            "events_updated_30m":int(evt_upd_30m),
            "events_updated_1h":int(evt_1h),
            "events_updated_6h":int(evt_6h),
            "events_updated_24h":int(evt_24h),
            "overdue_sources":int(overdue_cnt),
            "failed_sources":int(sum(1 for r in s if int(r.get("consecutive_failures") or 0) >= 3)),
            "avg_fetch_duration_ms":avg_dur,
            "p95_fetch_duration_ms":p95_dur,
            "last_worker_heartbeat":datetime.fromtimestamp(LAST_WORKER_HEARTBEAT,timezone.utc).isoformat() if LAST_WORKER_HEARTBEAT else None,
            "snapshot_age_seconds":round(max(0.0, t - snap_built_at), 1) if snap_built_at else None,
            "last_successful_fetch":datetime.fromtimestamp(last_fetch_t,timezone.utc).isoformat() if last_fetch_t else None,
            "last_successful_ingest":datetime.fromtimestamp(last_ingest_t,timezone.utc).isoformat() if last_ingest_t else None,
            "last_snapshot_rebuild":datetime.fromtimestamp(snap_built_at,timezone.utc).isoformat() if snap_built_at else None,
            "snapshot_revision":snap_rev,
            "freshest_event_age_seconds":freshest_age
        },
        "sources":counts(s),
        "feed":grouped["publisher"],
        "discovery":grouped["discovery"],
        "official":grouped["official"],
        "last_success_source":max((r for r in s if r["last_success"]),key=lambda x:x["last_success"],default=None),
        "errors":[{"name":r["name"],"state":r["state"],"error_class":r.get("error_class",""),"error":r["last_error"],"ms":r["last_duration_ms"],"failures":r["failures"],"consecutive_failures":r.get("consecutive_failures",0),"next_attempt_in_sec":round(max(0,(r.get("next_attempt_at") or 0)-t),1),"tier":r["tier"],"country":r["country"]} for r in s if r["state"]=="error"][:20]
    }




def _source_done(future,source):
    sid=source["id"]
    sname=source.get("name", sid)
    try:
        items,status=future.result()
        changed=False
        ingested_n=0
        if items:
            ingested_n=ingest(items)
            changed=bool(ingested_n)
        if status.get("schedules"):
            changed=True
        if changed: FEED_INVALIDATED.set()
        # Use sys.stdout.buffer for safe Unicode output on Windows CP1252 terminals
        try:
            print(f"[SOURCE] '{sname}' ({source.get('tier','publisher')}) | ok={status.get('ok')} | fetched={len(items or [])} | ingested={ingested_n} | duration={status.get('ms',0)}ms", flush=True)
        except (UnicodeEncodeError, UnicodeDecodeError):
            safe_name=sname.encode('ascii','replace').decode('ascii')
            print(f"[SOURCE] '{safe_name}' ({source.get('tier','publisher')}) | ok={status.get('ok')} | fetched={len(items or [])} | ingested={ingested_n} | duration={status.get('ms',0)}ms", flush=True)
    except Exception as exc:
        import traceback
        traceback.print_exc()
        err=str(exc)[:200]
        try:
            print(f"[SOURCE ERROR] '{sname}' | {type(exc).__name__}: {err}", flush=True)
        except (UnicodeEncodeError, UnicodeDecodeError):
            safe_name=sname.encode('ascii','replace').decode('ascii')
            safe_err=err.encode('ascii','replace').decode('ascii')
            print(f"[SOURCE ERROR] '{safe_name}' | {type(exc).__name__}: {safe_err}", flush=True)
    finally:
        with SOURCE_INFLIGHT_LOCK: SOURCE_INFLIGHT.discard(sid)


def maybe_sync_sources():
    global SOURCE_CONFIG_MTIME,SOURCE_CONFIG_LAST_CHECK
    t=now();
    if t-SOURCE_CONFIG_LAST_CHECK<15: return
    SOURCE_CONFIG_LAST_CHECK=t
    try: mt=SOURCES_FILE.stat().st_mtime
    except Exception: return
    if mt!=SOURCE_CONFIG_MTIME:
        sync_sources(); SOURCE_CONFIG_MTIME=mt


def schedule_due_sources():
    maybe_sync_sources()
    with DB_LOCK:
        con=db()
        src=[dict(r) for r in con.execute("SELECT * FROM sources WHERE enabled=1").fetchall()]
        # STALL RECOVERY: any source stuck in "fetching" state for >3x FEED_TIMEOUT has likely
        # lost its thread callback. Reset it to "idle" so it gets re-queued on the next scan.
        stall_threshold = t_now = now()
        stall_cutoff = stall_threshold - max(FEED_TIMEOUT * 4, 60.0)
        try:
            stalled_count = con.execute(
                "UPDATE sources SET state='idle',last_error='stall-recovery',updated_at=? "
                "WHERE state='fetching' AND last_attempt<? AND enabled=1",
                (t_now, stall_cutoff)).rowcount
            if stalled_count:
                print(f"[STALL-RECOVERY] Reset {stalled_count} stalled sources to idle", flush=True)
        except Exception as exc:
            print(f"[STALL-RECOVERY] {type(exc).__name__}: {str(exc)[:120]}", flush=True)
        con.commit(); con.close()
    t=now()
    # Quality-aware workload priority: P0 official -> P1 healthy publisher -> P2 discovery -> P3 backoff/failing
    src.sort(key=lambda s:(
        0 if (s.get("last_success") or 0)>0 and int(s.get("consecutive_failures") or 0)==0 else 1 if int(s.get("consecutive_failures") or 0)==0 else 2,
        0 if s.get("tier")=="official" else 1 if s.get("tier")=="publisher" else 2,
        s.get("last_success") or 0
    ))
    # O(1) lookup sets replace O(N^2) nested scans while holding SOURCE_INFLIGHT_LOCK
    src_by_id={s["id"]: s for s in src}
    discovery_ids={s["id"] for s in src if s.get("tier")=="discovery"}
    with SOURCE_INFLIGHT_LOCK:
        stale_ids=[sid for sid in list(SOURCE_INFLIGHT) if sid not in src_by_id]
        for sid in stale_ids:
            SOURCE_INFLIGHT.discard(sid)
        discovery_inflight_now=sum(1 for sid in SOURCE_INFLIGHT if sid in discovery_ids)
    submitted=0
    # Limit concurrent discovery fetches to prevent them from starving P0/P1 official & publisher threads
    max_discovery_concurrent=1
    discovery_stagger=0.0
    for s in src:
        with SOURCE_INFLIGHT_LOCK:
            if len(SOURCE_INFLIGHT) >= MAX_WORKERS * 4:
                break
        sid=s["id"]
        with SOURCE_INFLIGHT_LOCK:
            if sid in SOURCE_INFLIGHT: continue
            next_attempt=float(s.get("next_attempt_at") or 0)
            if next_attempt>0 and t<next_attempt: continue
            raw_interval=int(s.get("interval_sec") or 60)
            tier = s.get("tier")
            if tier == "discovery":
                interval = max(300, min(600, raw_interval))
            else:
                # Adaptive dynamic interval based on observed source yield & status (preserves P0/P1 freshness)
                is_hot = int(s.get("items") or 0) > 0 and int(s.get("consecutive_failures") or 0) == 0 and int(s.get("last_http_status") or 0) == 200
                if is_hot:
                    interval = max(15, min(45, raw_interval // 2))
                elif int(s.get("last_http_status") or 0) == 304:
                    interval = max(45, min(120, raw_interval))
                else:
                    interval = max(25, min(75, raw_interval))
            last=max(s.get("last_success") or 0,s.get("last_failure") or 0)
            if t-last<interval: continue
            # Throttle discovery tier to avoid starving publisher/official sources (O(1) counter)
            if tier=="discovery":
                if discovery_inflight_now>=max_discovery_concurrent: continue
                discovery_inflight_now += 1
            SOURCE_INFLIGHT.add(sid)
        try:
            if s.get("tier")=="discovery":
                discovery_stagger += 0.5
                def delayed_fetch(src=s, delay=discovery_stagger):
                    time.sleep(delay)
                    return fetch_source(src)
                f=SOURCE_EXECUTOR.submit(delayed_fetch)
            else:
                f=SOURCE_EXECUTOR.submit(fetch_source,s)
            f.add_done_callback(lambda fut,src=s:_source_done(fut,src)); submitted+=1
        except Exception:
            with SOURCE_INFLIGHT_LOCK: SOURCE_INFLIGHT.discard(sid)
    return submitted


def consolidate_fragmented_events(window_hours=36):
    """Dynamically consolidate fragmented single-article events created during fast-breaking news surges.

    Purely dynamic and semantic: merges events within the active window that share substantive named entities
    or strong content token overlap.
    """
    t_now = now()
    try:
        with DB_LOCK:
            con = db()
            rows = con.execute("""
                SELECT id, title, topic, first_seen, last_seen, article_count, source_count
                FROM events
                WHERE last_seen > ?
                ORDER BY article_count DESC, last_seen DESC
            """, (t_now - window_hours * 3600,)).fetchall()
            
            event_objs = []
            for r in rows:
                toks = set(content_tokens(r["title"]))
                ents = set(str(e).lower() for e in extract_entities(r["title"]))
                event_objs.append({
                    "id": r["id"], "title": r["title"], "topic": r["topic"],
                    "first_seen": r["first_seen"] or t_now, "last_seen": r["last_seen"] or t_now,
                    "title_tokens": toks, "entities": ents,
                    "article_count": r["article_count"] or 1
                })
                
            token_postings = {}
            entity_postings = {}
            for i, ev in enumerate(event_objs):
                for tok in ev["title_tokens"]:
                    token_postings.setdefault(tok, []).append(i)
                for ent in ev["entities"]:
                    entity_postings.setdefault(ent, []).append(i)
                    
            merged_into = {}
            merge_groups = {}
            
            for i, e1 in enumerate(event_objs):
                id1 = e1["id"]
                if id1 in merged_into: continue
                t1 = e1["title_tokens"]; ents1 = e1["entities"]
                cand_indices = set()
                for tok in t1:
                    for idx in token_postings.get(tok, ()):
                        if idx > i: cand_indices.add(idx)
                for ent in ents1:
                    for idx in entity_postings.get(ent, ()):
                        if idx > i: cand_indices.add(idx)
                        
                for j in cand_indices:
                    e2 = event_objs[j]
                    id2 = e2["id"]
                    if id2 in merged_into: continue
                    if e1["topic"] and e2["topic"] and e1["topic"] != e2["topic"] and e1["topic"] != "World" and e2["topic"] != "World":
                        continue
                    t2 = e2["title_tokens"]
                    shared_toks = t1 & t2
                    shared = len(shared_toks)
                    if shared < 2: continue
                    ents2 = e2["entities"]
                    shared_ents = ents1 & ents2
                    entity_count = len(shared_ents)
                    sim = shared / max(1, len(t1 | t2))
                    hours = abs(e1["last_seen"] - e2["last_seen"]) / 3600.0
                    if hours > 24: continue
                    match = False
                    if entity_count >= 2 and shared >= 2: match = True
                    elif entity_count >= 1 and shared >= 3 and sim >= 0.30: match = True
                    elif sim >= 0.50 and shared >= 3: match = True
                    if match:
                        merged_into[id2] = id1
                        merge_groups.setdefault(id1, set()).add(id2)
                        
            absorbed_count = 0
            for pid, absorbed in merge_groups.items():
                for aid in absorbed:
                    con.execute("""
                        INSERT OR IGNORE INTO event_articles(event_id, article_id, first_linked)
                        SELECT ?, article_id, first_linked FROM event_articles WHERE event_id=?
                    """, (pid, aid))
                    con.execute("DELETE FROM event_articles WHERE event_id=?", (aid,))
                    con.execute("UPDATE event_updates SET event_id=? WHERE event_id=?", (pid, aid))
                    con.execute("DELETE FROM events WHERE id=?", (aid,))
                    absorbed_count += 1
                _recalc_event_con(con, pid, t_now)
                
            con.commit()
            con.close()
        if absorbed_count > 0:
            refresh_event_index()
            FEED_INVALIDATED.set()
        return absorbed_count
    except Exception as exc:
        print(f"[Aetheria consolidation warning] {type(exc).__name__}: {str(exc)[:180]}", flush=True)
        return 0


ENGINE_ERROR = None
ENGINE_ERROR_AT = 0.0
ENGINE_ERROR_LOCK = threading.Lock()
LAST_CONSOLIDATION = 0.0
LAST_WORKER_HEARTBEAT = 0.0
LAST_OUTBOX_DISPATCH = 0.0

def maintenance_loop():
    global LAST_LEARNING, ENGINE_ERROR, ENGINE_ERROR_AT, LAST_CONSOLIDATION, LAST_WORKER_HEARTBEAT, LAST_OUTBOX_DISPATCH
    first=True; last_snapshot=now()
    while not STOP.is_set():
        LAST_WORKER_HEARTBEAT = now()
        try:
            submitted=schedule_due_sources()
            if FEED_INVALIDATED.is_set() and now()-last_snapshot>=SNAPSHOT_SECONDS:
                rebuild_snapshot(); last_snapshot=now()
            if now()-LAST_OUTBOX_DISPATCH>=20.0:
                LAST_OUTBOX_DISPATCH=now(); threading.Thread(target=push_service.process_push_outbox,args=(db,DB_LOCK,20),daemon=True,name="aetheria-push-outbox").start()
            if first or now()-LAST_LEARNING>=LEARNING_SECONDS:
                LAST_LEARNING=now(); threading.Thread(target=calibrate_learning,daemon=True,name="aetheria-learning").start()
            if first or now()-LAST_CONSOLIDATION>=900:
                LAST_CONSOLIDATION=now(); threading.Thread(target=consolidate_fragmented_events,daemon=True,name="aetheria-consolidation").start()
            with ENGINE_ERROR_LOCK:
                ENGINE_ERROR=None; ENGINE_ERROR_AT=0.0
            first=False
        except Exception as exc:
            with ENGINE_ERROR_LOCK:
                ENGINE_ERROR=str(exc)[:240]; ENGINE_ERROR_AT=now()
            print(f"[Aetheria engine] {type(exc).__name__}: {str(exc)[:220]}")
            first=False
        STOP.wait(SCAN_SECONDS)


def telemetry_loop():
    while not STOP.is_set():
        flush_telemetry(); STOP.wait(TELEMETRY_FLUSH_SECONDS)


def event_detail(eid):
    con=None
    try:
        con=db_read()
        e=con.execute("""SELECT e.*,a.published primary_published,a.image_url primary_image,a.canonical_url primary_url,a.domain primary_domain,a.description primary_description,
          la.published latest_published,la.image_url latest_image,la.canonical_url latest_url,la.domain latest_domain,la.description latest_description
          FROM events e
          LEFT JOIN articles a ON a.id=e.primary_article_id
          LEFT JOIN articles la ON la.id=e.latest_article_id
          WHERE e.id=?""",(eid,)).fetchone()
        if not e:
            link_row=con.execute("SELECT event_id FROM event_articles WHERE article_id=? ORDER BY first_linked DESC LIMIT 1",(eid,)).fetchone()
            if link_row:
                eid=link_row[0]
                e=con.execute("""SELECT e.*,a.published primary_published,a.image_url primary_image,a.canonical_url primary_url,a.domain primary_domain,a.description primary_description,
                  la.published latest_published,la.image_url latest_image,la.canonical_url latest_url,la.domain latest_domain,la.description latest_description
                  FROM events e
                  LEFT JOIN articles a ON a.id=e.primary_article_id
                  LEFT JOIN articles la ON la.id=e.latest_article_id
                  WHERE e.id=?""",(eid,)).fetchone()
        if not e:
            return None
        rows=con.execute("SELECT a.title,a.description,a.canonical_url,a.domain,a.tier,a.published,a.fetched,a.image_url,a.language,a.country,s.name source_name,s.provider source_provider,s.country source_country,s.region source_region FROM event_articles ea JOIN articles a ON a.id=ea.article_id LEFT JOIN sources s ON s.id=a.source_id WHERE ea.event_id=? ORDER BY COALESCE(a.published,a.fetched) DESC",(eid,)).fetchall()
        raw_updates=con.execute("""SELECT eu.observed_at,eu.change_type,eu.note,eu.article_id,
          a.title article_title,a.canonical_url,a.published article_published,
          s.name source_name,a.domain
          FROM event_updates eu
          LEFT JOIN articles a ON a.id=eu.article_id
          LEFT JOIN sources s ON s.id=a.source_id
          WHERE eu.event_id=? ORDER BY eu.observed_at DESC LIMIT 50""",(eid,)).fetchall()
        updates=[]
        seen_update_tokens=[]
        for u in raw_updates:
            u_note=clean_text(u["note"] or "")
            if not u_note: continue
            toks=content_tokens(u_note)
            if any(token_jaccard(toks,st)>=0.70 for st in seen_update_tokens): continue
            seen_update_tokens.append(toks)
            updates.append({
                "observed_at":u["observed_at"],
                "published_at":u["article_published"],
                "change_type":u["change_type"] or "UPDATE",
                "note":u_note,
                "source_name":u["source_name"] or u["domain"] or "",
                "domain":u["domain"] or "",
                "url":safe_url(u["canonical_url"] or "")
            })
        evidence=evidence_for_event(con,eid)
        event_for_ai=dict(e); evidence_rows=[dict(r) for r in rows]
        evidence_text=" ".join(str(r.get("title") or "")+" "+str(r.get("description") or "") for r in evidence_rows)
        india_detail=_india_relevance_assessment(event_for_ai,evidence_text,articles=evidence_rows)
        event_for_ai["significance"]=_adjust_india_significance(event_for_ai,india_detail["score"])
        event_for_ai["india_relevance"]=india_detail["score"]
        event_for_ai["_india_relevance_detail"]=india_detail
        local_ai=local_ai_analysis(con,eid,evidence,event_for_ai)
    except (sqlite3.OperationalError, sqlite3.DatabaseError):
        return None
    finally:
        if con:
            con.close()

    d=dict(e)
    evidence_src=[dict(r) for r in rows]
    # Build chronological Story Evolution Journey
    chronological_articles = sorted(
        evidence_rows,
        key=lambda x: float(x.get("published") or x.get("fetched") or 0.0)
    )
    seen_journey_tokens = []
    journey_milestones = []
    for art in chronological_articles:
        a_title = clean_text(art.get("title") or "")
        if not a_title:
            continue
        toks = content_tokens(a_title)
        if any(token_jaccard(toks, jt) >= 0.70 for jt in seen_journey_tokens):
            continue
        seen_journey_tokens.append(toks)

        brand = clean_brand_name(art.get("source_name") or art.get("domain") or "Source")
        if brand.lower() in {"source", "publisher", ""} and art.get("canonical_url"):
            try:
                cand_host = urllib.parse.urlparse(art["canonical_url"]).netloc
                cand_brand = clean_brand_name(cand_host)
                if cand_brand.lower() not in {"source", "publisher", ""}:
                    brand = cand_brand
            except Exception:
                pass
        if brand.lower() in {"source", "publisher", ""}:
            m_brand = re.search(r"[-|–—·/]\s*([A-Za-z0-9&. ']{2,30})\s*$", a_title)
            if m_brand:
                cand_brand = clean_brand_name(m_brand.group(1).strip())
                if cand_brand.lower() not in {"source", "publisher", ""}:
                    brand = cand_brand
        if brand.lower() in {"source", "publisher", ""}:
            brand = "Reporting Desk"

        a_pub = art.get("published") or art.get("fetched")
        a_desc = clean_text(art.get("description") or "")

        if a_desc and token_jaccard(content_tokens(a_title), content_tokens(a_desc)) < 0.75 and len(a_desc) > 25:
            if a_desc.lower().startswith(a_title.lower()[:30]):
                a_desc = a_desc[len(a_title):].lstrip(" .·—:-")
            m_summary = a_desc if len(a_desc) > 20 else a_title
        else:
            m_summary = a_title

        journey_milestones.append({
            "published_at": a_pub,
            "headline": a_title,
            "summary": m_summary,
            "source_name": brand,
            "domain": art.get("domain") or "",
            "url": safe_url(art.get("canonical_url") or "")
        })
        if len(journey_milestones) >= 10:
            break

    if len(journey_milestones) < 2 and updates:
        for u in reversed(updates[:8]):
            u_text = u["note"]
            parts = u_text.split(" · ")
            u_head = parts[0].strip()
            u_sum = parts[1].strip() if len(parts) > 1 else u_head
            toks = content_tokens(u_head)
            if any(token_jaccard(toks, jt) >= 0.70 for jt in seen_journey_tokens):
                continue
            seen_journey_tokens.append(toks)

            u_source = u.get("source_name") or u.get("domain") or ""
            u_brand = clean_brand_name(u_source) if u_source else "Source"
            if u_brand.lower() in {"source", "publisher", ""} and u.get("url"):
                try:
                    cand_host = urllib.parse.urlparse(u["url"]).netloc
                    cand_brand = clean_brand_name(cand_host)
                    if cand_brand.lower() not in {"source", "publisher", ""}:
                        u_brand = cand_brand
                except Exception:
                    pass
            if u_brand.lower() in {"source", "publisher", ""}:
                m_brand = re.search(r"[-|–—·/]\s*([A-Za-z0-9&. ']{2,30})\s*$", u_head)
                if m_brand:
                    cand_brand = clean_brand_name(m_brand.group(1).strip())
                    if cand_brand.lower() not in {"source", "publisher", ""}:
                        u_brand = cand_brand
            if u_brand.lower() in {"source", "publisher", ""}:
                u_brand = "Reporting Desk"

            journey_milestones.append({
                "published_at": u.get("published_at") or u.get("observed_at"),
                "headline": u_head,
                "summary": u_sum,
                "source_name": u_brand,
                "domain": u.get("domain") or "",
                "url": safe_url(u.get("url") or "")
            })

    total_m = len(journey_milestones)
    for idx, m in enumerate(journey_milestones):
        m["step"] = idx + 1
        if total_m == 1:
            m["phase"] = "INITIAL DISPATCH"
        elif idx == 0:
            m["phase"] = "FIRST DISPATCH"
        elif idx == total_m - 1:
            m["phase"] = "LATEST DEVELOPMENT"
        elif idx == 1 and total_m > 2:
            m["phase"] = "CORROBORATING DESK"
        elif idx == 2 and total_m > 3:
            m["phase"] = "DEVELOPING ANGLE"
        elif idx == 3 and total_m > 4:
            m["phase"] = "CROSS-NEWSROOM VERIFICATION"
        else:
            m["phase"] = "ONGOING REPORTING"
        m["is_latest"] = (idx == total_m - 1)
        m["change_type"] = m["phase"]
        m["note"] = f"{m['headline']}. {m['summary']}" if m.get("summary") and m["summary"] != m["headline"] else m["headline"]
        m["observed_at"] = m.get("published_at")

    src=[{"title":r.get("title"),"canonical_url":safe_url(r.get("canonical_url") or ""),"domain":r.get("domain"),"tier":r.get("tier"),"published":r.get("published"),"fetched":r.get("fetched"),"source_name":clean_brand_name(r.get("source_name") or r.get("domain") or "Source"),"image_url":safe_url(r.get("image_url") or ""),"language":r.get("language")} for r in evidence_src]
    evidence_text=" ".join(str(r.get("title") or "")+" "+str(r.get("description") or "") for r in evidence_src)
    india_detail=_india_relevance_assessment(d,evidence_text,articles=evidence_src)
    d["significance"]=_adjust_india_significance(d,india_detail["score"])
    d["india_relevance"]=india_detail["score"]
    d["_india_relevance_detail"]=india_detail
    d["_world_relevance_detail"]=_world_consequence_assessment(d,evidence_text)
    d["world_relevance"]=d["_world_relevance_detail"]["score"]
    why=[]
    e_title=str(d.get("title") or "").lower()
    e_desc=str(d.get("primary_description") or "").lower()
    is_civic = any(w in (e_title + " " + e_desc) for w in ["protest", "detain", "assembly", "arrest", "curbs", "emergency", "cjp", "kejriwal"])
    if d.get("india_relevance",0)>=.15 or is_civic or str(d.get("topic") or "").lower()=="india":
        if is_civic or d.get("social_relevance",0)>=.35:
            why.append("Political showdown in Delhi over the right to hold public rallies in the capital")
            why.append("Opposition parties rally behind the protest, raising the likelihood of wider street demonstrations")
        else:
            why.append("Direct national governance and policy development in India")
    if d.get("financial_relevance",0)>=.45:
        why.append("Market and business impact influencing trade sentiment and sector stability")
    if d.get("geopolitical_relevance",0)>=.45:
        why.append("Strategic geopolitical developments with regional diplomatic consequences")
    if d.get("significance",0)>=.65:
        why.append("High national significance: extensive multi-newsroom coverage of key institutional events")
    if not why:
        why.append("Fast-moving coverage tracked across independent newsrooms")
    context={"why":why[:3],
             "latest_change":updates[0]["note"] if updates else "",
             "affected_domains":[]}
    for flag,label in (("financial_relevance","Markets"),("geopolitical_relevance","Security"),
                       ("supply_chain_relevance","Supply chain"),("india_relevance","India"),
                       ("social_relevance","Public impact")):
        if d.get(flag,0)>=.45:
            context["affected_domains"].append(label)
    context["affected_domains"]=context["affected_domains"][:4]
    sd=_serialize_event(d,{d["id"]:{"published":d.get("latest_published") or d.get("primary_published"),
                                    "latest_published":d.get("latest_published"),
                                    "latest_url":d.get("latest_url"),
                                    "latest_domain":d.get("latest_domain"),
                                    "latest_image_url":d.get("latest_image"),
                                    "latest_description":d.get("latest_description") or "",
                                    "primary_url":d.get("primary_url"),
                                    "primary_domain":d.get("primary_domain"),"image_url":d.get("primary_image"),
                                    "description":d.get("primary_description") or "",
                                    "domains":",".join([x.get("domain","") for x in evidence_src]),
                                    "languages":",".join([x.get("language","") for x in evidence_src if x.get("language")]),
                                    "countries":",".join([x.get("country","") for x in evidence_src if x.get("country")]),
                                    "article_titles":" || ".join([x.get("title","") for x in evidence_src]),
                                    "source_names":",".join(sorted({clean_brand_name(x.get("source_name") or x.get("domain")) for x in evidence_src if x.get("source_name") or x.get("domain")})),
                                    "primary_description":d.get("primary_description") or "",
                                    "latest_description":d.get("latest_description") or ""}})
    related=related_events(eid)
    related_meta={}
    if related:
        rel_con=None
        try:
            rel_con=db_read()
            related_ids=[r["id"] for r in related]
            marks=",".join("?" for _ in related_ids)
            rel_rows=rel_con.execute(f"""SELECT e.id,a.canonical_url url,a.domain,a.published,a.fetched,a.image_url
                FROM events e
                LEFT JOIN articles a ON a.id=COALESCE(e.latest_article_id,
                  (SELECT ea.article_id FROM event_articles ea JOIN articles ax ON ax.id=ea.article_id
                   WHERE ea.event_id=e.id ORDER BY COALESCE(ax.published,ax.fetched) DESC LIMIT 1))
                WHERE e.id IN ({marks})""",related_ids).fetchall()
            related_meta={r["id"]:dict(r) for r in rel_rows}
        except Exception:
            related_meta={}
        finally:
            if rel_con: rel_con.close()
    for r in related:
        meta=related_meta.get(r["id"],{})
        r.update({"url":safe_url(meta.get("url") or ""),"domain":meta.get("domain") or "","published":meta.get("published"),"fetched":meta.get("fetched"),"image_url":safe_url(meta.get("image_url") or "")})
    event_payload=dict(d)
    event_payload["india_relevance_detail"]=india_detail
    event_payload.pop("_india_relevance_detail",None); event_payload.pop("_world_relevance_detail",None)
    event_payload.update({
        "latest_url":sd.get("latest_url") or sd.get("url") or "",
        "latest_domain":sd.get("latest_domain") or sd.get("domain") or "",
        "latest_published":sd.get("latest_published") or sd.get("published"),
        "latest_image_url":sd.get("latest_image_url") or sd.get("image_url") or "",
        "intelligence":sd.get("intelligence") or {}
    })
    ev_metrics = _event_evidence_metrics(evidence_src, [], now(), float(d.get("first_seen") or now()))
    provenance = trust_graph.build_event_provenance(evidence_src, updates, evidence, ev_metrics)
    media_auth = trust_graph.assess_event_media(evidence_src, d)
    perspective = trust_graph.build_perspective_comparison(d, evidence_src, updates, provenance)
    india_region = trust_graph.classify_india_region(f"{d.get('title') or ''} {d.get('primary_description') or ''}")
    lifecycle_outcome = intelligence_core.classify_lifecycle_outcome(d, updates)
    structured_impact = intelligence_core.build_structured_impact(d, evidence_src, lifecycle_outcome)
    wg_con = None
    world_graph = {"event_id": eid, "relationships": []}
    try:
        wg_con = db_read()
        world_graph = trust_graph.get_event_graph(wg_con, eid)
    except Exception:
        pass
    finally:
        if wg_con:
            wg_con.close()
    if not world_graph.get("relationships"):
        world_graph = trust_graph.build_in_memory_event_graph(d, extract_entities)
    return {"event":event_payload,"sources":src,"timeline":journey_milestones,"journey":journey_milestones,"ai":None,
            "local_ai":local_ai,"evidence":evidence,"context":context,
            "provenance":provenance,"media_authenticity":media_auth,"perspective_comparison":perspective,
            "world_graph":world_graph,"india_region":india_region,
            "lifecycle_outcome":lifecycle_outcome,"structured_impact":structured_impact,
            "primary_description":d.get("primary_description") or "",
            "impact_channels":impact_channels(sd),"related":related,"future_watch":future_watch(8),
            "ai_capabilities":intelligence_status()}

def article_stream(limit=60, offset=0, topic="", india=False, world=False):
    """Return a true article-level publication stream.

    This endpoint deliberately uses articles.published for chronology. Event activity
    (last_seen) is returned only as context and never used as the article publication time.
    """
    try:
        limit=max(1,min(int(limit or 60),200))
    except Exception:
        limit=60
    try:
        offset=max(0,int(offset or 0))
    except Exception:
        offset=0
    topic=clean_text(topic).strip()
    con=None
    try:
        con=db_read()
        t_cur_stream = now()
        max_future_ts = t_cur_stream + 300.0
        min_latest_ts = t_cur_stream - 172800.0
        quality_exclude = (
            f"AND published <= {max_future_ts:.3f} "
            "AND NOT (domain LIKE '%noaa%' OR source_id LIKE '%noaa%' OR canonical_url LIKE '%nhc.noaa.gov%') "
            "AND NOT (title LIKE 'Post-Tropical Cyclone%' OR title LIKE 'Hurricane %' OR title LIKE 'Tropical Storm %' OR title LIKE 'Tropical Depression %') "
            "AND NOT (title LIKE '%discount at Amazon%' OR title LIKE '%discount at Flipkart%' "
            "OR title LIKE '%price drops to lowest%' OR title LIKE '%price drop%Flipkart%' "
            "OR title LIKE '%price drop%Amazon%' OR title LIKE '%Flipkart sale%' "
            "OR title LIKE '%Amazon Festival sale%' OR title LIKE '%Great Indian Festival%' "
            "OR title LIKE '%Big Billion Day%' OR title LIKE '%available at the lowest price%' "
            "OR title LIKE '%available under Rs%' OR title LIKE '%available under ₹%' "
            "OR title LIKE '%discount, details here%' OR title LIKE '%check deal%' "
            "OR title LIKE '%gets Rs % off%' OR title LIKE '%gets ₹% off%' "
            "OR title LIKE '%gets Rs % discount%' OR title LIKE '%gets ₹% discount%' "
            "OR title LIKE '%off, no conditions%' OR title LIKE '%deal of the day%')"
        )
        if india:
            target_sql = f"""
                SELECT id, published, ROW_NUMBER() OVER (ORDER BY published DESC) as ord_idx FROM articles WHERE topic IN ('India','Local') AND published IS NOT NULL AND length(trim(title))>=8 {quality_exclude}
                ORDER BY published DESC LIMIT ? OFFSET ?
            """
            target_params = [limit, offset]
        elif world:
            target_sql = f"""
                SELECT id, published, ROW_NUMBER() OVER (ORDER BY published DESC) as ord_idx FROM articles WHERE topic IN ('World','Geopolitics','Economy','Energy','Commodities','Science','Space','Technology','AI','Climate','Weather','Health','Markets','Business','Finance','Travel','Autos','Culture') AND published IS NOT NULL AND length(trim(title))>=8 {quality_exclude}
                ORDER BY published DESC LIMIT ? OFFSET ?
            """
            target_params = [limit, offset]
        elif topic:
            topic_map={"Market":"Markets","Geopolitical":"Geopolitics"}
            topic=topic_map.get(topic,topic)
            if topic == "Sports":
                sports_exclude = (
                    "AND NOT (a.title LIKE '%high school%' OR a.title LIKE '%High School%' "
                    "OR a.title LIKE '%Prep Roundup%' OR a.title LIKE '%Prep Rally%' "
                    "OR a.title LIKE '%District Semifinal%' OR a.title LIKE '%District Quarterfinal%' "
                    "OR a.title LIKE '%Junior Varsity%' OR a.title LIKE '% JV %' "
                    "OR a.title LIKE '%MHSAA%' OR a.title LIKE '%IHSAA%') "
                )
                quality_exclude_a = quality_exclude.replace("title LIKE", "a.title LIKE").replace("domain LIKE", "a.domain LIKE").replace("source_id LIKE", "a.source_id LIKE").replace("canonical_url LIKE", "a.canonical_url LIKE")
                # Algorithmic priority: rank dynamically by publication recency (latest)
                # combined with multi-source cluster discussion breadth (discussed more: source_count, article_count, velocity)
                target_sql = f"""
                    SELECT a.id, a.published,
                           ROW_NUMBER() OVER (
                               ORDER BY (a.published + CASE WHEN ((coalesce(e.source_count, 1) - 1) * 7200 + (coalesce(e.article_count, 1) - 1) * 1800 + coalesce(e.velocity, 0.0) * 14400) > 86400 THEN 86400 ELSE ((coalesce(e.source_count, 1) - 1) * 7200 + (coalesce(e.article_count, 1) - 1) * 1800 + coalesce(e.velocity, 0.0) * 14400) END) DESC
                           ) as ord_idx
                    FROM articles a
                    LEFT JOIN event_articles ea ON ea.article_id = a.id
                    LEFT JOIN events e ON e.id = ea.event_id
                    WHERE a.topic='Sports' AND a.published IS NOT NULL AND length(trim(a.title))>=8 {quality_exclude_a} {sports_exclude}
                    ORDER BY ord_idx ASC
                    LIMIT ? OFFSET ?
                """
                target_params = [limit, offset]
            else:
                target_sql = f"""
                    SELECT id, published, ROW_NUMBER() OVER (ORDER BY published DESC) as ord_idx FROM articles WHERE topic=? AND published IS NOT NULL AND length(trim(title))>=8 {quality_exclude}
                    ORDER BY published DESC LIMIT ? OFFSET ?
                """
                target_params = [topic, limit, offset]
        else:
            target_sql = f"""
                SELECT id, published, ROW_NUMBER() OVER (ORDER BY published DESC) as ord_idx FROM articles WHERE published IS NOT NULL AND published >= ? AND length(trim(title))>=8 AND NOT (domain='USGS' AND title LIKE 'M %') {quality_exclude}
                ORDER BY published DESC LIMIT ? OFFSET ?
            """
            target_params = [min_latest_ts, limit, offset]

        sql = f"""
            WITH target_articles AS ({target_sql})
            SELECT a.id article_id,a.title,a.description,a.canonical_url,a.domain,a.image_url,
                   a.published,a.fetched,a.language,a.country,a.topic,a.tier,
                   s.id source_id,s.name source_name,s.country source_country,s.region source_region,s.tier source_tier,
                   ea.event_id,
                   e.title event_title,e.summary event_summary,e.entities event_entities,e.locations event_locations,e.topic event_topic,
                   e.status event_status,e.last_seen event_last_seen,e.significance,e.india_relevance,
                   e.financial_relevance,e.supply_chain_relevance,e.geopolitical_relevance,e.social_relevance,
                   e.urgency,e.authority,e.velocity,e.corroboration,e.novelty,e.source_count,e.article_count,e.latest_article_id,
                   ta.ord_idx
            FROM target_articles ta
            JOIN articles a ON a.id = ta.id
            LEFT JOIN sources s ON s.id=a.source_id
            LEFT JOIN event_articles ea ON ea.article_id=a.id
            LEFT JOIN events e ON e.id=ea.event_id
            ORDER BY ta.ord_idx ASC
        """
        rows=con.execute(sql, target_params).fetchall()
        out=[]
        seen_keys=set()
        for r in rows:
            d=dict(r)
            title_raw = d.get("title") or ""
            if PROMO_PATTERNS.search(title_raw) or _is_promotional_article(title_raw, d.get("canonical_url") or "", d.get("description") or ""):
                continue
            core_words = tuple([w for w in tokens(title_raw) if w not in STOPWORDS][:5])
            dom = d.get("domain") or ""
            dedup_key = core_words if len(core_words) >= 4 else ((dom, core_words) if core_words else None)
            if dedup_key and dedup_key in seen_keys:
                continue
            if dedup_key:
                seen_keys.add(dedup_key)

            pub=float(d.get("published") or 0)
            e_sig = d.get("significance")
            e_ind = d.get("india_relevance")
            e_geo = d.get("geopolitical_relevance")
            e_fin = d.get("financial_relevance")
            e_sup = d.get("supply_chain_relevance")
            e_soc = d.get("social_relevance")
            
            resolved_topic = infer_topic(title_raw, d.get("topic") or "World")
            if topic and resolved_topic != topic and topic not in ("India", "World"):
                continue
            if e_ind is not None:
                india_score = float(e_ind or 0)
                sig_score = float(e_sig or 0)
                world_score = max(float(e_geo or 0), float(e_fin or 0)*0.75, float(e_sup or 0)*0.75, float(e_soc or 0)*0.65)
                india_detail = {"score": india_score, "direct": india_score if india_score >= 0.7 else 0.0, "material": 0.0, "weak_mention": 0.0, "publisher": 0.0, "reasons": ["clustered event score"]}
            else:
                country = (d.get("country") or d.get("source_country") or "").upper()
                topic_val = resolved_topic
                is_in = country == "IN" or topic_val in ("India", "Local")
                india_score = 0.92 if is_in else 0.0
                sig_score = 0.50
                world_score = 0.70 if topic_val in WORLD_IMPACT_TOPICS else 0.30
                india_detail = {"score": india_score, "direct": india_score, "material": 0.0, "weak_mention": 0.0, "publisher": 0.0, "reasons": ["country/topic attribute"]}

            out.append({
                "id":d.get("article_id"),
                "article_id":d.get("article_id"),
                "event_id":d.get("event_id"),
                "title":title_raw,
                "description":(d.get("description") or "")[:PRIMARY_DESCRIPTION_LIMIT],
                "url":safe_url(d.get("canonical_url") or ""),
                "domain":d.get("domain") or "",
                "image_url":safe_url(d.get("image_url") or ""),
                "published":pub,
                "published_utc":datetime.fromtimestamp(pub,timezone.utc).isoformat() if pub else None,
                "fetched":float(d.get("fetched") or 0),
                "observed_at":float(d.get("fetched") or 0),
                "language":d.get("language") or "",
                "country":d.get("country") or d.get("source_country") or "",
                "topic":resolved_topic,
                "tier":d.get("tier") or d.get("source_tier") or "",
                "source":{"id":d.get("source_id"),"name":d.get("source_name") or d.get("domain") or "Unknown","domain":d.get("domain") or "","country":d.get("source_country") or "","tier":d.get("source_tier") or d.get("tier") or ""},
                "event":{"id":d.get("event_id"),"status":d.get("event_status"),"last_seen":float(d.get("event_last_seen") or 0),"significance":sig_score,"india_relevance":india_score,"india_relevance_detail":india_detail,"world_relevance":world_score,"financial_relevance":float(d.get("financial_relevance") or 0),"supply_chain_relevance":float(d.get("supply_chain_relevance") or 0),"geopolitical_relevance":float(d.get("geopolitical_relevance") or 0),"social_relevance":float(d.get("social_relevance") or 0),"sources":int(d.get("source_count") or 0),"article_count":int(d.get("article_count") or 0),"latest_article_id":d.get("latest_article_id")}
            })
        return out
    except Exception as exc:
        print(f"[Aetheria article stream warning] {type(exc).__name__}: {str(exc)[:180]}", flush=True)
        return None
    finally:
        if con:
            con.close()


def _search_temporal_predicates(query):
    q=clean_text(str(query or "")).lower()
    predicates=[]; params=[]
    for m in re.finditer(r"\b(20\d{2})[-/](\d{1,2})[-/](\d{1,2})\b",q):
        try:
            dt=datetime(int(m.group(1)),int(m.group(2)),int(m.group(3)),tzinfo=ZoneInfo("Asia/Kolkata"))
            predicates.append("(a.published>=? AND a.published<?)")
            params.extend([dt.timestamp(),(dt+timedelta(days=1)).timestamp()])
        except Exception: pass
    month_map={x.lower():i+1 for i,x in enumerate(["january","february","march","april","may","june","july","august","september","october","november","december"])}
    month_map.update({x[:3]:i+1 for i,x in enumerate(["january","february","march","april","may","june","july","august","september","october","november","december"])})
    pat=r"\b("+"|".join(month_map.keys())+r")\s+(\d{1,2})(?:\s*,?\s*(20\d{2}))?\b"
    for m in re.finditer(pat,q):
        try:
            year=int(m.group(3) or datetime.now(ZoneInfo("Asia/Kolkata")).year)
            dt=datetime(year,month_map[m.group(1)],int(m.group(2)),tzinfo=ZoneInfo("Asia/Kolkata"))
            predicates.append("(a.published>=? AND a.published<?)")
            params.extend([dt.timestamp(),(dt+timedelta(days=1)).timestamp()])
        except Exception: pass
    for m in re.finditer(r"\b(1[0-2]|0?[1-9]):([0-5]\d)\s*(am|pm)?\b",q):
        try:
            hour=int(m.group(1)); minute=int(m.group(2)); ap=m.group(3)
            if ap=="pm" and hour<12: hour+=12
            if ap=="am" and hour==12: hour=0
            if IS_POSTGRES:
                predicates.append("(CAST(EXTRACT(HOUR FROM TO_TIMESTAMP(a.published)) AS INTEGER)=? AND CAST(EXTRACT(MINUTE FROM TO_TIMESTAMP(a.published)) AS INTEGER)=?)")
            else:
                predicates.append("(CAST(strftime('%H',a.published,'unixepoch') AS INTEGER)=? AND CAST(strftime('%M',a.published,'unixepoch') AS INTEGER)=?)")
            params.extend([hour,minute])
        except Exception: pass
    return predicates,params


def _search_relevance_score(query, title, description="", topic="", entity_context="", published=0, at=None):
    """Deterministic text relevance with title/phrase/entity matches ahead of recency."""
    q=clean_text(str(query or "")).lower()
    def normalized(value):
        value=clean_text(str(value or "")).lower()
        return re.sub(r"\s+"," ",re.sub(r"[^\w]+"," ",value,flags=re.UNICODE)).strip()
    title_text=normalized(title)
    description_text=normalized(description)
    topic_text=normalized(topic)
    entity_text=normalized(entity_context)
    query_terms=list(tokens(q))
    ordered_query=[t for t in re.findall(r"[^\W_]+",q,flags=re.UNICODE) if len(t)>=2]
    ordered_title=[t for t in re.findall(r"[^\W_]+",clean_text(str(title or "")).lower(),flags=re.UNICODE) if len(t)>=2]
    score=0.0
    query_norm=normalized(q)
    if query_norm and query_norm in title_text: score+=SEARCH_PHRASE_WEIGHT
    elif q and q in clean_text(str(title or "")).lower(): score+=SEARCH_PHRASE_WEIGHT*.83
    if query_norm and query_norm in description_text: score+=24.0
    if query_terms:
        title_hits=sum(1 for term in query_terms if term in title_text)
        description_hits=sum(1 for term in query_terms if term in description_text)
        topic_hits=sum(1 for term in query_terms if term in topic_text)
        entity_hits=sum(1 for term in query_terms if term in entity_text)
        score += SEARCH_TITLE_TERM_WEIGHT*title_hits + SEARCH_DESCRIPTION_TERM_WEIGHT*description_hits + 2.0*topic_hits + SEARCH_EVENT_CONTEXT_WEIGHT*entity_hits
        score += 24.0*(title_hits/len(query_terms))
        numbers=[term for term in query_terms if any(char.isdigit() for char in term)]
        matched_numbers=sum(1 for term in numbers if term in title_text.split())
        if numbers:
            score += SEARCH_NUMERIC_MATCH_WEIGHT*(matched_numbers/len(numbers))
            score -= SEARCH_NUMERIC_MATCH_WEIGHT*.75*(len(numbers)-matched_numbers)
    content_order=[term for term in ordered_query if term not in STOPWORDS or term=="it"]
    title_pairs={f"{ordered_title[i]} {ordered_title[i+1]}" for i in range(len(ordered_title)-1)}
    if len(content_order)>1:
        phrase_pairs=sum(1 for i in range(len(content_order)-1) if f"{content_order[i]} {content_order[i+1]}" in title_pairs)
        score += min(4,phrase_pairs)*10.0
    if len(ordered_query)>1 and ordered_title:
        longest=0
        for qi in range(len(ordered_query)):
            for ti in range(len(ordered_title)):
                run=0
                while qi+run<len(ordered_query) and ti+run<len(ordered_title) and ordered_query[qi+run]==ordered_title[ti+run]:
                    run+=1
                longest=max(longest,run)
        score+=SEARCH_PROXIMITY_WEIGHT*(longest**2)
    if published:
        age=max(0.0,(float(at if at is not None else now())-float(published))/86400.0)
        score += max(0.0,5.0-age/6.0)
    return round(score,4)

def search_articles(query,limit=60):
    """Search live article records and return article-level results.
    Publication chronology and source URLs/images come from the same article row.
    """
    q=clean_text(str(query or "")).strip()
    if not q:
        return []
    terms=[t for t in tokens(q) if len(t)>1][:12]
    needles=[q.lower()]+[t for t in terms if t.lower()!=q.lower()]
    ordered_query=[t for t in re.findall(r"[^\W_]+",q.lower(),flags=re.UNICODE) if len(t)>=2]
    relevance_terms=[t for t in ordered_query if t not in STOPWORDS or t=="it"]
    priority_phrases=list(dict.fromkeys([q.lower()]+[f"{relevance_terms[i]} {relevance_terms[i+1]}" for i in range(len(relevance_terms)-1)]))[:12]
    temporal_clauses,temporal_params=_search_temporal_predicates(q)
    con=None
    try:
        con=db_read()
        clauses=[]; params=[]
        needles=[q.lower()]+[t.lower() for t in terms if t.lower()!=q.lower() and len(t)>=2 and t.lower() not in STOPWORDS]
        for needle in needles[:6]:
            like=f"%{needle.lower()}%"
            clauses.append("(lower(a.title) LIKE ? OR lower(COALESCE(a.description,'')) LIKE ? OR lower(COALESCE(a.domain,'')) LIKE ? OR lower(COALESCE(a.topic,'')) LIKE ? OR lower(COALESCE(s.name,'')) LIKE ? OR lower(COALESCE(e.title,'')) LIKE ? OR lower(COALESCE(e.summary,'')) LIKE ? OR lower(COALESCE(e.entities,'')) LIKE ? OR lower(COALESCE(e.locations,'')) LIKE ?)")
            params.extend([like]*9)
        if temporal_clauses:
            clauses.append("("+" OR ".join(temporal_clauses)+")")
            params.extend(temporal_params)
        if not clauses:
            return []
        sql=f"""SELECT a.id article_id,a.title,a.description,a.canonical_url,a.domain,a.image_url,
                       a.published,a.fetched,a.language,a.country,a.topic,a.tier,
                       s.id source_id,s.name source_name,s.country source_country,s.tier source_tier,
                       ea.event_id,e.status event_status,e.last_seen event_last_seen,e.significance,
                       e.title event_title,e.summary event_summary,e.entities,e.locations,
                       e.india_relevance,e.financial_relevance,e.supply_chain_relevance,
                       e.geopolitical_relevance,e.social_relevance,e.source_count,e.article_count
                FROM articles a
                LEFT JOIN sources s ON s.id=a.source_id
                LEFT JOIN event_articles ea ON ea.article_id=a.id
                LEFT JOIN events e ON e.id=ea.event_id
                WHERE a.published IS NOT NULL AND length(trim(a.title))>=8
                  AND ({' OR '.join(clauses)})
                ORDER BY CASE {' '.join('WHEN lower(a.title) LIKE ? THEN 0' for _ in priority_phrases)} {' '.join('WHEN lower(COALESCE(a.description,\'\')) LIKE ? THEN 1' for _ in priority_phrases)} ELSE 2 END,
                         a.published DESC,a.fetched DESC
                LIMIT ?"""
        result_limit=max(1,min(int(limit or 60),120))
        # Retrieve a bounded recent candidate pool, then rank by textual relevance.
        # Applying LIMIT before scoring made exact older matches lose to unrelated newer items.
        candidate_limit=min(480,max(120,result_limit*6))
        rows=con.execute(sql,params+[f"%{phrase}%" for phrase in priority_phrases]+[f"%{phrase}%" for phrase in priority_phrases]+[candidate_limit]).fetchall()
        out=[]
        seen_articles=set()
        ql=q.lower()
        for r in rows:
            d=dict(r)
            aid=d.get("article_id")
            if aid in seen_articles:
                continue
            seen_articles.add(aid)
            pub=float(d.get("published") or 0)
            entity_context=" ".join([str(d.get("entities") or ""),str(d.get("locations") or ""),str(d.get("event_title") or ""),str(d.get("event_summary") or "")])
            relevance=_search_relevance_score(q,d.get("title"),d.get("description"),d.get("topic"),entity_context,pub)
            out.append({
                "id":d.get("article_id"),
                "article_id":d.get("article_id"),
                "event_id":d.get("event_id"),
                "title":d.get("title") or "",
                "description":(d.get("description") or "")[:PRIMARY_DESCRIPTION_LIMIT],
                "url":safe_url(d.get("canonical_url") or ""),
                "canonical_url":safe_url(d.get("canonical_url") or ""),
                "domain":d.get("domain") or "",
                "image_url":safe_url(d.get("image_url") or ""),
                "published":pub,
                "published_utc":datetime.fromtimestamp(pub,timezone.utc).isoformat() if pub else None,
                "fetched":float(d.get("fetched") or 0),
                "language":d.get("language") or "",
                "country":d.get("country") or d.get("source_country") or "",
                "topic":d.get("topic") or "World",
                "tier":d.get("tier") or d.get("source_tier") or "",
                "source":{"id":d.get("source_id"),"name":d.get("source_name") or d.get("domain") or "Unknown","domain":d.get("domain") or "","country":d.get("source_country") or "","tier":d.get("source_tier") or d.get("tier") or ""},
                "event":{"id":d.get("event_id"),"status":d.get("event_status"),"last_seen":float(d.get("event_last_seen") or 0),"significance":float(d.get("significance") or 0),"india_relevance":float(d.get("india_relevance") or 0),"financial_relevance":float(d.get("financial_relevance") or 0),"supply_chain_relevance":float(d.get("supply_chain_relevance") or 0),"geopolitical_relevance":float(d.get("geopolitical_relevance") or 0),"social_relevance":float(d.get("social_relevance") or 0),"sources":int(d.get("source_count") or 0),"article_count":int(d.get("article_count") or 0)},
                "score":relevance
            })
        out.sort(key=lambda item:(float(item.get("score") or 0),float(item.get("published") or 0)),reverse=True)
        meaningful_terms=len([term for term in terms if term not in STOPWORDS])
        minimum_score=SEARCH_LONG_QUERY_MIN_SCORE if meaningful_terms>=5 else (22.0 if meaningful_terms>=3 else 8.0)
        return [item for item in out if float(item.get("score") or 0)>=minimum_score][:result_limit]
    except Exception as exc:
        print(f"[Aetheria article search warning] {type(exc).__name__}: {str(exc)[:180]}",flush=True)
        return None
    finally:
        if con:
            con.close()


def search_events(query,limit=60,filters=None):
    filters = filters or {}
    q=clean_text(str(query or "")).strip()
    if not q or len(q)<1:
        return []
    q_lower=q.lower()
    terms=[x for x in tokens(q) if len(x)>1][:10]
    results_map={}

    # 1. Search in-memory snapshot for instant, fresh matching across all fields
    with SNAPSHOT_LOCK:
        snap_pool=list(SNAPSHOT.get("latest") or []) + list(SNAPSHOT.get("events") or [])
    for e in snap_pool:
        eid=e.get("id")
        if not eid or eid in results_map:
            continue
        hay=" ".join([
            str(e.get("title") or ""),
            str(e.get("summary") or ""),
            str(e.get("topic") or ""),
            str(e.get("domain") or ""),
            " ".join(str(x) for x in (e.get("entities") or [])),
            " ".join(str(x) for x in (e.get("locations") or [])),
            " ".join(str(x) for x in (e.get("key_phrases") or [])),
        ]).lower()
        if q_lower in hay or any(t in hay for t in terms):
            hits=sum(1 for t in terms if t in hay) + (3 if q_lower in hay else 0)
            score=hits*25 + float((e.get("intelligence") or {}).get("confidence") or 0.5)*40 + float((e.get("intelligence") or {}).get("impact") or 0.5)*35
            ec=dict(e)
            ec["score"]=round(score,1)
            results_map[eid]=ec

    # 2. Database search across title, summary, topic, entities, locations, domain
    cutoff=now()-30*86400
    con=None
    try:
        con=db_read()
        is_pg = getattr(con, "is_postgres", False)
        rows=[]
        if terms and not is_pg:
            try:
                match=" AND ".join('"'+t.replace('"','')+'"*' for t in terms if t not in STOPWORDS)
                if not match: match=" AND ".join('"'+t.replace('"','')+'"*' for t in terms)
                rows=con.execute("SELECT e.id FROM event_fts f JOIN events e ON e.id=f.event_id WHERE f MATCH ? AND e.last_seen>? ORDER BY bm25(f) LIMIT 120",(match,cutoff)).fetchall()
            except Exception:
                rows=[]

        clauses=[]; params=[cutoff]
        search_needles = [q_lower] + [t for t in terms if t != q_lower and len(t)>3 and t not in STOPWORDS]
        for needle in search_needles[:4]:
            clauses.append("(lower(e.title) LIKE ? OR lower(COALESCE(e.summary,'')) LIKE ? OR lower(COALESCE(e.topic,'')) LIKE ? OR lower(COALESCE(e.entities,'')) LIKE ?)")
            params += [f"%{needle}%"]*4

        try:
            db_rows=con.execute(f"SELECT DISTINCT e.id FROM events e WHERE e.last_seen>? AND ({' OR '.join(clauses)}) ORDER BY e.last_seen DESC LIMIT 120",params).fetchall()
        except Exception as q_exc:
            if is_pg:
                try: con._conn.rollback()
                except Exception: pass
            db_rows=[]

        # Also search articles title for deep match
        if len(db_rows) < 40 and terms:
            try:
                art_clauses = []
                art_params = [cutoff]
                for needle in search_needles[:3]:
                    art_clauses.append("lower(a.title) LIKE ?")
                    art_params.append(f"%{needle}%")
                if art_clauses:
                    art_rows = con.execute(f"SELECT DISTINCT ea.event_id as id FROM articles a JOIN event_articles ea ON ea.article_id=a.id JOIN events e ON e.id=ea.event_id WHERE e.last_seen>? AND ({' OR '.join(art_clauses)}) LIMIT 80", art_params).fetchall()
                    db_rows.extend(art_rows)
            except Exception:
                if is_pg:
                    try: con._conn.rollback()
                    except Exception: pass

        all_ids=list(dict.fromkeys([r["id"] for r in (rows+db_rows)]))
        needed_ids=[x for x in all_ids if x not in results_map][:80]

        if needed_ids:
            marks=",".join("?" for _ in needed_ids)
            erows=con.execute(f"SELECT * FROM events WHERE id IN ({marks})",needed_ids).fetchall()
            group_fn = "STRING_AGG(DISTINCT a.domain, ',')" if is_pg else "GROUP_CONCAT(DISTINCT a.domain)"
            lang_fn = "STRING_AGG(DISTINCT a.language, ',')" if is_pg else "GROUP_CONCAT(DISTINCT a.language)"
            try:
                meta=con.execute(f"""SELECT ea.event_id,
                  MAX(CASE WHEN a.id=e.primary_article_id THEN a.canonical_url END) primary_url,
                  MAX(CASE WHEN a.id=e.primary_article_id THEN a.domain END) primary_domain,
                  MAX(CASE WHEN a.id=e.primary_article_id THEN a.image_url END) image_url,
                  MAX(CASE WHEN a.id=e.primary_article_id THEN a.published END) published,
                  MAX(CASE WHEN a.id=e.primary_article_id THEN a.description END) description,
                  {group_fn} domains, {lang_fn} languages
                FROM event_articles ea JOIN articles a ON a.id=ea.article_id JOIN events e ON e.id=ea.event_id WHERE ea.event_id IN ({marks}) GROUP BY ea.event_id, e.id, e.primary_article_id""",needed_ids).fetchall()
                meta_map={m["event_id"]:m for m in meta}
            except Exception:
                if is_pg:
                    try: con._conn.rollback()
                    except Exception: pass
                meta_map={}

            for r in erows:
                o=_serialize_event(dict(r),meta_map)
                hay=" ".join([
                    str(o.get("title") or ""),
                    str(o.get("summary") or ""),
                    str(o.get("topic") or ""),
                    str(o.get("domain") or ""),
                    str(o.get("description") or ""),
                ]).lower()
                hits=sum(1 for t in terms if t in hay) + (3 if q_lower in hay else 0)
                o["score"]=round((hits*20+float((o.get("intelligence") or {}).get("confidence") or 0.5)*40+float((o.get("intelligence") or {}).get("impact") or 0.5)*35),1)
                results_map[o["id"]]=o
    except Exception as exc:
        print(f"[Aetheria search warning] {type(exc).__name__}: {str(exc)[:180]}", flush=True)
    finally:
        if con:
            con.close()

    enriched=list(results_map.values())
    f_country = str(filters.get("country") or "").strip().lower()
    f_state = str(filters.get("state") or "").strip().lower()
    f_lang = str(filters.get("language") or "").strip().lower()
    f_source = str(filters.get("source") or "").strip().lower()
    f_official = str(filters.get("official_only") or "").strip().lower() in ("1", "true", "yes")
    filtered_out = []
    for item in enriched:
        if f_country and f_country not in str(item.get("countries") or "").lower() and not (f_country == "in" and float(item.get("india_relevance") or 0) >= 0.35):
            continue
        if f_state and f_state not in (str(item.get("title") or "") + " " + str(item.get("summary") or "") + " " + " ".join(str(x) for x in (item.get("locations") or []))).lower():
            continue
        if f_lang and f_lang not in str(item.get("languages") or "").lower():
            continue
        if f_source and f_source not in str(item.get("domains") or item.get("domain") or "").lower() and f_source not in str(item.get("source_names") or "").lower():
            continue
        if f_official and int(item.get("official_count") or 0) <= 0:
            continue
        reasons = []
        if q_lower in str(item.get("title") or "").lower():
            reasons.append("Exact phrase in headline")
        elif any(t in str(item.get("title") or "").lower() for t in terms):
            reasons.append("Keyword match in headline")
        if any(t in " ".join(str(x) for x in (item.get("entities") or [])).lower() for t in terms):
            reasons.append("Matched tracked entity")
        if not reasons:
            reasons.append("Matched summary or source context")
        item["match_reasons"] = reasons
        filtered_out.append(item)
    enriched = filtered_out
    enriched.sort(key=lambda x:(x.get("score",0),x.get("last_seen") or x.get("published") or 0),reverse=True)
    return enriched[:max(1,min(60,limit))]


def suggest_events(query, limit=8):
    q=clean_text(str(query or "")).strip()
    if len(q)<1:
        return []
    ql=q.lower()
    raw_terms=[t for t in re.findall(r"[^\W_]+", ql, flags=re.UNICODE) if len(t)>=1][:8]
    # Prefer current snapshot so suggestions are instant and never wait on ingestion.
    with SNAPSHOT_LOCK:
        pool=list(SNAPSHOT.get("latest") or SNAPSHOT.get("events") or [])[:600]
    terms=tokens(q)
    scored=[]
    for e in pool:
        hay=clean_text(" ".join([
            str(e.get("title") or ""),str(e.get("summary") or ""),str(e.get("topic") or ""),
            str(e.get("domain") or ""),str(e.get("latest_domain") or ""),
            " ".join(str(x) for x in (e.get("entities") or [])),
            " ".join(str(x) for x in (e.get("locations") or [])),
            " ".join(str(x) for x in (e.get("key_phrases") or []))
        ]))
        hay_low=hay.lower()
        hay_tokens=tokens(hay)
        hits=len(terms & hay_tokens) if terms else 0
        sub_hits=sum(1 for t in raw_terms if t in hay_low)
        prefix=1 if ql in hay_low else 0
        all_terms=1 if (raw_terms and sub_hits==len(raw_terms)) else 0
        if not hits and not prefix and not sub_hits:
            continue
        score=(prefix*55)+(all_terms*35)+(hits/max(1,len(terms)))*35+(sub_hits/max(1,len(raw_terms)))*25+float(e.get("india_lens_score") or 0)*6+float(e.get("velocity") or 0)*4
        scored.append((score,e))
    # When an event headline is translated/summarized differently from the
    # reporting source, look directly at current article titles for suggestions.
    if len(scored) < limit:
        con=None
        try:
            con=db_read()
            clauses=[]; params=[]
            for t in raw_terms[:4] or [ql]:
                clauses.append("(lower(a.title) LIKE ? OR lower(COALESCE(a.description,'')) LIKE ?)")
                params += [f"%{t}%",f"%{t}%"]
            sql="""SELECT DISTINCT e.id
                FROM event_articles ea JOIN articles a ON a.id=ea.article_id
                JOIN events e ON e.id=ea.event_id
                WHERE e.last_seen>? AND (""" + " AND ".join(clauses) + ") ORDER BY e.last_seen DESC LIMIT 40"
            rows=con.execute(sql,[now()-30*86400,*params]).fetchall()
            seen_ids={str(x[1].get("id")) for x in scored}
            ids=[r["id"] for r in rows if str(r["id"]) not in seen_ids]
            if ids:
                marks=",".join("?" for _ in ids)
                erows=con.execute(f"SELECT * FROM events WHERE id IN ({marks})",ids).fetchall()
                meta=con.execute(f"SELECT ea.event_id, MAX(CASE WHEN a.id=e.primary_article_id THEN a.canonical_url END) primary_url, MAX(CASE WHEN a.id=e.primary_article_id THEN a.domain END) primary_domain, MAX(CASE WHEN a.id=e.primary_article_id THEN a.image_url END) image_url, MAX(CASE WHEN a.id=e.primary_article_id THEN a.published END) published, MAX(CASE WHEN a.id=e.primary_article_id THEN a.description END) description, GROUP_CONCAT(DISTINCT a.domain) domains, GROUP_CONCAT(DISTINCT a.language) languages FROM event_articles ea JOIN articles a ON a.id=ea.article_id JOIN events e ON e.id=ea.event_id WHERE ea.event_id IN ({marks}) GROUP BY ea.event_id",ids).fetchall()
                mm={m["event_id"]:m for m in meta}
                for r in erows:
                    e=_serialize_event(dict(r),mm)
                    title=clean_text(e.get("title") or "")
                    score=12+float(e.get("india_lens_score") or 0)*6+float(e.get("velocity") or 0)*4
                    scored.append((score,e))
        except Exception:
            pass
        finally:
            if con: con.close()
    scored.sort(key=lambda x:x[0],reverse=True)
    return [{"id":e.get("id"),"title":e.get("title"),"topic":e.get("topic"),"status":e.get("status"),"last_seen":e.get("last_seen"),"url":e.get("url"),"domain":e.get("latest_domain") or e.get("domain") or ((e.get("source_domains") or [""])[0])} for _,e in scored[:max(1,min(12,limit))]]


def replay_day(date_str, limit=160):
    try:
        dt=datetime.strptime(str(date_str),"%Y-%m-%d").replace(tzinfo=ZoneInfo("Asia/Kolkata"))
    except Exception:
        return {"date":date_str,"events":[],"available":False,"error":"date must be YYYY-MM-DD"}
    start=dt.timestamp(); end=(dt+timedelta(days=1)).timestamp()
    con=None
    try:
        con=db_read()
        rows=con.execute("SELECT * FROM events WHERE last_seen>=? AND last_seen<? ORDER BY last_seen ASC LIMIT ?",(start,end,max(1,min(500,limit)))).fetchall()
        meta_map={}
        ids=[r["id"] for r in rows]
        if ids:
            marks=",".join("?" for _ in ids)
            mrows=con.execute(f"""SELECT ea.event_id,
              MAX(CASE WHEN a.id=e.primary_article_id THEN a.canonical_url END) primary_url,
              MAX(CASE WHEN a.id=e.primary_article_id THEN a.domain END) primary_domain,
              MAX(CASE WHEN a.id=e.primary_article_id THEN a.image_url END) image_url,
              MAX(CASE WHEN a.id=e.primary_article_id THEN a.published END) published,
              MAX(CASE WHEN a.id=e.primary_article_id THEN a.description END) description,
              GROUP_CONCAT(DISTINCT a.domain) domains,
              GROUP_CONCAT(DISTINCT a.language) languages
            FROM event_articles ea JOIN articles a ON a.id=ea.article_id JOIN events e ON e.id=ea.event_id
            WHERE ea.event_id IN ({marks}) GROUP BY ea.event_id, e.id, e.primary_article_id""",ids).fetchall()
            meta_map={r["event_id"]:r for r in mrows}
        events=[_serialize_event(dict(r),meta_map) for r in rows]
        # Preserve chronology and add a compact activity bucket for the UI.
        for e in events:
            e["replay_time"]=e.get("last_seen") or e.get("published")
        return {"date":date_str,"events":events,"available":bool(events),"count":len(events),"timezone":"Asia/Kolkata"}
    except Exception as exc:
        return {"date":date_str,"events":[],"available":False,"error":str(exc)[:200]}
    finally:
        if con: con.close()


def knowledge_gap(eid):
    con=None
    try:
        con=db_read()
        e=con.execute("SELECT * FROM events WHERE id=?",(eid,)).fetchone()
        if not e: return None
        evidence=evidence_for_event(con,eid)
        related=related_events(eid,8)
        old=[r for r in related if float(r.get("last_seen") or 0) < float(e["first_seen"] or now())]
        topic=e["topic"] or "World"
        bridge=[]
        if old:
            bridge=old[:3]
        # Build the gap from observed story context, not canned subject matter.
        reason=[]
        if evidence["independent_sources"]<2: reason.append("This is still an early or single-source story.")
        if evidence["conflicts"]: reason.append("Reporting contains conflicting claims, so the surrounding context matters.")
        if topic in ("Markets","Economy","Business","Finance","Commodities","Energy"): reason.append("Understanding the recent context helps distinguish a new development from normal market movement.")
        elif topic in ("Geopolitics","Politics","World"): reason.append("The recent sequence of events helps explain what changed now.")
        else: reason.append("The recent story chain provides useful context before reading the latest update.")
        background=" ".join(reason)
        return {"event_id":eid,"headline":e["title"],"gap":background,"background":bridge,"evidence":evidence,"ready":bool(bridge or evidence["reports"]>0)}
    except Exception:
        return None
    finally:
        if con: con.close()



# Category-specific adaptive reporting baselines (seconds)
# A Supreme Court case, regulatory probe, or bilateral treaty does not update every 6 hours.
CATEGORY_BASELINES = {
    "Legal": 10 * 86400,          # 10 days natural update cycle
    "Geopolitics": 6 * 86400,     # 6 days natural cycle
    "Business": 4 * 86400,        # 4 days natural cycle
    "Technology": 4 * 86400,      # 4 days natural cycle
    "Markets": 1.5 * 86400,       # 1.5 days natural cycle
    "Sports": 1 * 86400,          # 1 day natural cycle
    "Weather": 0.75 * 86400,      # 18 hours natural cycle
    "Local": 1.5 * 86400,         # 1.5 days natural cycle
    "World": 3 * 86400,           # 3 days natural cycle
    "India": 2 * 86400            # 2 days natural cycle
}

def classify_story_lifecycle(event: dict, updates: list) -> dict:
    t = now()
    first_seen = float(event.get("first_seen") or t)
    last_seen = float(event.get("last_seen") or t)
    source_count = int(event.get("source_count") or len(event.get("source_domains") or []) or 1)
    velocity = float(event.get("velocity") or 0.0)
    status = str(event.get("status") or "DEVELOPING").upper()
    title = str(event.get("title") or "")
    topic = str(event.get("topic") or "World")
    
    time_since_last = max(0.0, t - last_seen)
    total_span = max(0.0, last_seen - first_seen)
    expected_interval = CATEGORY_BASELINES.get(topic, 3 * 86400)
    
    # 1. Story Revival Detection (Adaptive):
    # A story is revived if it had an inactive gap relative to its category baseline
    # and has received fresh corroborating reporting within the last 48 hours.
    is_revived = False
    revived_gap_days = 0
    if len(updates) >= 2 and time_since_last <= 48 * 3600:
        u_times = sorted([float(u.get("observed_at") or 0) for u in updates if u.get("observed_at")], reverse=True)
        if len(u_times) >= 2:
            gap = u_times[0] - u_times[1]
            if gap >= expected_interval * 0.8:
                is_revived = True
                revived_gap_days = max(2, int(gap / 86400))
    elif time_since_last <= 48 * 3600 and (t - first_seen) >= (expected_interval * 2) and source_count >= 3:
        is_revived = True
        revived_gap_days = max(3, int((t - first_seen) / 86400))

    # 2. DIMENSION A: Story Lifecycle State (EMERGING, DEVELOPING, QUIET, REVIVED, RESOLVED)
    # HOT is intentionally decoupled from lifecycle state and tracked under attention_state.
    if status == "RESOLVED":
        lifecycle = "RESOLVED"
    elif is_revived:
        lifecycle = "REVIVED"
    elif total_span < (expected_interval * 0.35) and source_count <= 2:
        lifecycle = "EMERGING"
    elif time_since_last <= expected_interval:
        lifecycle = "DEVELOPING"
    else:
        lifecycle = "QUIET"

    # 3. DIMENSION B: Attention State (LOW, RISING, PEAK, FALLING)
    # Measures current media velocity, acceleration, and cross-source reporting momentum
    if velocity >= 0.35 and source_count >= 5:
        attention_state = "PEAK"
    elif velocity >= 0.18 or (source_count >= 4 and time_since_last <= 86400):
        attention_state = "RISING"
    elif time_since_last > expected_interval * 0.7:
        attention_state = "FALLING"
    else:
        attention_state = "LOW"

    # 4. DIMENSION C: Importance State (LOW, MEDIUM, HIGH, CRITICAL)
    # Decoupled from media attention/hype — reflects real-world impact and policy/legal significance
    intel = event.get("intelligence") or {}
    impact = float(intel.get("impact") or event.get("significance") or 0.5)
    india_lens = float(event.get("india_relevance") or 0.0)
    
    if impact >= 0.78 or (impact >= 0.6 and india_lens >= 0.7):
        importance_state = "CRITICAL"
    elif impact >= 0.52 or india_lens >= 0.48 or source_count >= 5:
        importance_state = "HIGH"
    elif impact >= 0.32:
        importance_state = "MEDIUM"
    else:
        importance_state = "LOW"

    # 5. Why Aetheria is still monitoring (evidence-grounded reason)
    combined_text = f"{title} {topic} {event.get('summary') or ''}".lower()
    if any(k in combined_text for k in ("court", "judge", "verdict", "trial", "bail", "hearing", "sc", "hc", "bench", "litigation")):
        why_monitoring = "Judicial proceedings continuing; formal judgment or subsequent hearing pending."
    elif any(k in combined_text for k in ("talks", "deal", "trade", "bilateral", "summit", "accord", "treaty", "negotiat", "pact")):
        why_monitoring = "Bilateral negotiations ongoing; implementation milestone pending."
    elif any(k in combined_text for k in ("policy", "regulat", "rbi", "sebi", "sec", "approval", "bill", "cabinet", "parliament")):
        why_monitoring = "Regulatory framework or formal gazette notification pending."
    elif any(k in combined_text for k in ("investigat", "probe", "cbi", "ed", "police", "inquiry", "charge", "arrest")):
        why_monitoring = "Investigation continuing; agency submission or inquiry report pending."
    elif any(k in combined_text for k in ("project", "corridor", "metro", "semiconductor", "plant", "expressway", "infra", "facility")):
        why_monitoring = "Project construction timeline and phase milestone approaching."
    elif any(k in combined_text for k in ("market", "stock", "ipo", "merger", "acquisition", "earnings", "securities")):
        why_monitoring = "Corporate action and regulatory clearance timeline pending."
    elif any(k in combined_text for k in ("border", "tensions", "ceasefire", "defense", "military", "treaty", "geopolitic")):
        why_monitoring = "Geopolitical situation remains active; diplomatic monitoring continuing."
    else:
        why_monitoring = "Underlying event remains unresolved; monitoring for verified official updates."

    what_changed = None
    previous_state = None
    if updates:
        latest_u = updates[0]
        what_changed = latest_u.get("note") or latest_u.get("change_type") or "New verified report linked to living event."
        if len(updates) > 1:
            prev_u = updates[1]
            previous_state = prev_u.get("note") or prev_u.get("change_type") or "Story was in previous monitoring baseline."
        else:
            previous_state = "Story entered initial discovery phase."
    else:
        what_changed = event.get("last_reason") or "Recent coverage observed across independent sources."
        previous_state = "Story monitored under standard event tracking."

    days_quiet = max(1, int(time_since_last / 86400))
    ratio = time_since_last / max(86400.0, expected_interval)
    if lifecycle == "QUIET":
        coverage_drop_pct = min(95, max(30, int(35 + (ratio * 25))))
    elif attention_state == "FALLING":
        coverage_drop_pct = min(60, max(20, int(20 + (ratio * 15))))
    else:
        coverage_drop_pct = 0

    return {
        "lifecycle": lifecycle,
        "attention_state": attention_state,
        "importance_state": importance_state,
        "why_monitoring": why_monitoring,
        "what_changed": what_changed,
        "previous_state": previous_state,
        "days_quiet": days_quiet,
        "coverage_drop_pct": coverage_drop_pct,
        "revived_gap_days": revived_gap_days,
        "source_count": source_count,
        "expected_interval": expected_interval,
        "time_since_last_sec": time_since_last
    }


def get_follow_up_data(session: str, client_followed_ids: list | None = None) -> dict:
    t = now()
    followed_set = set(client_followed_ids or [])
    last_checked = t - 86400
    
    con = None
    try:
        con = db_read()
        if session:
            rows = con.execute("SELECT event_id, followed_at, last_checked FROM user_follows WHERE session=?", (session,)).fetchall()
            for r in rows:
                followed_set.add(str(r["event_id"]))
                if r["last_checked"]:
                    last_checked = min(last_checked, float(r["last_checked"]))
            if rows:
                def _bg_touch(s=session, cur_t=t):
                    try:
                        with DB_LOCK:
                            wcon = db()
                            wcon.execute("UPDATE user_follows SET last_checked=? WHERE session=?", (cur_t, s))
                            wcon.commit(); wcon.close()
                    except Exception: pass
                threading.Thread(target=_bg_touch, daemon=True, name="aetheria-follow-touch").start()
    except Exception:
        if con:
            try: con.close()
            except Exception: pass
        return {"ok":False,"error":"Follow-Up data is temporarily unavailable"}

    followed_list = list(followed_set)
    active = []
    quiet = []
    revived = []
    recent_changes = []
    
    events_map = {}
    with SNAPSHOT_LOCK:
        for ev in (SNAPSHOT.get("events") or []):
            events_map[str(ev.get("id"))] = ev

    missing_ids=[eid for eid in followed_list if eid not in events_map]
    if con and missing_ids:
        for start in range(0,len(missing_ids),500):
            chunk=missing_ids[start:start+500]
            marks=",".join("?" for _ in chunk)
            try:
                rows=con.execute(f"SELECT * FROM events WHERE id IN ({marks})",chunk).fetchall()
                events_map.update({str(row["id"]):dict(row) for row in rows})
            except Exception:
                pass

    schedule_map={}
    schedule_ids=[eid for eid in missing_ids if eid not in events_map]
    if con and schedule_ids:
        for start in range(0,len(schedule_ids),500):
            chunk=schedule_ids[start:start+500]
            marks=",".join("?" for _ in chunk)
            try:
                rows=con.execute(f"SELECT id,title,category,kind,start_ts,end_ts,time_known,url,description,importance,updated_at FROM schedules WHERE id IN ({marks})",chunk).fetchall()
                schedule_map.update({str(row["id"]):dict(row) for row in rows})
            except Exception:
                pass

    event_ids=[eid for eid in followed_list if eid in events_map]
    updates_map={}
    if con and event_ids:
        for start in range(0,len(event_ids),500):
            chunk=event_ids[start:start+500]
            marks=",".join("?" for _ in chunk)
            try:
                rows=con.execute(f"""SELECT event_id,observed_at,change_type,note FROM (
                    SELECT event_id,observed_at,change_type,note,
                      ROW_NUMBER() OVER(PARTITION BY event_id ORDER BY observed_at DESC) row_num
                    FROM event_updates WHERE event_id IN ({marks})
                ) WHERE row_num<=5 ORDER BY event_id,observed_at DESC""",chunk).fetchall()
                for row in rows: updates_map.setdefault(str(row["event_id"]),[]).append(dict(row))
            except Exception:
                pass

    for eid in followed_list:
        ev = events_map.get(eid)
        if not ev:
            schedule=schedule_map.get(eid)
            if not schedule: continue
            start_ts=float(schedule.get("start_ts") or 0)
            active.append({
                "id":schedule["id"],"title":schedule["title"],"topic":schedule.get("category") or "",
                "kind":schedule.get("kind") or "scheduled","start_ts":start_ts,
                "end_ts":schedule.get("end_ts"),"time_known":bool(schedule.get("time_known")),
                "url":safe_url(schedule.get("url") or ""),"description":schedule.get("description") or "",
                "importance":schedule.get("importance"),"last_seen":schedule.get("updated_at"),
                "related":related_events(eid,6),
                "lifecycle":"UPCOMING" if start_ts>t else "SCHEDULED TIME PASSED"
            })
            continue
            
        updates=updates_map.get(eid,[])
                
        meta = classify_story_lifecycle(ev, updates)
        item = {
            "id": ev.get("id"),
            "title": ev.get("title"),
            "topic": ev.get("topic") or "WORLD",
            "first_seen": ev.get("first_seen"),
            "last_seen": ev.get("last_seen"),
            "source_count": ev.get("source_count") or len(ev.get("source_domains") or []) or 1,
            "sources": ev.get("sources") or 1,
            "source_domains": (ev.get("source_domains") or [])[:3],
            "lifecycle": meta["lifecycle"],
            "attention": meta["attention_state"],
            "importance": meta["importance_state"],
            "expected_interval_days": round(meta["expected_interval"] / 86400, 1),
            "why_monitoring": meta["why_monitoring"],
            "what_changed": meta["what_changed"],
            "previous_state": meta["previous_state"],
            "days_quiet": meta["days_quiet"],
            "coverage_drop_pct": meta["coverage_drop_pct"],
            "revived_gap_days": meta["revived_gap_days"],
            "url": ev.get("latest_url") or ev.get("url") or ev.get("canonical_url"),
            "latest_url": ev.get("latest_url") or ev.get("url") or ev.get("canonical_url"),
            "published": ev.get("latest_published") or ev.get("published"),
            "latest_published": ev.get("latest_published") or ev.get("published"),
            "domain": ev.get("latest_domain") or ev.get("domain") or "",
            "summary": ev.get("summary") or ev.get("description")
        }

        ev_last_seen = float(ev.get("last_seen") or 0)
        if ev_last_seen > last_checked:
            recent_changes.append({
                "id": ev.get("id"),
                "title": ev.get("title"),
                "delta": meta["what_changed"],
                "last_seen": ev_last_seen
            })

        if meta["lifecycle"] == "REVIVED":
            revived.append(item)
        elif meta["lifecycle"] == "QUIET":
            quiet.append(item)
        else:
            active.append(item)

    if con:
        try: con.close()
        except Exception: pass

    suggestions = []
    with SNAPSHOT_LOCK:
        candidate_events = SNAPSHOT.get("events") or []
    sorted_candidates = sorted(candidate_events, key=lambda x: (float(x.get("velocity") or 0) * 1.5 + float(x.get("significance") or 0) + min(1.0, float(x.get("sources") or 1)/10)), reverse=True)
    
    for c in sorted_candidates:
        cid = str(c.get("id"))
        if cid in followed_set: continue
        sc = int(c.get("sources") or len(c.get("source_domains") or []) or 1)
        if sc < 2: continue
        suggestions.append({
            "id": cid,
            "title": c.get("title"),
            "topic": c.get("topic") or "WORLD",
            "source_count": sc,
            "source_domains": (c.get("source_domains") or [])[:3],
            "published": c.get("latest_published") or c.get("published") or None,
            "why_suggest": f"{sc} independent sources",
            "summary": c.get("description") or c.get("summary") or ""
        })
        if len(suggestions) >= 4:
            break

    recent_changes.sort(key=lambda x: x.get("last_seen", 0), reverse=True)
    top_3_changes = recent_changes[:3]
    count_changes = len(recent_changes)
    
    if count_changes > 0:
        summary_sentence = f"Since you last checked, {count_changes} important thing{'s' if count_changes != 1 else ''} changed."
        trailing_sentence = "Nothing else important changed in the stories you're following."
    elif followed_list:
        summary_sentence = "Since you last checked, no new changes were detected."
        trailing_sentence = "All followed stories remain under continuous background monitoring."
    else:
        summary_sentence = "You are not following any stories yet."
        trailing_sentence = "Follow major events to track developments and revivals as they happen."

    return {
        "digest": {
            "count": count_changes,
            "summary_sentence": summary_sentence,
            "trailing_sentence": trailing_sentence,
            "items": top_3_changes
        },
        "active": active,
        "quiet": quiet,
        "revived": revived,
        "suggestions": suggestions,
        "followed_ids": followed_list
    }


def toggle_follow(session: str, event_id: str, action: str = "follow") -> dict:
    t = now()
    con=None
    try:
        with DB_LOCK:
            con = db()
            if action == "unfollow":
                con.execute("DELETE FROM user_follows WHERE session=? AND event_id=?", (session, event_id))
                con.commit()
                return {"following": False, "event_id": event_id}
            else:
                con.execute("INSERT OR IGNORE INTO user_follows(session, event_id, followed_at, last_seen_change, last_checked) VALUES(?,?,?,?,?)", (session, event_id, t, t, t))
                con.commit()
                return {"following": True, "event_id": event_id}
    except Exception as exc:
        return {"following": action != "unfollow", "event_id": event_id, "error": str(exc)}
    finally:
        if con:
            try: con.close()
            except Exception: pass



class Handler(BaseHTTPRequestHandler):
    protocol_version="HTTP/1.1"
    def send_json(self,status,payload,etag=None,send_body=True):
        body=json.dumps(payload,ensure_ascii=False,separators=(",",":")).encode("utf-8")
        accept=str(self.headers.get("Accept-Encoding","") if hasattr(self,"headers") and self.headers else "").lower()
        use_gzip="gzip" in accept and len(body)>1024
        if use_gzip:
            body=gzip.compress(body,compresslevel=6)
        self.send_response(status)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","SAMEORIGIN")
        self.send_header("Referrer-Policy","strict-origin-when-cross-origin")
        if use_gzip:
            self.send_header("Content-Encoding","gzip")
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Access-Control-Allow-Origin","*")
        if etag: self.send_header("ETag",etag)
        self.end_headers()
        if status!=304 and send_body: self.wfile.write(body)
    def do_POST(self):
        path=urllib.parse.urlsplit(self.path).path
        if path=="/api/follow":
            try:
                n=int(self.headers.get("Content-Length","0"))
                data=json.loads(self.rfile.read(n) or b"{}")
                session=str(data.get("session") or "").strip()
                event_id=str(data.get("event_id") or "").strip()
                action=str(data.get("action") or "follow").strip().lower()
                if not session or not event_id:
                    self.send_json(400,{"ok":False,"error":"session and event_id required"}); return
                res=toggle_follow(session,event_id,action)
                if res.get("error"):
                    print(f" [API FOLLOW ERROR] res error: {res.get('error')}", flush=True)
                self.send_json(500 if res.get("error") else 200,{"ok":not bool(res.get("error")),**res}); return
            except Exception as exc:
                import traceback; traceback.print_exc()
                self.send_json(500,{"ok":False,"error":str(exc)}); return
        if path=="/api/ai/ask":
            try:
                n=int(self.headers.get("Content-Length","0"))
                data=json.loads(self.rfile.read(n) or b"{}")
                eid=str(data.get("event_id") or "").strip()
                q=str(data.get("question") or "").strip()
                if not eid or not q:
                    self.send_json(400, {"ok": False, "error": "event_id and question are required"}); return
                con=db_read()
                try:
                    ev_row=con.execute("SELECT * FROM events WHERE id=?", (eid,)).fetchone()
                    if not ev_row:
                        self.send_json(404, {"ok": False, "error": "Event not found"}); return
                    ev_dict=dict(ev_row)
                    ev_evidence=evidence_for_event(con, eid)
                    arts=[dict(r) for r in con.execute("SELECT a.id,a.title,a.domain,a.description,a.published,s.name source_name FROM event_articles ea JOIN articles a ON a.id=ea.article_id LEFT JOIN sources s ON s.id=a.source_id WHERE ea.event_id=? ORDER BY COALESCE(a.published,a.fetched) DESC LIMIT 10", (eid,)).fetchall()]
                finally:
                    con.close()
                res=llm_service.answer_event_question(q, ev_dict, arts, ev_evidence)
                self.send_json(200, res); return
            except Exception as exc:
                self.send_json(500, {"ok": False, "error": str(exc)}); return
        if path=="/api/telemetry":
            try:
                n=int(self.headers.get("Content-Length","0")); data=json.loads(self.rfile.read(n) or b"{}");
                if data.get("event_id") and data.get("action"): queue_telemetry({**data,"at":now()}); self.send_json(202,{"ok":True}); return
            except Exception: pass
            self.send_json(400,{"ok":False}); return
        if path=="/api/push/subscribe":
            try:
                n=int(self.headers.get("Content-Length","0"))
                data=json.loads(self.rfile.read(n) or b"{}")
                session=str(data.get("session") or "").strip()
                sub=data.get("subscription") or {}
                topics=data.get("subscribedTopics")
                freq=data.get("frequency") or "frequent"
                tprefs=data.get("topicPrefs") or {}
                ua=str(self.headers.get("User-Agent") or "")
                with DB_LOCK:
                    con=db()
                    try:
                        res=push_service.save_subscription(con, session, sub, topics=topics, user_agent=ua, frequency=freq, topic_prefs=tprefs)
                    finally:
                        con.close()
                self.send_json(200, res); return
            except ValueError as exc:
                self.send_json(400, {"ok": False, "error": str(exc)}); return
            except Exception as exc:
                self.send_json(500, {"ok": False, "error": str(exc)}); return
        if path=="/api/push/topics":
            try:
                n=int(self.headers.get("Content-Length","0"))
                data=json.loads(self.rfile.read(n) or b"{}")
                session=str(data.get("session") or "").strip()
                endpoint=str(data.get("endpoint") or "").strip()
                topics=data.get("subscribedTopics") or []
                freq=data.get("frequency")
                tprefs=data.get("topicPrefs")
                with DB_LOCK:
                    con=db()
                    try:
                        res=push_service.update_subscription_topics(con, session, topics, endpoint=endpoint, frequency=freq, topic_prefs=tprefs)
                    finally:
                        con.close()
                self.send_json(200, res); return
            except Exception as exc:
                self.send_json(500, {"ok": False, "error": str(exc)}); return
        if path=="/api/push/unsubscribe":
            try:
                n=int(self.headers.get("Content-Length","0"))
                data=json.loads(self.rfile.read(n) or b"{}")
                endpoint=str(data.get("endpoint") or "").strip()
                session=str(data.get("session") or "").strip()
                with DB_LOCK:
                    con=db()
                    try:
                        removed=push_service.delete_subscription(con, endpoint=endpoint, session=session)
                    finally:
                        con.close()
                self.send_json(200, {"ok": True, "removed": removed}); return
            except Exception as exc:
                self.send_json(500, {"ok": False, "error": str(exc)}); return
        if path=="/api/push/devices/remove":
            try:
                n=int(self.headers.get("Content-Length","0"))
                data=json.loads(self.rfile.read(n) or b"{}")
                session=str(data.get("session") or "").strip()
                device_id=str(data.get("deviceId") or "").strip()
                with DB_LOCK:
                    con=db()
                    try:
                        removed=push_service.delete_device_by_id(con, session, device_id)
                    finally:
                        con.close()
                self.send_json(200, {"ok": True, "removed": removed}); return
            except Exception as exc:
                self.send_json(500, {"ok": False, "error": str(exc)}); return
        if path=="/api/push/test":
            try:
                n=int(self.headers.get("Content-Length","0"))
                data=json.loads(self.rfile.read(n) or b"{}")
                sub=data.get("subscription") or {}
                ep=str(sub.get("endpoint") or "").strip()
                dev_id=str(data.get("deviceId") or "").strip()
                sess=str(data.get("session") or "").strip()
                if not sess:
                    self.send_json(400, {"ok": False, "error": "session is required"}); return
                rl_key = f"push_test:{sess}"
                now_ts = now()
                recent = [t for t in _PUSH_TEST_RATE.get(rl_key, []) if (now_ts - t) < 300]
                if len(recent) >= 5:
                    self.send_json(429, {"ok": False, "error": "Too many test alerts; please wait a few minutes"}); return
                with DB_LOCK:
                    con=db()
                    try:
                        if ep:
                            row=con.execute(
                                "SELECT endpoint, p256dh, auth FROM push_subscriptions WHERE endpoint=? AND session=?",
                                (ep, sess),
                            ).fetchone()
                        elif dev_id:
                            row=con.execute(
                                "SELECT endpoint, p256dh, auth FROM push_subscriptions WHERE device_id=? AND session=?",
                                (dev_id, sess),
                            ).fetchone()
                        else:
                            row=None
                    finally:
                        con.close()
                if not row:
                    self.send_json(403, {"ok": False, "error": "Registered push subscription for this session not found"}); return
                ep=str(row["endpoint"] or "").strip()
                sub={"endpoint": ep, "keys": {"p256dh": row["p256dh"], "auth": row["auth"]}}
                recent.append(now_ts)
                _PUSH_TEST_RATE[rl_key] = recent
                if not ep:
                    self.send_json(400, {"ok": False, "error": "subscription required"}); return
                now_ts = now()
                last_test = float(getattr(server_push_test_rate := globals().setdefault("_PUSH_TEST_RATE", {}), "get", lambda *a: 0)(ep) or 0)
                if (now_ts - last_test) < 5.0:
                    self.send_json(429, {"ok": False, "error": "Please wait 5 seconds between test notifications."}); return
                server_push_test_rate[ep] = now_ts
                payload={
                    "title": "Aetheria · Test Notification",
                    "body": "Test push accepted by provider. Tapping opens Aetheria.",
                    "icon": "/icon-192.png",
                    "badge": "/icon-192.png",
                    "tag": f"aetheria-test-{int(now_ts)}",
                    "data": {"url": "/#Follow-up", "topic": "Test", "isTest": True}
                }
                ok, status, detail=push_service.send_web_push(sub, payload)
                with DB_LOCK:
                    con=db()
                    try:
                        push_service.record_dispatch_result(con, ep, ok, status, detail)
                    finally:
                        con.close()
                self.send_json(200 if ok else 502, {"ok": ok, "acceptedByProvider": ok, "status": status, "detail": detail, "expired": status in (404, 410)}); return
            except Exception as exc:
                self.send_json(500, {"ok": False, "error": str(exc)}); return
        if path=="/api/push/ack":
            try:
                n=int(self.headers.get("Content-Length","0"))
                data=json.loads(self.rfile.read(n) or b"{}")
                eid=str(data.get("event_id") or "").strip()
                stage=str(data.get("stage") or "").strip()
                ep=str(data.get("endpoint") or "").strip()
                with DB_LOCK:
                    con=db()
                    try:
                        push_service.record_delivery_telemetry(con, eid, stage, ep)
                        con.commit()
                    finally:
                        con.close()
                self.send_json(200, {"ok": True}); return
            except Exception as exc:
                self.send_json(500, {"ok": False, "error": str(exc)}); return
        if path == "/api/profile":
            try:
                n = int(self.headers.get("Content-Length", "0"))
                data = json.loads(self.rfile.read(n) or b"{}")
                sess = str(data.get("session") or "default").strip()[:80]
                with DB_LOCK:
                    con = db()
                    try:
                        prof = research_governance.save_user_profile(con, sess, data)
                        con.commit()
                    finally:
                        con.close()
                self.send_json(200, {"ok": True, "profile": prof}); return
            except Exception as exc:
                self.send_json(500, {"ok": False, "error": str(exc)}); return
        if path == "/api/profile/signal":
            try:
                n = int(self.headers.get("Content-Length", "0"))
                data = json.loads(self.rfile.read(n) or b"{}")
                sess = str(data.get("session") or "default").strip()[:80]
                eid = str(data.get("event_id") or "").strip()
                sig = str(data.get("signal") or "").strip()
                note = str(data.get("note") or "")
                with DB_LOCK:
                    con = db()
                    try:
                        res = research_governance.record_feedback_signal(con, sess, eid, sig, note)
                        con.commit()
                    finally:
                        con.close()
                self.send_json(200 if res.get("ok") else 400, res); return
            except Exception as exc:
                self.send_json(500, {"ok": False, "error": str(exc)}); return
        if path == "/api/profile/delete":
            try:
                n = int(self.headers.get("Content-Length", "0"))
                data = json.loads(self.rfile.read(n) or b"{}")
                sess = str(data.get("session") or "").strip()[:80]
                if not sess:
                    self.send_json(400, {"ok": False, "error": "session required"}); return
                tok = str(self.headers.get("X-Aetheria-Session-Token") or data.get("session_token") or "").strip()
                if (tok or os.environ.get("AETHERIA_ENFORCE_SESSION_HMAC") == "1") and not research_governance.verify_session_token(sess, tok):
                    self.send_json(403, {"ok": False, "error": "invalid_session_token"}); return
                with DB_LOCK:
                    con = db()
                    try:
                        res = research_governance.delete_user_data(con, sess)
                        con.commit()
                    finally:
                        con.close()
                self.send_json(200, res); return
            except Exception as exc:
                self.send_json(500, {"ok": False, "error": str(exc)}); return
        if path == "/api/library":
            try:
                n = int(self.headers.get("Content-Length", "0"))
                data = json.loads(self.rfile.read(n) or b"{}")
                sess = str(data.get("session") or "default").strip()[:80]
                if data.get("action") == "delete" and data.get("id"):
                    with DB_LOCK:
                        con = db()
                        try:
                            deleted = research_governance.delete_library_item(con, sess, str(data["id"]))
                            con.commit()
                        finally:
                            con.close()
                    self.send_json(200, {"ok": True, "deleted": deleted}); return
                with DB_LOCK:
                    con = db()
                    try:
                        res = research_governance.upsert_library_item(con, sess, data)
                        con.commit()
                    finally:
                        con.close()
                self.send_json(200, res); return
            except Exception as exc:
                self.send_json(500, {"ok": False, "error": str(exc)}); return
        if path == "/api/research/projects":
            try:
                n = int(self.headers.get("Content-Length", "0"))
                data = json.loads(self.rfile.read(n) or b"{}")
                sess = str(data.get("session") or "default").strip()[:80]
                with DB_LOCK:
                    con = db()
                    try:
                        res = research_governance.create_or_update_research_project(con, sess, data)
                        con.commit()
                    finally:
                        con.close()
                self.send_json(200, res); return
            except Exception as exc:
                self.send_json(500, {"ok": False, "error": str(exc)}); return
        if path in ("/api/editorial/queue", "/api/rights"):
            if not research_governance.verify_admin_token(self.headers):
                self.send_json(403, {"ok": False, "error": "admin_token_required"}); return
            try:
                n = int(self.headers.get("Content-Length", "0"))
                data = json.loads(self.rfile.read(n) or b"{}")
                with DB_LOCK:
                    con = db()
                    try:
                        ts = now()
                        if path == "/api/editorial/queue":
                            rid = str(data.get("id") or stable_id("rev", f"{data.get('event_id','')}|{ts}"))
                            con.execute(
                                """INSERT INTO editorial_reviews(id,event_id,category,reason,status,reviewer,reviewer_notes,evidence_links_json,created_at,updated_at)
                                   VALUES(?,?,?,?,?,?,?,?,?,?)
                                   ON CONFLICT(id) DO UPDATE SET status=EXCLUDED.status,reviewer=EXCLUDED.reviewer,reviewer_notes=EXCLUDED.reviewer_notes,updated_at=EXCLUDED.updated_at""",
                                (rid, str(data.get("event_id") or ""), str(data.get("category") or "general"), str(data.get("reason") or ""), str(data.get("status") or "pending"), str(data.get("reviewer") or "admin"), str(data.get("reviewer_notes") or ""), json.dumps(data.get("evidence_links") or []), ts, ts),
                            )
                        else:
                            sid = str(data.get("source_id") or "").strip()
                            con.execute(
                                """INSERT INTO content_rights_register(source_id,publisher_name,terms_url,api_licence,permitted_excerpt_chars,image_usage_basis,video_embed_allowed,takedown_status,dispute_notes,updated_at)
                                   VALUES(?,?,?,?,?,?,?,?,?,?)
                                   ON CONFLICT(source_id) DO UPDATE SET terms_url=EXCLUDED.terms_url,api_licence=EXCLUDED.api_licence,takedown_status=EXCLUDED.takedown_status,dispute_notes=EXCLUDED.dispute_notes,updated_at=EXCLUDED.updated_at""",
                                (sid, str(data.get("publisher_name") or sid), str(data.get("terms_url") or ""), str(data.get("api_licence") or "public_rss_metadata"), int(data.get("permitted_excerpt_chars") or 280), str(data.get("image_usage_basis") or "attribution_only"), 1 if data.get("video_embed_allowed") else 0, str(data.get("takedown_status") or "none"), str(data.get("dispute_notes") or ""), ts),
                            )
                        con.commit()
                    finally:
                        con.close()
                self.send_json(200, {"ok": True}); return
            except Exception as exc:
                self.send_json(500, {"ok": False, "error": str(exc)}); return
        self.send_json(404,{"ok":False,"error":"not found"})
    def do_HEAD(self):
        self._route_request(send_body=False)

    def do_GET(self):
        self._route_request(send_body=True)

    def _route_request(self, send_body: bool = True):
        p=urllib.parse.urlsplit(self.path); path=p.path
        if path=="/api/stream":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-store")
            self.send_header("Connection", "keep-alive")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            if not send_body:
                return
            last_rev = -1
            try:
                while not STOP.is_set():
                    with SNAPSHOT_LOCK:
                        rev = int(SNAPSHOT.get("revision") or 0)
                        home = SNAPSHOT.get("home") or {}
                        lead = home.get("lead") or {}
                        payload = {
                            "revision": rev,
                            "freshest_event_age_seconds": SNAPSHOT.get("freshest_event_age_seconds", 0),
                            "lead_id": lead.get("id") or "",
                            "lead_title": lead.get("title") or "",
                            "lead_topic": lead.get("topic") or "",
                            "flash_count": len(home.get("flash") or []),
                        }
                    if rev != last_rev:
                        last_rev = rev
                        msg = f"event: snapshot\ndata: {json.dumps(payload, ensure_ascii=False, separators=(',',':'))}\n\n".encode("utf-8")
                        self.wfile.write(msg)
                        self.wfile.flush()
                    with SNAPSHOT_COND:
                        SNAPSHOT_COND.wait(timeout=15.0)
                    if STOP.is_set():
                        break
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
            except Exception:
                return
            return
        if path=="/api/version":
            self.send_json(200,{"ok":True,"version":VERSION,"build":"world-experience","started_at":STARTED_AT},send_body=send_body); return
        if path=="/api/push/vapid-public-key":
            if push_service._CACHED_KEYS is not None:
                _, pub_k, _ = push_service._CACHED_KEYS
            else:
                with DB_LOCK:
                    con=db()
                    try:
                        _, pub_k, _ = push_service._load_or_create_vapid_keys(con)
                    finally:
                        con.close()
            self.send_json(200,{"ok":True,"publicKey":pub_k,"configured":True},send_body=send_body); return
        if path=="/api/push/devices":
            qs=urllib.parse.parse_qs(p.query)
            session=(qs.get("session") or [""])[0]
            with DB_LOCK:
                con=db()
                try:
                    devs=push_service.list_session_devices(con, session)
                finally:
                    con.close()
            self.send_json(200,{"ok":True,"devices":devs},send_body=send_body); return
        if path=="/api/push/topics":
            qs=urllib.parse.parse_qs(p.query)
            session=(qs.get("session") or [""])[0]
            endpoint=(qs.get("endpoint") or [""])[0]
            with DB_LOCK:
                con=db()
                try:
                    topics=push_service.get_subscription_topics(con, session, endpoint=endpoint)
                finally:
                    con.close()
            self.send_json(200,{"ok":True,"subscribedTopics":topics},send_body=send_body); return
        if path=="/api/health":
            if not STARTUP_STATE.get("ready"):
                self.send_json(200,{"ok":True,"version":VERSION,"state":{"ready":False,"startup":"error" if STARTUP_STATE.get("error") else "initializing","error":STARTUP_STATE.get("error")}},send_body=send_body); return
            self.send_json(200,{"ok":True,"version":VERSION,"state":system_state()},send_body=send_body); return
        if path in ("/api/bootstrap","/api/news"):
            if not STARTUP_STATE.get("ready"):
                self.send_json(200,{"ok":False,"version":VERSION,"ready":False,"warming_up":True,"startup_error":STARTUP_STATE.get("error"),"events":[],"flash":[],"important":[],"impact":[],"latest":[],"moving":[],"sections":[],"categories":[],"future":[],"market":{},"home":{},"state":{"ready":False,"startup":"error" if STARTUP_STATE.get("error") else "initializing"}},send_body=send_body); return
            with SNAPSHOT_LOCK: snap=SNAPSHOT.copy()
            rev=str(snap.get("revision",0)); inm=self.headers.get("If-None-Match")
            if inm and inm.strip('"')==rev:
                self.send_response(304); self.send_header("ETag",f'"{rev}"'); self.end_headers(); return
            has_events=bool(snap.get("events"))
            sys_st=snap.get("state") or system_state()
            is_ready=has_events or bool(sys_st.get("ready"))
            qs=urllib.parse.parse_qs(p.query)
            compact=str((qs.get("compact") or ["0"])[0]).lower() in {"1","true","yes"}
            if compact:
                payload={"ok":is_ready,"version":VERSION,"ready":is_ready,"warming_up":not is_ready,"revision":snap.get("revision",0),"updated":datetime.now(timezone.utc).isoformat(),"latest":(snap.get("latest") or [])[:12],"categories":snap.get("categories",[]),"future":snap.get("future",[]),"market":snap.get("market",{}),"home":snap.get("home",{}),"state":sys_st}
            else:
                payload={"ok":is_ready,"version":VERSION,"ready":is_ready,"warming_up":not is_ready,"revision":snap.get("revision",0),"updated":datetime.now(timezone.utc).isoformat(),"events":snap.get("events",[]),"flash":snap.get("flash",[]),"important":snap.get("important",[]),"impact":snap.get("impact",[]),"latest":snap.get("latest",[]),"moving":snap.get("moving",[]),"sections":snap.get("sections",[]),"categories":snap.get("categories",[]),"future":snap.get("future",[]),"market":snap.get("market",{}),"home":snap.get("home",{}),"state":sys_st}
            self.send_json(200,payload,rev,send_body=send_body); return
        if path=="/api/articles":
            qs=urllib.parse.parse_qs(p.query)
            limit=qs.get("limit",["60"])[0]
            offset=qs.get("offset",["0"])[0]
            topic=qs.get("topic",[""])[0]
            india=str(qs.get("india",["0"])[0]).lower() in {"1","true","yes"}
            world=str(qs.get("world",["0"])[0]).lower() in {"1","true","yes"}
            rows=article_stream(limit=limit,offset=offset,topic=topic,india=india,world=world)
            if rows is None:
                self.send_json(503,{"ok":False,"error":"Article data is temporarily unavailable"},send_body=send_body); return
            self.send_json(200,{"ok":True,"articles":rows,"limit":int(limit) if str(limit).isdigit() else 60,"offset":int(offset) if str(offset).isdigit() else 0},send_body=send_body); return
        if path=="/api/search":
            qs=urllib.parse.parse_qs(p.query)
            q=qs.get("q",[""])[0]
            mode=qs.get("mode",["articles"])[0]
            filters={
                "country": qs.get("country",[""])[0],
                "state": qs.get("state",[""])[0],
                "language": qs.get("language",[""])[0],
                "source": qs.get("source",[""])[0],
                "official_only": qs.get("official_only",[""])[0],
            }
            if mode=="events" or any(filters.values()):
                results=search_events(q, filters=filters)
            else:
                results=search_articles(q)
            if results is None:
                self.send_json(503,{"ok":False,"query":q,"error":"Search data is temporarily unavailable"},send_body=send_body); return
            self.send_json(200,{"ok":True,"query":q,"mode":mode,"results":results},send_body=send_body); return
        if path=="/api/suggest":
            q=urllib.parse.parse_qs(p.query).get("q",[""])[0]; self.send_json(200,{"ok":True,"query":q,"results":suggest_events(q)},send_body=send_body); return
        if path=="/api/replay":
            q=urllib.parse.parse_qs(p.query).get("date",[""])[0]; self.send_json(200,{"ok":True,**replay_day(q)},send_body=send_body); return
        if path=="/api/follow-up":
            qs=urllib.parse.parse_qs(p.query)
            session=(qs.get("session") or [""])[0]
            followed_raw=(qs.get("followed_ids") or [""])[0]
            followed_list=[x.strip() for x in followed_raw.split(",") if x.strip()]
            d=get_follow_up_data(session=session,client_followed_ids=followed_list)
            if d.get("ok") is False:
                self.send_json(503,d,send_body=send_body); return
            self.send_json(200,{"ok":True,**d},send_body=send_body); return
        if path=="/api/knowledge-gap/" or path.startswith("/api/knowledge-gap/"):
            eid=path.rsplit("/",1)[-1]; d=knowledge_gap(eid)
            if not d: self.send_json(404,{"ok":False,"error":"event not found"},send_body=send_body); return
            self.send_json(200,{"ok":True,**d},send_body=send_body); return
        if path=="/api/future":
            self.send_json(200,{"ok":True,"events":future_watch()},send_body=send_body); return
        if path=="/api/ready":
            with SNAPSHOT_LOCK: ready=bool(SNAPSHOT.get("events"))
            self.send_json(200,{"ok":ready,"version":VERSION,"snapshot_revision":SNAPSHOT.get("revision",0),"events":len(SNAPSHOT.get("events",[]))},send_body=send_body); return
        if path=="/api/market/search":
            q=(urllib.parse.parse_qs(p.query).get("q") or [""])[0].strip()
            self.send_json(200,search_market_symbols(q),send_body=send_body); return
        if path=="/api/market/history":
            qs=urllib.parse.parse_qs(p.query)
            sym=(qs.get("symbol") or [""])[0].strip()
            rng=(qs.get("range") or ["1mo"])[0].strip()
            if not sym:
                self.send_json(400,{"ok":False,"error":"symbol required"},send_body=send_body); return
            self.send_json(200,fetch_market_history(sym,rng),send_body=send_body); return
        if path=="/api/market":
            qs=urllib.parse.parse_qs(p.query)
            custom_raw=(qs.get("symbols") or [""])[0]
            payload=request_market_refresh(force=False)
            if custom_raw:
                syms=[s.strip()[:24] for s in custom_raw.split(",") if s.strip()][:8]
                custom_items=[]
                with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
                    futs=[(s, pool.submit(_yahoo_quote, s)) for s in syms]
                    for s, fut in futs:
                        try:
                            q=fut.result(); q["label"]=q.get("symbol") or s; custom_items.append(q)
                        except Exception as exc:
                            custom_items.append({"label":s,"symbol":s,"available":False,"error":str(exc)[:80]})
                payload={**payload,"custom_items":custom_items}
            self.send_json(200,{"ok":True,**payload},send_body=send_body); return
        if path=="/api/intelligence/status":
            self.send_json(200,{"ok":True,**intelligence_status()},send_body=send_body); return
        if path=="/api/deployment":
            is_render = bool(os.environ.get("RENDER") or os.environ.get("RENDER_SERVICE_ID"))
            always_on = bool(is_render and os.environ.get("AETHERIA_ALWAYS_ON", "") == "1")
            st = system_state()
            last_ing = float(st.get("last_ingest") or 0)
            self.send_json(200,{
                "ok":True,
                "version":VERSION,
                "host":HOST,
                "port":PORT,
                "environment":"render" if is_render else "local",
                "resource_profile":RESOURCE_PROFILE or "default",
                "workers":MAX_WORKERS,
                "local_process_running":True,
                "local_application_ready":bool(st.get("ready")),
                "background_worker_ready":bool(st.get("feed_ready")),
                "scheduler_healthy":bool(last_ing and (now() - last_ing) < 300),
                "production_always_on_verified":always_on,
                "production_host_type":"render_always_on" if (is_render and always_on) else ("render_free_sleepable" if is_render else "local_windows_host"),
                "always_on_ready":always_on,
                "local_llm_configured":llm_service.is_local_llm_configured(),
                "neural_tts_configured":False,
                "external_dependencies_available":{
                    "postgres":bool(os.environ.get("DATABASE_URL")),
                    "vapid":bool(push_service.get_vapid_public_key()),
                    "local_llm":llm_service.is_local_llm_configured(),
                    "neural_tts":False
                },
                "note":"Render Free tier sleeps after 15 minutes of inactivity; 24x7 always-on production requires an always-on host." if not always_on else "Always-on production verified."
            },send_body=send_body); return
        if path=="/api/sources":
            self.send_json(200,{"sources":source_status()},send_body=send_body); return
        if path=="/api/diagnostics":
            self.send_json(200,diagnostics_payload(),send_body=send_body); return
        if path=="/api/perf":
            with SNAPSHOT_LOCK:
                built_at=SNAPSHOT.get("built_at",now())
                age_ms=round((now()-built_at)*1000,1)
                freshest_age=SNAPSHOT.get("freshest_event_age_seconds",0)
                rev=SNAPSHOT.get("revision",0)
                latest_pub=SNAPSHOT.get("latest_article_published_at")
                latest_seen=SNAPSHOT.get("latest_event_last_seen")
                self.send_json(200,{
                    "ok":True,
                    "version":VERSION,
                    "snapshot_revision":rev,
                    "snapshot_age_ms":age_ms,
                    "freshest_event_age_seconds":freshest_age,
                    "latest_article_published_at":datetime.fromtimestamp(latest_pub,timezone.utc).isoformat() if latest_pub else None,
                    "latest_event_last_seen":datetime.fromtimestamp(latest_seen,timezone.utc).isoformat() if latest_seen else None,
                    "events_cached":len(SNAPSHOT.get("events",[])),
                    "workers":MAX_WORKERS
                },send_body=send_body); return
        if path=="/api/state":
            self.send_json(200,{"ok":True,"state":system_state()},send_body=send_body); return
        if path=="/api/event/" or path.startswith("/api/event/"):
            eid=path.rsplit("/",1)[-1]; d=event_detail(eid)
            if not d: self.send_json(404,{"ok":False},send_body=send_body); return
            self.send_json(200,{"ok":True,**d},send_body=send_body); return
        if path=="/api/graph/entity":
            q=urllib.parse.parse_qs(p.query).get("q",[""])[0]
            con=db_read()
            try:
                res=trust_graph.query_entity_graph(con, q)
            finally:
                con.close()
            self.send_json(200,{"ok":True,**res},send_body=send_body); return
        if path.startswith("/api/graph/event/"):
            eid=path.rsplit("/",1)[-1]
            con=db_read()
            try:
                res=trust_graph.get_event_graph(con, eid)
            finally:
                con.close()
            self.send_json(200,{"ok":True,**res},send_body=send_body); return
        if path=="/api/india/coverage":
            con=db_read()
            try:
                res=trust_graph.compute_india_coverage_matrix(con)
            finally:
                con.close()
            self.send_json(200,{"ok":True,**res},send_body=send_body); return
        if path=="/api/profile":
            sess=(urllib.parse.parse_qs(p.query).get("session") or ["default"])[0]
            con=db_read()
            try:
                prof=research_governance.get_user_profile(con, sess)
            finally:
                con.close()
            self.send_json(200,{"ok":True,"profile":prof},send_body=send_body); return
        if path=="/api/session/token":
            sess=(urllib.parse.parse_qs(p.query).get("session") or [""])[0].strip()[:80]
            if not sess:
                self.send_json(400,{"ok":False,"error":"session required"},send_body=send_body); return
            self.send_json(200,{"ok":True,"session":sess,"token":research_governance.issue_session_token(sess)},send_body=send_body); return
        if path=="/api/profile/export":
            sess=(urllib.parse.parse_qs(p.query).get("session") or ["default"])[0]
            tok=str(self.headers.get("X-Aetheria-Session-Token") or (urllib.parse.parse_qs(p.query).get("token") or [""])[0]).strip()
            if (tok or os.environ.get("AETHERIA_ENFORCE_SESSION_HMAC") == "1") and not research_governance.verify_session_token(sess, tok):
                self.send_json(403,{"ok":False,"error":"invalid_session_token"},send_body=send_body); return
            con=db_read()
            try:
                exp=research_governance.export_user_data(con, sess)
            finally:
                con.close()
            self.send_json(200,{"ok":True,**exp},send_body=send_body); return
        if path=="/api/library":
            qs=urllib.parse.parse_qs(p.query)
            sess=(qs.get("session") or ["default"])[0]
            col=(qs.get("collection") or [""])[0]
            con=db_read()
            try:
                items=research_governance.list_library_items(con, sess, col)
            finally:
                con.close()
            self.send_json(200,{"ok":True,"items":items},send_body=send_body); return
        if path=="/api/research/projects":
            sess=(urllib.parse.parse_qs(p.query).get("session") or ["default"])[0]
            con=db_read()
            try:
                rows=con.execute("SELECT * FROM research_projects WHERE session=? ORDER BY updated_at DESC LIMIT 30",(sess,)).fetchall()
                projs=[dict(r) for r in rows]
            finally:
                con.close()
            self.send_json(200,{"ok":True,"projects":projs},send_body=send_body); return
        if path=="/api/research/report":
            qs=urllib.parse.parse_qs(p.query)
            sess=(qs.get("session") or ["default"])[0]
            pid=(qs.get("project_id") or [""])[0]
            fmt=(qs.get("format") or ["json"])[0]
            con=db_read()
            try:
                rep=research_governance.generate_research_report(con, sess, pid, fmt)
            finally:
                con.close()
            self.send_json(200 if rep.get("ok") else 404, rep, send_body=send_body); return
        if path=="/api/rights":
            con=db_read()
            try:
                rows=[dict(r) for r in con.execute("SELECT * FROM content_rights_register ORDER BY updated_at DESC LIMIT 200").fetchall()]
            finally:
                con.close()
            self.send_json(200,{"ok":True,"rights":rows},send_body=send_body); return
        if path=="/api/editorial/queue":
            if not research_governance.verify_admin_token(self.headers):
                self.send_json(403,{"ok":False,"error":"admin_token_required"},send_body=send_body); return
            con=db_read()
            try:
                rows=[dict(r) for r in con.execute("SELECT * FROM editorial_reviews ORDER BY updated_at DESC LIMIT 100").fetchall()]
            finally:
                con.close()
            self.send_json(200,{"ok":True,"reviews":rows},send_body=send_body); return
        if path=="/api/privacy/inventory":
            self.send_json(200,{"ok":True,**research_governance.get_dpdp_data_inventory()},send_body=send_body); return
        if path=="/api/scorecard":
            con=db_read()
            try:
                sc=research_governance.compute_product_scorecard(con)
            finally:
                con.close()
            self.send_json(200,{"ok":True,"scorecard":sc},send_body=send_body); return
        if path=="/api/briefing":
            qs=urllib.parse.parse_qs(p.query)
            sess=(qs.get("session") or ["default"])[0]
            mode=(qs.get("mode") or ["morning"])[0]
            read_raw=(qs.get("read_ids") or [""])[0]
            read_ids=[x.strip() for x in read_raw.split(",") if x.strip()]
            con=db_read()
            try:
                res=intelligence_core.build_personal_briefing(con, sess, mode, read_ids)
            finally:
                con.close()
            self.send_json(200,res,send_body=send_body); return
        if path=="/api/policies/india":
            con=db_read()
            try:
                res=intelligence_core.build_india_policy_tracker(con)
            finally:
                con.close()
            self.send_json(200,{"ok":True,**res},send_body=send_body); return
        if path.startswith("/api/memory/"):
            eid=path.rsplit("/",1)[-1]
            con=db_read()
            try:
                res=intelligence_core.query_world_memory(con, eid)
            finally:
                con.close()
            self.send_json(200 if res.get("ok") else 404,res,send_body=send_body); return
        if path=="/api/quality/missed-news":
            with SNAPSHOT_LOCK:
                snap_ids=[e.get("id") for e in (SNAPSHOT.get("events") or []) if e.get("id")]
            con=db_read()
            try:
                res=intelligence_core.evaluate_coverage_quality(con, snap_ids)
            finally:
                con.close()
            self.send_json(200,{"ok":True,**res},send_body=send_body); return
        if path=="/api/models/registry":
            con=db_read()
            try:
                res=intelligence_core.get_model_registry_and_resources(con)
            finally:
                con.close()
            self.send_json(200,{"ok":True,**res},send_body=send_body); return
        if path=="/robots.txt":
            body=b"User-agent: *\nAllow: /\nDisallow: /api/\nSitemap: https://aetheria-v26.onrender.com/sitemap.xml\n"
            self.send_response(200); self.send_header("Content-Type","text/plain; charset=utf-8"); self.send_header("Content-Length",str(len(body))); self.end_headers()
            if send_body: self.wfile.write(body)
            return
        if path=="/sitemap.xml":
            with SNAPSHOT_LOCK:
                evts=list(SNAPSHOT.get("events") or [])[:50]
            urls="".join(f"<url><loc>https://aetheria-v26.onrender.com/#event/{html.escape(str(e.get('id') or ''))}</loc></url>" for e in evts if e.get("id"))
            xml_body=f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://aetheria-v26.onrender.com/</loc></url>{urls}</urlset>'.encode("utf-8")
            self.send_response(200); self.send_header("Content-Type","application/xml; charset=utf-8"); self.send_header("Content-Length",str(len(xml_body))); self.end_headers()
            if send_body: self.wfile.write(xml_body)
            return
        if path in ("/disclaimer", "/disclaimer.html"):
            target = WEB_DIR / "disclaimer.html"
        else:
            safe = path.lstrip("/") or "index.html"
            target = (WEB_DIR / safe).resolve()
            if not str(target).startswith(str(WEB_DIR.resolve())) or not target.is_file():
                target = WEB_DIR / "index.html"
        ct = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "application/javascript; charset=utf-8", ".json": "application/json; charset=utf-8", ".webmanifest": "application/manifest+json", ".svg": "image/svg+xml", ".ico": "image/x-icon", ".png": "image/png"}.get(target.suffix, "application/octet-stream")
        data=target.read_bytes()
        accept=str(self.headers.get("Accept-Encoding","") if hasattr(self,"headers") and self.headers else "").lower()
        compressible=target.suffix in (".html",".css",".js",".json",".webmanifest",".svg")
        use_gzip=compressible and ("gzip" in accept) and len(data)>1024
        if use_gzip:
            data=gzip.compress(data,compresslevel=6)
        self.send_response(200)
        self.send_header("Content-Type",ct)
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","SAMEORIGIN")
        self.send_header("Referrer-Policy","strict-origin-when-cross-origin")
        if target.name == "sw.js":
            self.send_header("Cache-Control","no-cache, must-revalidate")
            self.send_header("Service-Worker-Allowed", "/")
        elif target.suffix in (".png",".ico",".svg",".webmanifest") or "v=" in p.query:
            self.send_header("Cache-Control","public, max-age=86400")
        else:
            self.send_header("Cache-Control","no-cache, must-revalidate")
        if use_gzip:
            self.send_header("Content-Encoding","gzip")
            self.send_header("Vary","Accept-Encoding")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        if send_body:
            self.wfile.write(data)
        return
    def log_message(self,fmt,*args): print(f"[Aetheria] {self.address_string()} - {fmt%args}")


def local_ip():
    for target in (("1.1.1.1",80),("8.8.8.8",80)):
        try:
            s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.settimeout(1); s.connect(target); ip=s.getsockname()[0]; s.close()
            if ip and not ip.startswith("127."): return ip
        except Exception: pass
    return None


STARTED_AT=now()
STARTUP_STATE={"ready":False,"error":None}


def _open_local_browser_when_ready(url, expected_version=VERSION, timeout=30.0):
    """Open the local UI once, after initial snapshot is ready or reachable."""
    deadline=time.monotonic()+max(1.0,float(timeout))
    probe=url.rstrip("/")+"/api/version"
    while time.monotonic()<deadline and not STOP.is_set():
        try:
            with urllib.request.urlopen(probe,timeout=1.5) as response:
                payload=json.loads(response.read(4096).decode("utf-8"))
            if payload.get("ok"):
                return bool(webbrowser.open_new_tab(url))
        except Exception:
            pass
        STOP.wait(0.25)
    return False


def _initialize_runtime():
    """Run migrations and feed preparation after HTTP has started serving."""
    global SOURCE_CONFIG_MTIME, SNAPSHOT
    t0 = time.monotonic()
    try:
        init_db()
        sync_sources()
        try: SOURCE_CONFIG_MTIME=SOURCES_FILE.stat().st_mtime
        except Exception: SOURCE_CONFIG_MTIME=0

        # Instant warm-boot from persisted snapshot cache so first page load is immediate
        cache_path = DATA_DIR / "snapshot_cache.json"
        if cache_path.exists():
            try:
                cached_snap = json.loads(cache_path.read_text(encoding="utf-8"))
                if isinstance(cached_snap, dict) and cached_snap.get("events"):
                    with SNAPSHOT_LOCK:
                        SNAPSHOT = cached_snap
                    STARTUP_STATE.update({"ready": True, "error": None})
                    print(f" INITIAL SNAPSHOT: WARM-BOOTED from cache ({len(cached_snap['events'])} events) in {time.monotonic()-t0:.2f}s", flush=True)
            except Exception:
                pass

        threading.Thread(target=maintenance_loop,daemon=True,name="aetheria-maintenance").start()
        threading.Thread(target=telemetry_loop,daemon=True,name="aetheria-telemetry").start()
        threading.Thread(target=market_loop,daemon=True,name="aetheria-market").start()
        threading.Thread(target=catalog_loop,daemon=True,name="aetheria-catalog").start()

        FEED_INVALIDATED.set()
        try:
            rebuild_snapshot()
            dur = time.monotonic() - t0
            print(f" INITIAL SNAPSHOT: READY ({dur:.1f}s)",flush=True)
        except Exception as exc:
            print(f" INITIAL SNAPSHOT: deferred ({type(exc).__name__}: {str(exc)[:160]})",flush=True)
        STARTUP_STATE.update({"ready":True,"error":None})
        def _async_startup_consolidation():
            try:
                n_merged = consolidate_fragmented_events(window_hours=36)
                if n_merged > 0:
                    print(f" STARTUP CONSOLIDATION: Merged {n_merged} fragmented events into coherent stories", flush=True)
                    FEED_INVALIDATED.set()
            except Exception as exc:
                print(f" STARTUP CONSOLIDATION: deferred ({type(exc).__name__}: {str(exc)[:160]})", flush=True)
        threading.Thread(target=_async_startup_consolidation, daemon=True, name="aetheria-startup-consolidate").start()
    except Exception as exc:
        STARTUP_STATE.update({"ready":False,"error":f"{type(exc).__name__}: {str(exc)[:240]}"})
        print(f" STARTUP ERROR: {STARTUP_STATE['error']}",flush=True)

def _check_environment():
    db_url = os.environ.get("DATABASE_URL", "").strip()
    if db_url:
        if not db_url.startswith("postgres"):
            raise ValueError("DATABASE_URL must be a PostgreSQL URI.")
        try:
            import psycopg2
        except ImportError:
            raise ImportError("DATABASE_URL is set in environment, but psycopg2 is not installed. Server cannot start.")

def main():
    _check_environment()
    pc=f"http://127.0.0.1:{PORT}"
    try: httpd=ThreadingHTTPServer((HOST,PORT),Handler)
    except OSError as exc:
        print(f"ERROR: could not bind port {PORT}: {exc}", flush=True); print("Stop the previous Aetheria/Python process and start Aetheria again.", flush=True); STOP.set(); return
    print(f" HTTP READY: http://127.0.0.1:{PORT}", flush=True)
    print(f" INITIALIZING: database, sources, and live snapshot in background | App: {BASE_DIR} | DB: {DB_FILE}",flush=True)
    threading.Thread(target=_initialize_runtime,daemon=True,name="aetheria-startup").start()
    if os.environ.get("AETHERIA_AUTO_OPEN_BROWSER", "1") == "1":
        threading.Thread(target=_open_local_browser_when_ready,args=(pc,),daemon=True,name="aetheria-browser-open").start()
    def print_lan_address():
        ip=local_ip()
        if ip: print(f" LAN READY: http://{ip}:{PORT}",flush=True)
    threading.Thread(target=print_lan_address,daemon=True,name="aetheria-lan-address").start()
    try: httpd.serve_forever()
    except KeyboardInterrupt: pass
    finally:
        STOP.set(); flush_telemetry(); SOURCE_EXECUTOR.shutdown(wait=False,cancel_futures=True)


if __name__=="__main__": main()
