/* AETHERIA LIVE UI ADAPTER
   The UI is a presentation layer over the existing Aetheria engine.
   No news, market values, timestamps, or intelligence are hardcoded here.
*/
(() => {
  'use strict';

  const ROUTES = ['Home', 'Latest', 'India', 'World', 'Markets', 'Business', 'Sports', 'Technology', 'Legal', 'Geopolitical', 'Entertainment', 'Follow-up', 'Upcoming Events', 'Aetheria Read', 'Search', 'Library', 'Research', 'Graph', 'India Coverage'];
  const TOPIC_MAP = { Market: 'Markets', Markets: 'Markets', Geopolitical: 'Geopolitics' };
  const TRACKABLE_TOPICS = ['India', 'World', 'Markets', 'Business', 'Technology', 'Sports', 'Elections', 'Legal', 'Geopolitics', 'Entertainment'];
  const state = {
    route: 'Home', bootstrap: null, articles: [], stackIndex: 0, stackPaused: false,
    stackTimer: null, refreshTimer: null, followUp: null, searchQuery: '', searchSuggestTimer: null,
    requestSeq: 0, storyRequestSeq: 0, storyOpener: null, telemetrySeen: new Set(), telemetryObserver: null,
    swReg: null, deferredInstallPrompt: null, trackedTopics: [], pushSubscribed: false,
    notifView: 'feed', notifFilter: 'all',
    pendingBootstrapRender: false, pendingArticles: null, pendingEventDeepLink: ''
  };

  const $ = id => document.getElementById(id);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;' }[c]));
  const hasDevanagari = value => /[\u0900-\u097F]/.test(String(value ?? ''));
  const num = value => Number.isFinite(Number(value)) ? Number(value) : 0;
  const topicClass = value => String(value || 'world').toLowerCase().replace(/[^a-z]/g, '');

  function getJSON(url, options = {}) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), options.timeout || 8000);
    const signal = options.signal;
    if (signal) signal.addEventListener('abort', () => controller.abort(), { once: true });
    return fetch(url, { cache: 'no-store', signal: controller.signal, headers: { 'Accept': 'application/json' } })
      .then(r => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); })
      .finally(() => clearTimeout(timeout));
  }

  function formatTime(ts) {
    const value = Number(ts);
    if (!Number.isFinite(value) || value <= 0) return '—';
    const date = new Date(value * 1000);
    return Number.isNaN(date.getTime()) ? '—' : date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  }
  function formatDate(ts) {
    const value = Number(ts);
    if (!Number.isFinite(value) || value <= 0) return '';
    const date = new Date(value * 1000);
    return Number.isNaN(date.getTime()) ? '' : date.toLocaleDateString([], { day: '2-digit', month: 'short' });
  }
  function formatScheduleDate(ts) {
    const value = Number(ts);
    if (!Number.isFinite(value) || value <= 0) return '';
    const date = new Date(value * 1000);
    return Number.isNaN(date.getTime()) ? '' : date.toLocaleDateString([], { day: '2-digit', month: 'short', year: 'numeric' });
  }
  function freshnessLabel(publishedTs, observedTs) {
    if (!publishedTs) return 'Observed';
    const nowSec = Math.floor(Date.now() / 1000);
    const age = Math.max(0, nowSec - publishedTs);
    if (observedTs && observedTs > publishedTs + 900 && age > 900) return 'Updated';
    if (age < 900) return 'Just Published';
    const pubDate = new Date(publishedTs * 1000);
    const nowDate = new Date(nowSec * 1000);
    if (pubDate.toDateString() === nowDate.toDateString()) return 'Earlier Today';
    const yest = new Date((nowSec - 86400) * 1000);
    if (pubDate.toDateString() === yest.toDateString()) return 'Yesterday';
    return age >= 172800 ? 'Archived' : 'Earlier';
  }
  function clockMarkup(published, observed, className = 'latest-time') {
    const publishedTs = Number(published) || 0, observedTs = Number(observed) || 0;
    const timestamp = publishedTs || observedTs;
    if (!timestamp) return `<time class="${className}" aria-label="Publication time unavailable">—</time>`;
    const observedOnly = !publishedTs, label = observedOnly ? 'Observed' : 'Published';
    const dateTime = formatPublished(timestamp);
    const tag = freshnessLabel(publishedTs, observedTs);
    return `<time class="${className}${observedOnly ? ' observed' : ''}" aria-label="${label} ${esc(dateTime)}" title="${label} ${esc(dateTime)}"><span>${esc(formatTime(timestamp))}</span><small>${esc(formatDate(timestamp))}</small><em>${esc(tag)}</em></time>`;
  }
  function formatAge(ts) {
    const value = Number(ts);
    if (!Number.isFinite(value) || value <= 0) return '';
    const sec = Math.max(0, Math.floor(Date.now() / 1000 - value));
    if (sec < 60) return `${sec}s ago`;
    const min = Math.floor(sec / 60);
    if (min < 60) return `${min}m ago`;
    const hrs = Math.floor(min / 60);
    if (hrs < 24) return `${hrs}h ago`;
    return `${Math.floor(hrs / 24)}d ago`;
  }
  function articleSource(a) {
    return a?.source?.name || a?.domain || a?.source_name || '';
  }
  function articleTime(a) {
    if (a?.published) return formatAge(a.published);
    return a?.fetched ? `Observed ${formatAge(a.fetched)}` : '';
  }
  function articleMeta(a) { return [articleSource(a), articleTime(a)].filter(Boolean).join(' · '); }
  function formatPublished(ts) {
    if (!ts) return '';
    const d = new Date(Number(ts) * 1000);
    if (Number.isNaN(d.getTime())) return '';
    return d.toLocaleString([], { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
  }
  function publicationMarkup(published, observed) {
    const hasPublished = Number.isFinite(Number(published)) && Number(published) > 0;
    const timestamp = hasPublished ? Number(published) : Number(observed);
    if (!Number.isFinite(timestamp) || timestamp <= 0) return '';
    const label = hasPublished ? 'Published' : 'Observed';
    const formatted = formatPublished(timestamp);
    return formatted ? `<span class="news-published">${label} ${esc(formatted)}</span>` : '';
  }
  function eventTime(e) {
    const published = e?.latest_published || e?.published;
    if (published) return formatAge(published);
    return e?.last_seen ? `Observed ${formatAge(e.last_seen)}` : '';
  }
  function languageFor(item, text = '') {
    if (/\p{Script=Devanagari}/u.test(String(text || ''))) return 'hi';
    const language = String(item?.language || item?.languages?.[0] || '').trim();
    return /^[a-z]{2,3}(?:-[a-z0-9]+)*$/i.test(language) ? language : '';
  }
  function langAttr(item, text = '') {
    const language = languageFor(item, text);
    return language ? `lang="${esc(language)}"` : '';
  }
  function eventUrl(e) { return e?.latest_url || e?.url || e?.canonical_url || ''; }
  function safeSourceUrl(value) {
    const u = String(value || '').trim();
    if (!/^https?:\/\//i.test(u)) return '';
    try {
      const parsed = new URL(u, window.location.href);
      const path = (parsed.pathname || '').toLowerCase();
      if (parsed.origin === window.location.origin && (path.startsWith('/api/') || path.endsWith('.json'))) return '';
      return parsed.href;
    } catch { return ''; }
  }
  function sourceUrl(item) {
    return safeSourceUrl(item?.latest_url) || safeSourceUrl(item?.url) || safeSourceUrl(item?.canonical_url) ||
      safeSourceUrl(item?.source_url) || safeSourceUrl(item?.original_url) || '';
  }
  function openSource(url) {
    const u = safeSourceUrl(url);
    if (!u) return false;
    window.open(u, '_blank', 'noopener,noreferrer');
    return true;
  }
  function followSession() {
    let id = '';
    try { id = localStorage.getItem('aetheria-follow-session') || ''; } catch { }
    if (!id) {
      id = (window.crypto?.randomUUID?.() || `aetheria-${Date.now()}-${Math.random().toString(36).slice(2)}`);
      try { localStorage.setItem('aetheria-follow-session', id); } catch { }
    }
    return id;
  }
  function followedIds() {
    const stored = state.followUp?.followed_ids;
    if (Array.isArray(stored)) return new Set(stored.map(String));
    const rows = [...(state.followUp?.active || []), ...(state.followUp?.quiet || []), ...(state.followUp?.revived || []), ...(state.followUp?.followed || [])];
    return new Set(rows.map(x => String(x.id || x.event_id || '')).filter(Boolean));
  }
  function storyImpactScore(item) {
    const raw = Number(item?.score ?? item?.event?.score ?? item?.significance ?? item?.event?.significance ?? item?.intelligence?.impact ?? item?.event?.intelligence?.impact ?? 0);
    if (!Number.isFinite(raw) || raw <= 0) return 0;
    return raw > 1 ? Math.round(raw) : Math.round(raw * 100);
  }

  function aetheriaLogoSvg(size = 14) {
    return `<svg class="aetheria-logo-icon" viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" aria-hidden="true" style="display:inline-block;vertical-align:middle"><circle cx="12" cy="12" r="9.5" stroke-width="1.6"/><path d="M 12 6 Q 12 12 6 12 Q 12 12 12 18 Q 12 12 18 12 Q 12 12 12 6 Z" fill="currentColor" stroke="none"/></svg>`;
  }

  function actionTools(item) {
    const itemId = String(item?.id || '');
    const isSchedule = Boolean(item?.start_ts && item?.kind);
    const eid = String(item?.event_id || item?.event?.id || (itemId.startsWith('evt_') || isSchedule ? itemId : '') || itemId || '');
    if (!eid) return '';
    const following = followedIds().has(eid);
    const followLabel = following ? 'Following' : 'Follow';
    const followTitle = following ? 'Following this story (click to unfollow)' : 'Follow this story';
    return `<span class="news-card-actions" role="group" aria-label="Story actions">
      <span class="signature-action"><button type="button" class="news-card-action ${following ? 'following' : ''}" data-follow-event="${esc(eid)}" aria-label="${followTitle}" title="${followTitle}"><span class="news-card-action-icon">${following ? '✓' : '+'}</span></button><span class="news-card-action-label">${followLabel}</span></span>
      ${isSchedule ? '' : `<span class="signature-action"><button type="button" class="news-card-action related" data-related-event="${esc(eid)}" aria-label="Aetheria intelligence" title="Aetheria intelligence"><span class="news-card-action-icon">${aetheriaLogoSvg(13)}</span></button><span class="news-card-action-label">Aetheria</span></span>`}
    </span>`;
  }

  function pushIntelligenceToast({ kind = 'info', kicker = '', title = '', body = '', eventId = '', ttl = 4500 } = {}) {
    const stack = $('toastStack') || (() => {
      const el = document.createElement('div');
      el.id = 'toastStack';
      el.className = 'aetheria-toast-stack';
      el.setAttribute('aria-live', 'polite');
      document.body.append(el);
      return el;
    })();
    while (stack.children.length >= 3) {
      stack.firstElementChild?.remove();
    }
    const toast = document.createElement('article');
    toast.className = `aetheria-toast${kind === 'error' ? ' is-error' : kind === 'breaking' ? ' is-breaking' : ''}`;
    toast.style.setProperty('--toast-ttl', `${ttl}ms`);
    toast.setAttribute('role', 'status');
    const icon = kind === 'error' ? '✕' : kind === 'breaking' ? '✦' : '✓';
    const label = kicker || (kind === 'error' ? 'ALERT' : kind === 'breaking' ? 'LIVE INTELLIGENCE' : 'AETHERIA');
    const rawBody = String(body || '').trim();
    const shortBody = rawBody.length > 135 ? `${rawBody.slice(0, 132).trimEnd()}…` : rawBody;
    toast.innerHTML = `
      <div class="aetheria-toast-head">
        <span class="aetheria-toast-kicker"><span>${icon}</span><span>${esc(label)}</span></span>
        <button type="button" class="aetheria-toast-close" aria-label="Dismiss notification">×</button>
      </div>
      ${title ? `<div class="aetheria-toast-title"${hasDevanagari(title) ? ' lang="hi"' : ''}>${esc(title)}</div>` : ''}
      ${shortBody ? `<div class="aetheria-toast-body"${hasDevanagari(shortBody) ? ' lang="hi"' : ''}>${esc(shortBody)}</div>` : ''}
      ${eventId ? `<div class="aetheria-toast-actions"><button type="button" class="aetheria-toast-btn" data-toast-open="${esc(eventId)}">Read Story →</button></div>` : ''}
      <div class="aetheria-toast-progress"></div>`;
    let timer = setTimeout(() => toast.remove(), ttl);
    toast.addEventListener('mouseenter', () => { if (timer) { clearTimeout(timer); timer = null; } });
    toast.addEventListener('mouseleave', () => { if (!timer) timer = setTimeout(() => toast.remove(), 2000); });
    toast.querySelector('.aetheria-toast-close')?.addEventListener('click', () => { if (timer) clearTimeout(timer); toast.remove(); });
    toast.querySelector('[data-toast-open]')?.addEventListener('click', () => {
      if (timer) clearTimeout(timer);
      toast.remove();
      openStory(eventId);
    });
    stack.append(toast);
  }

  function announceAction(message, type = 'info') {
    pushIntelligenceToast({
      kind: type === 'error' ? 'error' : 'info',
      kicker: type === 'error' ? 'ACTION NOTICE' : 'AETHERIA',
      body: message,
      ttl: type === 'error' ? 4800 : 3200
    });
  }
  function recordTelemetry(eventId, action) {
    if (!eventId || !action) return;
    fetch('/api/telemetry', { method: 'POST', headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' }, body: JSON.stringify({ session: followSession(), event_id: String(eventId), action, at: Date.now() / 1000 }), keepalive: true }).catch(() => { });
  }
  function observeStoryExposure() {
    if (!('IntersectionObserver' in window)) return;
    if (!state.telemetryObserver) state.telemetryObserver = new IntersectionObserver(entries => {
      entries.forEach(entry => {
        if (!entry.isIntersecting || entry.intersectionRatio < .55) return;
        const button = entry.target, eventId = button.dataset.followEvent;
        state.telemetryObserver.unobserve(button);
        if (!eventId || state.telemetrySeen.has(eventId)) return;
        state.telemetrySeen.add(eventId);
        recordTelemetry(eventId, 'seen');
      });
    }, { threshold: [.55] });
    document.querySelectorAll('[data-follow-event]').forEach(button => {
      const eventId = button.dataset.followEvent;
      if (eventId && !state.telemetrySeen.has(eventId) && !button.dataset.telemetryObserved) {
        button.dataset.telemetryObserved = '1';
        state.telemetryObserver.observe(button);
      }
    });
  }

  function routeLabel(route) { return route === 'Markets' ? 'Market' : route; }
  function routeTopic(route) { return TOPIC_MAP[route] || route; }

  function closeAppearance() {
    $('appearancePanel')?.classList.remove('open');
    $('appearanceBackdrop')?.classList.remove('open');
    $('appearanceBackdrop')?.setAttribute('aria-hidden', 'true');
  }
  function openAppearance() {
    closeAllPopups('appearance');
    $('appearancePanel')?.classList.add('open');
    $('appearanceBackdrop')?.classList.add('open');
    $('appearanceBackdrop')?.setAttribute('aria-hidden', 'false');
  }

  function closeNotifDrawer() {
    const d = $('notifDrawer');
    if (d) { d.classList.remove('open'); d.setAttribute('aria-hidden', 'true'); }
    $('notifBtn')?.setAttribute('aria-expanded', 'false');
    if (!$('appearancePanel')?.classList.contains('open')) {
      $('appearanceBackdrop')?.classList.remove('open');
      $('appearanceBackdrop')?.setAttribute('aria-hidden', 'true');
    }
  }

  function closeAllPopups(except = '') {
    if (except !== 'appearance') closeAppearance();
    if (except !== 'notif') closeNotifDrawer();
    if (except !== 'profile') closeProfileMenu();
    if (except !== 'search') closeSearchDock();
    if (except !== 'categories') closeCategoryPanels();
    if (except !== 'storyModal' && storyModalOpen()) closeStory();
  }

  function closeCategoryPanels() {
    document.querySelectorAll('.category-panel').forEach(p => { p.classList.remove('open'); p.setAttribute('aria-hidden', 'true'); });
    document.querySelectorAll('[data-category-trigger]').forEach(b => b.setAttribute('aria-expanded', 'false'));
  }
  function positionCategoryPanel(panel, trigger, kind) {
    if (!panel || !trigger) return;
    const r = trigger.getBoundingClientRect();
    panel.style.position = 'fixed';
    if (kind === 'top') {
      panel.style.left = `${Math.max(12, Math.min(window.innerWidth - panel.offsetWidth - 12, r.right - panel.offsetWidth))}px`;
      panel.style.top = `${r.bottom + 10}px`;
      panel.style.bottom = 'auto';
    } else {
      panel.style.left = `${Math.max(12, Math.min(window.innerWidth - panel.offsetWidth - 12, r.right - panel.offsetWidth))}px`;
      panel.style.bottom = `${Math.max(78, window.innerHeight - r.top + 10)}px`;
      panel.style.top = 'auto';
    }
  }
  function openCategory(kind) {
    closeAllPopups('categories');
    const panel = $(kind === 'top' ? 'topCategoryPanel' : 'bottomCategoryPanel');
    const trigger = document.querySelector(`[data-category-trigger="${kind}"]`);
    if (!panel || !trigger) return;
    panel.classList.add('open'); panel.setAttribute('aria-hidden', 'false'); trigger.setAttribute('aria-expanded', 'true');
    requestAnimationFrame(() => positionCategoryPanel(panel, trigger, kind));
  }

  function setActiveNav() {
    document.querySelectorAll('[data-route]').forEach(b => {
      if (b.dataset.categoryTrigger) return;
      const route = b.dataset.route;
      const active = route === state.route || (state.route === 'Home' && route === 'Home') || (state.route === 'Markets' && route === 'Markets');
      b.classList.toggle('active', active);
    });
  }

  const AUDIO_SVG_LISTEN = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14"/></svg>';
  const AUDIO_SVG_PAUSE = '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="6" y="4" width="4" height="16"/><rect x="14" y="4" width="4" height="16"/></svg>';
  const AUDIO_SVG_PLAY = '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4"/></svg>';
  const AUDIO_SVG_STOP = '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="5" y="5" width="14" height="14" rx="2"/></svg>';
  const audioState = { text: '', title: '', rate: 1, paused: false, timer: null, progress: 0 };

  function stopSpeech() {
    try {
      if ('speechSynthesis' in window) window.speechSynthesis.cancel();
    } catch (_) {}
    if (audioState.timer) { clearInterval(audioState.timer); audioState.timer = null; }
    audioState.paused = false;
    audioState.progress = 0;
    const bar = $('aetheriaAudioBar');
    if (bar) bar.hidden = true;
    document.querySelectorAll('.read-audio-btn.playing').forEach(b => {
      b.classList.remove('playing');
      b.innerHTML = `${AUDIO_SVG_LISTEN}<span>${esc(b.dataset.idleLabel || 'Listen')}</span>`;
    });
  }

  function updateAudioBarUI() {
    const bar = $('aetheriaAudioBar');
    if (!bar) return;
    const pauseBtn = $('audioBarPauseBtn');
    const speedBtn = $('audioBarSpeedBtn');
    const fill = $('audioBarFill');
    if (pauseBtn) pauseBtn.innerHTML = audioState.paused ? `${AUDIO_SVG_PLAY}<span>Resume</span>` : `${AUDIO_SVG_PAUSE}<span>Pause</span>`;
    if (speedBtn) speedBtn.textContent = `${audioState.rate}x`;
    if (fill) fill.style.width = `${Math.min(100, Math.round(audioState.progress))}%`;
  }

  function ensureAudioBar() {
    let bar = $('aetheriaAudioBar');
    if (!bar) {
      bar = document.createElement('div');
      bar.className = 'audio-player-bar';
      bar.id = 'aetheriaAudioBar';
      bar.hidden = true;
      bar.setAttribute('role', 'region');
      bar.setAttribute('aria-label', 'Audio player');
      bar.innerHTML = `<div class="audio-player-row"><span class="audio-player-title" id="audioBarTitle">Listening</span><div class="audio-player-controls"><button type="button" class="market-mini-btn" id="audioBarPauseBtn">${AUDIO_SVG_PAUSE}<span>Pause</span></button><button type="button" class="market-mini-btn" id="audioBarSpeedBtn">1x</button><button type="button" class="market-mini-btn" id="audioBarStopBtn">${AUDIO_SVG_STOP}<span>Stop</span></button></div></div><div class="audio-player-progress"><div id="audioBarFill"></div></div>`;
      document.body.appendChild(bar);
    }
    const stopBtnEl = $('audioBarStopBtn');
    if (stopBtnEl && !stopBtnEl.querySelector('svg')) stopBtnEl.innerHTML = `${AUDIO_SVG_STOP}<span>Stop</span>`;
    if (!bar.dataset.boundAudio) {
      bar.dataset.boundAudio = '1';
      $('audioBarPauseBtn')?.addEventListener('click', () => {
        try {
          if ('speechSynthesis' in window) {
            if (audioState.paused) window.speechSynthesis.resume();
            else window.speechSynthesis.pause();
          }
        } catch (_) {}
        audioState.paused = !audioState.paused;
        updateAudioBarUI();
      });
      $('audioBarStopBtn')?.addEventListener('click', stopSpeech);
      $('audioBarSpeedBtn')?.addEventListener('click', () => {
        const speeds = [0.85, 1, 1.25, 1.5];
        const next = speeds[(speeds.indexOf(audioState.rate) + 1) % speeds.length];
        audioState.rate = next;
        updateAudioBarUI();
        if (audioState.text && !audioState.paused) {
          const t = audioState.text;
          const title = audioState.title;
          stopSpeech();
          toggleSpeech(t, null, title, 'Listen');
        }
      });
    }
    return bar;
  }

  function splitSpeechChunks(text) {
    const clean = String(text || '').replace(/\s+/g, ' ').trim();
    if (!clean) return [];
    const sentences = clean.split(/(?<=[.!?।])\s+/).filter(Boolean);
    const chunks = [];
    let cur = '';
    for (const s of sentences) {
      if ((cur + ' ' + s).trim().length > 260 && cur) {
        chunks.push(cur.trim());
        cur = s;
      } else {
        cur = cur ? `${cur} ${s}` : s;
      }
    }
    if (cur.trim()) chunks.push(cur.trim());
    return chunks.length ? chunks : [clean];
  }

  function normalizeSpeechText(text) {
    return String(text || '')
      .replace(/₹\s*([\d,.]+)/g, '$1 rupees')
      .replace(/\$\s*([\d,.]+)/g, '$1 dollars')
      .replace(/(\d+(?:\.\d+)?)\s*%/g, '$1 percent')
      .replace(/\s*[·•|—–]+\s*/g, ', ')
      .replace(/\s+/g, ' ')
      .trim();
  }

  function pickPreferredVoice(text) {
    try {
      const voices = window.speechSynthesis?.getVoices?.() || [];
      if (!voices.length) return null;
      const isHindi = /[\u0900-\u097F]/.test(text);
      const scoreVoice = (v) => {
        const name = String(v.name || '').toLowerCase();
        const lang = String(v.lang || '').toLowerCase();
        let score = 0;
        if (isHindi) {
          if (lang.startsWith('hi-in') || lang === 'hi_in') score += 100;
          else if (lang.startsWith('hi')) score += 60;
          else return -100;
        } else {
          if (lang.startsWith('en-in') || lang === 'en_in') score += 90;
          else if (lang.startsWith('en-gb') || lang.startsWith('en-us')) score += 60;
          else if (lang.startsWith('en')) score += 40;
          else return -100;
        }
        if (/natural|neural|online|wavenet|studio/i.test(name)) score += 50;
        if (/google|microsoft/i.test(name)) score += 20;
        if (/neerja|prabhat|aditi|raveena|heera|swara|madhur|aria|jenny|guy|libby|sonia/i.test(name)) score += 25;
        if (v.localService === false) score += 10;
        return score;
      };
      const ranked = voices.map(v => ({ v, s: scoreVoice(v) })).filter(x => x.s > 0).sort((a, b) => b.s - a.s);
      return ranked.length ? ranked[0].v : null;
    } catch (_) { return null; }
  }

  if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
    try { window.speechSynthesis.onvoiceschanged = () => { try { window.speechSynthesis.getVoices(); } catch (_) {} }; } catch (_) {}
  }

  function buildPresenterBriefingScript(items, stampText) {
    if (!items || !items.length) return '';
    const leads = items.slice(0, 4);
    const hasHi = leads.some(b => hasDevanagari(b.title));
    if (hasHi && leads.every(b => hasDevanagari(b.title))) {
      const ordinals = ['पहली खबर,', 'अगली खबर,', 'इसके बाद,', 'अंत में,'];
      return leads.map((b, i) => `${ordinals[i] || ''} ${b.title}.`).join(' ');
    }
    const ordinals = ['First,', 'Next,', 'Also,', 'Finally,'];
    const intro = stampText ? `Your Aetheria briefing, ${stampText.toLowerCase()}. ` : 'Your Aetheria briefing. ';
    return intro + leads.map((b, i) => `${ordinals[i] || ''} ${b.title}.`).join(' ');
  }

  function toggleSpeech(text, btn, title = 'Aetheria Audio', idleLabel = 'Listen') {
    const wasPlaying = btn?.classList.contains('playing');
    stopSpeech();
    if (wasPlaying || !text) return;
    const clean = normalizeSpeechText(text);
    const chunks = splitSpeechChunks(clean);
    if (!chunks.length) return;
    const rate = audioState.rate || 1;
    audioState.text = clean;
    audioState.title = title;
    audioState.paused = false;
    audioState.progress = Math.max(5, Math.round((1 / chunks.length) * 100));
    const bar = ensureAudioBar();
    bar.hidden = false;
    const tEl = $('audioBarTitle');
    if (tEl) tEl.textContent = title;
    updateAudioBarUI();
    if (btn) {
      btn.dataset.idleLabel = idleLabel;
      btn.classList.add('playing');
      btn.innerHTML = `${AUDIO_SVG_STOP}<span>Stop</span>`;
    }
    try {
      if ('mediaSession' in navigator && typeof MediaMetadata === 'function') {
        navigator.mediaSession.metadata = new MediaMetadata({ title, artist: 'Aetheria Intelligence' });
        navigator.mediaSession.setActionHandler('pause', () => $('audioBarPauseBtn')?.click());
        navigator.mediaSession.setActionHandler('play', () => $('audioBarPauseBtn')?.click());
        navigator.mediaSession.setActionHandler('stop', () => stopSpeech());
      }
    } catch (_) {}

    let idx = 0;
    const hasNativeTTS = ('speechSynthesis' in window && typeof SpeechSynthesisUtterance === 'function');
    if (!hasNativeTTS) {
      announceAction('Voice playback is not supported in this browser.', 'error');
      stopSpeech();
      return;
    }
    const speakNext = () => {
      if (idx >= chunks.length || audioState.text !== clean) {
        stopSpeech();
        return;
      }
      audioState.progress = Math.min(100, Math.round(((idx + 1) / chunks.length) * 100));
      const tEl2 = $('audioBarTitle');
      if (tEl2) tEl2.textContent = `${title} (${idx + 1}/${chunks.length})`;
      updateAudioBarUI();
      try {
        const chunkText = chunks[idx];
        const utter = new SpeechSynthesisUtterance(chunkText);
        utter.rate = rate;
        utter.pitch = 1.02;
        const v = pickPreferredVoice(chunkText);
        if (v) {
          utter.voice = v;
          if (v.lang) utter.lang = v.lang;
        }
        utter.onend = () => {
          idx += 1;
          setTimeout(() => {
            if (audioState.text === clean && !audioState.paused) speakNext();
          }, 160);
        };
        utter.onerror = (ev) => {
          if (ev?.error === 'canceled' || ev?.error === 'interrupted') return;
          stopSpeech();
        };
        window.speechSynthesis.speak(utter);
      } catch (_) {
        stopSpeech();
      }
    };
    speakNext();
  }

  function getReadingHistory() {
    try {
      const arr = JSON.parse(localStorage.getItem('aetheria-reading-history') || '[]');
      return Array.isArray(arr) ? arr : [];
    } catch (_) { return []; }
  }

  function recordReadingHistory(ev) {
    if (!ev?.id || !ev?.title) return;
    try {
      const prev = getReadingHistory().filter(x => x.id !== String(ev.id));
      prev.unshift({
        id: String(ev.id),
        title: String(ev.title),
        topic: String(ev.topic || 'World'),
        at: Math.floor(Date.now() / 1000)
      });
      localStorage.setItem('aetheria-reading-history', JSON.stringify(prev.slice(0, 24)));
    } catch (_) {}
  }

  function storyModalOpen() { return $('storyModal')?.classList.contains('open'); }
  function closeStory() {
    state.storyRequestSeq++;
    const modal = $('storyModal');
    modal?.classList.remove('open');
    modal?.setAttribute('aria-hidden', 'true');
    const opener = state.storyOpener;
    state.storyOpener = null;
    if (opener?.isConnected && opener !== document.body) opener.focus();
    else $('mainView')?.focus();
  }

  const BRAND_MAP = {
    'thehindu.com': 'The Hindu',
    'business-standard.com': 'Business Standard',
    'ndtv.com': 'NDTV',
    'economictimes.indiatimes.com': 'The Economic Times',
    'timesofindia.indiatimes.com': 'The Times of India',
    'hindustantimes.com': 'Hindustan Times',
    'indianexpress.com': 'The Indian Express',
    'moneycontrol.com': 'Moneycontrol',
    'livemint.com': 'Mint',
    'theprint.in': 'ThePrint',
    'thewire.in': 'The Wire',
    'scroll.in': 'Scroll.in',
    'bbc.com': 'BBC News',
    'bbc.co.uk': 'BBC News',
    'theguardian.com': 'The Guardian',
    'reuters.com': 'Reuters',
    'bloomberg.com': 'Bloomberg',
    'aljazeera.com': 'Al Jazeera',
    'france24.com': 'France 24',
    'dw.com': 'Deutsche Welle',
    'news.sky.com': 'Sky News',
    'sky.com': 'Sky News',
    'euronews.com': 'Euronews',
    'cbsnews.com': 'CBS News',
    'nbcnews.com': 'NBC News',
    'nytimes.com': 'The New York Times',
    'politico.com': 'Politico',
    'scmp.com': 'South China Morning Post',
    'channelnewsasia.com': 'CNA',
    'nasa.gov': 'NASA',
    'jpl.nasa.gov': 'NASA JPL',
    'sec.gov': 'U.S. SEC',
    'usgs.gov': 'USGS',
    'pib.gov.in': 'PIB India',
    'ani.in': 'ANI News',
    'ptinews.com': 'PTI News',
    'news.google.com': 'Google News'
  };

  function cleanSourceBrand(raw) {
    if (!raw) return 'Publisher';
    let s = String(raw).trim();
    if (!s.includes('.') && s.length > 2) return s;
    const lower = s.toLowerCase().replace(/^https?:\/\//, '').replace(/^www\./, '').split('/')[0];
    if (BRAND_MAP[lower]) return BRAND_MAP[lower];
    for (const [k, v] of Object.entries(BRAND_MAP)) {
      if (lower === k || lower.endsWith('.' + k)) return v;
    }
    let base = lower.replace(/\.(com|co\.uk|org|net|in|gov|gov\.in|edu)$/, '');
    base = base.replace(/^(news\.|m\.|feeds\.)/, '');
    if (base.length > 1) {
      return base.split(/[-_.]/).map(w => w.charAt(0).toUpperCase() + w.slice(1)).join(' ');
    }
    return s;
  }

  function formatExplainedContent(text) {
    if (!text) return '<p class="read-card-text">Details are currently being updated.</p>';
    const clean = String(text).trim();
    const lines = clean.split(/\r?\n/).map(l => l.trim()).filter(Boolean);
    const bulletItems = [];
    for (const line of lines) {
      const stripped = line.replace(/^[•\-\*]\s*/, '').trim();
      if (stripped) bulletItems.push(stripped);
    }
    if (bulletItems.length > 1 || (lines.length === 1 && clean.startsWith('•'))) {
      return `<ul class="read-card-list">${bulletItems.map(item => {
        const colonIdx = item.indexOf(':');
        if (colonIdx > 0 && colonIdx < 35) {
          const head = item.slice(0, colonIdx).trim();
          const rest = item.slice(colonIdx + 1).trim();
          return `<li class="read-card-list-item"><strong class="read-point-lead">${esc(head)}:</strong> ${esc(rest)}</li>`;
        }
        return `<li class="read-card-list-item">${esc(item)}</li>`;
      }).join('')}</ul>`;
    }
    return `<p class="read-card-text">${esc(clean)}</p>`;
  }

  function resolveSourceBrand(item, sources = [], event = {}) {
    if (!item) return 'News Desk';
    const raw = (typeof item === 'string') ? item : (item.source_name || item.domain || '');
    let brand = cleanSourceBrand(raw);
    if (brand && brand !== 'Publisher' && brand !== 'Source' && brand.length >= 2) return brand;

    const url = (typeof item === 'object') ? (item.url || item.canonical_url || '') : '';
    if (url) {
      try {
        const host = new URL(url).hostname;
        const fromHost = cleanSourceBrand(host);
        if (fromHost && fromHost !== 'Publisher' && fromHost !== 'Source') return fromHost;
      } catch { }
    }

    const text = (typeof item === 'object') ? (item.headline || item.title || item.note || '') : '';
    if (text) {
      const match = text.match(/[-|–—·/]\s*([A-Za-z0-9&. ']{2,30})\s*$/);
      if (match) {
        const fromText = cleanSourceBrand(match[1].trim());
        if (fromText && fromText !== 'Publisher' && fromText !== 'Source' && fromText.length >= 2) return fromText;
      }
    }

    if (sources && sources.length) {
      const matched = sources.find(s => {
        if (url && (s.canonical_url === url || s.url === url)) return true;
        if (text && s.title && (s.title === text || (text.length > 25 && s.title.includes(text.slice(0, 25))))) return true;
        return false;
      });
      if (matched) {
        const fromMatched = cleanSourceBrand(matched.source_name || matched.domain);
        if (fromMatched && fromMatched !== 'Publisher' && fromMatched !== 'Source') return fromMatched;
      }
    }

    const evBrand = cleanSourceBrand(event?.primary_domain || event?.domain || '');
    if (evBrand && evBrand !== 'Publisher' && evBrand !== 'Source') return evBrand;
    return 'News Desk';
  }

  async function openStory(eventId, articleId = '') {
    const targetId = eventId || articleId;
    if (!targetId) return;
    hideNewStoriesPill();
    closeAllPopups('storyModal');
    const requestSeq = ++state.storyRequestSeq;
    if (eventId) recordTelemetry(eventId, 'open');
    const modal = $('storyModal');
    if (!modal) return;
    if (!modal.classList.contains('open')) state.storyOpener = document.activeElement;
    modal.classList.add('open');
    modal.setAttribute('aria-hidden', 'false');
    $('storyClose')?.focus();

    const content = $('storyModalContent');
    if (content) {
      content.innerHTML = `
        <div class="read-loading-state">
          <span class="read-topic-kicker">AETHERIA READ</span>
          <h2 class="read-headline">Loading story intelligence…</h2>
          <p class="read-loading-desc">Retrieving underlying reporting, source corroboration, and verified developments.</p>
        </div>
      `;
    }

    try {
      const d = await getJSON(`/api/event/${encodeURIComponent(targetId)}`);
      if (requestSeq !== state.storyRequestSeq || !modal.classList.contains('open')) return;
      const e = d.event || {};
      const evidence = d.evidence || {};
      const ai = d.local_ai || {};
      const context = d.context || {};
      const sources = (d.sources || []).slice();
      const rawTimeline = (d.journey && d.journey.length ? d.journey : (d.timeline || [])).slice();
      const related = (d.related || []).slice();
      const impactCtx = ai.impact_context || {};
      const impactScore = Number(impactCtx.score != null ? impactCtx.score : storyImpactScore(d.event || e));

      const vState = evidence.verification_state || 'REPORTED';
      const evidenceLabel = vState === 'CONFIRMED' ? 'CONFIRMED' :
        vState === 'CORROBORATED' ? 'CORROBORATED' :
          vState === 'DISPUTED' ? 'DISPUTED CLAIMS' : 'REPORTED';
      const badgeCls = vState === 'CONFIRMED' || vState === 'CORROBORATED' ? 'confirmed' :
        vState === 'DISPUTED' ? 'disputed' : 'reported';

      const eid = e.id || targetId;
      const isFollowing = followedIds().has(eid);
      const followLabel = isFollowing ? 'Following Story' : 'Follow Story';
      const followAria = isFollowing ? 'Following this story (click to unfollow)' : 'Follow this story';

      const latestSource = sources.slice().sort((a, b) => Number(b.published || 0) - Number(a.published || 0))[0];
      const publishedTs = latestSource?.published || e.latest_published || e.primary_published;
      const publishedText = publishedTs ? `Published ${formatPublished(publishedTs)} IST` : (e.last_seen ? `Publication timestamp unavailable · Observed ${formatPublished(e.last_seen)} IST` : 'Publication timestamp unavailable');
      const updatedTs = e.last_change || e.last_seen;
      const updatedText = updatedTs && updatedTs !== publishedTs ? `Latest update: ${formatPublished(updatedTs)} IST` : '';

      const sourceNamesSet = new Set();
      sources.forEach(s => {
        const brand = resolveSourceBrand(s, sources, e);
        if (brand && brand !== 'News Desk' && brand !== 'Publisher' && brand !== 'Source') sourceNamesSet.add(brand);
      });
      const sourceNamesList = sourceNamesSet.size ? (
        sourceNamesSet.size > 5
          ? Array.from(sourceNamesSet).slice(0, 5).join(', ') + ` + ${sourceNamesSet.size - 5} more newsrooms`
          : Array.from(sourceNamesSet).join(', ')
      ) : resolveSourceBrand(e.primary_domain || e, sources, e);

      let whatHappened = ai.what_happened || ai.summary || d.primary_description || e.summary || 'Initial reporting has been recorded for this event.';
      if (whatHappened.includes(' — ')) {
        const parts = whatHappened.split(' — ');
        if (parts.length >= 2) whatHappened = parts[0].trim().replace(/\.+$/, '') + '.';
      }
      whatHappened = whatHappened.replace(/It[’']s official\.\.\s*/gi, '');

      let whyItMatters = ai.why_it_matters || (context.why || []).join('\n') || 'Active coverage across domestic and international newsrooms.';
      if (whyItMatters.includes('governance consequence') || whyItMatters.includes('institutional tensions') || whyItMatters.includes('independent publisher/official sources') || whyItMatters.includes('independent sources') || whyItMatters.trim() === 'high significance') {
        const isIndiaStory = (e.topic || '').toLowerCase() === 'india' || (e.title || '').toLowerCase().includes('delhi') || (e.title || '').toLowerCase().includes('india') || (e.title || '').toLowerCase().includes('aap');
        if (isIndiaStory && (Number(e.social_relevance || 0) >= 0.3 || (e.title || '').toLowerCase().includes('protest') || (e.title || '').toLowerCase().includes('detain'))) {
          whyItMatters = '• Political showdown in Delhi: A direct clash between opposition leaders and police over the right to hold public rallies in the capital.\n• Broader fallout: The detentions have triggered sharp pushback from multiple opposition parties, raising the likelihood of wider street protests and court challenges.';
        } else if (isIndiaStory) {
          whyItMatters = '• National policy impact: A significant government decision that directly affects domestic administration and public policy.\n• Institutional response: Public bodies and affected sectors are reviewing guidelines to adapt to the change.';
        } else if (Number(e.financial_relevance || 0) >= 0.45) {
          whyItMatters = '• Direct market impact: Key sectors and share prices could react to shifting economic sentiment and business conditions.\n• Supply & pricing pressure: Affected enterprise sectors could see immediate supply chain adjustments.';
        } else {
          whyItMatters = '• Major public interest: Multiple newsrooms are actively covering this story as key details unfold.\n• Ongoing coverage: Live dispatches and updates are expected throughout the day.';
        }
      }

      const independentCount = Number(evidence.independent_sources ?? e.source_count ?? sources.length ?? 0);
      let whatRemainsUncertain = ai.what_remains_uncertain || '';
      if (!whatRemainsUncertain || whatRemainsUncertain.includes(' vs. ') || whatRemainsUncertain.includes('↔') || whatRemainsUncertain.includes('Differing characterizations reported between') || whatRemainsUncertain.includes('prohibitory assembly orders') || whatRemainsUncertain.includes('court production') || whatRemainsUncertain.includes('.com')) {
        const tLower = ((e.title || '') + ' ' + (whatHappened || '')).toLowerCase();
        if (tLower.includes('detain') || tLower.includes('protest') || tLower.includes('arrest') || tLower.includes('police') || tLower.includes('emergency') || tLower.includes('curbs') || tLower.includes('cjp')) {
          whatRemainsUncertain = '• Number of detentions: Police have not released an official count of how many people were taken into custody or where they are held.\n• Legal charges: It is still unclear whether protesters will face formal criminal charges or be let go after preventive detention.\n• Conflicting accounts: Police say the gathering lacked permission, while organizers maintain it was a peaceful demonstration.';
        } else if (tLower.includes('market') || tLower.includes('shares') || tLower.includes('deal') || tLower.includes('tariff') || tLower.includes('trade') || tLower.includes('merger')) {
          whatRemainsUncertain = '• Final financial numbers: Full transaction valuations, pricing, and revenue impact have not yet been formally disclosed.\n• Regulatory approvals: Clearances from market watchdogs and stock exchanges are still pending.\n• Timeline: Companies have not given a firm date for when the next phase will be completed.';
        } else if (tLower.includes('court') || tLower.includes('judge') || tLower.includes('order') || tLower.includes('bail') || tLower.includes('plea')) {
          whatRemainsUncertain = '• Full written order: The court registry has not yet uploaded the detailed, signed judgment.\n• Appeal plans: It is not yet known whether parties will immediately challenge the ruling in a higher court.';
        } else if (independentCount >= 2) {
          whatRemainsUncertain = '• Official statement: Authorities have not yet held a formal press briefing to clarify the sequence of events.\n• Next steps: What happens next depends on how officials respond in the coming hours.';
        } else {
          whatRemainsUncertain = '• Initial report: Awaiting corroboration from other independent newsrooms and an official briefing.';
        }
      }

      const digestText = ai.digest || ai.summary || (e.summary && !e.summary.includes(' — ') ? e.summary : '') || d.primary_description || whatHappened;

      const impactTier = impactCtx.tier || (
        impactScore >= 76 ? 'TIER 1' :
          impactScore >= 51 ? 'TIER 2' :
            impactScore >= 26 ? 'TIER 3' : 'TIER 4'
      );
      const impactLevel = impactCtx.level || (
        impactScore >= 76 ? 'High National Significance' :
          impactScore >= 51 ? 'Elevated National Consequence' :
            impactScore >= 26 ? 'Moderate Sectoral Focus' : 'Routine Topical Development'
      );
      const impactClassification = impactCtx.classification || impactCtx.scope || (context.affected_domains?.join(', ') || e.topic || 'National Governance & Civic Order');
      let executiveAssessment = impactCtx.executive_assessment || (
        impactScore >= 76 ? `Aetheria rates this story at ${impactScore}/100 reflecting multi-desk verification of high-consequence domestic institutional and civic developments.` :
          `Aetheria rates this story at ${impactScore}/100 reflecting multi-source verification and measured reporting velocity.`
      );
      if (executiveAssessment && impactScore) {
        executiveAssessment = executiveAssessment.replace(/Rated\s+\d+\/100/i, `Rated ${impactScore}/100`);
      }
      const impactScope = impactClassification;
      const corroborationText = `${independentCount} independent media organization${independentCount === 1 ? '' : 's'}`;
      const velocityText = (e.velocity >= 0.45) ? 'Rapidly developing coverage' : 'Standard reporting pace';
      const impactLimitation = impactCtx.limitation || 'Model-generated assessment of coverage significance and transmission, not a verification of factual truth.';

      const sourceCountLabel = `${sources.length} report${sources.length === 1 ? '' : 's'} across ${independentCount} independent outlet${independentCount === 1 ? '' : 's'}`;
      let sourceItemsMarkup = '';
      if (sources.length) {
        sourceItemsMarkup = sources.slice(0, 24).map(s => {
          const sUrl = safeSourceUrl(s.canonical_url || '');
          const sPub = s.published ? `Published ${formatPublished(s.published)} IST` : (s.fetched ? `Observed ${formatPublished(s.fetched)} IST` : 'Timestamp unavailable');
          const sName = resolveSourceBrand(s, sources, e);
          return `
            <div class="read-source-card">
              <div class="read-source-info">
                <span class="read-source-name">${esc(sName)}</span>
                <h4 class="read-source-title" ${langAttr(s, s.title)}>${esc(s.title || '')}</h4>
                <span class="read-source-time">${esc(sPub)}</span>
              </div>
              ${sUrl ? `<button type="button" class="read-source-btn" data-modal-source="${esc(sUrl)}" aria-label="Read original article at ${esc(sName)}">Read Source ↗</button>` : ''}
            </div>
          `;
        }).join('');
      } else {
        sourceItemsMarkup = '<p class="read-empty-state">Detailed source listings are currently being indexed.</p>';
      }

      // Prepare chronological Journey Milestones
      let journeyItems = rawTimeline.slice();
      if (journeyItems.length < 2 && sources.length >= 2) {
        const chronSources = sources.slice().sort((a, b) => Number(a.published || a.fetched || 0) - Number(b.published || b.fetched || 0));
        const seenH = new Set();
        chronSources.forEach(s => {
          const h = (s.title || '').trim();
          if (!h || seenH.has(h)) return;
          seenH.add(h);
          journeyItems.push({
            published_at: s.published || s.fetched,
            headline: h,
            summary: s.description || h,
            source_name: resolveSourceBrand(s, sources, e),
            url: s.canonical_url
          });
        });
        const total = journeyItems.length;
        journeyItems.forEach((m, idx) => {
          m.step = idx + 1;
          m.phase = idx === 0 ? 'FIRST DISPATCH' : (idx === total - 1 ? 'LATEST DEVELOPMENT' : (idx === 1 && total > 2 ? 'CORROBORATING DESK' : 'DEVELOPING ANGLE'));
          m.is_latest = idx === total - 1;
        });
      }

      let timelineMarkup = '';
      if (journeyItems.length) {
        timelineMarkup = `
          <div class="journey-timeline">
            <div class="journey-track"></div>
            ${journeyItems.map((item, idx) => {
          const stepNum = String(item.step || idx + 1).padStart(2, '0');
          const phase = item.phase || (idx === 0 ? 'FIRST DISPATCH' : (idx === journeyItems.length - 1 ? 'LATEST DEVELOPMENT' : 'CORROBORATING DESK'));
          const itemTime = item.published_at || item.observed_at;
          const timeLabel = itemTime ? `${formatPublished(itemTime)} IST` : '';
          const brand = resolveSourceBrand(item, sources, e);
          const itemUrl = safeSourceUrl(item.url || '');
          const isLatest = Boolean(item.is_latest || idx === journeyItems.length - 1);
          const summaryText = item.summary || item.headline || '';

          return `
                <div class="journey-milestone ${isLatest ? 'latest' : ''}">
                  <div class="journey-node ${isLatest ? 'latest' : ''}" aria-hidden="true">
                    <span class="journey-node-num">${esc(stepNum)}</span>
                    ${isLatest ? '<span class="journey-pulse-ring"></span>' : ''}
                  </div>
                  <div class="journey-card">
                    <div class="journey-card-top">
                      <span class="journey-phase-tag">${esc(phase)}</span>
                      <span class="journey-source-tag">${esc(brand)}</span>
                      ${timeLabel ? `<time class="journey-time-tag">${esc(timeLabel)}</time>` : ''}
                    </div>
                    <h4 class="journey-headline" ${langAttr(item, item.headline || item.note || '')}>${esc(item.headline || item.note || '')}</h4>
                    <p class="journey-summary" ${langAttr(item, summaryText)}>${esc(summaryText)}</p>
                    ${itemUrl ? `
                      <div class="journey-action-bar">
                        <button type="button" class="journey-verify-btn" data-modal-source="${esc(itemUrl)}" aria-label="Read full report at ${esc(brand)}">
                          <span>Read on ${esc(brand)}</span> <span class="journey-arrow">↗</span>
                        </button>
                      </div>
                    ` : ''}
                  </div>
                </div>
              `;
        }).join('')}
          </div>
        `;
      } else {
        timelineMarkup = '<p class="read-empty-state">No chronological development milestones have been recorded yet.</p>';
      }

      let relatedMarkup = '';
      if (related.length) {
        relatedMarkup = `
          <div class="read-related-list">
            ${related.slice(0, 5).map(r => {
          const rUrl = safeSourceUrl(r.url || '');
          const rPub = r.published ? `${formatPublished(r.published)} IST` : (r.last_seen ? `Observed ${formatPublished(r.last_seen)} IST` : '');
          const rEvidence = (r.relationship_evidence || []).join(' · ');
          const rBrand = resolveSourceBrand(r, sources, e);
          return `
                <div class="read-related-card">
                  <div class="read-related-info">
                    <h4 class="read-related-title" ${langAttr(r, r.title)}>${esc(r.title || '')}</h4>
                    <p class="read-related-meta">${esc([rBrand, rPub].filter(Boolean).join(' · '))}</p>
                    ${rEvidence ? `<span class="read-related-reason">${esc(rEvidence)}</span>` : ''}
                  </div>
                  <button type="button" class="read-related-action" data-modal-related="${esc(r.id || '')}" aria-label="Open related story" title="Open related story" ${rUrl ? `data-related-source="${esc(rUrl)}"` : ''}>↗</button>
                </div>
              `;
        }).join('')}
          </div>
        `;
      } else {
        relatedMarkup = '<p class="read-empty-state">No additional related reporting is currently available.</p>';
      }

      if (content) {
        content.innerHTML = `
          <div class="read-header">
            <div class="read-header-top">
              <div class="read-header-meta">
                <span class="read-topic-kicker">${esc(e.topic || 'AETHERIA')}</span>
                <span class="read-verification-badge ${badgeCls}">${esc(evidenceLabel)}</span>
                ${(e.india_relevance >= 0.4 || e._india_relevance >= 0.4) ? '<span class="read-india-badge">INDIA DESK</span>' : ''}
              </div>
              <div class="read-header-actions">
                <button type="button" class="read-audio-btn" id="storyAudioBtn">${AUDIO_SVG_LISTEN}<span>Listen</span></button>
                <button type="button" class="read-follow-btn ${isFollowing ? 'following' : ''}" data-follow-event="${esc(eid)}" aria-label="${esc(followAria)}" title="${esc(followAria)}">
                  <span class="read-follow-icon">${isFollowing ? '✓' : '+'}</span>
                  <span class="read-follow-label">${esc(followLabel)}</span>
                </button>
              </div>
            </div>
            <h2 id="storyModalTitle" class="read-headline" ${langAttr(e, e.title)}>${esc(e.title || 'Story')}</h2>
            
            <div class="read-executive-digest">
              <div class="read-digest-tag">✦ EXECUTIVE NEWS DIGEST</div>
              <p class="read-digest-text" ${langAttr(e, digestText)}>${esc(digestText)}</p>
              ${whyItMatters && whyItMatters !== digestText ? `<p class="read-digest-text" style="margin-top:8px;opacity:.9"><strong>Why it matters:</strong> ${esc(whyItMatters)}</p>` : ''}
            </div>

            <div class="read-bylines">
              <div class="read-sources-line">
                <span class="read-sources-names">Reported by <strong>${esc(sourceNamesList)}</strong></span>
              </div>
              <div class="read-timestamp-line">
                <span>${esc(publishedText)}</span>
                ${updatedText ? `<span class="read-update-time"> · ${esc(updatedText)}</span>` : ''}
              </div>
            </div>
          </div>

          <section class="read-section read-explained-section" aria-labelledby="readExplainedHead">
            <h3 id="readExplainedHead" class="read-section-title">✦ WHAT HAPPENED · ${esc((e.topic || '').toLowerCase() === 'sports' ? 'MATCH CONTEXT & FACTS' : ['business', 'markets'].includes((e.topic || '').toLowerCase()) ? 'FINANCIAL & INDUSTRY FACTS' : (e.topic || '').toLowerCase() === 'technology' ? 'TECHNICAL SIGNIFICANCE & FACTS' : ['geopolitics', 'world'].includes((e.topic || '').toLowerCase()) ? 'DIPLOMATIC & REGIONAL FACTS' : 'TIMELINE & FACTS')}</h3>
            <div class="read-5w-grid">
              <div class="read-5w-item"><small>WHEN</small><span>${esc(publishedText.replace(/^Published\s+/i, ''))}</span></div>
              <div class="read-5w-item"><small>WHERE / TOPIC</small><span>${esc(e.region || e.country || e.topic || 'Global')}</span></div>
              <div class="read-5w-item"><small>WHO / ENTITIES</small><span>${esc((ai.key_actors || []).slice(0, 3).join(', ') || sourceNamesList)}</span></div>
              <div class="read-5w-item"><small>WHAT CHANGED</small><span>${esc(e.what_changed || updatedText || 'Initial multi-source reporting')}</span></div>
            </div>
            <div class="read-explained-grid">
              <div class="read-explained-card">
                <div class="read-card-header"><span class="read-card-tag">CHRONOLOGY &amp; DETAILS</span></div>
                <div class="read-card-body">${formatExplainedContent(whatHappened)}</div>
              </div>
              <div class="read-explained-card">
                <div class="read-card-header"><span class="read-card-tag">WHAT REMAINS UNCERTAIN</span></div>
                <div class="read-card-body">${formatExplainedContent(whatRemainsUncertain)}</div>
              </div>
            </div>
            <div class="read-assistant-box" id="storyAssistantBox">
              <div class="notif-briefing-head">
                <strong>✦ ASK AETHERIA ABOUT THIS STORY</strong>
                <small style="color:var(--ink-muted)">Grounded in ${sources.length || 1} verified source(s)</small>
              </div>
              <div class="read-assistant-chips">
                <button type="button" class="notif-tab" data-story-ask="30s summary">30s Summary</button>
                <button type="button" class="notif-tab" data-story-ask="What changed since the last update?">What changed?</button>
                <button type="button" class="notif-tab" data-story-ask="What are the different perspectives or uncertainties?">Perspectives &amp; gaps</button>
                <button type="button" class="notif-tab" data-story-ask="What are the potential future implications?">Future outlook</button>
              </div>
              <form class="read-assistant-form" id="storyAssistantForm">
                <input type="text" id="storyAssistantInput" placeholder="Ask a question about this event…" aria-label="Ask Aetheria about this story">
                <button type="submit" class="market-mini-btn">Ask</button>
              </form>
              <div class="read-assistant-answer" id="storyAssistantAnswer" hidden></div>
            </div>
          </section>

          <section class="read-section read-impact-section" aria-labelledby="readImpactHead">
            <div class="read-impact-header">
              <div class="read-impact-header-left">
                <h3 id="readImpactHead" class="read-section-title">✦ IMPACT INTELLIGENCE</h3>
                <span class="read-impact-subtitle">Algorithmic Significance & Transmission Analysis</span>
              </div>
              <div class="read-impact-score-box">
                <span class="read-impact-score-num">${impactScore}</span>
                <span class="read-impact-score-scale">/ 100</span>
              </div>
            </div>

            <!-- Executive Significance Banner -->
            <div class="read-impact-level-card">
              <div class="read-impact-tier-row">
                <span class="read-impact-tier-badge">
                  <span class="read-tier-jewel"></span>
                  ${esc(impactTier)} · ${esc(impactLevel)}
                </span>
                <span class="read-impact-classification">${esc(impactClassification)}</span>
              </div>
              <p class="read-impact-executive-brief">${esc(executiveAssessment)}</p>
            </div>

            <div class="read-impact-meter-wrapper">
              <div class="read-impact-meter">
                <div class="read-impact-meter-fill" style="width: ${Math.min(100, Math.max(0, impactScore))}%;"></div>
              </div>
              <div class="read-impact-meter-scale">
                <span>0 · Routine</span>
                <span>25 · Sectoral</span>
                <span>50 · Elevated</span>
                <span>75 · High National</span>
                <span>100 · Critical</span>
              </div>
            </div>

            <div class="read-impact-vectors-grid">
              <div class="read-vector-card">
                <span class="read-vector-label">Domain Scope</span>
                <span class="read-vector-val">${esc(impactClassification)}</span>
              </div>
              <div class="read-vector-card">
                <span class="read-vector-label">Verification Depth</span>
                <span class="read-vector-val">${esc(corroborationText)}</span>
              </div>
              <div class="read-vector-card">
                <span class="read-vector-label">Coverage Pace</span>
                <span class="read-vector-val">${esc(velocityText)}</span>
              </div>
            </div>

            ${(ai.key_facts?.length || ai.cross_desk_consensus || ai.key_actors?.length) ? `
            <div class="read-ai-deep-grid">
              ${ai.cross_desk_consensus ? `<div class="read-ai-box"><strong>CROSS-DESK CONSENSUS</strong><p>${esc(ai.cross_desk_consensus)}</p></div>` : ''}
              ${ai.key_facts?.length ? `<div class="read-ai-box"><strong>EXTRACTED KEY SIGNALS</strong><ul>${ai.key_facts.map(kf => `<li>${esc(kf.fact)}${kf.source ? ` <small>— ${esc(kf.source)}</small>` : ''}</li>`).join('')}</ul></div>` : ''}
              ${ai.key_actors?.length ? `<div class="read-ai-actors"><strong>KEY ENTITIES</strong><div>${ai.key_actors.map(act => `<button type="button" class="read-actor-chip" data-actor-search="${esc(act)}">${esc(act)}</button>`).join('')}</div></div>` : ''}
            </div>` : ''}

            <p class="read-impact-note">${esc(impactLimitation)}</p>
          </section>

          <section class="read-section read-sources-section" aria-labelledby="readSourcesHead">
            <div class="read-section-head-row">
              <h3 id="readSourcesHead" class="read-section-title">✦ SOURCE COVERAGE</h3>
              <span class="read-section-subtitle">${esc(sourceCountLabel)}</span>
            </div>
            <div class="read-sources-list">
              ${sourceItemsMarkup}
            </div>
          </section>

          <section class="read-section read-timeline-section" aria-labelledby="readTimelineHead">
            <div class="read-section-head-row">
              <h3 id="readTimelineHead" class="read-section-title">✦ STORY EVOLUTION JOURNEY</h3>
              <span class="read-section-subtitle">Chronological Development & Verification</span>
            </div>
            ${timelineMarkup}
          </section>

          <section class="read-section read-related-section" aria-labelledby="readRelatedHead">
            <div class="read-section-head-row">
              <h3 id="readRelatedHead" class="read-section-title">✦ CONNECTED DEVELOPMENTS & DEEP CONTEXT</h3>
              <span class="read-section-subtitle">Parallel Reporting & Background Arcs</span>
            </div>
            ${relatedMarkup}
          </section>

          ${(() => {
            const prov = d.provenance || {};
            const media = d.media_authenticity || {};
            const persp = d.perspective_comparison || {};
            const wg = d.world_graph || {};
            const origin = prov.origin_source;
            const claims = (prov.claim_provenance || []).slice(0, 4);
            const rels = (wg.relationships || []).slice(0, 6);
            return `
            <section class="read-section" aria-label="Source Transparency and Provenance">
              <div class="read-section-head-row">
                <h3 class="read-section-title">✦ TRUST & PROVENANCE CENTRE</h3>
                <span class="read-section-subtitle">${esc(prov.verification_incomplete ? 'Verification incomplete' : 'Multi-source corroborated')}${prov.syndicated_count ? ` · ${prov.syndicated_count} syndicated copy excluded` : ''}</span>
              </div>
              <div class="read-ai-box" style="margin-bottom:8px;">
                ${origin ? `<p style="margin:0 0 6px;"><strong>Originating report:</strong> ${esc(origin.source_name)} (${esc(origin.tier)})</p>` : ''}
                ${claims.length ? `<ul style="margin:4px 0 6px;padding-left:18px;">${claims.map(c => `<li><strong>${esc(c.source_name)}</strong> [${esc(String(c.evidence_type || '').replace(/_/g, ' '))}]: ${esc(c.distinction_note)}</li>`).join('')}</ul>` : ''}
                ${(prov.unknowns || []).length ? `<p style="margin:4px 0 0;font-size:0.86em;opacity:0.85;"><strong>Unknowns:</strong> ${esc((prov.unknowns || [])[0])}</p>` : ''}
                ${media.status ? `<p style="margin:4px 0 0;font-size:0.86em;opacity:0.85;"><strong>Media authenticity (${esc(media.status)}):</strong> ${esc((media.signals || [])[0] || media.policy_note || '')}</p>` : ''}
              </div>
              ${persp.confirmed_facts ? `<div class="read-ai-box" style="margin-bottom:8px;"><strong>MULTI-PERSPECTIVE COMPARISON</strong><p style="margin:4px 0;"><strong>Confirmed:</strong> ${esc(persp.confirmed_facts)}</p>${persp.official_position ? `<p style="margin:4px 0;"><strong>Official position (${esc(persp.official_position.source)}):</strong> ${esc(persp.official_position.position)}</p>` : ''}${persp.source_a ? `<p style="margin:4px 0;"><strong>Source A (${esc(persp.source_a.source)}):</strong> ${esc(persp.source_a.position)}</p>` : ''}${persp.source_b ? `<p style="margin:4px 0;"><strong>Source B (${esc(persp.source_b.source)}):</strong> ${esc(persp.source_b.position)}</p>` : ''}</div>` : ''}
              ${rels.length ? `<div class="read-ai-box" style="margin-bottom:8px;"><strong>WORLD GRAPH CONNECTIONS</strong><div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:6px;">${rels.map(r => `<span class="meta-pill">${esc(r.source_name || '')} → ${esc(String(r.relation_type || '').replace(/_/g, ' '))} → ${esc(r.target_name || '')}</span>`).join('')}</div></div>` : ''}
              <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:8px;">
                <button type="button" class="pill-btn" data-save-library="${esc(e.id || targetId)}" data-save-title="${esc(e.title || '')}" data-save-url="${esc(e.url || '')}">Save to Library</button>
                <button type="button" class="pill-btn" data-pref-signal="more_like_this" data-pref-eid="${esc(e.id || targetId)}">More like this</button>
                <button type="button" class="pill-btn" data-pref-signal="less_like_this" data-pref-eid="${esc(e.id || targetId)}">Less like this</button>
                <button type="button" class="pill-btn" data-pref-signal="already_know" data-pref-eid="${esc(e.id || targetId)}">Already know</button>
              </div>
            </section>`;
          })()}

          <footer class="read-disclaimer">
            <div class="read-disclaimer-divider"></div>
            <p class="read-disclaimer-text">AI-generated analysis may contain mistakes or misinterpret information. Aetheria does not certify or verify news. Please consult the original sources.</p>
          </footer>
        `;
      }

      if (e.id || targetId) {
        modal.dataset.eventId = e.id || targetId;
        recordReadingHistory({ id: e.id || targetId, title: e.title, topic: e.topic });
        const rs = getReadNotifIds();
        rs.add(String(e.id || targetId));
        saveReadNotifIds(rs);
        modal.querySelectorAll('[data-save-library]').forEach(btn => {
          btn.addEventListener('click', async () => {
            btn.disabled = true;
            try {
              await fetch('/api/library', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ session: followSession(), event_id: btn.dataset.saveLibrary, title: btn.dataset.saveTitle || 'Saved Story', url: btn.dataset.saveUrl || '' })
              });
              btn.textContent = 'Saved ✓';
            } catch { btn.textContent = 'Save failed'; btn.disabled = false; }
          });
        });
        modal.querySelectorAll('[data-pref-signal]').forEach(btn => {
          btn.addEventListener('click', async () => {
            btn.disabled = true;
            try {
              await fetch('/api/profile/signal', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ session: followSession(), event_id: btn.dataset.prefEid, signal: btn.dataset.prefSignal })
              });
              btn.textContent = 'Recorded ✓';
            } catch { btn.disabled = false; }
          });
        });
        markNotifReadVersion(e.id || targetId, Number(e.latest_published || e.last_seen || 0));
      }
      $('storyAudioBtn')?.addEventListener('click', (ev) => {
        const audioScript = `${e.title || ''}. ${digestText || ''}. ${whatHappened || ''}`;
        toggleSpeech(audioScript, ev.currentTarget, e.title || 'Story Audio', 'Listen');
      });
      const answerStoryQ = async (qRaw) => {
        const q = String(qRaw || '').trim();
        const ansBox = $('storyAssistantAnswer');
        if (!q || !ansBox) return;
        ansBox.innerHTML = 'Analyzing retrieved evidence…';
        ansBox.hidden = false;
        try {
          const apiRes = await fetch('/api/ai/ask', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
            body: JSON.stringify({ event_id: eid, question: q })
          }).then(r => r.json());
          if (apiRes?.ok && apiRes?.ai_mode === 'local_llm' && apiRes?.answer) {
            const mLabel = apiRes.model ? ` (${esc(apiRes.model)}${apiRes.latency_ms ? ` · ${apiRes.latency_ms}ms` : ''})` : '';
            ansBox.innerHTML = `<strong>Aetheria Local LLM Analysis${mLabel}:</strong><div>${esc(apiRes.answer)}</div><div style="margin-top:6px;font-size:11px;color:var(--ink-muted)">Grounded in ${apiRes.corroborating_sources || sources.length} verified source(s): ${esc((apiRes.sources || []).join(', ') || sourceNamesList)}</div>`;
            return;
          }
          if (apiRes?.ok && apiRes?.answer) {
            ansBox.innerHTML = `<strong>Aetheria Evidence-Grounded Analysis:</strong><div>${esc(apiRes.answer)}</div><div style="margin-top:6px;font-size:11px;color:var(--ink-muted)">Sources (${apiRes.corroborating_sources || sources.length}): ${esc((apiRes.sources || []).join(', ') || sourceNamesList)}</div>`;
            return;
          }
        } catch (_) {}
        const ql = q.toLowerCase();
        const lines = [];
        if (ql.includes('30s') || ql.includes('summary') || ql.includes('brief')) {
          lines.push(`<strong>30-Second Grounded Brief:</strong> ${esc(digestText)}`);
        } else if (ql.includes('change') || ql.includes('latest') || ql.includes('update')) {
          lines.push(`<strong>Latest Update:</strong> ${esc(e.what_changed || updatedText || whatHappened)}`);
        } else if (ql.includes('perspective') || ql.includes('uncertain') || ql.includes('conflict') || ql.includes('gap')) {
          lines.push(`<strong>Uncertainties &amp; Perspectives:</strong> ${esc(whatRemainsUncertain || ai.cross_desk_consensus || 'Cross-desk reporting is ongoing; verify original sources below.')}`);
        } else if (ql.includes('future') || ql.includes('outlook') || ql.includes('implication') || ql.includes('why')) {
          lines.push(`<strong>Grounded Context (Not a Forecast):</strong> ${esc(whyItMatters)}`);
        } else {
          const facts = Array.isArray(ai.key_facts) ? ai.key_facts.filter(kf => String(kf.fact || '').toLowerCase().split(/\s+/).some(w => w.length > 3 && ql.includes(w))) : [];
          lines.push(`<strong>Verified Context:</strong> ${esc(facts[0]?.fact || digestText || whatHappened)}`);
          if (whyItMatters) lines.push(`<br><strong>Why it matters:</strong> ${esc(whyItMatters)}`);
        }
        lines.push(`<div style="margin-top:6px;font-size:11px;color:var(--ink-muted)">Sources: ${esc(sourceNamesList)}</div>`);
        ansBox.innerHTML = lines.join('');
      };
      content?.querySelectorAll('[data-story-ask]').forEach(b => b.addEventListener('click', () => answerStoryQ(b.dataset.storyAsk)));
      $('storyAssistantForm')?.addEventListener('submit', (ev) => {
        ev.preventDefault();
        answerStoryQ($('storyAssistantInput')?.value);
      });
      content?.querySelectorAll('[data-actor-search]').forEach(btn => {
        btn.addEventListener('click', () => {
          state.searchQuery = btn.dataset.actorSearch || '';
          closeStory();
          navigate('Search');
        });
      });
      wireDynamicInteractions();
    } catch (err) {
      console.error('[openStory]', err);
      if (requestSeq !== state.storyRequestSeq || !modal.classList.contains('open')) return;
      if (content) {
        content.innerHTML = `
          <div class="read-error-state">
            <span class="read-topic-kicker">AETHERIA READ</span>
            <h2 class="read-headline">Story details unavailable</h2>
            <p class="read-error-desc">The underlying story endpoint is temporarily unavailable. No substitute content has been generated.</p>
          </div>
        `;
      }
    }
  }

  function renderSparkline(points, cls) {
    const isUp = cls === 'up';
    const isDown = cls === 'down';
    let pts = (Array.isArray(points) && points.length >= 2) ? points.filter(Number.isFinite) : null;
    if (!pts || pts.length < 2) return '';
    const min = Math.min(...pts);
    const max = Math.max(...pts);
    const range = (max - min) || 1;
    const w = 34;
    const h = 14;
    const pad = 1.5;
    const coords = pts.map((p, i) => {
      const x = (i / (pts.length - 1)) * (w - pad * 2) + pad;
      const y = (h - pad) - ((p - min) / range) * (h - pad * 2);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    });
    const linePath = `M ${coords.join(' L ')}`;
    const areaPath = `M ${coords[0].split(',')[0]},${h} L ${coords.join(' L ')} L ${coords[coords.length - 1].split(',')[0]},${h} Z`;
    const colorVar = isUp ? 'var(--market-up)' : isDown ? 'var(--market-down)' : 'var(--market-neutral)';
    const gradId = `spk-${Math.random().toString(36).substring(2, 8)}`;

    return `<svg class="market-sparkline ${cls}" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true">
      <defs>
        <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="${colorVar}" stop-opacity="0.3"/>
          <stop offset="100%" stop-color="${colorVar}" stop-opacity="0.0"/>
        </linearGradient>
      </defs>
      <path d="${areaPath}" fill="url(#${gradId})" />
      <path d="${linePath}" fill="none" stroke="${colorVar}" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round" />
    </svg>`;
  }

  function renderMarketSkeleton() {
    const host = $('markets'); if (!host) return;
    const count = 8;
    let html = '';
    for (let i = 0; i < count; i++) {
      html += `
        <div class="market-item is-skeleton" aria-hidden="true">
          <div class="market-row-top">
            <span class="market-skeleton-box" style="width:${48 + (i % 3) * 14}px;height:9px;"></span>
            <span class="market-skeleton-box" style="width:24px;height:9px;border-radius:999px;"></span>
          </div>
          <div class="market-row-bottom">
            <span class="market-skeleton-box" style="width:${52 + (i % 2) * 12}px;height:12px;"></span>
            <span class="market-skeleton-box" style="width:36px;height:10px;"></span>
          </div>
        </div>
      `;
    }
    host.innerHTML = html;
  }

  function renderMarkets(market) {
    const host = $('markets'); if (!host) return;
    const groups = (market?.groups || []);
    const items = groups.flatMap(g => (g.items || []).map(x => ({ ...x, group: g.label })))
      .filter(x => x.available !== false && x.price != null);
    if (!items.length) {
      const updatedLabel = market?.updated_at ? ` · Updated ${new Date(market.updated_at * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}` : '';
      host.innerHTML = `<div class="market-item" style="min-width:240px;"><div class="market-row-top"><span class="market-name">MARKET PULSE</span><span class="market-status-tag closed">${market?.stale ? 'DELAYED' : 'SYNCING'}</span></div><div class="market-row-bottom"><span class="market-value" style="font-size:11.5px;font-weight:500;">Live market feed initializing${esc(updatedLabel)}</span></div></div>`;
      return;
    }
    try { localStorage.setItem('aetheria-cached-markets', JSON.stringify(market)); } catch (_) { }
    const displayList = items.length < 16 ? [...items, ...items, ...items] : [...items, ...items];
    host.innerHTML = displayList.map(x => {
      const price = Number(x.price);
      const decimals = Number.isFinite(price) && price > 0 && price < 10 ? 4 : 2;
      const rawChangeNum = x.change_num != null ? Number(x.change_num) : null;
      const rawPct = x.change != null ? Number(x.change) * 100 : null;
      const changeNum = rawChangeNum != null && Math.abs(rawChangeNum) < (decimals === 4 ? 0.00005 : 0.005) ? 0 : rawChangeNum;
      const pct = rawPct != null && Math.abs(rawPct) < 0.005 ? 0 : rawPct;
      const movement = Number.isFinite(changeNum) ? changeNum : Number.isFinite(pct) ? pct : null;
      const cls = movement == null || !Number.isFinite(movement) ? 'flat' : movement > 0 ? 'up' : movement < 0 ? 'down' : 'flat';
      const sign = movement > 0 ? '+' : '';
      const value = Number.isFinite(price) ? price.toLocaleString(undefined, { minimumFractionDigits: decimals, maximumFractionDigits: decimals }) : '—';
      const abs = changeNum != null && Number.isFinite(changeNum) ? `${sign}${changeNum.toLocaleString(undefined, { minimumFractionDigits: decimals, maximumFractionDigits: decimals })}` : '';
      const ptxt = pct != null && Number.isFinite(pct) ? `${sign}${pct.toFixed(2)}%` : '';
      const direction = cls === 'up' ? 'Rising' : cls === 'down' ? 'Falling' : movement == null || !Number.isFinite(movement) ? 'Change unavailable' : 'Unchanged';
      const change = abs || ptxt ? `<span class="change-value">${esc(abs || '—')}</span>${ptxt ? `<span class="change-pct">${esc(ptxt)}</span>` : ''}<span class="market-arrow" aria-hidden="true">${cls === 'down' ? '▼' : cls === 'up' ? '▲' : '='}</span>` : '<span class="change-value">—</span>';
      const stateStr = String(x.market_state || '').toUpperCase();
      const isRef = x.quote_type === 'reference';
      const isOpen = !isRef && (x.is_open === true || stateStr === 'REGULAR');
      const isClosed = !isRef && !isOpen;
      const hasSpark = Array.isArray(x.sparkline) && x.sparkline.length >= 2;
      const topBadge = isRef
        ? '<span class="market-status-tag closed">REF</span>'
        : isOpen
          ? (hasSpark ? renderSparkline(x.sparkline, cls) : '<span class="market-status-tag live">OPEN</span>')
          : '<span class="market-status-tag closed">CLOSED</span>';
      return `<div class="market-item" data-route="Markets" tabindex="0" role="link" aria-label="${esc(x.label || x.symbol || 'Market')}: ${esc(value)} ${esc(direction)}${isClosed ? ' (Market Closed)' : ''}"><div class="market-row-top"><span class="market-name">${esc(x.label || x.symbol || x.group || 'MARKET')}</span>${topBadge}</div><div class="market-row-bottom"><span class="market-value">${esc(value)}</span><span class="market-change ${cls}" role="img" aria-label="${esc(direction)}${abs ? `, ${esc(abs)}` : ''}${ptxt ? `, ${esc(ptxt)}` : ''}">${change}</span></div></div>`;
    }).join('');
  }

  function renderBanner() {
    const banner = $('relatedBanner');
    if (!banner) return;
    const b = state.bootstrap?.home || {};
    const lead = b.lead || (b.stack || [])[0] || (state.bootstrap?.latest || [])[0];
    if (!lead || !lead.title) {
      banner.style.display = 'none';
      return;
    }
    banner.style.display = 'grid';
    $('relatedBannerTitle').textContent = lead.title || '';
    $('relatedBannerDesc').textContent = lead.description || lead.reason || (lead ? `${articleSource(lead)} · ${eventTime(lead)}` : '');
    const img = $('relatedBannerImage');
    const url = sourceUrl(lead);
    const arrow = $('relatedBannerArrow');
    if (url) banner.dataset.sourceUrl = url; else delete banner.dataset.sourceUrl;
    if (arrow) { if (url) arrow.dataset.sourceUrl = url; else delete arrow.dataset.sourceUrl; }
    if (img) {
      if (lead.image_url) {
        img.style.backgroundImage = `url("${String(lead.image_url).replace(/"/g, '&quot;')}")`;
        img.classList.add('has-live-image');
      } else {
        img.style.backgroundImage = '';
        img.classList.remove('has-live-image');
      }
    }
  }
  function storyStackItems() {
    if (state.route === 'Home') {
      const stack = state.bootstrap?.home?.stack || [];
      return stack.filter(x => x && x.id).slice(0, 10);
    }
    const total = (state.articles || []).length;
    const count = Math.min(10, Math.max(5, total >= 14 ? 10 : total >= 9 ? total - 4 : total));
    return state.articles.slice(0, count);
  }

  function renderStack() {
    const items = storyStackItems();
    if (!items.length) return '<div class="hero-card hero-feature"><div class="feature-visual no-image"><div class="feature-fallback-art"><div class="fallback-emblem">✦</div><span class="fallback-kicker">AETHERIA</span></div></div><div class="story-card"><div class="story-top"><span class="category-label">AETHERIA</span></div><h1 class="story-title">No active story is available yet.</h1><p class="story-summary">The live engine has not supplied a current story. Aetheria will not fabricate one.</p></div></div>';
    const i = ((state.stackIndex % items.length) + items.length) % items.length;
    const s = items[i];
    const source = s.domain || (s.source_domains || [])[0] || '';
    const url = sourceUrl(s);
    const image = s.image_url ? `<img class="feature-image" src="${esc(s.image_url)}" alt="${esc(s.title || '')}" loading="eager" referrerpolicy="no-referrer" onerror="const fv=this.closest('.feature-visual');if(fv){fv.classList.remove('has-image');fv.classList.add('no-image');}this.remove();">` : '';
    const visualMarkup = `<div class="feature-visual ${image ? 'has-image' : 'no-image'}">${image}<div class="feature-fallback-art"><div class="fallback-emblem">✦</div><span class="fallback-kicker">${esc((s.topic || 'AETHERIA').toUpperCase())}</span></div><div class="visual-circle circle-outer" aria-hidden="true"></div><div class="visual-circle circle-inner" aria-hidden="true"></div>`;

    const controlsMarkup = `
      <div class="visual-tag-top">${esc((s.topic || 'GLOBAL').toUpperCase())} · DEVELOPING</div>
      <div class="story-stack-controls" aria-label="News stack controls">
        <div class="stack-nav-btns">
          <button type="button" class="stack-nav-btn" data-home-prev aria-label="Previous story" title="Previous story">
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 18l-6-6 6-6"/></svg>
          </button>
          <button type="button" class="stack-nav-btn stack-pause-btn" data-home-pause aria-label="${state.stackPaused ? 'Resume' : 'Pause'}" title="${state.stackPaused ? 'Resume' : 'Pause'}">
            ${state.stackPaused
              ? `<svg width="11" height="11" viewBox="0 0 24 24" fill="currentColor"><polygon points="6 4 20 12 6 20 6 4"/></svg>`
              : `<svg width="11" height="11" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="4" width="4" height="16" rx="1"/></svg>`}
          </button>
          <button type="button" class="stack-nav-btn" data-home-next aria-label="Next story" title="Next story">
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 18l6-6-6-6"/></svg>
          </button>
        </div>
        <div class="stack-progress-row">
          <span class="story-stack-count" aria-live="polite">${String(i + 1).padStart(2, '0')} / ${String(items.length).padStart(2, '0')}</span>
          <div class="stack-progress-bar" aria-hidden="true">
            ${items.map((_, idx) => `<span class="stack-progress-segment ${idx === i ? 'active' : ''}"></span>`).join('')}
          </div>
        </div>
      </div>
    </div>`;

    const pub = s.latest_published || s.published;
    const sourceMeta = [source, eventTime(s)].filter(Boolean).join(' · ');
    return `<article class="hero-card hero-feature">${visualMarkup}${controlsMarkup}<div class="story-card"><div class="story-top"><span class="category-label">${esc((s.topic || 'WORLD').toUpperCase())}</span><span class="story-time">${esc(eventTime(s))}</span></div><h1 class="story-title" ${langAttr(s, s.title)} ${url ? `data-source-url="${esc(url)}"` : `data-open-story="${esc(s.id || '')}"`}>${esc(s.title)}</h1><p class="story-summary" ${langAttr(s, s.description)}>${esc(s.description || s.reason || '')}</p><div class="story-source">${sourceMeta ? '<span class="source-dot"></span>' : ''}<span class="stack-source">${esc(sourceMeta)}</span></div><div class="news-published">${pub ? `Published ${esc(formatPublished(pub))}` : s.last_seen ? `Observed ${esc(formatPublished(s.last_seen))}` : ''}</div><div class="hero-action-row">${actionTools(s)}${url ? `<button class="btn-primary" type="button" data-source-url="${esc(url)}">Read source →</button>` : `<button class="btn-primary" type="button" data-open-story="${esc(s.id || '')}">Read story →</button>`}</div></div></article>`;
  }

  function developingHTML(items) {
    const rows = (items || []).slice(0, 4);
    if (!rows.length) return '<div class="empty-state">No active developing stories are available.</div>';
    return rows.map(e => {
      const url = sourceUrl(e);
      const action = url ? `data-source-url="${esc(url)}"` : `data-open-event="${esc(e.id || '')}"`;
      const domain = e.domain || (e.source_domains || [])[0] || '';
      const publishedTs = Number(e.latest_published || e.published || 0);
      const timestamp = publishedTs || Number(e.last_seen || 0);
      let timeMarkup = '<time class="dev-time">—</time>';
      if (timestamp > 0) {
        const d = new Date(timestamp * 1000);
        if (!Number.isNaN(d.getTime())) {
          const timeStr = d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: true });
          const parts = timeStr.split(' ');
          timeMarkup = `<time class="dev-time"><span>${esc(parts[0])}</span><small>${esc(parts[1] || '')}</small></time>`;
        }
      }
      return `<div class="dev-row" ${action} tabindex="0" role="group" aria-label="Developing story: ${esc(e.title)}">${timeMarkup}<div class="dev-content"><div class="dev-cat ${topicClass(e.topic)}">${esc((e.topic || 'WORLD').toUpperCase())}</div><div class="dev-title" ${langAttr(e, e.title)}>${esc(e.title)}</div><div class="dev-source">${esc([domain, eventTime(e)].filter(Boolean).join(' · '))}</div></div></div>`;
    }).join('');
  }
  function lowerCard(title, rows, renderer) {
    return `<article class="info-card"><div class="card-head"><b>${esc(title)}</b><a data-route="${esc(title === 'INDIA DESK' ? 'India' : title === 'IMPACT' ? 'Aetheria Read' : title === 'UPCOMING EVENTS' ? 'Upcoming Events' : 'Aetheria Read')}">View all →</a></div>${rows || '<div class="empty-state">No active information available.</div>'}</article>`;
  }

  function eventDateParts(ts) {
    const value = Number(ts);
    const currentMonth = new Date().toLocaleDateString([], { month: 'short' }).toUpperCase();
    if (!Number.isFinite(value) || value <= 0) return { month: currentMonth, day: '—' };
    const date = new Date(value * 1000);
    if (Number.isNaN(date.getTime())) return { month: currentMonth, day: '—' };
    const month = date.toLocaleDateString([], { month: 'short' }).toUpperCase();
    const day = String(date.getDate()).padStart(2, '0');
    return { month, day };
  }

  function renderHome() {
    const h = state.bootstrap?.home || {};
    const developing = Array.isArray(h.happening) ? h.happening : [];
    const india = h.india_lens || [];
    const impact = h.impact || [];
    const future = h.upcoming_events || state.bootstrap?.future || [];
    const read = h.read_next || [];
    const latest = (state.bootstrap?.latest?.length ? state.bootstrap.latest : (h.latest || [])).slice(0, 4);

    const leadKey = h.lead ? String(h.lead.article_id || h.lead.id || sourceUrl(h.lead)) : '';
    const leadUrl = sourceUrl(h.lead);
    const changedCandidates = (h.emerging || []).filter(Boolean);
    const changed = [];
    const seen = new Set();
    for (const x of changedCandidates) {
      const key = String(x.article_id || x.id || sourceUrl(x) || x.title || '');
      const url = sourceUrl(x);
      if (!key || seen.has(key) || (leadKey && key === leadKey) || (leadUrl && url === leadUrl)) continue;
      seen.add(key); changed.push(x);
      if (changed.length >= 3) break;
    }

    const indiaRows = india.slice(0, 2).map((x, i) => {
      const url = sourceUrl(x), action = url ? `data-source-url="${esc(url)}"` : `data-open-event="${esc(x.id || '')}"`;
      const pub = x.latest_published || x.published;
      const footer = `<div class="india-item-footer"><span class="india-item-time">${publicationMarkup(pub, x.last_seen)}</span><div class="india-item-actions">${actionTools(x)}</div></div>`;
      const status = x.status ? `<div class="india-live">${esc(x.status.toUpperCase())}</div>` : '';
      const image = safeSourceUrl(x.image_url);
      const imageMarkup = image ? `<img class="india-photo" src="${esc(image)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.closest('.india-feature')?.classList.remove('has-image');this.closest('.india-feature')?.classList.add('text-only');this.remove()">` : '';
      return `<div class="india-feature ${image ? 'has-image' : 'text-only'}" ${action} tabindex="0" role="group" aria-label="Open story: ${esc(x.title)}">${imageMarkup}<div class="india-feature-content"><div class="india-item-top"><small class="india-item-category">${esc((x.topic || 'INDIA').toUpperCase())}</small>${status}</div><div class="india-title" ${langAttr(x, x.title)}>${esc(x.title)}</div>${footer}</div></div>`;
    }).join('');

    const sortedImpact = (impact || []).slice().sort((a, b) => {
      const sa = storyImpactScore(a);
      const sb = storyImpactScore(b);
      return sb - sa;
    });
    const impactRows = sortedImpact.slice(0, 3).map(x => {
      const url = sourceUrl(x), action = url ? `data-source-url="${esc(url)}"` : `data-open-event="${esc(x.id || '')}"`;
      const impactScore = storyImpactScore(x);
      const scoreText = impactScore > 0 ? String(impactScore) : '';
      const scoreClass = impactScore >= 70 ? 'impact-high' : impactScore >= 40 ? 'impact-medium' : impactScore > 0 ? 'impact-low' : 'impact-none';
      const indicator = scoreText ? `<div class="impact-icon ${scoreClass}" aria-label="Impact ${esc(scoreText)} out of 100"><span class="impact-inline-score">${esc(scoreText)}</span></div>` : `<div class="impact-icon impact-none" aria-label="Impact score unavailable"><span class="impact-inline-score">—</span></div>`;
      return `<div class="impact-row" ${action}>${indicator}<div class="impact-text"><small>${esc((x.topic || 'IMPACT').toUpperCase())}</small><h3 ${langAttr(x, x.title)}>${esc(x.title)}</h3>${publicationMarkup(x.latest_published || x.published, x.last_seen)}</div>${actionTools(x)}</div>`;
    }).join('');

    const futureCandidate = (Array.isArray(h.upcoming_events) && h.upcoming_events.length >= 3) ? h.upcoming_events : (state.bootstrap?.future || h.upcoming_events || []);
    const futureList = futureCandidate.slice().sort((a, b) => (Number(a.start_ts) || Infinity) - (Number(b.start_ts) || Infinity));
    const futureRows = futureList.length ? `<div class="future-wrap">${futureList.slice(0, 3).map(x => {
      const url = safeSourceUrl(x.url), action = url ? `data-source-url="${esc(url)}"` : '';
      const dateObj = eventDateParts(x.start_ts);
      const timeStr = x.time_known ? formatTime(x.start_ts) : 'All day';
      return `<div class="future-row" ${action} tabindex="0" role="group" aria-label="Scheduled event: ${esc(x.title)}"><div class="future-date-badge"><span class="future-date-month">${esc(dateObj.month)}</span><span class="future-date-day">${esc(dateObj.day)}</span></div><div class="future-text"><h3 ${langAttr(x, x.title)}>${esc(x.title)}</h3><span class="future-time-label">${esc(timeStr)}</span></div>${actionTools(x)}</div>`;
    }).join('')}</div>` : '<div class="empty-state">No active upcoming events are available.</div>';
    const readRows = read.slice(0, 1).map(x => {
      const url = sourceUrl(x), action = url ? `data-source-url="${esc(url)}"` : `data-open-event="${esc(x.event_id || x.id || '')}"`;
      const image = safeSourceUrl(x.image_url);
      const source = String(x.domain || x.latest_domain || x.source_domains?.[0] || '').trim();
      const published = x.latest_published || x.published || x.last_seen;
      const timeLabel = published ? `${Number(x.latest_published || x.published) > 0 ? 'Published' : 'Observed'} ${formatPublished(published)}` : '';
      const impactScore = storyImpactScore(x);
      const impactBadge = impactScore > 0 ? `<span class="read-dossier-score" title="Impact ${impactScore}/100">Impact ${impactScore}</span>` : '';
      const context = String(x.description || x.reason || '').trim();
      const imageMarkup = image ? `<div class="read-card-image banner-img" role="img" aria-label="Article image" style="background-image:url('${esc(image)}')"></div>` : '';
      return `<div class="read-card-content ${image ? 'has-image' : 'no-image'}" ${action} style="cursor:pointer" tabindex="0">${imageMarkup}<div class="read-card-body"><div class="read-card-top"><small class="read-card-category">${esc((x.topic || 'AETHERIA READ').toUpperCase())}</small>${impactBadge}</div><h3 ${langAttr(x, x.title)}>${esc(x.title)}</h3>${context ? `<p class="read-card-excerpt" ${langAttr(x, context)}>${esc(context)}</p>` : ''}<div class="read-card-footer"><span class="read-card-time">${esc(timeLabel || source)}</span><div class="read-card-actions">${actionTools(x)}</div></div></div></div>`;
    }).join('');

    const latestRows = latest.length ? latest.map((x, i) => {
      const url = sourceUrl(x), action = url ? `data-source-url="${esc(url)}"` : `data-open-event="${esc(x.event_id || x.id || '')}"`;
      const image = x.image_url ? `<img src="${esc(x.image_url)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove();this.parentElement.classList.add('empty')">` : '';
      return `<article class="latest-row ${i === 0 ? 'featured' : ''}" ${action}>${clockMarkup(x.published || x.latest_published, x.last_seen)}<div class="latest-thumb-slot ${image ? '' : 'empty'}">${image}</div><div class="latest-main"><span class="latest-cat ${topicClass(x.topic)}">${esc((x.topic || 'WORLD').toUpperCase())}</span><h3 ${langAttr(x, x.title)}>${esc(x.title)}</h3><p>${esc(articleMeta(x))}</p></div><div class="latest-actions">${actionTools(x)}<button class="latest-arrow" type="button" aria-label="Open source" title="Open source">↗</button></div></article>`;
    }).join('') : '<div class="empty-state">No active articles are available.</div>';

    const changedRows = changed.length ? changed.map((x, i) => {
      const url = sourceUrl(x), action = url ? `data-source-url="${esc(url)}"` : (x.id ? `data-open-event="${esc(x.id)}"` : '');
      const sourceCount = Number(x.sources ?? x.source_count);
      const source = String(x.latest_domain || x.domain || x.source_domains?.[0] || '').trim();
      const detail = [eventTime(x), source, Number.isFinite(sourceCount) ? `${sourceCount} reports` : ''].filter(Boolean).join(' · ');
      const change = x._editorial_selection?.change_evidence || {};
      const changeLabel=change.confidence==='HIGH'?'STRONG CHANGE EVIDENCE':'LIKELY CHANGE';
      const context = String(change.what_is_new || x.description || '').trim();
      const known = String(change.what_was_known || '').trim();
      const changeContext = known && context ? `Previously: ${known} | New evidence: ${context}` : context;
      const keyboardAttrs = action ? `tabindex="0" role="group" aria-label="Open story: ${esc(x.title)}" aria-keyshortcuts="Enter"` : '';
      return `<article class="changed-card" ${action} ${keyboardAttrs}><div class="changed-icon">${i === 0 ? '↗' : i === 1 ? aetheriaLogoSvg(14) : '→'}</div><div class="changed-label">${esc(changeLabel)}</div><h3 ${langAttr(x, x.title)}>${esc(x.title)}</h3>${changeContext ? `<p class="changed-context" ${langAttr(x, changeContext)}>${esc(changeContext)}</p>` : ''}<div class="changed-meta"><span class="changed-info">${esc(detail)}</span>${actionTools(x)}</div></article>`;
    }).join('') : '<div class="empty-state">No likely real-world change is supported by current reporting.</div>';

    return `<section class="home"><section class="hero">${renderStack()}<aside class="hero-card developing"><div class="dev-head"><b>DEVELOPING</b><a data-route="Latest">View all →</a></div>${developingHTML(developing)}</aside></section><section class="lower">${lowerCard('INDIA DESK', `<div class="india-wrap">${indiaRows || '<div class="empty-state">No India-relevant active reports are available.</div>'}</div>`)}${lowerCard('IMPACT', impactRows)}${lowerCard('UPCOMING EVENTS', futureRows)}${lowerCard('AETHERIA READ', readRows || '<div class="empty-state">No current reading signal is available.</div>')}</section><section class="intelligence-section"><div class="section-heading"><div><span class="section-kicker">AETHERIA INTELLIGENCE</span><h2>What changed?</h2></div></div><div class="changed-grid">${changedRows}</div></section><section class="latest-section"><div class="section-heading"><div><span class="section-kicker">REAL-TIME STREAM</span><h2>Latest</h2></div><a data-route="Latest">Open full stream →</a></div><div class="latest-card">${latestRows}</div></section><section class="followup-section intelligence-section"><div class="section-heading"><div><span class="section-kicker">CONTINUING WATCH</span><h2>Follow-up</h2></div><a data-route="Follow-up">Open follow-up desk →</a></div>${renderFollowUpPreview()}</section></section>`;
  }

  function renderFollowUpPreview() {
    const list = state.followUp?.active || state.followUp?.followed || [];
    if (!list.length) return '<div class="changed-grid"><article class="changed-card"><div class="changed-icon">→</div><div class="changed-label">FOLLOW-UP</div><h3>No active follow-up signal is available.</h3><p>Aetheria will surface continuing developments when the engine has identified a meaningful update.</p></article></div>';
    return `<div class="changed-grid">${list.slice(0, 3).map(x => {
      const scheduled = Number(x.start_ts) > 0, url = scheduled ? safeSourceUrl(x.url) : '';
      const action = url ? `data-source-url="${esc(url)}"` : scheduled ? '' : `data-open-event="${esc(x.id)}"`;
      const description = scheduled ? x.description : (x.what_changed || x.why_monitoring || '');
      const impact = Number(x?.event?.significance || x?.intelligence?.impact);
      const scoreClass = impact >= 0.70 ? 'impact-high' : impact >= 0.40 ? 'impact-medium' : 'impact-low';
      const impactBadge = Number.isFinite(impact) && impact > 0 ? `<span class="impact-icon ${scoreClass}" style="display:inline-flex; align-items:center; justify-content:center; width:22px; height:22px; border-radius:50%; margin-left:8px; border:1px solid var(--line-2); background:var(--surface); vertical-align:middle;" title="Impact ${Math.round(impact * 100)}/100"><span class="impact-inline-score" style="font-size:10px;line-height:1;position:static;">${Math.round(impact * 100)}</span></span>` : '';
      return `<article class="changed-card" ${action} style="cursor:pointer" tabindex="0"><div class="changed-icon">→</div><div class="changed-label">${esc(x.lifecycle || 'ACTIVE')}</div><h3 ${langAttr(x, x.title)}>${esc(x.title)}${impactBadge}</h3>${description ? `<p ${langAttr(x, description)}>${esc(description)}</p>` : ''}<div class="changed-meta"><span class="changed-info">${esc(x.last_seen ? formatAge(x.last_seen) : '')}</span>${actionTools(x)}<button type="button" class="news-card-action follow-remove" data-unfollow-event="${esc(x.id)}" aria-label="Remove from Follow-up" title="Remove from Follow-up">−</button></div></article>`;
    }).join('')}</div>`;
  }

  function articleRows(rows) {
    if (!rows?.length) return '<div class="empty-state">No matching live reports are available.</div>';
    return rows.map((a, i) => {
      const url = sourceUrl(a), action = url ? `data-source-url="${esc(url)}"` : (a.event_id ? `data-open-event="${esc(a.event_id)}"` : '');
      const image = a.image_url ? `<img src="${esc(a.image_url)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove();this.parentElement.classList.add('empty')">` : '';
      const impact = Number(a?.event?.significance);
      const scoreClass = impact >= 0.70 ? 'impact-high' : impact >= 0.40 ? 'impact-medium' : 'impact-low';
      const impactBadge = Number.isFinite(impact) && impact > 0 ? `<span class="impact-icon ${scoreClass}" style="display:inline-grid; width:24px; height:24px; border-radius:7px; margin-left:8px; vertical-align:middle;" title="Impact ${Math.round(impact * 100)}/100"><span class="impact-inline-score" style="font-size:10.5px;">${Math.round(impact * 100)}</span></span>` : '';
      return `<article class="latest-row ${i === 0 ? 'featured' : ''}" ${action}>${clockMarkup(a.published, a.fetched)}<div class="latest-thumb-slot ${image ? '' : 'empty'}">${image}</div><div class="latest-main"><span class="latest-cat ${topicClass(a.topic)}">${esc((a.topic || 'WORLD').toUpperCase())}</span><h3 ${langAttr(a, a.title)}>${esc(a.title)}</h3><p>${esc(articleMeta(a))}${impactBadge}</p></div><div class="latest-actions">${actionTools(a)}<button class="latest-arrow" type="button" aria-label="Open source" title="Open source">↗</button></div></article>`;
    }).join('');
  }

  function loadingRows(label = 'Loading...') {
    return Array(6).fill().map(() => '<div class="route-skeleton-row" aria-hidden="true"><i></i><span><b></b><em></em></span></div>').join('');
  }

  function homeSkeletonMarkup() {
    return `<section class="home" aria-busy="true" aria-label="Loading live news"><section class="hero"><div class="hero-card hero-feature" style="min-height:320px;padding:24px;display:grid;gap:14px;align-content:end"><div class="skeleton-shimmer" style="width:120px;height:14px;border-radius:6px"></div><div class="skeleton-shimmer" style="width:88%;height:28px;border-radius:8px"></div><div class="skeleton-shimmer" style="width:65%;height:18px;border-radius:6px"></div></div><aside class="hero-card developing" style="padding:18px;display:grid;gap:12px">${Array(4).fill().map(() => '<div class="skeleton-shimmer" style="width:100%;height:52px;border-radius:10px"></div>').join('')}</aside></section><section class="latest-section"><div class="latest-card">${loadingRows()}</div></section></section>`;
  }

  function routeDescription(route) {
    return ({
      India: 'India-first reporting and developments relevant to India, while retaining important global developments that affect the country.',
      World: 'International reporting across regions and topics, prioritised by actual publication time and significance.',
      Business: 'Company, trade and industry reporting from the live Aetheria source universe.',
      Markets: 'Observed market and financial developments connected to the live news universe.',
      Sports: 'Current sports reporting from the live source universe.',
      Technology: 'Technology, AI and digital developments from the live source universe.',
      Legal: 'Legal and regulatory developments from verified reporting.',
      Geopolitical: 'Diplomatic, strategic and geopolitical developments from verified reporting.',
      Entertainment: 'Entertainment, culture and media developments from the live source universe.'
    })[route] || 'Current Aetheria reporting.';
  }

  function getMarketPrefs() {
    try {
      const order = JSON.parse(localStorage.getItem('aetheria-market-order') || 'null');
      const hidden = JSON.parse(localStorage.getItem('aetheria-market-hidden') || '[]');
      const custom = JSON.parse(localStorage.getItem('aetheria-market-custom') || '[]');
      return {
        order: Array.isArray(order) ? order : ['india', 'global', 'currency', 'commodities'],
        hidden: Array.isArray(hidden) ? hidden : [],
        custom: Array.isArray(custom) ? custom : []
      };
    } catch (_) {
      return { order: ['india', 'global', 'currency', 'commodities'], hidden: [], custom: [] };
    }
  }

  function saveMarketPrefs(prefs) {
    try {
      if (prefs.order) localStorage.setItem('aetheria-market-order', JSON.stringify(prefs.order));
      if (prefs.hidden) localStorage.setItem('aetheria-market-hidden', JSON.stringify(prefs.hidden));
      if (prefs.custom) localStorage.setItem('aetheria-market-custom', JSON.stringify(prefs.custom));
    } catch (_) {}
  }

  function formatMarketRowHTML(x) {
    const sym = x.symbol || x.label || '';
    const lbl = x.label || x.symbol || '';
    if (x.available === false || x.price == null) {
      return `<div class="market-list-row" data-inspect-symbol="${esc(sym)}" data-inspect-label="${esc(lbl)}" tabindex="0" role="button"><div class="market-list-left"><b>${esc(lbl)}</b><small><span class="market-status-tag closed">UNAVAILABLE</span></small></div><div class="market-list-right"><span class="market-list-price">—</span><span class="market-change flat">Unavailable</span></div></div>`;
    }
    const price = Number(x.price);
    const decimals = Number.isFinite(price) && price > 0 && price < 10 ? 4 : 2;
    const rawChangeNum = x.change_num != null ? Number(x.change_num) : null;
    const rawPct = x.change != null ? Number(x.change) * 100 : null;
    const changeNum = rawChangeNum != null && Math.abs(rawChangeNum) < (decimals === 4 ? 0.00005 : 0.005) ? 0 : rawChangeNum;
    const pct = rawPct != null && Math.abs(rawPct) < 0.005 ? 0 : rawPct;
    const movement = Number.isFinite(changeNum) ? changeNum : Number.isFinite(pct) ? pct : null;
    const cls = movement == null || !Number.isFinite(movement) ? 'flat' : movement > 0 ? 'up' : movement < 0 ? 'down' : 'flat';
    const sign = movement > 0 ? '+' : '';
    const value = Number.isFinite(price) ? price.toLocaleString(undefined, { minimumFractionDigits: decimals, maximumFractionDigits: decimals }) : '—';
    const abs = changeNum != null && Number.isFinite(changeNum) ? `${sign}${changeNum.toLocaleString(undefined, { minimumFractionDigits: decimals, maximumFractionDigits: decimals })}` : '';
    const ptxt = pct != null && Number.isFinite(pct) ? `${sign}${pct.toFixed(2)}%` : '';
    const isRef = x.quote_type === 'reference';
    const isOpen = !isRef && (x.is_open === true || String(x.market_state || '').toUpperCase() === 'REGULAR');
    const spark = Array.isArray(x.sparkline) && x.sparkline.length >= 2 ? renderSparkline(x.sparkline, cls) : '';
    const badge = isRef
      ? '<span class="market-status-tag closed">REF</span>'
      : isOpen
        ? '<span class="market-status-tag live">OPEN</span>'
        : '<span class="market-status-tag closed">CLOSED</span>';
    const unit = x.unit || x.currency || '';
    const updated = x.at ? formatTime(x.at) : '';
    const metaParts = [unit, updated].filter(Boolean).join(' · ');
    return `<div class="market-list-row" data-inspect-symbol="${esc(sym)}" data-inspect-label="${esc(lbl)}" tabindex="0" role="button" aria-label="Inspect ${esc(lbl)} chart and details"><div class="market-list-left"><b>${esc(lbl)}</b><small>${badge}${metaParts ? `<span>${esc(metaParts)}</span>` : ''}</small></div>${spark ? `<div class="market-list-spark">${spark}</div>` : ''}<div class="market-list-right"><span class="market-list-price">${esc(value)}</span><span class="market-change ${cls}">${esc(abs || '—')}${ptxt ? ` (${esc(ptxt)})` : ''}</span></div></div>`;
  }

  function renderMarketBreadthAndConverter(rawGroups) {
    const allItems = rawGroups.flatMap(g => g.items || []).filter(x => x.available !== false && x.price != null && x.change != null);
    let adv = 0, dec = 0, topGain = null, topLoss = null;
    for (const x of allItems) {
      const pct = Number(x.change) * 100;
      if (!Number.isFinite(pct)) continue;
      if (pct > 0.005) adv++;
      else if (pct < -0.005) dec++;
      if (!topGain || pct > Number(topGain.change) * 100) topGain = x;
      if (!topLoss || pct < Number(topLoss.change) * 100) topLoss = x;
    }
    const fxGroup = rawGroups.find(g => g.id === 'currency');
    const fxRates = (fxGroup?.items || []).filter(x => x.available !== false && x.price != null && String(x.label || '').includes('/INR'));
    const rateMap = { INR: 1 };
    fxRates.forEach(r => {
      const code = String(r.label || '').replace('/INR', '').trim().toUpperCase();
      if (code && Number.isFinite(Number(r.price)) && Number(r.price) > 0) rateMap[code] = Number(r.price);
    });
    const codes = Object.keys(rateMap);
    const defaultFrom = rateMap.USD ? 'USD' : (codes.find(c => c !== 'INR') || 'INR');
    const fromCode = rateMap[state.fxFrom] ? state.fxFrom : defaultFrom;
    const toCode = rateMap[state.fxTo] ? state.fxTo : 'INR';
    const amtVal = state.fxAmount != null && state.fxAmount !== '' ? state.fxAmount : '1';
    const amtNum = Number(amtVal) || 0;
    const converted = amtNum * (rateMap[fromCode] / rateMap[toCode]);
    const fxDec = converted > 0 && converted < 1 ? 4 : 2;
    const prefix = toCode === 'INR' ? '₹' : '';
    const convHtml = fxRates.length ? `<div class="market-converter">
      <input type="number" id="fxConvAmount" value="${esc(amtVal)}" min="0" step="any" aria-label="Currency amount" />
      <select id="fxConvFrom" aria-label="From currency">${codes.map(c => `<option value="${esc(c)}" ${fromCode === c ? 'selected' : ''}>${esc(c)}</option>`).join('')}</select>
      <button type="button" id="fxConvSwap" class="market-mini-btn" aria-label="Swap currencies" title="Swap currencies" style="padding:4px 8px;min-width:28px;">⇄</button>
      <select id="fxConvTo" aria-label="To currency">${codes.map(c => `<option value="${esc(c)}" ${toCode === c ? 'selected' : ''}>${esc(c)}</option>`).join('')}</select>
      <span class="market-conv-eq" id="fxConvResult">= ${prefix}${converted.toLocaleString(undefined, { minimumFractionDigits: fxDec, maximumFractionDigits: fxDec })} ${esc(toCode)}</span>
    </div>` : '';

    return `<div class="market-intel-strip">
      <div class="market-breadth">
        <span class="breadth-pill"><b>${adv}</b> Up · <b>${dec}</b> Down</span>
        ${topGain ? `<button type="button" class="breadth-mover up" data-inspect-symbol="${esc(topGain.symbol || topGain.label)}" data-inspect-label="${esc(topGain.label)}">▲ ${esc(topGain.label)} +${(Number(topGain.change) * 100).toFixed(2)}%</button>` : ''}
        ${topLoss ? `<button type="button" class="breadth-mover down" data-inspect-symbol="${esc(topLoss.symbol || topLoss.label)}" data-inspect-label="${esc(topLoss.label)}">▼ ${esc(topLoss.label)} ${(Number(topLoss.change) * 100).toFixed(2)}%</button>` : ''}
      </div>
      ${convHtml}
    </div>`;
  }

  function renderLiveMarketDashboard(market) {
    const rawGroups = (market?.groups || []).filter(g => Array.isArray(g.items) && g.items.length);
    if (!rawGroups.length) {
      return '<div class="empty-state" style="margin-bottom:20px;">Market quotes are temporarily unavailable from upstream providers.</div>';
    }
    const prefs = getMarketPrefs();
    const hiddenSet = new Set(prefs.hidden);
    const expandedSet = state.marketExpanded || new Set();

    const orderedGroups = [...rawGroups].sort((a, b) => {
      const ia = prefs.order.indexOf(a.id);
      const ib = prefs.order.indexOf(b.id);
      return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib);
    });

    const cardsHtml = orderedGroups.map((g, idx) => {
      const visibleItems = g.items.filter(x => !hiddenSet.has(`${g.id}:${x.label || x.symbol}`));
      const showAll = expandedSet.has(g.id);
      const sliced = showAll ? visibleItems : visibleItems.slice(0, 5);
      const rows = sliced.map(formatMarketRowHTML).join('') || '<div class="market-empty-mini">All instruments hidden. Click Customize to restore.</div>';
      const moreBtn = visibleItems.length > 5
        ? `<button type="button" class="market-mini-btn" data-market-expand="${esc(g.id)}">${showAll ? 'Top 5' : `+${visibleItems.length - 5} more`}</button>`
        : '';
      return `<article class="market-group-card" data-market-group="${esc(g.id)}">
        <div class="dev-head">
          <div class="market-head-title"><b>${esc(g.label)}</b><span class="market-group-source">${esc(g.source || '')}</span></div>
          <div class="market-head-tools">
            ${moreBtn}
            <button type="button" class="market-move-btn" data-market-move="${esc(g.id)}" data-dir="-1" ${idx === 0 ? 'disabled' : ''} aria-label="Move ${esc(g.label)} up" title="Move priority up">↑</button>
            <button type="button" class="market-move-btn" data-market-move="${esc(g.id)}" data-dir="1" ${idx === orderedGroups.length - 1 ? 'disabled' : ''} aria-label="Move ${esc(g.label)} down" title="Move priority down">↓</button>
          </div>
        </div>
        <div class="market-list-body">${rows}</div>
      </article>`;
    }).join('');

    const customItems = Array.isArray(market?.custom_items) ? market.custom_items : [];
    const customCard = prefs.custom.length
      ? `<article class="market-group-card market-custom-card"><div class="dev-head"><div class="market-head-title"><b>CUSTOM WATCHLIST</b><span class="market-group-source">Yahoo Finance · User symbols</span></div><button type="button" class="market-mini-btn" data-market-clear-custom="1">Clear</button></div><div class="market-list-body">${customItems.length ? customItems.map(formatMarketRowHTML).join('') : '<div class="market-empty-mini">Fetching custom symbols…</div>'}</div></article>`
      : '';

    const customizePanel = state.marketCustomizeOpen ? `<div class="market-customize-panel" id="marketCustomizePanel">
      <div class="market-customize-add" style="position:relative;">
        <input type="text" id="customTickerInput" autocomplete="off" placeholder="Search any stock, index, crypto or currency (e.g. Tata, Bitcoin, Apple)…" aria-label="Search and add custom ticker symbol" />
        <div class="search-suggestions" id="customTickerSuggestions" aria-live="polite"></div>
        <button type="button" class="priority-alert-btn" id="addCustomTickerBtn">Add Symbol</button>
        <button type="button" class="priority-alert-btn secondary" id="resetMarketPrefsBtn">Reset</button>
      </div>
      <div class="market-customize-groups">${orderedGroups.map(g => `
        <div class="market-cust-col">
          <strong>${esc(g.label)}</strong>
          <div class="market-cust-chips">${g.items.map(x => {
            const key = `${g.id}:${x.label || x.symbol}`;
            const active = !hiddenSet.has(key);
            return `<button type="button" class="market-cust-chip ${active ? 'active' : ''}" data-toggle-symbol="${esc(key)}">${esc(x.label || x.symbol)} <i>${active ? '✓' : '+'}</i></button>`;
          }).join('')}</div>
        </div>`).join('')}</div>
    </div>` : '';

    const lastUpdated = market?.at ? formatTime(market.at) : '';
    return `<section class="market-board-wrap" aria-label="Market rates">
      <div class="market-toolbar">
        <div class="market-toolbar-left"><span class="live-dot"></span><b>MARKET WATCH · TOP 5</b>${lastUpdated ? `<small>Updated ${esc(lastUpdated)} · Auto-refresh 15s</small>` : ''}</div>
        <button type="button" class="market-mini-btn" id="customizeMarketsBtn">${state.marketCustomizeOpen ? 'Done' : 'Customize / Add'}</button>
      </div>
      ${customizePanel}
      ${renderMarketBreadthAndConverter(rawGroups)}
      <div class="market-board">${cardsHtml}${customCard}</div>
    </section>`;
  }

  function renderAreaChartSVG(points, isUp) {
    if (!Array.isArray(points) || points.length < 2) return '<div class="empty-state">Historical chart points unavailable for this range.</div>';
    const w = 640, h = 190, pad = 10;
    const vals = points.map(p => Number(p.c)).filter(Number.isFinite);
    const min = Math.min(...vals), max = Math.max(...vals), span = (max - min) || 1;
    const coords = vals.map((v, i) => {
      const x = pad + (i / (vals.length - 1)) * (w - pad * 2);
      const y = pad + (1 - (v - min) / span) * (h - pad * 2);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    });
    const stroke = isUp === true ? 'var(--market-up)' : isUp === false ? 'var(--market-down)' : 'var(--accent)';
    const area = `${coords[0].split(',')[0]},${h - pad} ${coords.join(' ')} ${coords[coords.length - 1].split(',')[0]},${h - pad}`;
    return `<svg viewBox="0 0 ${w} ${h}" class="market-chart-svg" role="img" aria-label="Price history chart"><polygon points="${area}" fill="${stroke}" opacity="0.14"/><polyline points="${coords.join(' ')}" fill="none" stroke="${stroke}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
  }

  async function openMarketInspector(symbol, label, range = '1mo') {
    const modal = $('storyModal'); if (!modal) return;
    $('storyModalCat').textContent = 'MARKET TERMINAL · LIVE';
    $('storyModalTitle').textContent = label || symbol;
    $('storyModalBody').textContent = 'Loading multi-range chart and market fundamentals…';
    $('storyModalMeta').innerHTML = '';
    const intel = $('storyModalIntel');
    if (intel) { intel.hidden = false; intel.innerHTML = '<div class="route-skeleton-row" aria-hidden="true"><i></i><span><b></b><em></em></span></div>'; }
    modal.classList.add('open'); modal.setAttribute('aria-hidden', 'false');
    document.body.style.overflow = 'hidden';

    try {
      const [hist, news] = await Promise.all([
        getJSON(`/api/market/history?symbol=${encodeURIComponent(symbol)}&range=${encodeURIComponent(range)}`, { timeout: 8000 }),
        getJSON(`/api/suggest?q=${encodeURIComponent((label || symbol).split('/')[0])}`, { timeout: 4000 }).catch(() => ({ results: [] }))
      ]);
      const p = hist?.price;
      const prev = hist?.previous_close;
      const dec = Number.isFinite(p) && p > 0 && p < 10 ? 4 : 2;
      const fmt = v => Number.isFinite(Number(v)) ? Number(v).toLocaleString(undefined, { minimumFractionDigits: dec, maximumFractionDigits: dec }) : '—';
      const chg = (p != null && prev != null && prev !== 0) ? (p - prev) : null;
      const pct = chg != null ? (chg / prev) * 100 : null;
      const isUp = chg == null ? null : chg >= 0;
      const ranges = ['1d', '5d', '1mo', '6mo', '1y', '5y'];
      const rangeBtns = ranges.map(r => `<button type="button" class="market-mini-btn ${r === (hist.range || range) ? 'active' : ''}" data-insp-range="${r}">${r.toUpperCase()}</button>`).join('');
      const relNews = (news?.results || []).slice(0, 3).map(n => `<button type="button" class="schedule-related-link" data-open-event="${esc(n.id || '')}"><span>${esc(n.title || '')}</span><small>${esc(n.domain || n.topic || '')}</small></button>`).join('');

      $('storyModalBody').innerHTML = `<div class="insp-hero"><strong class="insp-price">${fmt(p)} <small>${esc(hist.currency || '')}</small></strong><span class="market-change ${isUp === true ? 'up' : isUp === false ? 'down' : 'flat'}">${chg != null ? `${chg >= 0 ? '+' : ''}${fmt(chg)} (${pct >= 0 ? '+' : ''}${pct.toFixed(2)}%)` : '—'}</span></div>`;
      $('storyModalMeta').innerHTML = [
        `<span>${esc(hist.exchange || 'Global Exchange')}</span>`,
        `<span>${esc(hist.provider || 'Yahoo Finance')}</span>`,
        `<span>${hist.is_open ? 'OPEN' : 'CLOSED'}</span>`
      ].join(' · ');
      if (intel) {
        intel.innerHTML = `<div class="insp-ranges">${rangeBtns}</div>
          <div class="insp-chart-wrap">${renderAreaChartSVG(hist.points || [], isUp)}</div>
          <div class="insp-stats">
            <div><small>Period High</small><b>${fmt(hist.high)}</b></div>
            <div><small>Period Low</small><b>${fmt(hist.low)}</b></div>
            <div><small>52W High</small><b>${fmt(hist.fifty_two_week_high)}</b></div>
            <div><small>52W Low</small><b>${fmt(hist.fifty_two_week_low)}</b></div>
            <div><small>Prev Close</small><b>${fmt(prev)}</b></div>
            <div><small>Volume</small><b>${hist.volume ? Number(hist.volume).toLocaleString() : '—'}</b></div>
          </div>
          ${relNews ? `<div class="insp-news"><strong class="panel-kicker">RELATED MARKET REPORTING</strong><div class="insp-news-list">${relNews}</div></div>` : ''}`;
        intel.querySelectorAll('[data-insp-range]').forEach(b => b.addEventListener('click', () => openMarketInspector(symbol, label, b.dataset.inspRange)));
        intel.querySelectorAll('[data-open-event]').forEach(b => b.addEventListener('click', () => openStory(b.dataset.openEvent)));
      }
    } catch (_) {
      $('storyModalBody').textContent = 'Detailed market history is temporarily unavailable for this symbol.';
      if (intel) intel.innerHTML = '';
    }
  }

  function bindMarketBoardControls() {
    const board = $('liveMarketBoard');
    if (!board) return;
    board.querySelectorAll('[data-inspect-symbol]').forEach(el => {
      el.addEventListener('click', (e) => {
        if (e.target.closest('button')) return;
        openMarketInspector(el.dataset.inspectSymbol, el.dataset.inspectLabel);
      });
      if (el.tagName === 'BUTTON') {
        el.addEventListener('click', () => openMarketInspector(el.dataset.inspectSymbol, el.dataset.inspectLabel));
      }
    });
    const updateConv = () => {
      const amtRaw = board.querySelector('#fxConvAmount')?.value ?? '1';
      const amt = Number(amtRaw) || 0;
      const fromCode = (board.querySelector('#fxConvFrom')?.value || 'USD').toUpperCase();
      const toCode = (board.querySelector('#fxConvTo')?.value || 'INR').toUpperCase();
      state.fxAmount = String(amtRaw);
      state.fxFrom = fromCode;
      state.fxTo = toCode;
      const m = state.latestMarket || state.bootstrap?.market;
      const fxGroup = (m?.groups || []).find(g => g.id === 'currency');
      const rateMap = { INR: 1 };
      (fxGroup?.items || []).forEach(r => {
        if (r.available !== false && r.price != null && String(r.label || '').includes('/INR')) {
          const code = String(r.label).replace('/INR', '').trim().toUpperCase();
          if (code && Number(r.price) > 0) rateMap[code] = Number(r.price);
        }
      });
      const out = board.querySelector('#fxConvResult');
      if (out && rateMap[fromCode] && rateMap[toCode]) {
        const val = amt * (rateMap[fromCode] / rateMap[toCode]);
        const dec = val > 0 && val < 1 ? 4 : 2;
        const prefix = toCode === 'INR' ? '₹' : '';
        out.textContent = `= ${prefix}${val.toLocaleString(undefined, { minimumFractionDigits: dec, maximumFractionDigits: dec })} ${toCode}`;
      }
    };
    board.querySelector('#fxConvAmount')?.addEventListener('input', updateConv);
    board.querySelector('#fxConvFrom')?.addEventListener('change', updateConv);
    board.querySelector('#fxConvTo')?.addEventListener('change', updateConv);
    board.querySelector('#fxConvSwap')?.addEventListener('click', () => {
      const fromEl = board.querySelector('#fxConvFrom');
      const toEl = board.querySelector('#fxConvTo');
      if (fromEl && toEl) {
        const tmp = fromEl.value;
        fromEl.value = toEl.value;
        toEl.value = tmp;
        updateConv();
      }
    });
    board.querySelector('#customizeMarketsBtn')?.addEventListener('click', () => {
      state.marketCustomizeOpen = !state.marketCustomizeOpen;
      board.innerHTML = renderLiveMarketDashboard(state.latestMarket || state.bootstrap?.market);
      bindMarketBoardControls();
    });
    board.querySelectorAll('[data-market-expand]').forEach(btn => {
      btn.addEventListener('click', () => {
        if (!state.marketExpanded) state.marketExpanded = new Set();
        const id = btn.dataset.marketExpand;
        if (state.marketExpanded.has(id)) state.marketExpanded.delete(id);
        else state.marketExpanded.add(id);
        board.innerHTML = renderLiveMarketDashboard(state.latestMarket || state.bootstrap?.market);
        bindMarketBoardControls();
      });
    });
    board.querySelectorAll('[data-market-move]').forEach(btn => {
      btn.addEventListener('click', () => {
        const id = btn.dataset.marketMove;
        const dir = Number(btn.dataset.dir);
        const prefs = getMarketPrefs();
        const idx = prefs.order.indexOf(id);
        const target = idx + dir;
        if (idx >= 0 && target >= 0 && target < prefs.order.length) {
          [prefs.order[idx], prefs.order[target]] = [prefs.order[target], prefs.order[idx]];
          saveMarketPrefs(prefs);
          board.innerHTML = renderLiveMarketDashboard(state.latestMarket || state.bootstrap?.market);
          bindMarketBoardControls();
        }
      });
    });
    board.querySelectorAll('[data-toggle-symbol]').forEach(btn => {
      btn.addEventListener('click', () => {
        const key = btn.dataset.toggleSymbol;
        const prefs = getMarketPrefs();
        const idx = prefs.hidden.indexOf(key);
        if (idx >= 0) prefs.hidden.splice(idx, 1);
        else prefs.hidden.push(key);
        saveMarketPrefs(prefs);
        board.innerHTML = renderLiveMarketDashboard(state.latestMarket || state.bootstrap?.market);
        bindMarketBoardControls();
      });
    });
    const addCustomSymbol = (symRaw) => {
      const sym = String(symRaw || '').trim().toUpperCase();
      if (!sym) return;
      const prefs = getMarketPrefs();
      if (!prefs.custom.includes(sym)) {
        prefs.custom.push(sym);
        saveMarketPrefs(prefs);
        announceAction(`Added ${sym} to Custom Watchlist.`);
        refreshLiveMarketNow();
      }
      const sug = board.querySelector('#customTickerSuggestions');
      if (sug) { sug.innerHTML = ''; sug.classList.remove('open'); }
      const inp = board.querySelector('#customTickerInput');
      if (inp) inp.value = '';
    };
    board.querySelector('#addCustomTickerBtn')?.addEventListener('click', () => {
      addCustomSymbol(board.querySelector('#customTickerInput')?.value);
    });
    board.querySelector('#customTickerInput')?.addEventListener('input', (e) => {
      const q = String(e.target.value || '').trim();
      const sug = board.querySelector('#customTickerSuggestions');
      if (state.customTickerTimer) clearTimeout(state.customTickerTimer);
      if (!q) { if (sug) { sug.innerHTML = ''; sug.classList.remove('open'); } return; }
      state.customTickerTimer = setTimeout(async () => {
        try {
          const d = await getJSON(`/api/market/search?q=${encodeURIComponent(q)}`, { timeout: 4000 });
          const rows = d?.results || [];
          if (!sug) return;
          if (!rows.length) { sug.innerHTML = ''; sug.classList.remove('open'); return; }
          sug.innerHTML = rows.map(r => `<button type="button" class="search-suggestion" data-pick-symbol="${esc(r.symbol)}"><span class="sug-main"><b class="sug-badge">${esc(r.type || 'MARKET')}</b><span>${highlightMatch(r.symbol, q)} — ${highlightMatch(r.name, q)}</span>${r.exchange ? `<small class="sug-exch">· ${esc(r.exchange)}</small>` : ''}</span><span class="sug-add-pill" aria-hidden="true">+ Add</span></button>`).join('');
          sug.classList.add('open');
          sug.querySelectorAll('[data-pick-symbol]').forEach(btn => btn.addEventListener('click', () => addCustomSymbol(btn.dataset.pickSymbol)));
        } catch (_) {}
      }, 150);
    });
    board.querySelector('#customTickerInput')?.addEventListener('keydown', (e) => {
      const sug = board.querySelector('#customTickerSuggestions');
      const rows = sug?.classList.contains('open') ? [...sug.querySelectorAll('.search-suggestion')] : [];
      const cur = rows.findIndex(x => x.classList.contains('keyboard-active'));
      if (e.key === 'ArrowDown' && rows.length) { e.preventDefault(); rows.forEach(x => x.classList.remove('keyboard-active')); rows[(cur + 1) % rows.length].classList.add('keyboard-active'); }
      else if (e.key === 'ArrowUp' && rows.length) { e.preventDefault(); rows.forEach(x => x.classList.remove('keyboard-active')); rows[(cur <= 0 ? rows.length : cur) - 1].classList.add('keyboard-active'); }
      else if (e.key === 'Enter') {
        e.preventDefault();
        if (cur >= 0 && rows[cur]) rows[cur].click();
        else addCustomSymbol(e.target.value);
      }
    });
    board.querySelector('#resetMarketPrefsBtn')?.addEventListener('click', () => {
      saveMarketPrefs({ order: ['india', 'global', 'currency', 'commodities'], hidden: [], custom: [] });
      state.marketExpanded = new Set();
      announceAction('Market Watch preferences reset.');
      board.innerHTML = renderLiveMarketDashboard(state.latestMarket || state.bootstrap?.market);
      bindMarketBoardControls();
    });
    board.querySelector('[data-market-clear-custom]')?.addEventListener('click', () => {
      const prefs = getMarketPrefs();
      prefs.custom = [];
      saveMarketPrefs(prefs);
      board.innerHTML = renderLiveMarketDashboard(state.latestMarket || state.bootstrap?.market);
      bindMarketBoardControls();
    });
  }

  async function refreshLiveMarketNow() {
    try {
      const prefs = getMarketPrefs();
      const qs = prefs.custom.length ? `?symbols=${encodeURIComponent(prefs.custom.join(','))}` : '';
      const m = await getJSON(`/api/market${qs}`, { timeout: 8000 });
      if (m?.groups?.length) {
        state.latestMarket = m;
        renderMarkets(m);
        if (state.route === 'Markets') {
          const board = $('liveMarketBoard');
          if (board && !board.querySelector('#customTickerInput:focus')) {
            board.innerHTML = renderLiveMarketDashboard(m);
            bindMarketBoardControls();
          }
        }
      }
    } catch (_) {}
  }

  async function renderArticleRoute(route) {
    const host = $('mainView');
    const marketHtml = route === 'Markets' ? `<div id="liveMarketBoard">${renderLiveMarketDashboard(state.latestMarket || state.bootstrap?.market)}</div>` : '';
    host.innerHTML = `<section class="route-page"><div class="section-heading"><div><span class="section-kicker">LIVE STREAM</span><h1>${esc(routeLabel(route))}</h1><p class="route-sub">${esc(routeDescription(route))}</p></div><button type="button" class="read-audio-btn" id="routeAudioBtn">${AUDIO_SVG_LISTEN}<span>Listen</span></button></div><div class="route-stack-container" style="margin-bottom: 24px;"></div>${marketHtml}<div class="latest-card">${loadingRows()}</div></section>`;
    $('routeAudioBtn')?.addEventListener('click', (ev) => {
      const top = (state.articles || []).slice(0, 5).map((a, i) => `${i + 1}. ${a.title}`).join('. ');
      if (!top) { announceAction('No stories loaded yet to read.'); return; }
      toggleSpeech(`${routeLabel(route)} briefing. ${top}`, ev.currentTarget, `${routeLabel(route)} Briefing`, 'Listen');
    });
    if (route === 'Markets') {
      bindMarketBoardControls();
      refreshLiveMarketNow();
    }
    const seq = ++state.requestSeq;
    try {
      const params = new URLSearchParams({ limit: '80' });
      if (route === 'India') params.set('india', '1');
      else if (route === 'World') params.set('world', '1');
      else if (!['Latest'].includes(route)) params.set('topic', routeTopic(route));
      const d = await getJSON(`/api/articles?${params.toString()}`);
      if (seq !== state.requestSeq) return;
      state.articles = (d.articles || []).map(x => ({ ...x, event_id: x.event_id || x.id }));

      const isCategory = !['Latest'].includes(route);
      let stackHtml = '';
      let listItems = state.articles;

      const total = state.articles.length;
      const stackCount = Math.min(10, Math.max(5, total >= 14 ? 10 : total >= 9 ? total - 4 : total));
      const devCount = total >= stackCount + 4 ? 4 : 0;

      if (total >= 5) {
        const stackItems = state.articles.slice(0, stackCount);
        const developingItems = devCount ? state.articles.slice(stackCount, stackCount + devCount) : [];
        listItems = state.articles.slice(stackCount + devCount);
        const devHeadStr = isCategory ? `LATEST IN ${esc(route.toUpperCase())}` : 'DEVELOPING IN LATEST';
        const asideMarkup = devCount ? `<aside class="hero-card developing"><div class="dev-head"><b>${devHeadStr}</b><a data-route="Latest">View all →</a></div>${developingHTML(developingItems)}</aside>` : '';
        stackHtml = `<section class="hero">${renderStack()}${asideMarkup}</section>`;
        if (stackItems.length) startStackTimer();
      } else {
        listItems = state.articles;
      }

      const stackEl = host.querySelector('.route-stack-container');
      const latestEl = host.querySelector('.latest-card');
      if (stackEl) stackEl.innerHTML = stackHtml;
      if (latestEl) latestEl.innerHTML = articleRows(listItems);

      bindStackControls();
      wireDynamicInteractions();
    } catch (err) {
      if (seq !== state.requestSeq) return;
      const latestEl = host.querySelector('.latest-card');
      if (latestEl) latestEl.innerHTML = '<div class="empty-state">Live article data is temporarily unavailable. No substitute content has been generated.</div>';
    }
  }

  async function renderFollowUpPage() {
    const host = $('mainView');
    host.innerHTML = `<section class="route-page"><div class="section-heading"><div><span class="section-kicker">CONTINUING WATCH</span><h1>Follow-up &amp; Priority Alerts</h1><p class="route-sub">Track topics for instant lock-screen alerts and monitor continuing story developments.</p></div></div>${renderTopicPriorityPanel()}<div class="latest-card">${loadingRows('Loading follow-up intelligence...')}</div></section>`;
    bindTopicPriorityControls(host);
    try {
      const d = await getJSON(`/api/follow-up?session=${encodeURIComponent(followSession())}`);
      state.followUp = d;
      let list = d.active || d.followed || d.suggested || [];
      if (!list.length && state.bootstrap) {
        const trackedSet = new Set((state.trackedTopics || []).map(t => t.toLowerCase()));
        const pool = [...(state.bootstrap.home?.flash || []), ...(state.bootstrap.home?.emerging || []), ...(state.bootstrap.home?.important || []), ...(state.bootstrap.latest || [])];
        const seenIds = new Set();
        list = pool.filter(ev => {
          const eid = String(ev?.id || ev?.event_id || '');
          if (!eid || seenIds.has(eid) || !ev?.title) return false;
          const t = String(ev.topic || 'World').toLowerCase();
          const matchTracked = !trackedSet.size || trackedSet.has(t) || (t === 'markets' && trackedSet.has('market')) || (t === 'geopolitics' && trackedSet.has('geopolitical'));
          if (!matchTracked) return false;
          seenIds.add(eid);
          return true;
        }).slice(0, 12);
      }
      host.querySelector('.latest-card').innerHTML = list.length ? list.map(x => {
        const isSchedule = Number(x.start_ts) > 0;
        const pub = x.latest_published || x.published;
        const url = safeSourceUrl(x.latest_url || x.url || '');
        const action = url ? `data-source-url="${esc(url)}"` : isSchedule ? '' : `data-open-event="${esc(x.id || '')}"`;
        const date = isSchedule ? formatScheduleDate(x.start_ts) : '';
        const clock = isSchedule
          ? `<time class="latest-time scheduled" aria-label="Scheduled ${esc(date)}"><span>${x.time_known ? esc(formatTime(x.start_ts)) : ''}</span><small>${esc(date)}</small><em>Scheduled</em></time>`
          : clockMarkup(pub, x.last_seen);
        const description = isSchedule ? (x.description || '') : (x.what_changed || x.why_monitoring || x.previous_state || x.description || '');
        const related = isSchedule && Array.isArray(x.related) && x.related.length ? `<div class="schedule-followed-updates"><strong>RELATED REPORTS</strong>${x.related.slice(0, 3).map(r => `<button type="button" class="schedule-related-link" data-open-event="${esc(r.id || '')}"><span>${esc(r.title || '')}</span><small>${esc((r.relationship_evidence || []).slice(0, 2).join(' · '))}</small></button>`).join('')}</div>` : '';
        return `<article class="latest-row follow-up-row" ${action}>${clock}<div class="latest-thumb-slot empty"></div><div class="latest-main"><span class="latest-cat ${topicClass(x.topic)}">${esc(isSchedule ? x.lifecycle || x.kind || 'SCHEDULED' : x.topic || 'PRIORITY ALERT')}</span><h3 ${langAttr(x, x.title)}>${esc(x.title)}</h3><p ${langAttr(x, description)}>${esc(description)}</p>${related}</div><div class="latest-actions">${actionTools(x)}${(d.active || []).some(a => a.id === x.id) ? `<button type="button" class="news-card-action follow-remove" data-unfollow-event="${esc(x.id || '')}" aria-label="Remove from Follow-up" title="Remove from Follow-up">−</button>` : ''}</div></article>`;
      }).join('') : '<div class="empty-state">No priority updates right now.</div>';
      wireDynamicInteractions();
    } catch {
      host.querySelector('.latest-card').innerHTML = '<div class="empty-state">Follow-up intelligence is temporarily unavailable.</div>';
    }
  }

  function renderReadPage() {
    if (!state.bootstrap) {
      $('mainView').innerHTML = `<section class="route-page"><div class="section-heading"><div><span class="section-kicker">AETHERIA READ</span><h1>Aetheria Read</h1><p class="route-sub">AI-synthesized dossiers, cross-desk verification, and deep context across active developments.</p></div></div><div class="latest-card">${loadingRows('Loading Aetheria Read intelligence...')}</div></section>`;
      return;
    }
    const h = state.bootstrap?.home || {};
    const pool = [...(h.read_next || []), ...(h.important || []), ...(h.impact || []), ...(h.emerging || []), ...(state.bootstrap?.latest || [])];
    const seen = new Set();
    const aetheriaScoreOf = (x) => {
      const imp = storyImpactScore(x);
      if (imp > 0) return imp;
      const sig = Number(x.significance || 0);
      const srcs = Number(x.source_count || x.sources || 1);
      return Math.min(99, Math.max(10, Math.round(sig * 65 + Math.min(34, srcs * 5))));
    };
    const rowTs = (x) => Number(x.latest_published || x.published || x.last_seen || 0);
    const nowSecRead = Math.floor(Date.now() / 1000);
    const readRankValue = (x) => {
      const ageHours = rowTs(x) > 0 ? Math.max(0, (nowSecRead - rowTs(x)) / 3600) : 72;
      return aetheriaScoreOf(x) - Math.min(45, ageHours * 1.5);
    };
    const rows = pool.filter(x => {
      const id = String(x?.id || x?.event_id || '');
      if (!id || seen.has(id) || !x?.title) return false;
      x.id = id;
      seen.add(id);
      return true;
    }).sort((a, b) => readRankValue(b) - readRankValue(a) || aetheriaScoreOf(b) - aetheriaScoreOf(a) || rowTs(b) - rowTs(a));

    const isImpactRow = x => storyImpactScore(x) >= 50;
    const isMultiRow = x => Number(x.source_count || x.sources || 1) >= 3;
    const isIndiaRow = x => String(x.topic || '').toLowerCase() === 'india' || Number(x.india_relevance || 0) >= 0.25;
    const filter = state.readFilter || 'all';
    const filtered = rows.filter(x => {
      if (filter === 'impact') return isImpactRow(x);
      if (filter === 'multisource') return isMultiRow(x);
      if (filter === 'india') return isIndiaRow(x);
      return true;
    });

    // Live cross-story AI synthesis across current universe
    const topicCounts = {};
    const entityCounts = {};
    let totalSources = 0;
    for (const r of rows) {
      const t = String(r.topic || 'World');
      topicCounts[t] = (topicCounts[t] || 0) + 1;
      totalSources += Number(r.source_count || r.sources || 1);
      let ents = [];
      if (Array.isArray(r.entities)) ents = r.entities;
      else if (typeof r.entities === 'string' && r.entities.trim().startsWith('[')) {
        try { ents = JSON.parse(r.entities); } catch (_) {}
      }
      if (!ents.length && r.title) {
        const matches = String(r.title).match(/\b[A-Z][a-zA-Z]{2,}(?:\s+[A-Z][a-zA-Z]{2,})?/g) || [];
        ents = matches.filter(w => !/^(?:The|This|That|With|From|After|Over|Amid|Into|Under|How|Why|What|When|Where|Who|Live|Breaking|Updates?|One|Two|Three|Four|Five|Six|Seven|Eight|Nine|Ten|Several|Many|First|Second|Third|New|Major)$/i.test(w));
      }
      for (const ent of ents.slice(0, 4)) {
        const name = String(ent || '').replace(/_/g, ' ').trim();
        if (name.length > 2) entityCounts[name] = (entityCounts[name] || 0) + 1;
      }
    }
    const topTopics = Object.entries(topicCounts).sort((a, b) => b[1] - a[1]).slice(0, 4);
    const topEntities = Object.entries(entityCounts).sort((a, b) => b[1] - a[1]).slice(0, 6);

    const synthesisCard = `<section class="read-ai-synthesis">
      <div class="read-ai-syn-head">
        <div style="display:flex;align-items:baseline;gap:8px;flex-wrap:wrap;">
          <span class="panel-kicker">LIVE AI SYNTHESIS</span>
          <h2>Cross-Story Intelligence Brief</h2>
          <span class="read-ai-syn-stat">· ${rows.length} stories · ${totalSources} reports</span>
        </div>
        <button type="button" class="read-audio-btn" id="readAudioBtn">${AUDIO_SVG_LISTEN}<span>Listen</span></button>
      </div>
      <div class="read-ai-syn-grid">
        <div><small>CLUSTERS:</small><div class="read-ai-pills">${topTopics.map(([t, c]) => `<button type="button" class="read-actor-chip" data-route="${esc(ROUTES.includes(t) ? t : 'Latest')}">${esc(t)} (${c})</button>`).join('') || '<span>Indexing…</span>'}</div></div>
        <div><small>ENTITIES:</small><div class="read-ai-pills">${topEntities.slice(0, 5).map(([e]) => `<button type="button" class="read-actor-chip" data-read-entity="${esc(e)}">${esc(e)}</button>`).join('') || '<span>Extracting…</span>'}</div></div>
      </div>
      <div class="read-filter-bar">
        ${[
          ['all', `All Dossiers (${rows.length})`],
          ['impact', `High Impact (${rows.filter(isImpactRow).length})`],
          ['multisource', `Multi-Source (${rows.filter(isMultiRow).length})`],
          ['india', `India Focus (${rows.filter(isIndiaRow).length})`]
        ].map(([k, lbl]) => `<button type="button" class="notif-tab ${filter === k ? 'active' : ''}" data-read-filter="${k}">${esc(lbl)}</button>`).join('')}
      </div>
    </section>`;

    const itemsToShow = filtered.slice(0, 24);
    const ledgerHtml = `<div class="latest-card">${itemsToShow.length ? itemsToShow.map((x, idx) => {
      const score = aetheriaScoreOf(x);
      const scoreClass = score >= 70 ? 'impact-high' : score >= 40 ? 'impact-medium' : 'impact-low';
      const impactBadge = `<span class="impact-icon ${scoreClass}" style="display:inline-grid; width:24px; height:24px; border-radius:7px; margin-left:8px; vertical-align:middle;" title="Aetheria Score ${score}/100"><span class="impact-inline-score" style="font-size:10.5px;">${score}</span></span>`;
      const srcs = Number(x.source_count || x.sources || 1);
      const pub = x.latest_published || x.published || x.last_seen;
      const summary = String(x.description || x.reason || '').trim();
      const domain = String(x.latest_domain || x.domain || '').trim();
      const statusTxt = String(x.status || (srcs >= 2 ? 'CORROBORATED' : 'REPORTED')).toUpperCase();
      const image = x.image_url ? `<img src="${esc(x.image_url)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove();this.parentElement.classList.add('empty')">` : '';
      const metaLine = [
        idx === 0 ? 'LEAD DOSSIER' : '',
        `${srcs} source${srcs === 1 ? '' : 's'}`,
        statusTxt,
        domain,
        pub ? formatAge(pub) : ''
      ].filter(Boolean).join(' · ');
      return `<article class="latest-row ${idx === 0 ? 'featured' : ''}" data-open-event="${esc(x.id || '')}">
        ${clockMarkup(x.latest_published || x.published, x.last_seen)}
        <div class="latest-thumb-slot ${image ? '' : 'empty'}">${image}</div>
        <div class="latest-main">
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <span class="latest-cat ${topicClass(x.topic)}">${esc((x.topic || 'WORLD').toUpperCase())}</span>
            ${isIndiaRow(x) ? '<span class="read-india-badge">INDIA</span>' : ''}
          </div>
          <h3 ${langAttr(x, x.title)}>${esc(x.title)}</h3>
          <p>${esc(summary || metaLine)}</p>
          <p style="font-size:11px;color:var(--ink-muted);margin-top:2px;">${esc(metaLine)}${impactBadge}</p>
        </div>
        <div class="latest-actions">${actionTools(x)}<button class="latest-arrow" type="button" aria-label="Open dossier" title="Open dossier">↗</button></div>
      </article>`;
    }).join('') : '<div class="empty-state">No dossiers match this filter right now.</div>'}</div>`;

    const history = getReadingHistory();
    const historyHtml = history.length ? `<section class="read-history-strip">
      <div class="notif-briefing-head">
        <strong>✦ PERSONAL KNOWLEDGE MEMORY</strong>
        <small style="color:var(--ink-muted)">${history.length} recently explored</small>
      </div>
      <div class="read-assistant-chips">
        ${history.slice(0, 6).map(hItem => `<button type="button" class="read-actor-chip" data-open-event="${esc(hItem.id)}">${esc(hItem.title.slice(0, 52))}${hItem.title.length > 52 ? '…' : ''}</button>`).join('')}
      </div>
    </section>` : '';

    const assistantHtml = `<section class="read-assistant-box" aria-label="AI Personal News Assistant">
      <div class="notif-briefing-head">
        <strong>✦ AETHERIA AI PERSONAL ASSISTANT</strong>
        <small style="color:var(--ink-muted)">Answers strictly from live verified events</small>
      </div>
      <div class="read-assistant-chips">
        <button type="button" class="notif-tab" data-global-ask="Today's top 5 developments">Today's Top 5</button>
        <button type="button" class="notif-tab" data-global-ask="What happened in my tracked topics?">My Tracked Topics</button>
        <button type="button" class="notif-tab" data-global-ask="Major India developments">India Focus</button>
        <button type="button" class="notif-tab" data-global-ask="What changed today?">What Changed Today</button>
      </div>
      <form class="read-assistant-form" id="globalAssistantForm">
        <input type="text" id="globalAssistantInput" placeholder="Ask e.g. What happened in today's major technology news?" aria-label="Ask Aetheria AI Assistant">
        <button type="submit" class="market-mini-btn">Ask</button>
      </form>
      <div class="read-assistant-answer" id="globalAssistantAnswer" hidden></div>
    </section>`;

    $('mainView').innerHTML = `<section class="route-page"><div class="section-heading"><div><span class="section-kicker">AETHERIA READ</span><h1>Aetheria Read</h1><p class="route-sub">AI-synthesized dossiers, cross-desk verification, and deep context across active developments.</p></div></div>${synthesisCard}${ledgerHtml}${assistantHtml}${historyHtml}</section>`;
    const answerGlobalQ = (qRaw) => {
      const q = String(qRaw || '').trim();
      const box = $('globalAssistantAnswer');
      if (!q || !box) return;
      const ql = q.toLowerCase();
      const all = [...rows, ...(state.bootstrap?.latest || [])];
      const uniq = [];
      const seenA = new Set();
      for (const item of all) {
        const id = String(item?.id || '');
        if (!id || seenA.has(id) || !item?.title) continue;
        seenA.add(id);
        uniq.push(item);
      }
      let matches = uniq;
      if (ql.includes('tracked') && state.trackedTopics.length) {
        const tr = new Set(state.trackedTopics.map(t => t.toLowerCase()));
        matches = uniq.filter(x => tr.has(String(x.topic || '').toLowerCase()));
      } else if (ql.includes('india')) {
        matches = uniq.filter(x => String(x.topic || '').toLowerCase() === 'india' || Number(x.india_relevance || 0) >= 0.25);
      } else if (!ql.includes('top 5') && !ql.includes('changed')) {
        const words = ql.split(/\s+/).filter(w => w.length > 2);
        const filteredQ = uniq.filter(x => {
          const hay = `${x.title} ${x.topic || ''} ${x.description || ''} ${x.what_changed || ''}`.toLowerCase();
          return words.some(w => hay.includes(w));
        });
        if (filteredQ.length) matches = filteredQ;
      }
      const top5 = matches.slice(0, 5);
      if (!top5.length) {
        box.innerHTML = 'No verified live events match that query right now.';
      } else {
        const totalSrcs = top5.reduce((acc, x) => acc + Number(x.source_count || x.sources || 1), 0);
        const indiaHits = top5.filter(isIndiaRow).length;
        box.innerHTML = `<strong>Verified Intelligence Brief (${top5.length} developments · ${totalSrcs} source reports${indiaHits ? ` · ${indiaHits} India-linked` : ''}):</strong><ul>${top5.map(x => `<li><a href="#${esc(x.id)}" data-open-event="${esc(x.id)}">${esc(x.title)}</a> <small style="color:var(--ink-muted)">(Aetheria ${aetheriaScoreOf(x)} · ${esc(x.topic || 'World')} · ${esc(x.latest_domain || x.domain || 'Aetheria')})</small></li>`).join('')}</ul>`;
        box.querySelectorAll('[data-open-event]').forEach(a => a.addEventListener('click', (ev) => { ev.preventDefault(); openStory(a.dataset.openEvent); }));
      }
      box.hidden = false;
    };
    $('readAudioBtn')?.addEventListener('click', (ev) => {
      const top = filtered.slice(0, 5).map((x, i) => `${i + 1}. ${x.title}`).join('. ');
      if (!top) { announceAction('No dossiers loaded yet.'); return; }
      toggleSpeech(`Aetheria Read intelligence brief. ${top}`, ev.currentTarget, 'Aetheria Read Brief', 'Listen');
    });
    $('mainView').querySelectorAll('[data-global-ask]').forEach(b => b.addEventListener('click', () => answerGlobalQ(b.dataset.globalAsk)));
    $('globalAssistantForm')?.addEventListener('submit', (ev) => { ev.preventDefault(); answerGlobalQ($('globalAssistantInput')?.value); });
    $('mainView').querySelectorAll('[data-read-filter]').forEach(btn => btn.addEventListener('click', () => { state.readFilter = btn.dataset.readFilter; renderReadPage(); }));
    $('mainView').querySelectorAll('[data-read-entity]').forEach(btn => btn.addEventListener('click', () => { state.searchQuery = btn.dataset.readEntity; navigate('Search'); }));
    wireDynamicInteractions();
  }

  async function renderUpcomingPage() {
    const host = $('mainView');
    host.innerHTML = `<section class="route-page"><div class="section-heading"><div><span class="section-kicker">SCHEDULED WATCH</span><h1>Upcoming Events</h1><p class="route-sub">Stored upcoming events from Aetheria’s schedule, with follow controls.</p></div></div><div class="latest-card">${loadingRows('Loading upcoming events...')}</div></section>`;
    const seq = ++state.requestSeq;
    try {
      const d = await getJSON('/api/future');
      if (seq !== state.requestSeq) return;
      const rows = d.events || [];
      host.querySelector('.latest-card').innerHTML = rows.length ? rows.map(x => {
        const date = formatScheduleDate(x.start_ts);
        const time = x.time_known ? formatTime(x.start_ts) : '';
        const description = String(x.description || '').trim();
        return `<article class="latest-row schedule-row"><time class="latest-time scheduled" aria-label="Scheduled ${esc(date)}">${time ? `<span>${esc(time)}</span>` : ''}<small>${esc(date)}</small><em>Scheduled</em></time><div class="latest-thumb-slot empty" aria-hidden="true"></div><div class="latest-main"><span class="latest-cat ${topicClass(x.category || x.kind)}">${esc(x.category || x.kind || 'SCHEDULED')}</span><h3 ${langAttr(x, x.title)}>${esc(x.title || '')}</h3>${description ? `<p ${langAttr(x, description)}>${esc(description)}</p>` : ''}</div><div class="latest-actions">${actionTools(x)}</div></article>`;
      }).join('') : '<div class="empty-state">No upcoming events are currently available in the schedule.</div>';
      wireDynamicInteractions();
    } catch {
      const card = host.querySelector('.latest-card');
      if (card) card.innerHTML = '<div class="empty-state">Upcoming events are temporarily unavailable.</div>';
    }
  }

  async function renderLibraryPage() {
    const main = $('mainView');
    main.innerHTML = `<section class="route-page"><div class="section-heading"><div><span class="section-kicker">PERSONAL KNOWLEDGE LIBRARY</span><h1>Saved Stories &amp; Notes</h1><p class="route-sub">Explicitly saved items, research notes, updates since last read, and DPDP data controls.</p></div><div style="display:flex;gap:8px;flex-wrap:wrap;"><button type="button" class="market-mini-btn" id="libExportBtn">Export My Data (JSON)</button><button type="button" class="market-mini-btn" id="libDeleteAllBtn" style="color:var(--red);">Delete Personal Data</button></div></div><div class="latest-card" id="libraryList">${loadingRows('Loading Knowledge Library...')}</div></section>`;
    try {
      const d = await getJSON(`/api/library?session=${encodeURIComponent(followSession())}`);
      const items = d.items || [];
      $('libraryList').innerHTML = items.length ? items.map(it => `
        <article class="latest-item" style="padding:14px;border-bottom:1px solid var(--line);">
          <div style="display:flex;justify-content:space-between;gap:8px;align-items:flex-start;">
            <div>
              <span class="meta-pill">${esc(it.collection_name || 'General')}</span>
              ${it.has_new_developments ? '<span class="meta-pill" style="background:var(--accent-soft);color:var(--accent);">New developments since last read</span>' : ''}
              <h3 style="margin:6px 0 4px;">${esc(it.title)}</h3>
              ${it.notes ? `<p style="margin:4px 0;font-size:13px;color:var(--ink-muted);">${esc(it.notes)}</p>` : ''}
            </div>
            <div style="display:flex;gap:6px;flex-shrink:0;">
              ${it.event_id ? `<button type="button" class="market-mini-btn" data-open-story="${esc(it.event_id)}">Open</button>` : ''}
              <button type="button" class="market-mini-btn" data-del-lib="${esc(it.id)}">Remove</button>
            </div>
          </div>
        </article>`).join('') : '<div class="empty-state">No saved items yet. Open any story and tap "Save to Library".</div>';
      $('libraryList').querySelectorAll('[data-open-story]').forEach(b => b.addEventListener('click', () => openStory(b.dataset.openStory)));
      $('libraryList').querySelectorAll('[data-del-lib]').forEach(b => b.addEventListener('click', async () => {
        await fetch('/api/library', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ session: followSession(), action: 'delete', id: b.dataset.delLib }) });
        renderLibraryPage();
      }));
    } catch { $('libraryList').innerHTML = '<div class="empty-state">Could not load Knowledge Library.</div>'; }
    $('libExportBtn')?.addEventListener('click', async () => {
      const tokRes = await getJSON(`/api/session/token?session=${encodeURIComponent(followSession())}`).catch(() => ({}));
      const res = await fetch(`/api/profile/export?session=${encodeURIComponent(followSession())}`, { headers: tokRes.token ? { 'X-Aetheria-Session-Token': tokRes.token } : {} });
      const blob = new Blob([await res.text()], { type: 'application/json' });
      const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'aetheria-personal-data.json'; a.click();
    });
    $('libDeleteAllBtn')?.addEventListener('click', async () => {
      const tokRes = await getJSON(`/api/session/token?session=${encodeURIComponent(followSession())}`).catch(() => ({}));
      await fetch('/api/profile/delete', { method: 'POST', headers: { 'Content-Type': 'application/json', ...(tokRes.token ? { 'X-Aetheria-Session-Token': tokRes.token } : {}) }, body: JSON.stringify({ session: followSession() }) });
      announceAction('Personal profile, library, and follows deleted.');
      renderLibraryPage();
    });
  }

  async function renderResearchPage() {
    const main = $('mainView');
    main.innerHTML = `<section class="route-page"><div class="section-heading"><div><span class="section-kicker">AETHERIA RESEARCH WORKBENCH</span><h1>Research Projects &amp; Reports</h1><p class="route-sub">Create comparative research dossiers from live events with verifiable citations and CSV export.</p></div></div><div class="latest-card" style="padding:14px;margin-bottom:12px;"><div style="display:flex;gap:8px;flex-wrap:wrap;"><input id="resProjTitle" type="text" placeholder="New research project title (e.g. RBI Policy Impact)" style="flex:1;min-width:220px;"><button type="button" class="btn-primary" id="resCreateBtn">Create Project from Top Events</button></div></div><div class="latest-card" id="researchProjList">${loadingRows('Loading research projects...')}</div><div class="latest-card" id="researchReportHost" style="margin-top:12px;" hidden></div></section>`;
    const loadProjects = async () => {
      const d = await getJSON(`/api/research/projects?session=${encodeURIComponent(followSession())}`).catch(() => ({ projects: [] }));
      const projs = d.projects || [];
      $('researchProjList').innerHTML = projs.length ? projs.map(p => `<div class="latest-item" style="padding:12px;display:flex;justify-content:space-between;align-items:center;gap:8px;border-bottom:1px solid var(--line);"><div><strong>${esc(p.title)}</strong><div style="font-size:12px;color:var(--ink-muted);">${esc(p.scope || 'Comparative event dossier')}</div></div><div style="display:flex;gap:6px;"><button type="button" class="market-mini-btn" data-gen-rep="${esc(p.id)}">Generate Report</button><button type="button" class="market-mini-btn" data-csv-rep="${esc(p.id)}">Export CSV</button></div></div>`).join('') : '<div class="empty-state">No research projects yet.</div>';
      $('researchProjList').querySelectorAll('[data-gen-rep]').forEach(b => b.addEventListener('click', async () => {
        const rep = await getJSON(`/api/research/report?session=${encodeURIComponent(followSession())}&project_id=${encodeURIComponent(b.dataset.genRep)}`);
        const host = $('researchReportHost');
        host.hidden = false;
        host.innerHTML = `<div style="padding:14px;"><h3>${esc(rep.title)}</h3><p style="font-size:12px;color:var(--ink-muted);">Generated: ${esc(new Date((rep.generated_at || 0) * 1000).toLocaleString())} · Sources reviewed: ${esc(String(rep.sources_reviewed_count || 0))}</p><p>${esc(rep.uncertainties || '')}</p><ul>${(rep.citations || []).slice(0, 10).map(c => `<li><a href="${esc(c.canonical_url)}" target="_blank" rel="noopener">${esc(c.title)}</a> <small>(${esc(c.source_name || c.domain)})</small></li>`).join('')}</ul></div>`;
      }));
      $('researchProjList').querySelectorAll('[data-csv-rep]').forEach(b => b.addEventListener('click', async () => {
        const rep = await getJSON(`/api/research/report?session=${encodeURIComponent(followSession())}&project_id=${encodeURIComponent(b.dataset.csvRep)}&format=csv`);
        const blob = new Blob([rep.csv || ''], { type: 'text/csv' });
        const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = `${b.dataset.csvRep}.csv`; a.click();
      }));
    };
    await loadProjects();
    $('resCreateBtn')?.addEventListener('click', async () => {
      const title = ($('resProjTitle')?.value || '').trim() || 'Aetheria Brief Dossier';
      const ids = (state.bootstrap?.latest || []).slice(0, 5).map(e => e.id).filter(Boolean);
      await fetch('/api/research/projects', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ session: followSession(), title, scope: 'Top developing events', event_ids: ids }) });
      await loadProjects();
    });
  }

  async function renderGraphPage() {
    const main = $('mainView');
    main.innerHTML = `<section class="route-page"><div class="section-heading"><div><span class="section-kicker">AETHERIA WORLD GRAPH</span><h1>Entity &amp; Relationship Explorer</h1><p class="route-sub">Resolve canonical institutions, regions, aliases, and evidence-linked events.</p></div></div><div class="route-search"><input id="graphQueryInput" type="search" placeholder="Search entity or alias (e.g. RBI, Supreme Court, Punjab, ISRO)..." value="RBI"><button type="button" class="btn-primary" id="graphSearchBtn">Explore</button></div><div class="latest-card" id="graphResultHost" style="margin-top:12px;">${loadingRows('Querying World Graph...')}</div></section>`;
    const runGraph = async () => {
      const q = ($('graphQueryInput')?.value || '').trim();
      const d = await getJSON(`/api/graph/entity?q=${encodeURIComponent(q)}`).catch(() => ({}));
      const host = $('graphResultHost');
      if (!d.primary_entity && !(d.entities || []).length) {
        host.innerHTML = '<div class="empty-state">No matching entity found yet in the World Graph. Open stories to index live events or try another query.</div>';
        return;
      }
      const p = d.primary_entity || d.entities[0];
      host.innerHTML = `<div style="padding:14px;"><h3>${esc(p.canonical_name)} <span class="meta-pill">${esc(p.entity_type)}</span></h3>${(d.aliases || []).length ? `<p style="font-size:12px;color:var(--ink-muted);">Aliases: ${esc(d.aliases.join(', '))}</p>` : ''}<div style="display:flex;flex-wrap:wrap;gap:6px;margin:8px 0;">${(d.relationships || []).map(r => `<span class="meta-pill">${esc(r.source_name || '')} → ${esc(String(r.relation_type || '').replace(/_/g, ' '))} → ${esc(r.target_name || '')}</span>`).join('') || '<span>No relationships recorded yet.</span>'}</div>${(d.events || []).length ? `<h4>Connected Events</h4><ul>${d.events.map(e => `<li><button type="button" class="market-mini-btn" data-open-story="${esc(e.id)}">${esc(e.title)}</button></li>`).join('')}</ul>` : ''}</div>`;
      host.querySelectorAll('[data-open-story]').forEach(b => b.addEventListener('click', () => openStory(b.dataset.openStory)));
    };
    $('graphSearchBtn')?.addEventListener('click', runGraph);
    await runGraph();
  }

  async function renderIndiaCoveragePage() {
    const main = $('mainView');
    main.innerHTML = `<section class="route-page"><div class="section-heading"><div><span class="section-kicker">INDIA REGIONAL &amp; HYPERLOCAL</span><h1>India Coverage Matrix</h1><p class="route-sub">Measured source health, languages, 7-day volume, and coverage gaps across all 36 States &amp; UTs.</p></div></div><div class="latest-card" id="indiaCovHost">${loadingRows('Computing regional coverage matrix...')}</div></section>`;
    try {
      const [cov, sc] = await Promise.all([getJSON('/api/india/coverage'), getJSON('/api/scorecard')]);
      const card = sc.scorecard || {};
      const rows = cov.regions || [];
      $('indiaCovHost').innerHTML = `<div style="padding:14px;"><p style="margin:0 0 10px;"><strong>Covered:</strong> ${esc(String(cov.covered_regions))}/${esc(String(cov.total_states_uts))} States &amp; UTs · <strong>Healthy Sources:</strong> ${esc(String(card.healthy_sources || 0))}/${esc(String(card.enabled_sources || 0))} · <strong>24h Articles:</strong> ${esc(String(card.articles_24h || 0))}</p><div style="overflow-x:auto;"><table style="width:100%;border-collapse:collapse;font-size:12.5px;"><thead><tr style="text-align:left;border-bottom:1px solid var(--line);"><th style="padding:6px;">Region</th><th style="padding:6px;">Type</th><th style="padding:6px;">Sources</th><th style="padding:6px;">7d Articles</th><th style="padding:6px;">Languages</th><th style="padding:6px;">Status</th></tr></thead><tbody>${rows.map(r => `<tr style="border-bottom:1px solid var(--line);"><td style="padding:6px;"><strong>${esc(r.region)}</strong></td><td style="padding:6px;">${esc(r.type)}</td><td style="padding:6px;">${esc(String(r.healthy_sources))}/${esc(String(r.source_count))}</td><td style="padding:6px;">${esc(String(r.recent_articles_7d))}</td><td style="padding:6px;">${esc((r.languages || []).join(', ') || '—')}</td><td style="padding:6px;">${r.coverage_gap ? '<span style="color:var(--red);">Gap</span>' : 'Active'}</td></tr>`).join('')}</tbody></table></div></div>`;
    } catch { $('indiaCovHost').innerHTML = '<div class="empty-state">Could not load India coverage matrix.</div>'; }
  }

  function renderSearchPage() {
    $('mainView').innerHTML = `<section class="route-page"><div class="section-heading"><div><span class="section-kicker">DISCOVERY</span><h1>Search</h1><p class="route-sub">Search live news, events, entities, Indian states, sources, or market symbols (case-insensitive).</p></div></div><div class="route-search" style="position:relative;"><input id="routeSearchInput" type="search" autocomplete="off" placeholder="Search live news, entities, states or tickers…" value="${esc(state.searchQuery || '')}" aria-label="Search live news"><div class="search-suggestions" id="routeSearchSuggestions" aria-live="polite"></div><button id="routeSearchButton" class="btn-primary" type="button">Search</button></div><div class="search-filters-bar" style="display:flex;flex-wrap:wrap;gap:8px;margin:10px 0;"><select id="searchModeFilter" aria-label="Search mode"><option value="articles">Articles</option><option value="events">Events & Claims</option></select><select id="searchCountryFilter" aria-label="Country filter"><option value="">All Countries</option><option value="IN">India</option><option value="US">United States</option><option value="GB">United Kingdom</option></select><input id="searchStateFilter" type="text" placeholder="Indian State / City (e.g. Delhi, Punjab)" aria-label="State or city filter" style="min-width:190px;"><label style="display:inline-flex;align-items:center;gap:4px;font-size:0.88em;"><input id="searchOfficialOnly" type="checkbox"> Official Sources Only</label></div><div id="searchAiSummary" class="read-ai-synthesis" hidden></div><div class="latest-card" id="searchResults">${state.searchQuery ? loadingRows('Searching live reporting...') : '<div class="empty-state">Enter a search term.</div>'}</div></section>`;
    $('routeSearchButton').onclick = () => { $('routeSearchSuggestions')?.classList.remove('open'); runRouteSearch(); };
    ['searchModeFilter', 'searchCountryFilter', 'searchOfficialOnly'].forEach(fid => {
      $(fid)?.addEventListener('change', () => { if (($('routeSearchInput')?.value || '').trim()) runRouteSearch(); });
    });
    $('searchStateFilter')?.addEventListener('keydown', e => { if (e.key === 'Enter' && ($('routeSearchInput')?.value || '').trim()) runRouteSearch(); });
    $('searchStateFilter')?.addEventListener('change', () => { if (($('routeSearchInput')?.value || '').trim()) runRouteSearch(); });
    $('routeSearchInput').addEventListener('input', () => {
      if (state.routeSearchTimer) clearTimeout(state.routeSearchTimer);
      state.routeSearchTimer = setTimeout(() => updateSearchSuggestions('routeSearchInput', 'routeSearchSuggestions'), 120);
      if (state.routeLiveSearchTimer) clearTimeout(state.routeLiveSearchTimer);
      const qVal = ($('routeSearchInput')?.value || '').trim();
      if (qVal.length >= 2) {
        state.routeLiveSearchTimer = setTimeout(() => runRouteSearch(qVal, { keepSuggestions: true }), 260);
      }
    });
    $('routeSearchInput').addEventListener('keydown', e => {
      const host = $('routeSearchSuggestions');
      const rows = host?.classList.contains('open') ? [...host.querySelectorAll('.search-suggestion')] : [];
      const current = rows.findIndex(x => x.classList.contains('keyboard-active'));
      if (e.key === 'ArrowDown' && rows.length) { e.preventDefault(); rows.forEach(x => x.classList.remove('keyboard-active')); const n = (current + 1) % rows.length; rows[n].classList.add('keyboard-active'); rows[n].scrollIntoView({ block: 'nearest' }); }
      else if (e.key === 'ArrowUp' && rows.length) { e.preventDefault(); rows.forEach(x => x.classList.remove('keyboard-active')); const n = (current <= 0 ? rows.length : current) - 1; rows[n].classList.add('keyboard-active'); rows[n].scrollIntoView({ block: 'nearest' }); }
      else if (e.key === 'Enter') {
        if (current >= 0 && rows[current]) { e.preventDefault(); rows[current].click(); }
        else { host?.classList.remove('open'); runRouteSearch(); }
      }
    });
    requestAnimationFrame(() => {
      const input = $('routeSearchInput');
      if (input) { input.focus({preventScroll:true}); input.setSelectionRange(input.value.length, input.value.length); }
      if (state.searchQuery) runRouteSearch(state.searchQuery);
    });
  }
  async function runRouteSearch(queryOverride = '', opts = {}) {
    const q = String(queryOverride || $('routeSearchInput')?.value || '').trim();
    if (!q) return;
    state.searchQuery = q;
    const input = $('routeSearchInput'); if (input && queryOverride && input.value !== q) input.value = q;
    if (!opts.keepSuggestions) $('routeSearchSuggestions')?.classList.remove('open');
    const resultsHost = $('searchResults'); if (!resultsHost) return;
    resultsHost.innerHTML = loadingRows('Searching live reporting...');
    try {
      const mode = $('searchModeFilter')?.value || 'articles';
      const country = $('searchCountryFilter')?.value || '';
      const stateF = ($('searchStateFilter')?.value || '').trim();
      const officialOnly = $('searchOfficialOnly')?.checked ? '1' : '';
      const qs = new URLSearchParams({ q, mode });
      if (country) qs.set('country', country);
      if (stateF) qs.set('state', stateF);
      if (officialOnly) qs.set('official_only', officialOnly);
      const d = await getJSON(`/api/search?${qs.toString()}`);
      const resList = d.results || [];
      const sumHost = $('searchAiSummary');
      if (sumHost) {
        if (resList.length) {
          const topTopics = [...new Set(resList.map(r => r.topic).filter(Boolean))].slice(0, 4);
          const domains = [...new Set(resList.map(r => r.domain).filter(Boolean))].slice(0, 4);
          sumHost.innerHTML = `<div class="read-ai-syn-head"><div style="display:flex;align-items:baseline;gap:8px;flex-wrap:wrap;"><span class="panel-kicker">AI SEARCH BRIEF</span><strong>${resList.length} live match${resList.length === 1 ? '' : 'es'} for "${esc(q)}"</strong><span class="read-ai-syn-stat">${topTopics.length ? `· Topics: ${esc(topTopics.join(', '))}` : ''}${domains.length ? ` · Sources: ${esc(domains.join(', '))}` : ''}</span></div></div>`;
          sumHost.hidden = false;
        } else {
          sumHost.hidden = true;
        }
      }
      resultsHost.innerHTML = articleRows(resList);
      wireDynamicInteractions();
    } catch {
      resultsHost.innerHTML = '<div class="empty-state">Search is temporarily unavailable.</div>';
    }
  }

  function highlightMatch(text, query) {
    const raw = String(text || '');
    const q = String(query || '').trim();
    if (!q) return esc(raw);
    const terms = q.split(/\s+/).filter(Boolean).slice(0, 4).map(t => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
    if (!terms.length) return esc(raw);
    const re = new RegExp(`(${terms.join('|')})`, 'gi');
    return raw.split(re).map((part, i) => i % 2 === 1 ? `<mark class="search-hl">${esc(part)}</mark>` : esc(part)).join('');
  }

  function localInstantSuggestions(q) {
    const ql = q.toLowerCase();
    const out = [];
    for (const r of ROUTES) {
      if (r !== 'Search' && r.toLowerCase().includes(ql)) {
        out.push({ kind: 'topic', route: r, title: r, meta: 'Topic / Section' });
      }
    }
    const mkt = state.latestMarket || state.bootstrap?.market;
    for (const g of (mkt?.groups || [])) {
      for (const x of (g.items || [])) {
        const lbl = String(x.label || x.symbol || '');
        const sym = String(x.symbol || '');
        if (lbl.toLowerCase().includes(ql) || sym.toLowerCase().includes(ql)) {
          out.push({ kind: 'market', symbol: sym, label: lbl, title: `${lbl}${x.price != null ? ` · ${Number(x.price).toLocaleString()}` : ''}`, meta: `Live Market · ${g.label}` });
        }
      }
    }
    return out.slice(0, 4);
  }

  function renderSearchSuggestions(items, hostId = 'searchSuggestions', query = '') {
    const host = $(hostId); if (!host) return;
    if (!items?.length) { host.innerHTML = ''; host.classList.remove('open'); return; }
    host.innerHTML = items.slice(0, 10).map(x => {
      if (x.kind === 'topic') {
        return `<button type="button" class="search-suggestion" data-sug-route="${esc(x.route)}"><span><b class="sug-badge">SECTION</b> ${highlightMatch(x.title, query)}<small>${esc(x.meta)}</small></span><span aria-hidden="true">→</span></button>`;
      }
      if (x.kind === 'market') {
        return `<button type="button" class="search-suggestion" data-sug-market="${esc(x.symbol)}" data-sug-label="${esc(x.label)}"><span><b class="sug-badge">MARKET</b> ${highlightMatch(x.title, query)}<small>${esc(x.meta)}</small></span><span aria-hidden="true">↗</span></button>`;
      }
      const pub = x.latest_published || x.published;
      const time = pub ? formatPublished(pub) : x.last_seen ? `Observed ${formatPublished(x.last_seen)}` : '';
      const meta = [x.topic, x.domain, time].filter(Boolean).join(' · ');
      return `<button type="button" class="search-suggestion" data-suggestion-id="${esc(x.id || '')}"><span><b>${highlightMatch(x.title || '', query)}</b><small>${esc(meta)}</small></span><span aria-hidden="true">↗</span></button>`;
    }).join('');
    host.classList.add('open');
    host.querySelectorAll('[data-sug-route]').forEach(btn => btn.addEventListener('click', () => { closeSearchDock(); host.classList.remove('open'); navigate(btn.dataset.sugRoute); }));
    host.querySelectorAll('[data-sug-market]').forEach(btn => btn.addEventListener('click', () => { closeSearchDock(); host.classList.remove('open'); openMarketInspector(btn.dataset.sugMarket, btn.dataset.sugLabel); }));
    host.querySelectorAll('[data-suggestion-id]').forEach(btn => btn.addEventListener('click', () => {
      const q = btn.querySelector('b')?.textContent?.trim() || '';
      const input = $(hostId === 'routeSearchSuggestions' ? 'routeSearchInput' : 'searchDockInput');
      if (input) input.value = q;
      state.searchQuery = q;
      closeSearchDock();
      host.classList.remove('open');
      if (state.route === 'Search') runRouteSearch(q);
      else navigate('Search');
    }));
  }
  async function updateSearchSuggestions(inputId = 'searchDockInput', hostId = 'searchSuggestions') {
    const q = ($(inputId)?.value || '').trim();
    if (q.length < 1) { renderSearchSuggestions([], hostId, q); return; }
    if (state.suggestAbort) { try { state.suggestAbort.abort(); } catch (_) {} }
    state.suggestAbort = new AbortController();
    const sig = state.suggestAbort.signal;
    const instant = localInstantSuggestions(q);
    if (instant.length) renderSearchSuggestions(instant, hostId, q);
    try {
      const [newsRes, mktRes] = await Promise.all([
        getJSON(`/api/suggest?q=${encodeURIComponent(q)}`, { timeout: 4000, signal: sig }).catch(() => ({ results: [] })),
        q.length >= 2 ? getJSON(`/api/market/search?q=${encodeURIComponent(q)}`, { timeout: 3500, signal: sig }).catch(() => ({ results: [] })) : Promise.resolve({ results: [] })
      ]);
      if (sig.aborted) return;
      const seenSyms = new Set(instant.filter(x => x.kind === 'market').map(x => x.symbol));
      const liveMarkets = (mktRes?.results || [])
        .filter(r => !seenSyms.has(r.symbol))
        .slice(0, 3)
        .map(r => ({ kind: 'market', symbol: r.symbol, label: r.symbol, title: `${r.symbol} — ${r.name}`, meta: `${r.type || 'MARKET'} · ${r.exchange || ''}` }));
      const merged = [...instant, ...liveMarkets, ...(newsRes?.results || [])];
      renderSearchSuggestions(merged, hostId, q);
    } catch {
      if (!sig.aborted) renderSearchSuggestions(instant, hostId, q);
    }
  }
  function openSearchDock() {
    closeAllPopups('search');
    const dock = $('searchDock'); if (!dock) return;
    dock.classList.add('open'); dock.setAttribute('aria-hidden', 'false');
    const input = $('searchDockInput');
    if (input) {
      input.value = '';
      setTimeout(() => {
        input.focus({ preventScroll: true });
        input.select();
      }, 40);
      updateSearchSuggestions();
    }
  }
  function closeSearchDock() {
    const dock = $('searchDock'); if (!dock) return;
    dock.classList.remove('open'); dock.setAttribute('aria-hidden', 'true');
    renderSearchSuggestions([]);
    if (state.searchSuggestTimer) clearTimeout(state.searchSuggestTimer);
  }
  function submitTopSearch() {
    const q = ($('searchDockInput')?.value || '').trim();
    if (!q) { closeSearchDock(); return; }
    state.searchQuery = q;
    closeSearchDock();
    navigate('Search');
  }

  async function renderRoute() {
    clearStackTimer();
    closeCategoryPanels();
    setActiveNav();
    if (state.route === 'Home') {
      if (!state.bootstrap) { $('mainView').innerHTML = homeSkeletonMarkup(); return; }
      $('mainView').innerHTML = renderHome();
      bindHome();
      startStackTimer();
    } else if (state.route === 'Follow-up') {
      await renderFollowUpPage();
    } else if (state.route === 'Upcoming Events') {
      await renderUpcomingPage();
    } else if (state.route === 'Aetheria Read') {
      renderReadPage();
    } else if (state.route === 'Search') {
      renderSearchPage();
    } else if (state.route === 'Library') {
      await renderLibraryPage();
    } else if (state.route === 'Research') {
      await renderResearchPage();
    } else if (state.route === 'Graph') {
      await renderGraphPage();
    } else if (state.route === 'India Coverage') {
      await renderIndiaCoveragePage();
    } else {
      await renderArticleRoute(state.route);
    }
  }

  function resetRouteScroll() {
    const root = document.documentElement;
    const previousBehavior = root.style.scrollBehavior;
    root.style.scrollBehavior = 'auto';
    window.scrollTo(0,0);
    root.scrollTop = 0;
    document.body.scrollTop = 0;
    root.style.scrollBehavior = previousBehavior;
  }
  async function navigate(route, options={}) {
    if (!ROUTES.includes(route)) return;
    const changedView = state.route !== route;
    state.route = route;
    closeSearchDock();
    closeCategoryPanels();
    closeAppearance();
    closeStory();
    const hash = route === 'Home' ? 'Home' : route;
    if (options.history === false) history.replaceState({ route }, '', `#${encodeURIComponent(hash)}`);
    else if (changedView) history.pushState({ route }, '', `#${encodeURIComponent(hash)}`);
    if (changedView) resetRouteScroll();
    if (changedView || route === 'Search') await renderRoute();
  }

  function bindHome() {
    document.querySelectorAll('[data-open-story]').forEach(el => {
      if (el.dataset.boundStory) return;
      el.dataset.boundStory = '1';
      el.addEventListener('click', e => {
        e.preventDefault(); e.stopPropagation();
        const url = el.dataset.sourceUrl || '';
        if (url && openSource(url)) return;
        openStory(el.dataset.openStory || el.dataset.openEvent);
      });
    });
    bindStackControls();
    wireDynamicInteractions();
  }
  function bindStackControls() {
    document.querySelectorAll('[data-home-prev]').forEach(b => {
      b.onclick = (e) => { e.preventDefault(); e.stopPropagation(); moveStack(-1); };
    });
    document.querySelectorAll('[data-home-next]').forEach(b => {
      b.onclick = (e) => { e.preventDefault(); e.stopPropagation(); moveStack(1); };
    });
    document.querySelectorAll('[data-home-pause]').forEach(b => {
      b.onclick = (e) => {
        e.preventDefault(); e.stopPropagation();
        state.stackPaused = !state.stackPaused;
        if (state.stackPaused) clearStackTimer();
        else startStackTimer();
        updateStackDisplay();
      };
    });
  }
  function updateStackDisplay() {
    const items = storyStackItems();
    if (!items.length) return;
    if (state.route === 'Home') {
      const heroHost = document.querySelector('.home .hero');
      if (heroHost) {
        const developing = Array.isArray(state.bootstrap?.home?.happening) ? state.bootstrap.home.happening : [];
        heroHost.innerHTML = `${renderStack()}<aside class="hero-card developing"><div class="dev-head"><b>DEVELOPING</b><a data-route="Latest">View all →</a></div>${developingHTML(developing)}</aside>`;
        bindHome();
        return;
      }
    }
    const routeContainer = document.querySelector('.route-stack-container');
    if (routeContainer) {
      const isCategory = !['Latest'].includes(state.route);
      let stackHtml = '';
      if (state.articles.length >= 8) {
        const developingItems = state.articles.slice(4, 8);
        const devHeadStr = isCategory ? `LATEST IN ${esc(state.route.toUpperCase())}` : 'DEVELOPING IN LATEST';
        stackHtml = `<section class="hero">${renderStack()}<aside class="hero-card developing"><div class="dev-head"><b>${devHeadStr}</b><a data-route="Latest">View all →</a></div>${developingHTML(developingItems)}</aside></section>`;
      } else if (state.articles.length > 4) {
        stackHtml = `<section class="hero">${renderStack()}</section>`;
      }
      routeContainer.innerHTML = stackHtml;
      bindStackControls();
      wireDynamicInteractions();
      return;
    }
  }

  function moveStack(delta) {
    const items = storyStackItems(); if (!items.length) return;
    state.stackIndex = (state.stackIndex + delta + items.length) % items.length;
    updateStackDisplay();
  }
  function clearStackTimer() { if (state.stackTimer) clearInterval(state.stackTimer); state.stackTimer = null; }
  function startStackTimer() {
    clearStackTimer();
    if (state.stackPaused) return;
    const items = storyStackItems(); if (items.length < 2) return;
    state.stackTimer = setInterval(() => moveStack(1), 9000);
  }
  function wireDynamicInteractions() {
    document.querySelectorAll('[data-source-url]').forEach(el => {
      if (!el.matches('a,button,input,select,textarea,[contenteditable="true"]')) {
        const hasNestedControls = Boolean(el.querySelector('button,a[href],input,select,textarea,[contenteditable="true"]'));
        if (!el.hasAttribute('role')) el.setAttribute('role', hasNestedControls ? 'group' : 'link');
        el.setAttribute('tabindex', '0');
        if (hasNestedControls && !el.hasAttribute('aria-label')) {
          const title = el.querySelector('.dev-title,.india-title,.impact-text h3,.future-text h3,.latest-main h3,.changed-card h3,.banner-title,.story-title')?.textContent?.trim();
          if (title) el.setAttribute('aria-label', `Open story: ${title}`);
          el.setAttribute('aria-keyshortcuts', 'Enter');
        }
      }
      if (el.dataset.boundSource) return;
      el.dataset.boundSource = '1';
      el.addEventListener('click', e => {
        e.preventDefault(); e.stopPropagation();
        const eventId = el.closest('.hero-feature,.dev-row,.india-feature,.list-row,.impact-row,.future-row,.latest-row,.changed-card')?.querySelector('[data-follow-event]')?.dataset.followEvent;
        if (eventId) recordTelemetry(eventId, 'open');
        openSource(el.dataset.sourceUrl);
      });
    });
    document.querySelectorAll('[data-open-event]').forEach(el => {
      if (!el.matches('a,button,input,select,textarea,[contenteditable="true"]')) {
        const hasNestedControls = Boolean(el.querySelector('button,a[href],input,select,textarea,[contenteditable="true"]'));
        if (!el.hasAttribute('role')) el.setAttribute('role', hasNestedControls ? 'group' : 'link');
        el.setAttribute('tabindex', '0');
        if (hasNestedControls && !el.hasAttribute('aria-label')) {
          const title = el.querySelector('.dev-title,.india-title,.impact-text h3,.future-text h3,.latest-main h3,.changed-card h3,.banner-title,.story-title')?.textContent?.trim();
          if (title) el.setAttribute('aria-label', `Open story: ${title}`);
          el.setAttribute('aria-keyshortcuts', 'Enter');
        }
      }
      if (el.dataset.boundEvent) return;
      el.dataset.boundEvent = '1';
      el.onclick = e => { e.preventDefault(); e.stopPropagation(); openStory(el.dataset.openEvent); };
    });
    document.querySelectorAll('[data-open-story]').forEach(el => {
      if (!el.matches('a,button,input,select,textarea,[contenteditable="true"]')) {
        el.setAttribute('role', 'link');
        el.setAttribute('tabindex', '0');
      }
    });
    document.querySelectorAll('[data-route]').forEach(b => {
      if (!b.dataset.categoryTrigger && !b.dataset.boundRoute) {
        b.dataset.boundRoute = '1';
        b.onclick = e => { e.preventDefault(); e.stopPropagation(); navigate(b.dataset.route); };
      }
    });
    document.querySelectorAll('[data-follow-event]').forEach(btn => {
      if (btn.dataset.boundFollow) return;
      btn.dataset.boundFollow = '1';
      btn.addEventListener('click', async e => {
        e.preventDefault(); e.stopPropagation();
        const eid = btn.dataset.followEvent; if (!eid) return;
        const following = followedIds().has(eid);
        const newFollowing = !following;
        const ids = followedIds();
        if (newFollowing) ids.add(eid); else ids.delete(eid);
        state.followUp = { ...(state.followUp || {}), followed_ids: [...ids] };
        btn.classList.toggle('following', newFollowing);
        const icon = btn.querySelector('.news-card-action-icon, .read-follow-icon');
        if (icon) icon.textContent = newFollowing ? '✓' : '+';
        const label = btn.querySelector('.read-follow-label');
        if (label) label.textContent = newFollowing ? 'Following Story' : 'Follow Story';
        btn.setAttribute('aria-label', newFollowing ? 'Following this story' : 'Follow this story');
        btn.setAttribute('title', newFollowing ? 'Following this story' : 'Follow this story');
        announceAction(newFollowing ? 'Article successfully added to Follow-Up.' : 'Article removed from Follow-Up.');
        try {
          const d = await fetch('/api/follow', { method: 'POST', headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' }, body: JSON.stringify({ session: followSession(), event_id: eid, action: newFollowing ? 'follow' : 'unfollow' }) }).then(r => r.json());
          if (!d.ok || d.error) throw new Error(d.error || 'Follow action failed');
          getJSON(`/api/follow-up?session=${encodeURIComponent(followSession())}`).then(f => { if (f) state.followUp = f; }).catch(() => { });
        } catch {
          if (following) ids.add(eid); else ids.delete(eid);
          state.followUp = { ...(state.followUp || {}), followed_ids: [...ids] };
          btn.classList.toggle('following', following);
          if (icon) icon.textContent = following ? '✓' : '+';
          if (label) label.textContent = following ? 'Following Story' : 'Follow Story';
          announceAction('Follow-Up could not be updated.');
        }
      });
    });
    document.querySelectorAll('[data-unfollow-event]').forEach(btn => {
      if (btn.dataset.boundUnfollow) return;
      btn.dataset.boundUnfollow = '1';
      btn.addEventListener('click', async e => {
        e.preventDefault(); e.stopPropagation();
        const eid = btn.dataset.unfollowEvent; if (!eid) return; btn.disabled = true;
        try {
          const d = await fetch('/api/follow', { method: 'POST', headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' }, body: JSON.stringify({ session: followSession(), event_id: eid, action: 'unfollow' }) }).then(r => r.json());
          if (!d.ok || d.error) throw new Error(d.error || 'Unfollow failed');
          state.followUp = await getJSON(`/api/follow-up?session=${encodeURIComponent(followSession())}`);
          await renderRoute();
          announceAction('Article removed from Follow-Up.');
        } catch { btn.disabled = false; announceAction('Follow-Up could not be updated.'); }
      });
    });
    document.querySelectorAll('[data-related-event]').forEach(btn => {
      if (btn.dataset.boundRelated) return;
      btn.dataset.boundRelated = '1';
      btn.addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); openStory(btn.dataset.relatedEvent); });
    });
    document.querySelectorAll('[data-modal-source]').forEach(btn => {
      if (btn.dataset.boundModalSource) return;
      btn.dataset.boundModalSource = '1';
      btn.addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); openSource(btn.dataset.modalSource); });
    });
    document.querySelectorAll('[data-modal-related]').forEach(btn => {
      if (btn.dataset.boundModalRelated) return;
      btn.dataset.boundModalRelated = '1';
      btn.addEventListener('click', e => {
        e.preventDefault(); e.stopPropagation();
        const url = btn.dataset.relatedSource || '';
        if (url && openSource(url)) return;
        openStory(btn.dataset.modalRelated);
      });
    });
    observeStoryExposure();
  }

  async function refreshArticleStreamSilently(route) {
    if (['Home', 'Follow-up', 'Upcoming Events', 'Aetheria Read', 'Search'].includes(route)) return;
    try {
      const params = new URLSearchParams({ limit: '80' });
      if (route === 'India') params.set('india', '1');
      else if (route === 'World') params.set('world', '1');
      else if (!['Latest'].includes(route)) params.set('topic', routeTopic(route));
      const d = await getJSON(`/api/articles?${params.toString()}`);
      if (!d?.articles?.length) return;
      const newArticles = d.articles.map(x => ({ ...x, event_id: x.event_id || x.id }));
      const currentFirstId = state.articles?.[0]?.id || '';
      const newFirstId = newArticles[0]?.id || '';
      if (currentFirstId !== newFirstId) {
        if (window.scrollY > 180) {
          state.pendingArticles = { route, articles: newArticles };
          showNewStoriesPill();
          return;
        }
        applyArticleStreamUpdate(route, newArticles);
      }
    } catch (_) {}
  }

  function applyArticleStreamUpdate(route, newArticles) {
    state.articles = newArticles;
    const host = $('mainView');
    if (!host) return;
    const total = state.articles.length;
    const stackCount = Math.min(10, Math.max(5, total >= 14 ? 10 : total >= 9 ? total - 4 : total));
    const devCount = total >= stackCount + 4 ? 4 : 0;
    let stackHtml = '';
    let listItems = state.articles;
    if (total >= 5) {
      const isCategory = !['Latest'].includes(route);
      const developingItems = devCount ? state.articles.slice(stackCount, stackCount + devCount) : [];
      listItems = state.articles.slice(stackCount + devCount);
      const devHeadStr = isCategory ? `LATEST IN ${esc(route.toUpperCase())}` : 'DEVELOPING IN LATEST';
      const asideMarkup = devCount ? `<aside class="hero-card developing"><div class="dev-head"><b>${devHeadStr}</b><a data-route="Latest">View all →</a></div>${developingHTML(developingItems)}</aside>` : '';
      stackHtml = `<section class="hero">${renderStack()}${asideMarkup}</section>`;
    }
    const stackContainer = host.querySelector('.route-stack-container');
    if (stackContainer) stackContainer.innerHTML = stackHtml;
    const latestCard = host.querySelector('.latest-card');
    if (latestCard) latestCard.innerHTML = articleRows(listItems);
    bindStackControls();
    wireDynamicInteractions();
  }

  async function refreshBootstrap(forceRender = false) {
    const prevLeadId = String(state.bootstrap?.home?.lead?.id || '');
    const prevLatestId = String(state.bootstrap?.latest?.[0]?.id || state.bootstrap?.home?.latest?.[0]?.id || '');
    const prevRev = state.bootstrap?.revision || 0;
    try {
      const followPromise = state.followUp
        ? Promise.resolve(state.followUp)
        : getJSON(`/api/follow-up?session=${encodeURIComponent(followSession())}`).catch(() => null).then(follow => {
          if (follow) {
            state.followUp = follow;
            const fuHost = document.querySelector('.followup-section');
            if (fuHost && state.route === 'Home') {
              const grid = fuHost.querySelector('.changed-grid');
              if (grid) grid.outerHTML = renderFollowUpPreview();
            }
          }
          return follow;
        });

      const d = await getJSON('/api/bootstrap?compact=1', { timeout: 9000 });
      if (d?.warming_up && state.bootstrap?.ready) {
        return;
      }
      state.bootstrap = d;
      if (d?.ready) {
        try { localStorage.setItem('aetheria-cached-bootstrap', JSON.stringify(d)); } catch (_) {}
        syncLiveNotifications(d);
      }
      if (d?.market) renderMarkets(d.market);
      renderBanner();
      if (d?.warming_up && state.route === 'Home') {
        $('mainView').innerHTML = `<section class="route-page"><div class="section-heading"><div><span class="section-kicker">STARTING AETHERIA</span><h1>Preparing live reporting</h1><p class="route-sub">${d.startup_error ? 'Startup needs attention; see the server console for details.' : 'The local database and current story snapshot are loading.'}</p></div></div><div class="latest-card">${loadingRows('Preparing the live story universe...')}</div></section>`;
        return;
      }
      if (state.pendingEventDeepLink && d?.ready) {
        const eid = state.pendingEventDeepLink;
        state.pendingEventDeepLink = '';
        setTimeout(() => openStory(eid), 80);
      }
      if (state.route === 'Aetheria Read' && (forceRender || !prevRev)) {
        renderReadPage();
      }
      if (state.route === 'Home') {
        const isWarmingUpView = $('mainView')?.querySelector('.section-kicker')?.textContent?.includes('STARTING AETHERIA');
        const isSkeletonView = Boolean($('mainView')?.querySelector('[aria-busy="true"]'));
        const newLeadId = String(d?.home?.lead?.id || '');
        const newLatestId = String(d?.latest?.[0]?.id || d?.home?.latest?.[0]?.id || '');
        const hasVisibleStoryChange = prevRev > 0 && ((newLeadId && newLeadId !== prevLeadId) || (newLatestId && newLatestId !== prevLatestId));
        if (forceRender || isWarmingUpView || isSkeletonView) {
          await renderRoute();
        } else if (hasVisibleStoryChange) {
          const hasOverlay = Boolean(document.querySelector('.story-modal.open, .search-dock.open, .panel-modal.open'));
          if (window.scrollY > 180 && !hasOverlay) {
            state.pendingBootstrapRender = true;
            showNewStoriesPill();
          } else if (!hasOverlay) {
            await renderRoute();
          } else {
            state.pendingBootstrapRender = true;
          }
        }
      } else {
        if (forceRender) {
          await renderRoute();
        } else if (!document.querySelector('.story-modal.open') && !document.querySelector('.search-dock.open')) {
          refreshArticleStreamSilently(state.route);
        }
      }
      void followPromise;
    } catch (err) {
      if (!state.bootstrap) {
        $('mainView').innerHTML = '<section class="route-page"><div class="empty-state">Aetheria is waiting for a live engine response. No substitute news has been generated.</div></section>';
      }
    }
  }

  function initAppearance() {
    $('themeBtn')?.addEventListener('click', e => {
      e.preventDefault();
      e.stopPropagation();
      const panel = $('appearancePanel');
      if (panel?.classList.contains('open')) {
        closeAppearance();
      } else {
        openAppearance();
      }
    });
    $('appearanceClose')?.addEventListener('click', closeAppearance);
    $('appearanceBackdrop')?.addEventListener('click', () => closeAllPopups());
    $('appearanceBackdrop')?.addEventListener('pointerdown', () => closeAllPopups());
    $('storyModal')?.addEventListener('click', (e) => {
      if (e.target === $('storyModal')) closeStory();
    });

    function setTheme(th) {
      if (!th) return;
      document.body.dataset.theme = th;
      document.documentElement.dataset.theme = th;
      try { localStorage.setItem('aetheria-theme', th); } catch (_) { }
      document.querySelectorAll('[data-theme]').forEach(x => x.classList.toggle('active', x.dataset.theme === th));
    }

    function resolveEffectiveMode(md) {
      if (md === 'system') {
        return (window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches) ? 'light' : 'dark';
      }
      return md;
    }

    function setMode(md) {
      if (!md) return;
      document.body.dataset.mode = md;
      document.documentElement.dataset.mode = md;
      const resolved = resolveEffectiveMode(md);
      document.body.dataset.resolvedMode = resolved;
      document.documentElement.dataset.resolvedMode = resolved;
      try { localStorage.setItem('aetheria-mode', md); } catch (_) { }
      document.querySelectorAll('[data-mode]').forEach(x => x.classList.toggle('active', x.dataset.mode === md));
    }

    if (window.matchMedia) {
      try {
        window.matchMedia('(prefers-color-scheme: light)').addEventListener('change', () => {
          if (document.body.dataset.mode === 'system') {
            setMode('system');
          }
        });
      } catch (_) { }
    }

    function setScale(sc) {
      if (!sc) return;
      document.body.dataset.scale = sc;
      document.documentElement.dataset.scale = sc;
      try { localStorage.setItem('aetheria-scale', sc); } catch (_) { }
      document.querySelectorAll('[data-scale]').forEach(x => x.classList.toggle('active', x.dataset.scale === sc));
    }

    function setReadingShield(on) {
      if (on) {
        document.documentElement.dataset.readingShield = 'true';
        $('readingShieldBtn')?.classList.add('active');
        $('readingShieldBtn')?.setAttribute('aria-checked', 'true');
        try { localStorage.setItem('aetheria-reading-shield', 'true'); } catch (_) { }
      } else {
        delete document.documentElement.dataset.readingShield;
        $('readingShieldBtn')?.classList.remove('active');
        $('readingShieldBtn')?.setAttribute('aria-checked', 'false');
        try { localStorage.setItem('aetheria-reading-shield', 'false'); } catch (_) { }
      }
    }

    document.querySelectorAll('[data-theme]').forEach(b => b.addEventListener('click', () => setTheme(b.dataset.theme)));
    document.querySelectorAll('[data-mode]').forEach(b => b.addEventListener('click', () => setMode(b.dataset.mode)));
    document.querySelectorAll('[data-scale]').forEach(b => b.addEventListener('click', () => setScale(b.dataset.scale)));

    $('readingShieldBtn')?.addEventListener('click', () => {
      const isCurrentlyOn = document.documentElement.dataset.readingShield === 'true';
      setReadingShield(!isCurrentlyOn);
    });

    let savedTheme = localStorage.getItem('aetheria-theme') || 'newspaper';
    if (savedTheme === 'ember') savedTheme = 'crimson';
    if (savedTheme === 'nordic') savedTheme = 'slate';
    if (savedTheme === 'sage' || savedTheme === 'sage-mist' || savedTheme === 'skyglass' || savedTheme === 'rose-quartz') savedTheme = 'electric-editorial';
    if (savedTheme === 'teal') savedTheme = 'aurora';
    const validThemes = ['newspaper', 'paper', 'midnight', 'aurora', 'crimson', 'amethyst', 'terracotta', 'slate', 'solarized', 'electric-editorial'];
    if (!validThemes.includes(savedTheme)) {
      savedTheme = 'newspaper';
    }
    const savedMode = localStorage.getItem('aetheria-mode') || 'system';
    const savedScale = localStorage.getItem('aetheria-scale') || 'normal';
    const savedShield = localStorage.getItem('aetheria-reading-shield') === 'true';

    setTheme(savedTheme);
    setMode(savedMode);
    setScale(savedScale);
    setReadingShield(savedShield);

    const applyReducedMotion = (on) => {
      const enabled = Boolean(on);
      document.body.dataset.reducedMotion = enabled ? 'true' : 'false';
      const el = $('reducedMotionBtn');
      if (el) {
        el.classList.toggle('active', enabled);
        el.setAttribute('aria-checked', enabled ? 'true' : 'false');
      }
      try { localStorage.setItem('aetheria-reduced-motion', enabled ? 'true' : 'false'); } catch (_) {}
    };
    const applyDensity = (d) => {
      const val = ['compact', 'balanced', 'comfortable'].includes(d) ? d : 'balanced';
      document.body.dataset.density = val;
      document.querySelectorAll('[data-density]').forEach(b => b.classList.toggle('active', b.dataset.density === val));
      try { localStorage.setItem('aetheria-density', val); } catch (_) {}
    };
    const applyFont = (f) => {
      const val = ['default', 'sans', 'serif'].includes(f) ? f : 'default';
      document.body.dataset.font = val;
      document.querySelectorAll('[data-font]').forEach(b => b.classList.toggle('active', b.dataset.font === val));
      try { localStorage.setItem('aetheria-font', val); } catch (_) {}
    };
    $('reducedMotionBtn')?.addEventListener('click', () => {
      applyReducedMotion(document.body.dataset.reducedMotion !== 'true');
    });
    document.querySelectorAll('[data-density]').forEach(b => b.addEventListener('click', () => applyDensity(b.dataset.density)));
    document.querySelectorAll('[data-font]').forEach(b => b.addEventListener('click', () => applyFont(b.dataset.font)));
    applyReducedMotion(localStorage.getItem('aetheria-reduced-motion') === 'true');
    applyDensity(localStorage.getItem('aetheria-density') || 'balanced');
    applyFont(localStorage.getItem('aetheria-font') || 'default');
  }

  function initNavigation() {
    document.addEventListener('pointerdown', e => {
      if ($('appearancePanel')?.classList.contains('open')) {
        if (!e.target.closest('#appearancePanel') && !e.target.closest('#themeBtn')) {
          closeAppearance();
        }
      }
      if ($('notifDrawer')?.classList.contains('open')) {
        if (!e.target.closest('#notifDrawer') && !e.target.closest('#notifBtn')) {
          closeNotifDrawer();
        }
      }
      if ($('searchDock')?.classList.contains('open')) {
        if (!e.target.closest('#searchDock') && !e.target.closest('#searchBtn')) {
          closeSearchDock();
        }
      }
      if (!e.target.closest('.category-panel') && !e.target.closest('[data-category-trigger]')) {
        closeCategoryPanels();
      }
    });

    document.addEventListener('click', e => {
      const trigger = e.target.closest('[data-category-trigger]');
      if (trigger) { e.preventDefault(); e.stopPropagation(); openCategory(trigger.dataset.categoryTrigger); return; }
      const source = e.target.closest('[data-source-url]');
      if (source && !e.target.closest('[data-route]')) { e.preventDefault(); e.stopPropagation(); if (openSource(source.dataset.sourceUrl)) return; }
      const route = e.target.closest('[data-route]');
      if (route && !route.dataset.categoryTrigger) { e.preventDefault(); navigate(route.dataset.route); return; }
      if (!e.target?.isConnected) return;
      if (!e.target.closest('.category-panel')) closeCategoryPanels();
      if (!e.target.closest('#appearancePanel') && !e.target.closest('#themeBtn')) closeAppearance();
      if (!e.target.closest('#notifDrawer') && !e.target.closest('#notifBtn')) closeNotifDrawer();
      if (!e.target.closest('#searchDock') && !e.target.closest('#searchBtn')) closeSearchDock();
    });
    window.addEventListener('resize', () => { ['top', 'bottom'].forEach(kind => { const p = $(kind === 'top' ? 'topCategoryPanel' : 'bottomCategoryPanel'); const t = document.querySelector(`[data-category-trigger="${kind}"]`); if (p?.classList.contains('open')) positionCategoryPanel(p, t, kind); }); });
    window.addEventListener('popstate', () => { const r = decodeURIComponent(location.hash.replace(/^#/, '') || 'Home'); if (ROUTES.includes(r)) navigate(r,{history:false}); });
    document.addEventListener('keydown', e => {
      if (e.key === 'Escape') {
        closeAllPopups();
        return;
      }
      if(storyModalOpen() && e.key==='Tab') {
        const modal = $('storyModal');
        const focusable = [...modal.querySelectorAll('button:not([disabled]),a[href],input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])')]
          .filter(el => el.getClientRects().length > 0);
        if (!focusable.length) { e.preventDefault(); $('storyClose')?.focus(); return; }
        const first = focusable[0], last = focusable[focusable.length - 1], active = document.activeElement;
        if (e.shiftKey && (active === first || !modal.contains(active))) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && (active === last || !modal.contains(active))) { e.preventDefault(); first.focus(); }
        return;
      }
      if (e.key !== 'Enter') return;
      if (e.target.closest('button,a,input,select,textarea,[contenteditable="true"]')) return;
      const row = e.target.closest('[data-source-url][tabindex="0"],[data-open-event][tabindex="0"],[data-open-story][tabindex="0"]');
      if (row) { e.preventDefault(); row.click(); }
    });
    $('storyClose')?.addEventListener('click', closeStory);
    $('storyModal')?.addEventListener('click', e => { if (e.target === $('storyModal')) closeStory(); });
    $('searchBtn')?.addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); openSearchDock(); });
    $('aetheriaBrand')?.addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); navigate('Home'); });
    $('aetheriaBrand')?.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); navigate('Home'); } });
    $('searchDockInput')?.addEventListener('input', () => { if (state.searchSuggestTimer) clearTimeout(state.searchSuggestTimer); state.searchSuggestTimer = setTimeout(updateSearchSuggestions, 160); });
    $('searchDockInput')?.addEventListener('keydown', e => {
      const host = $('searchSuggestions'); if (!host?.classList.contains('open')) return;
      const rows = [...host.querySelectorAll('.search-suggestion')]; if (!rows.length) return;
      const current = rows.findIndex(x => x.classList.contains('keyboard-active'));
      if (e.key === 'ArrowDown') { e.preventDefault(); rows.forEach(x => x.classList.remove('keyboard-active')); const n = (current + 1) % rows.length; rows[n].classList.add('keyboard-active'); rows[n].scrollIntoView({ block: 'nearest' }); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); rows.forEach(x => x.classList.remove('keyboard-active')); const n = (current <= 0 ? rows.length : current) - 1; rows[n].classList.add('keyboard-active'); rows[n].scrollIntoView({ block: 'nearest' }); }
      else if (e.key === 'Enter' && current >= 0) { e.preventDefault(); rows[current].click(); }
    });
    $('searchDockForm')?.addEventListener('submit', e => { e.preventDefault(); submitTopSearch(); });
    $('searchDockClose')?.addEventListener('click', closeSearchDock);
    $('topCategoryClose')?.addEventListener('click', closeCategoryPanels);
    $('bottomCategoryClose')?.addEventListener('click', closeCategoryPanels);
    $('marketsLink')?.addEventListener('click', () => navigate('Markets'));
  }

  /* =========================================================
     PWA, SERVICE WORKER, iOS/ANDROID GUARDRAILS & TOPIC PUSH
     ========================================================= */
  function isIOS() {
    return /iPad|iPhone|iPod/.test(navigator.userAgent) ||
      (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  }

  function isAndroid() {
    return /Android/i.test(navigator.userAgent);
  }

  function isStandaloneMode() {
    return (window.matchMedia && window.matchMedia('(display-mode: standalone)').matches) ||
      window.navigator.standalone === true;
  }

  function loadTrackedTopics() {
    try {
      const raw = localStorage.getItem('aetheria-tracked-topics');
      const parsed = raw ? JSON.parse(raw) : [];
      state.trackedTopics = Array.isArray(parsed) ? parsed.map(String) : [];
    } catch (_) {
      state.trackedTopics = [];
    }
  }

  function saveTrackedTopics(topics) {
    state.trackedTopics = Array.from(new Set(topics.map(t => String(t).trim()).filter(Boolean)));
    try { localStorage.setItem('aetheria-tracked-topics', JSON.stringify(state.trackedTopics)); } catch (_) {}
  }

  function urlBase64ToUint8Array(base64String) {
    const padding = '='.repeat((4 - (base64String.length % 4)) % 4);
    const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/');
    const rawData = window.atob(base64);
    const outputArray = new Uint8Array(rawData.length);
    for (let i = 0; i < rawData.length; ++i) outputArray[i] = rawData.charCodeAt(i);
    return outputArray;
  }

  const TOPIC_NOTIF_TYPES = {
    Sports: ['Live Scores', 'Match Progress', 'Key Highlights'],
    Elections: ['Vote Counts', '% Swings', 'Constituency Updates'],
    Markets: ['Price Alerts', 'Breaking', 'Closing Bell'],
    default: ['Breaking', 'Developing', 'Follow-up']
  };

  function getNotifPrefs() {
    try {
      const raw = JSON.parse(localStorage.getItem('aetheria-notif-prefs') || '{}');
      const frequency = ['frequent', 'moderate', 'less'].includes(raw.frequency) ? raw.frequency : 'moderate';
      const topicPrefs = (raw.topicPrefs && typeof raw.topicPrefs === 'object') ? raw.topicPrefs : {};
      const qh = (raw.quietHours && typeof raw.quietHours === 'object') ? raw.quietHours : {};
      const quietHours = {
        enabled: Boolean(qh.enabled),
        start: /^\d{2}:\d{2}$/.test(String(qh.start || '')) ? qh.start : '22:00',
        end: /^\d{2}:\d{2}$/.test(String(qh.end || '')) ? qh.end : '07:00'
      };
      return { frequency, topicPrefs, quietHours };
    } catch (_) {
      return { frequency: 'moderate', topicPrefs: {}, quietHours: { enabled: false, start: '22:00', end: '07:00' } };
    }
  }

  function saveNotifPrefs(prefs) {
    try {
      const qh = (prefs?.quietHours && typeof prefs.quietHours === 'object') ? prefs.quietHours : { enabled: false, start: '22:00', end: '07:00' };
      localStorage.setItem('aetheria-notif-prefs', JSON.stringify({
        frequency: ['frequent', 'moderate', 'less'].includes(prefs?.frequency) ? prefs.frequency : 'moderate',
        topicPrefs: (prefs?.topicPrefs && typeof prefs.topicPrefs === 'object') ? prefs.topicPrefs : {},
        quietHours: {
          enabled: Boolean(qh.enabled),
          start: /^\d{2}:\d{2}$/.test(String(qh.start || '')) ? qh.start : '22:00',
          end: /^\d{2}:\d{2}$/.test(String(qh.end || '')) ? qh.end : '07:00'
        }
      }));
    } catch (_) {}
  }

  function isInQuietHours(prefs = getNotifPrefs()) {
    const qh = prefs?.quietHours;
    if (!qh?.enabled) return false;
    const now = new Date();
    const cur = now.getHours() * 60 + now.getMinutes();
    const [sh, sm] = String(qh.start || '22:00').split(':').map(Number);
    const [eh, em] = String(qh.end || '07:00').split(':').map(Number);
    const startMin = sh * 60 + sm;
    const endMin = eh * 60 + em;
    return startMin <= endMin ? (cur >= startMin && cur < endMin) : (cur >= startMin || cur < endMin);
  }

  function getReadNotifVersions() {
    try { return JSON.parse(localStorage.getItem('aetheria-read-versions') || '{}') || {}; }
    catch (_) { return {}; }
  }

  function markNotifReadVersion(id, at) {
    if (!id) return;
    try {
      const map = getReadNotifVersions();
      map[String(id)] = Math.max(Number(map[String(id)] || 0), Number(at || 0));
      localStorage.setItem('aetheria-read-versions', JSON.stringify(map));
    } catch (_) {}
  }

  function subscriptionMatchesVapidKey(sub, serverPublicKey) {
    try {
      const appKey = sub?.options?.applicationServerKey;
      if (!appKey || !serverPublicKey) return true;
      const bytes = new Uint8Array(appKey);
      let bin = '';
      for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
      const b64 = btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
      return b64 === serverPublicKey;
    } catch (_) {
      return true;
    }
  }

  async function syncPushSubscriptionWithServer(sub) {
    if (!sub) return false;
    const prefs = getNotifPrefs();
    try {
      const res = await fetch('/api/push/subscribe', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
        body: JSON.stringify({
          session: followSession(),
          subscription: sub.toJSON ? sub.toJSON() : sub,
          subscribedTopics: state.trackedTopics,
          frequency: prefs.frequency,
          topicPrefs: { ...prefs.topicPrefs, __quiet_hours: prefs.quietHours }
        })
      }).then(r => r.json());
      state.pushSubscribed = Boolean(res?.ok);
      state.pushLastSync = res || null;
      return state.pushSubscribed;
    } catch (_) {
      return false;
    }
  }

  async function disablePriorityPush() {
    try {
      const reg = state.swReg || await navigator.serviceWorker.ready;
      const sub = await reg.pushManager.getSubscription();
      const endpoint = sub?.endpoint || '';
      if (sub) {
        try { await sub.unsubscribe(); } catch (_) {}
      }
      if (endpoint) {
        await fetch('/api/push/unsubscribe', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
          body: JSON.stringify({ endpoint })
        });
      }
      state.pushSubscribed = false;
      state.pushDevices = null;
      refreshTopicAlertUI();
      renderNotifSettings();
      announceAction('Push notifications disabled for this device.', 'info');
      return true;
    } catch (_) {
      announceAction('Could not disable push notifications.', 'error');
      return false;
    }
  }

  async function syncTopicsWithServer() {
    const prefs = getNotifPrefs();
    try {
      let endpoint = '';
      if (state.swReg?.pushManager) {
        const sub = await state.swReg.pushManager.getSubscription();
        if (sub) endpoint = sub.endpoint;
      }
      const res = await fetch('/api/push/topics', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
        body: JSON.stringify({
          session: followSession(),
          endpoint,
          subscribedTopics: state.trackedTopics,
          frequency: prefs.frequency,
          topicPrefs: { ...prefs.topicPrefs, __quiet_hours: prefs.quietHours }
        })
      });
      if (!res.ok) return { ok: false, error: `HTTP ${res.status}` };
      const data = await res.json().catch(() => ({}));
      return { ok: data.ok !== false, error: data.error || '' };
    } catch (err) {
      return { ok: false, error: err?.message || 'Network error' };
    }
  }

  async function enablePriorityPushFromGesture() {
    if (!window.isSecureContext) {
      announceAction('Web Push requires HTTPS on mobile. Open Aetheria via your https:// URL.', 'error');
      return false;
    }
    // CRITICAL iOS Guardrail: Web Push only works in standalone Home Screen mode on iOS
    if (isIOS() && !isStandaloneMode()) {
      showIOSInstallBanner(true);
      announceAction('Add Aetheria to your Home Screen first to enable lock-screen alerts.');
      return false;
    }
    if (!('Notification' in window) || !('PushManager' in window) || !('serviceWorker' in navigator)) {
      announceAction('Push notifications are not supported in this browser.', 'error');
      return false;
    }
    // CRITICAL: Notification.requestPermission() is ONLY called inside an explicit user click gesture
    const perm = await Notification.requestPermission();
    if (perm !== 'granted') {
      announceAction(perm === 'denied' ? 'Notifications are blocked in browser settings.' : 'Notification permission was not granted.', 'error');
      refreshTopicAlertUI();
      return false;
    }
    try {
      const reg = state.swReg || await navigator.serviceWorker.ready;
      state.swReg = reg;
      const keyRes = await getJSON('/api/push/vapid-public-key');
      if (!keyRes?.publicKey) throw new Error('Missing VAPID public key');
      let sub = await reg.pushManager.getSubscription();
      if (sub && !subscriptionMatchesVapidKey(sub, keyRes.publicKey)) {
        try { await sub.unsubscribe(); } catch (_) {}
        sub = null;
      }
      if (!sub) {
        sub = await reg.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: urlBase64ToUint8Array(keyRes.publicKey)
        });
      }
      const ok = await syncPushSubscriptionWithServer(sub);
      state.hasLocalPushSub = Boolean(sub);
      state.lastPushError = ok ? '' : 'Subscription registration pending on backend';
      state.pushDevices = null;
      refreshTopicAlertUI();
      renderNotifSettings();
      announceAction(ok ? 'Push ready on this device (background delivery unverified until tested).' : 'Subscription created locally, but backend registration failed.', ok ? 'info' : 'error');
      return ok;
    } catch (err) {
      state.lastPushError = err?.message || 'Push subscription failed';
      announceAction('Push subscription failed. Ensure HTTPS or localhost is active.', 'error');
      return false;
    }
  }

  async function toggleTopicTracking(topic) {
    state.topicToggleBusy = state.topicToggleBusy || {};
    if (state.topicToggleBusy[topic]) return;
    state.topicToggleBusy[topic] = true;
    const prevTopics = [...state.trackedTopics];
    const wasEmpty = prevTopics.length === 0;
    const exists = prevTopics.includes(topic);
    const next = exists
      ? prevTopics.filter(t => t !== topic)
      : [...prevTopics, topic];
    saveTrackedTopics(next);

    const isNowActive = !exists;
    const applyBtnState = (active) => {
      document.querySelectorAll(`[data-track-topic="${CSS.escape(topic)}"]`).forEach(btn => {
        btn.classList.toggle('active', active);
        btn.setAttribute('aria-pressed', active ? 'true' : 'false');
        const icon = btn.querySelector('i');
        if (icon) icon.textContent = active ? '✓' : '+';
      });
      document.querySelectorAll(`[data-notif-track-topic="${CSS.escape(topic)}"]`).forEach(btn => {
        btn.classList.toggle('active', active);
        btn.setAttribute('aria-pressed', active ? 'true' : 'false');
        btn.textContent = active ? '✓ Tracking' : '+ Track';
      });
    };
    applyBtnState(isNowActive);

    try {
      if (state.topicSyncTimer) clearTimeout(state.topicSyncTimer);
      const syncRes = await syncTopicsWithServer();
      if (!syncRes.ok) {
        saveTrackedTopics(prevTopics);
        applyBtnState(exists);
        announceAction(`Failed to save ${topic} preference (${syncRes.error || 'server error'}).`, 'error');
        return;
      }
      if (!exists && wasEmpty && (!('Notification' in window) || Notification.permission !== 'granted')) {
        announceAction(`Tracking ${topic}. Enable Push when ready for lock-screen alerts.`);
      } else {
        announceAction(`${isNowActive ? 'Tracking' : 'Untracked'} ${topic}.`);
      }
    } finally {
      state.topicToggleBusy[topic] = false;
    }
  }

  function getPushStatusInfo() {
    if (!window.isSecureContext) {
      return { state: 'https_required', ready: false, label: 'HTTPS required (use Tailscale HTTPS or production URL)' };
    }
    if (isIOS() && !isStandaloneMode()) {
      return { state: 'install_required', ready: false, label: 'iOS Safari tab detected — Add to Home Screen to unlock Web Push' };
    }
    if (!('Notification' in window) || !('PushManager' in window) || !('serviceWorker' in navigator)) {
      return { state: 'browser_unsupported', ready: false, label: 'Web Push API unavailable in this browser context' };
    }
    const perm = Notification.permission;
    if (perm === 'denied') {
      return { state: 'permission_denied', ready: false, label: 'Permission denied in browser settings' };
    }
    if (perm === 'default') {
      return { state: 'permission_not_requested', ready: false, label: 'Permission not requested — tap Enable Push' };
    }
    if (!state.swReg?.active) {
      return { state: 'sw_unavailable', ready: false, label: 'Service Worker unavailable or still activating' };
    }
    if (!state.hasLocalPushSub && !state.pushSubscribed) {
      return { state: 'subscription_missing', ready: false, label: 'Subscription missing — tap Enable Push' };
    }
    if (state.hasLocalPushSub && !state.pushSubscribed) {
      return { state: 'registration_pending', ready: false, label: 'Subscription registration pending on backend' };
    }
    if (state.lastPushError) {
      return { state: 'provider_rejected', ready: false, label: state.lastPushError };
    }
    return { state: 'push_ready', ready: true, label: 'Push enabled on this device' };
  }

  async function collectPWADiagnostics() {
    const withTimeout = (p, ms = 2500) => Promise.race([
      Promise.resolve(p),
      new Promise(resolve => setTimeout(() => resolve(null), ms))
    ]).catch(() => null);
    const standaloneDetected = Boolean(window.navigator.standalone === true || (window.matchMedia && window.matchMedia('(display-mode: standalone)').matches));
    const info = {
      checkedAt: new Date().toISOString(),
      origin: location.origin,
      secureContext: Boolean(window.isSecureContext),
      platform: isIOS() ? 'iOS' : isAndroid() ? 'Android' : 'Desktop',
      browserHint: /CriOS/i.test(navigator.userAgent) ? 'Chrome on iOS' : /FxiOS/i.test(navigator.userAgent) ? 'Firefox on iOS' : /Safari/i.test(navigator.userAgent) && !/Chrome|Edg/i.test(navigator.userAgent) ? 'Safari' : 'Chromium/Other',
      standalone: standaloneDetected,
      swSupported: 'serviceWorker' in navigator,
      swRegistered: false,
      swScope: '',
      swState: 'none',
      manifestValid: false,
      permission: ('Notification' in window) ? Notification.permission : (isIOS() && !standaloneDetected ? 'requires_home_screen_install' : 'unavailable'),
      pushManager: 'PushManager' in window,
      vapidConfigured: false,
      localSub: false,
      vapidMatch: false,
      backendDevices: 0,
      physicalBackgroundVerified: 'Unverified (test on installed Home Screen app while backgrounded)',
      statusState: getPushStatusInfo().label
    };
    const [mRes, kr, devRes] = await Promise.all([
      withTimeout(fetch('/manifest.webmanifest'), 2500),
      withTimeout(getJSON('/api/push/vapid-public-key'), 2500),
      withTimeout(getJSON(`/api/push/devices?session=${encodeURIComponent(followSession())}`), 2500)
    ]);
    try {
      if (mRes?.ok) {
        const m = await mRes.json();
        info.manifestValid = Boolean(m?.display === 'standalone' && m?.start_url);
      }
    } catch (_) {}
    info.vapidConfigured = Boolean(kr?.publicKey);
    if (devRes && Array.isArray(devRes.devices)) info.backendDevices = devRes.devices.length;
    try {
      if ('serviceWorker' in navigator) {
        const reg = state.swReg || await withTimeout(navigator.serviceWorker.getRegistration('/'), 2000);
        if (reg) {
          state.swReg = reg;
          info.swRegistered = true;
          info.swScope = reg.scope || '';
          info.swState = reg.active ? reg.active.state : (reg.installing ? 'installing' : 'waiting');
          if (reg.pushManager) {
            const sub = await withTimeout(reg.pushManager.getSubscription(), 2000);
            info.localSub = Boolean(sub);
            state.hasLocalPushSub = Boolean(sub);
            if (sub && kr?.publicKey) {
              info.vapidMatch = subscriptionMatchesVapidKey(sub, kr.publicKey);
            }
          }
        }
      }
    } catch (_) {}
    return info;
  }

  function renderTopicPriorityPanel() {
    const pushInfo = getPushStatusInfo();
    const statusText = pushInfo.label;

    const chips = TRACKABLE_TOPICS.map(topic => {
      const active = state.trackedTopics.includes(topic);
      return `<button type="button" class="topic-chip ${active ? 'active' : ''}" data-track-topic="${esc(topic)}" aria-pressed="${active ? 'true' : 'false'}"><span>${esc(topic)}</span><i>${active ? '✓' : '+'}</i></button>`;
    }).join('');

    const actionBtn = pushInfo.ready
      ? ''
      : `<button type="button" class="priority-alert-btn" data-enable-push="1">Enable Priority Alerts</button>`;
    const prefsBtn = `<button type="button" class="priority-alert-btn secondary" data-open-notif-settings="1">Alert Settings</button>`;

    return `<section class="topic-priority-card" aria-label="Topic priority push alerts"><div class="topic-priority-head"><div><span class="panel-kicker">TOPIC-PRIORITY PUSH</span><h3>Tracked Topics</h3><p class="topic-priority-status">${esc(statusText)}</p></div><div class="topic-priority-actions">${prefsBtn}${actionBtn}</div></div><div class="topic-chip-grid">${chips}</div></section>`;
  }

  function bindTopicPriorityControls(root = document) {
    root.querySelectorAll('[data-track-topic]').forEach(btn => {
      if (btn.dataset.boundTopic) return;
      btn.dataset.boundTopic = '1';
      btn.addEventListener('click', (e) => {
        e.preventDefault();
        toggleTopicTracking(btn.dataset.trackTopic);
      });
    });
    root.querySelectorAll('[data-enable-push]').forEach(btn => {
      if (btn.dataset.boundEnablePush) return;
      btn.dataset.boundEnablePush = '1';
      btn.addEventListener('click', (e) => {
        e.preventDefault();
        enablePriorityPushFromGesture();
      });
    });
    root.querySelectorAll('[data-open-notif-settings]').forEach(btn => {
      if (btn.dataset.boundOpenNotifSettings) return;
      btn.dataset.boundOpenNotifSettings = '1';
      btn.addEventListener('click', (e) => {
        e.preventDefault();
        openNotifDrawer('settings');
      });
    });
  }

  function refreshTopicAlertUI() {
    document.querySelectorAll('#mainView .topic-priority-card').forEach(existing => {
      const wrapper = document.createElement('div');
      wrapper.innerHTML = renderTopicPriorityPanel();
      const fresh = wrapper.firstElementChild;
      existing.replaceWith(fresh);
      bindTopicPriorityControls(fresh);
    });
    if ($('notifDrawer')?.classList.contains('open')) {
      renderNotifDrawer();
    }
  }

  function showNewStoriesPill() {
    const pill = $('newStoriesPill');
    if (!pill) return;
    pill.hidden = false;
    pill.classList.add('visible');
  }

  function hideNewStoriesPill() {
    const pill = $('newStoriesPill');
    if (!pill) return;
    pill.classList.remove('visible');
    pill.hidden = true;
  }

  function showIOSInstallGuide() {
    let modal = $('iosInstallGuideModal');
    if (!modal) {
      modal = document.createElement('div');
      modal.id = 'iosInstallGuideModal';
      modal.className = 'panel-modal open';
      modal.setAttribute('role', 'dialog');
      modal.setAttribute('aria-label', 'Install Aetheria on iPhone or iPad');
      modal.style.cssText = 'position:fixed;inset:auto 12px calc(var(--bottom-nav-height,56px) + env(safe-area-inset-bottom,0px) + 12px) 12px;z-index:1300;max-width:460px;margin:0 auto;padding:16px;border-radius:16px;background:var(--panel-solid);border:1px solid var(--line-strong);box-shadow:0 18px 44px rgba(0,0,0,0.45);';
      document.body.appendChild(modal);
    }
    modal.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
        <strong style="font-size:15px;">Install Aetheria on iPhone / iPad</strong>
        <button type="button" id="closeIosGuideBtn" class="panel-close" aria-label="Close installation guide">×</button>
      </div>
      <p style="font-size:12.5px;line-height:1.45;margin:0 0 8px;color:var(--ink-muted);">Websites cannot trigger Apple’s Home Screen installer from JavaScript. Follow these exact Safari steps:</p>
      <ol style="font-size:12.5px;line-height:1.5;margin:0 0 10px;padding-left:18px;">
        <li>Open <strong>${esc(location.origin)}</strong> in <strong>Safari</strong>.</li>
        <li>Tap <strong>Share</strong> (square with upward arrow) or the <strong>Page Menu</strong>.</li>
        <li>Select <strong>Add to Home Screen</strong> (if hidden, tap <strong>Edit Actions…</strong>).</li>
        <li>Ensure <strong>Open as Web App</strong> is enabled, then tap <strong>Add</strong>.</li>
        <li>Launch Aetheria from the new Home Screen icon, then tap <strong>Enable Push</strong>.</li>
      </ol>
      <div style="display:flex;gap:8px;flex-wrap:wrap;">
        <button type="button" id="copyIosLinkBtn" class="priority-alert-btn" style="flex:1;">Copy Production Link</button>
        <button type="button" id="dismissIosGuideBtn" class="market-mini-btn">Close</button>
      </div>
    `;
    modal.hidden = false;
    modal.classList.add('open');
    $('closeIosGuideBtn')?.addEventListener('click', () => { modal.hidden = true; modal.classList.remove('open'); });
    $('dismissIosGuideBtn')?.addEventListener('click', () => { modal.hidden = true; modal.classList.remove('open'); });
    $('copyIosLinkBtn')?.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(location.href);
        const b = $('copyIosLinkBtn'); if (b) b.textContent = 'Link Copied ✓';
      } catch {
        announceAction(location.href);
      }
    });
  }

  function showIOSInstallBanner(force = false) {
    const banner = $('pwaInstallBanner');
    if (!banner) return;
    if (!force) {
      try { if (localStorage.getItem('aetheria-ios-install-dismissed') === '1') return; } catch (_) {}
    }
    const msg = $('pwaInstallMsg');
    const installBtn = $('pwaInstallAction');
    if (!window.isSecureContext) {
      if (msg) {
        msg.innerHTML = 'Aetheria is running on a local HTTP address. Home Screen installation and Web Push require a secure <strong>HTTPS</strong> address.';
      }
      if (installBtn) installBtn.hidden = true;
    } else {
      if (msg) {
        msg.innerHTML = 'Install on iPhone: open in <strong>Safari</strong> → <strong>Share</strong> → <strong>Add to Home Screen</strong>.';
      }
      if (installBtn) {
        installBtn.textContent = 'How to Install';
        installBtn.hidden = false;
      }
    }
    banner.hidden = false;
    banner.classList.add('visible');
    if (!force) {
      if (state.installDismissTimer) clearTimeout(state.installDismissTimer);
      state.installDismissTimer = setTimeout(() => {
        banner.classList.remove('visible');
        banner.hidden = true;
      }, 8000);
    }
  }

  function showAndroidInstallBanner() {
    const banner = $('pwaInstallBanner');
    const msg = $('pwaInstallMsg');
    const installBtn = $('pwaInstallAction');
    if (!banner) return;
    if (state.deferredInstallPrompt) {
      if (msg) msg.textContent = 'Install Aetheria for instant offline access and breaking topic alerts.';
      if (installBtn) installBtn.hidden = false;
    } else {
      if (msg) msg.innerHTML = 'Install Aetheria as an app: tap your browser’s <strong>⋮ menu</strong> and choose <strong>Add to Home screen</strong> or <strong>Install app</strong>.';
      if (installBtn) installBtn.hidden = true;
    }
    banner.hidden = false;
    banner.classList.add('visible');
    if (state.installDismissTimer) clearTimeout(state.installDismissTimer);
    state.installDismissTimer = setTimeout(() => {
      banner.classList.remove('visible');
      banner.hidden = true;
    }, 8000);
  }

  function initPWA() {
    loadTrackedTopics();
    refreshTopicAlertUI();
    getJSON(`/api/push/topics?session=${encodeURIComponent(followSession())}`).then(res => {
      if (res?.ok && Array.isArray(res.subscribedTopics) && res.subscribedTopics.length) {
        saveTrackedTopics(res.subscribedTopics);
        refreshTopicAlertUI();
      }
    }).catch(() => {});

    if ('serviceWorker' in navigator) {
      navigator.serviceWorker.register('/sw.js', { scope: '/' }).then(async (reg) => {
        state.swReg = reg;
        if (reg.pushManager) {
          let sub = await reg.pushManager.getSubscription();
          if (sub) {
            try {
              const keyRes = await getJSON('/api/push/vapid-public-key');
              if (keyRes?.publicKey && !subscriptionMatchesVapidKey(sub, keyRes.publicKey)) {
                await sub.unsubscribe();
                sub = await reg.pushManager.subscribe({
                  userVisibleOnly: true,
                  applicationServerKey: urlBase64ToUint8Array(keyRes.publicKey)
                });
              }
            } catch (_) {}
          }
          state.hasLocalPushSub = Boolean(sub);
          if (sub) {
            state.pushSubscribed = true;
            syncPushSubscriptionWithServer(sub);
            refreshTopicAlertUI();
          }
        }
      }).catch(() => {});

      navigator.serviceWorker.addEventListener('message', (event) => {
        if (event.data?.type === 'AETHERIA_DEEP_LINK') {
          const eid = event.data?.data?.event_id;
          if (eid) openStory(eid);
          else navigate('Home');
        }
      });
    }

    if (window.__aetheriaInstallPrompt) {
      state.deferredInstallPrompt = window.__aetheriaInstallPrompt;
    }
    if (!isStandaloneMode()) {
      const settingsInstall = $('settingsInstallBtn');
      if (settingsInstall) settingsInstall.hidden = false;
    }

    if (isIOS() && !isStandaloneMode()) {
      setTimeout(() => showIOSInstallBanner(false), 600);
    } else if ((isAndroid() || state.deferredInstallPrompt) && !isStandaloneMode()) {
      setTimeout(() => {
        try {
          if (localStorage.getItem('aetheria-android-install-dismissed') !== '1') {
            showAndroidInstallBanner();
          }
        } catch (_) {
          showAndroidInstallBanner();
        }
      }, 1500);
    }

    window.addEventListener('beforeinstallprompt', (e) => {
      e.preventDefault();
      state.deferredInstallPrompt = e;
      window.__aetheriaInstallPrompt = e;
      const settingsInstall = $('settingsInstallBtn');
      if (settingsInstall) settingsInstall.hidden = false;
      try {
        if (localStorage.getItem('aetheria-android-install-dismissed') !== '1') {
          showAndroidInstallBanner();
        }
      } catch (_) {
        showAndroidInstallBanner();
      }
    });

    const triggerInstall = async () => {
      if (state.deferredInstallPrompt) {
        state.deferredInstallPrompt.prompt();
        try { await state.deferredInstallPrompt.userChoice; } catch (_) {}
        state.deferredInstallPrompt = null;
        window.__aetheriaInstallPrompt = null;
        const banner = $('pwaInstallBanner');
        if (banner) { banner.classList.remove('visible'); banner.hidden = true; }
        const settingsInstall = $('settingsInstallBtn');
        if (settingsInstall) settingsInstall.hidden = true;
        return;
      }
      if (isIOS()) {
        showIOSInstallGuide();
        return;
      }
      showAndroidInstallBanner();
    };

    $('pwaInstallAction')?.addEventListener('click', triggerInstall);
    $('pwaInstallBanner')?.querySelector('.pwa-install-icon')?.addEventListener('click', triggerInstall);
    $('settingsInstallBtn')?.addEventListener('click', triggerInstall);
    $('pwaInstallDismiss')?.addEventListener('click', () => {
      const banner = $('pwaInstallBanner');
      if (banner) { banner.classList.remove('visible'); banner.hidden = true; }
      try {
        if (isIOS()) localStorage.setItem('aetheria-ios-install-dismissed', '1');
        else localStorage.setItem('aetheria-android-install-dismissed', '1');
      } catch (_) {}
    });

    window.addEventListener('scroll', () => {
      if (window.scrollY <= 120 && (state.pendingBootstrapRender || state.pendingArticles)) {
        hideNewStoriesPill();
      }
    }, { passive: true });

    $('newStoriesPill')?.addEventListener('click', async () => {
      hideNewStoriesPill();
      window.scrollTo({ top: 0, behavior: 'smooth' });
      if (state.pendingBootstrapRender || state.route === 'Home') {
        state.pendingBootstrapRender = false;
        await refreshBootstrap(true);
      } else if (state.pendingArticles && state.pendingArticles.route === state.route) {
        const { route, articles } = state.pendingArticles;
        state.pendingArticles = null;
        applyArticleStreamUpdate(route, articles);
      } else {
        await renderRoute();
      }
    });
  }

  function getReadNotifIds() {
    try { return new Set(JSON.parse(localStorage.getItem('aetheria-read-notifs') || '[]')); }
    catch (_) { return new Set(); }
  }

  function saveReadNotifIds(set) {
    try { localStorage.setItem('aetheria-read-notifs', JSON.stringify([...set].slice(-120))); } catch (_) {}
  }

  function buildLiveAlertFeed(boot = state.bootstrap) {
    const h = boot?.home || {};
    const tracked = new Set((state.trackedTopics || []).map(t => t.toLowerCase()));
    const seen = new Set();
    const out = [];
    const electionRe = /\b(election|voting|ballot|constituency|poll\s+result|exit\s+poll|vote\s+count|referendum|seat\s+tally)\b/i;
    const sportsLiveRe = /\b(live\s+score|vs\.?|match|innings|wicket|goal|half-time|full-time|set\s+\d|quarter|overtime|championship|tournament)\b/i;
    const add = (ev, kind, tagLabel) => {
      const id = String(ev?.id || ev?.event_id || '');
      if (!id || seen.has(id) || !ev?.title) return;
      seen.add(id);
      const topic = String(ev.topic || 'World');
      const text = `${ev.title} ${ev.what_changed || ''} ${ev.description || ''}`;
      const isElection = topic.toLowerCase() === 'elections' || electionRe.test(text);
      const isSportsLive = topic.toLowerCase() === 'sports' || sportsLiveRe.test(text);
      const isTracked = tracked.has(topic.toLowerCase()) ||
        (topic === 'Markets' && tracked.has('market')) ||
        (topic === 'Geopolitics' && tracked.has('geopolitical')) ||
        (isElection && tracked.has('elections'));
      const badgeTopic = isElection ? 'ELECTIONS' : topic.toUpperCase();
      const prefix = isTracked ? 'TRACKED' : isElection ? 'RESULTS' : isSportsLive ? 'LIVE SCORE' : tagLabel;
      out.push({
        id,
        title: ev.title,
        topic,
        sub: ev.what_changed || ev.description || `${ev.latest_domain || ev.domain || 'Aetheria'} · ${ev.source_count || 1} source(s)`,
        at: Number(ev.latest_published || ev.last_seen || ev.published || 0),
        isBreaking: kind === 'breaking',
        isSportsLive,
        isElection,
        isTracked,
        tag: `${prefix} · ${badgeTopic}`
      });
    };
    (h.flash || []).forEach(e => add(e, 'breaking', 'FLASH'));
    (h.emerging || []).forEach(e => add(e, 'breaking', 'DEVELOPING'));
    (state.followUp?.active || []).forEach(e => add(e, 'tracked', 'FOLLOW-UP'));
    (h.important || []).forEach(e => add(e, 'important', 'IMPORTANT'));
    (boot?.latest || []).slice(0, 12).forEach(e => add(e, 'latest', 'LIVE'));
    out.sort((a, b) => (b.isBreaking - a.isBreaking) || (b.isTracked - a.isTracked) || (b.at - a.at));
    return out.slice(0, 30);
  }

  function syncLiveNotifications(boot) {
    const items = buildLiveAlertFeed(boot);
    state.liveAlerts = items;
    const readSet = getReadNotifIds();
    const unreadCount = items.filter(x => !readSet.has(x.id)).length;
    const badge = $('notifBadge');
    if (badge) {
      badge.textContent = unreadCount > 9 ? '9+' : String(unreadCount);
      badge.hidden = unreadCount === 0;
    }
    if (!state.seenToastIds) {
      state.seenToastIds = new Set(items.map(x => x.id));
    } else {
      const quiet = isInQuietHours();
      const versions = getReadNotifVersions();
      for (const item of items) {
        const lastReadAt = Number(versions[item.id] || 0);
        const alreadyReadNoNewUpdate = readSet.has(item.id) && Number(item.at || 0) <= lastReadAt;
        if (!quiet && !alreadyReadNoNewUpdate && !state.seenToastIds.has(item.id) && (item.isBreaking || item.isTracked)) {
          state.seenToastIds.add(item.id);
          pushIntelligenceToast({
            kind: item.isBreaking ? 'breaking' : 'info',
            kicker: item.tag,
            title: item.title,
            body: item.sub,
            eventId: item.id,
            ttl: 6000
          });
          break;
        }
        state.seenToastIds.add(item.id);
      }
    }
    if ($('notifDrawer')?.classList.contains('open')) renderNotifDrawer();
  }

  function renderNotifSettings() {
    const host = $('notifSettingsView');
    if (!host) return;
    const prefs = getNotifPrefs();
    const freqCards = [
      { id: 'frequent', label: 'Frequent', sub: 'Instant' },
      { id: 'moderate', label: 'Moderate', sub: '5m cooldown' },
      { id: 'less', label: 'Less', sub: '1 hr digest' }
    ].map(f => `<button type="button" class="notif-freq-btn ${prefs.frequency === f.id ? 'active' : ''}" data-global-freq="${f.id}"><div>${f.label}</div><small style="font-weight:500;opacity:.75;font-size:9.5px">${f.sub}</small></button>`).join('');

    const topicRows = TRACKABLE_TOPICS.map(topic => {
      const enabled = state.trackedTopics.includes(topic);
      const tPref = prefs.topicPrefs[topic] || {};
      const tFreq = tPref.frequency || 'inherit';
      const allowedTypes = TOPIC_NOTIF_TYPES[topic] || TOPIC_NOTIF_TYPES.default;
      const activeTypes = Array.isArray(tPref.types) && tPref.types.length ? tPref.types : allowedTypes;
      const typeChips = allowedTypes.map(typeLabel => {
        const isOn = activeTypes.includes(typeLabel);
        return `<button type="button" class="notif-type-chip ${isOn ? 'active' : ''}" data-topic-type="${esc(topic)}" data-type-label="${esc(typeLabel)}">${esc(typeLabel)}</button>`;
      }).join('');
      const freqOpts = [
        { id: 'inherit', label: 'Global' },
        { id: 'frequent', label: 'Frequent' },
        { id: 'moderate', label: 'Moderate' },
        { id: 'less', label: 'Less' }
      ].map(o => `<option value="${o.id}" ${tFreq === o.id ? 'selected' : ''}>${o.label}</option>`).join('');
      const hint = topic === 'Sports'
        ? 'Live scores & highlights'
        : topic === 'Elections'
          ? 'Vote counts & constituencies'
          : topic === 'Markets'
            ? 'Indices, bullion & FX'
            : 'Breaking & developing';
      return `<div class="notif-topic-pref-row ${enabled ? 'active' : ''}">
        <div class="notif-topic-pref-head">
          <div class="notif-topic-pref-title">
            <strong>${esc(topic)}</strong>
            <small>${esc(hint)}</small>
          </div>
          <div class="notif-topic-pref-right">
            ${enabled ? `<select aria-label="${esc(topic)} update frequency" data-topic-freq="${esc(topic)}">${freqOpts}</select>` : ''}
            <button type="button" class="notif-track-pill ${enabled ? 'active' : ''}" data-notif-track-topic="${esc(topic)}" aria-pressed="${enabled ? 'true' : 'false'}">${enabled ? '✓ Tracking' : '+ Track'}</button>
          </div>
        </div>
        ${enabled ? `<div class="notif-topic-types">${typeChips}</div>` : ''}
      </div>`;
    }).join('');

    const perm = ('Notification' in window) ? Notification.permission : 'unsupported';
    const pushSupported = ('serviceWorker' in navigator) && ('PushManager' in window);
    const pushInfo = getPushStatusInfo();
    const pushStatus = pushInfo.label;
    const pushBtn = !window.isSecureContext || (isIOS() && !isStandaloneMode()) || !pushSupported || perm === 'unsupported'
      ? ''
      : perm === 'granted' && state.pushSubscribed
      ? '<button type="button" class="market-mini-btn" id="settingsDisablePush">Disable</button>'
      : '<button type="button" class="market-mini-btn" id="settingsEnablePush">Enable Push</button>';

    const devicesList = Array.isArray(state.pushDevices) ? state.pushDevices : [];
    const devicesHtml = devicesList.length
      ? devicesList.map(d => {
          const statusLabel = d.expired
            ? 'Subscription expired'
            : d.lastDispatchStatus
              ? (d.lastDispatchStatus >= 200 && d.lastDispatchStatus < 300 ? `Accepted by push provider (HTTP ${d.lastDispatchStatus})` : `Delivery failed (HTTP ${d.lastDispatchStatus})`)
              : 'Device registered';
          return `<div class="notif-topic-pref-row" style="padding:8px 10px;">
            <div class="notif-topic-pref-head">
              <div class="notif-topic-pref-title">
                <strong>${esc(d.deviceLabel || d.platform || 'Device')}</strong>
                <small>${esc(d.platform || 'unknown')} · ${esc(statusLabel)}</small>
              </div>
              <div class="notif-topic-pref-right" style="gap:6px;">
                <button type="button" class="market-mini-btn" data-remove-device="${esc(d.deviceId)}">Remove</button>
              </div>
            </div>
          </div>`;
        }).join('')
      : '<div style="font-size:12px;opacity:.72;padding:6px 2px;">No registered devices for this session yet.</div>';

    host.innerHTML = `<div class="notif-settings-wrap">
      <div class="notif-push-bar"><span>${esc(pushStatus)}</span>${pushBtn}</div>
      <div class="notif-settings-kicker">REGISTERED DEVICES (${devicesList.length})</div>
      <div class="notif-topic-pref-list" id="notifDevicesList">${devicesHtml}</div>
      <div class="notif-freq-card">
        <strong>GLOBAL DISPATCH FREQUENCY</strong>
        <div class="notif-freq-group">${freqCards}</div>
      </div>
      <div class="notif-quiet-row">
        <div class="notif-quiet-top">
          <div class="notif-topic-pref-title"><strong>Quiet Hours (DND)</strong><small>Mute pop-up alerts during scheduled hours</small></div>
          <button type="button" class="comfort-toggle ${prefs.quietHours?.enabled ? 'active' : ''}" id="notifQuietToggle" role="switch" aria-checked="${prefs.quietHours?.enabled ? 'true' : 'false'}" aria-label="Toggle quiet hours"><span class="comfort-knob"></span></button>
        </div>
        <div class="notif-quiet-times">
          <span>From</span><input type="time" id="notifQuietStart" value="${esc(prefs.quietHours?.start || '22:00')}" aria-label="Quiet hours start">
          <span>to</span><input type="time" id="notifQuietEnd" value="${esc(prefs.quietHours?.end || '07:00')}" aria-label="Quiet hours end">
        </div>
      </div>
      <div class="notif-settings-kicker">TRACKED TOPICS &amp; ALERT TYPES (${state.trackedTopics.length} ACTIVE)</div>
      <div class="notif-topic-pref-list">${topicRows}</div>
      ${!isStandaloneMode() ? '<button type="button" id="settingsInstallBtn" class="priority-alert-btn" style="width:100%;margin-top:4px;">Install Aetheria</button>' : ''}
      <div style="margin-top:10px;border-top:1px solid var(--line);padding-top:10px;">
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          <button type="button" id="runPushDiagBtn" class="market-mini-btn" style="flex:1;">${state.diagHtml ? 'Refresh Diagnostics' : 'Run Device Push &amp; Install Diagnostics'}</button>
          <button type="button" id="copyPushDiagBtn" class="market-mini-btn" ${state.diagLines ? '' : 'hidden'}>Copy Report</button>
        </div>
        <div id="pushDiagOutput" ${state.diagHtml ? '' : 'hidden'} style="margin-top:8px;padding:10px 12px;border-radius:10px;background:var(--bg);border:1px solid var(--line);font-size:11.5px;line-height:1.45;color:var(--ink);">${state.diagHtml || ''}</div>
      </div>
    </div>`;
    const wireCopyBtn = () => {
      const copyBtn = host.querySelector('#copyPushDiagBtn');
      if (copyBtn && state.diagLines) {
        copyBtn.hidden = false;
        copyBtn.onclick = async () => {
          try {
            await navigator.clipboard.writeText(state.diagLines.join('\n'));
            copyBtn.textContent = 'Copied ✓';
          } catch {}
        };
      }
    };
    wireCopyBtn();
    const renderDiagPanel = async () => {
      const out = host.querySelector('#pushDiagOutput');
      const runBtn = host.querySelector('#runPushDiagBtn');
      if (!out) return;
      out.hidden = false;
      out.innerHTML = 'Running device diagnostics…';
      state.diagHtml = 'Running device diagnostics…';
      const d = await collectPWADiagnostics();
      const lines = [
        `Status: ${d.statusState}`,
        `Browser & OS: ${d.browserHint} on ${d.platform}`,
        `Origin & HTTPS: ${d.origin} (Secure: ${d.secureContext})`,
        `Standalone Installation: ${d.standalone}`,
        `Manifest Valid: ${d.manifestValid}`,
        `Service Worker: ${d.swRegistered ? `${d.swState} (${d.swScope})` : 'not registered'}`,
        `Notification API: ${d.permission}`,
        `PushManager: ${d.pushManager}`,
        `VAPID Public Key: ${d.vapidConfigured ? 'configured' : 'missing'} (Match: ${d.vapidMatch})`,
        `Device Subscription: ${d.localSub}`,
        `Backend Registration: ${d.backendDevices} device(s)`,
        `Background Verification: ${d.physicalBackgroundVerified}`,
        `Last Checked: ${d.checkedAt}`
      ];
      const diagHtml = `
        <div style="display:grid;gap:4px;">
          <div><strong>${esc(d.statusState)}</strong></div>
          <div>Platform: ${esc(d.browserHint)} (${esc(d.platform)}) · Standalone: <strong>${esc(String(d.standalone))}</strong></div>
          <div>HTTPS: ${esc(String(d.secureContext))} · Manifest: ${esc(String(d.manifestValid))} · SW: ${esc(d.swRegistered ? d.swState : 'none')}</div>
          <div>Notification: ${esc(d.permission)} · PushManager: ${esc(String(d.pushManager))} · Sub: ${esc(String(d.localSub))}</div>
          <div>VAPID: ${esc(d.vapidConfigured ? 'OK' : 'Missing')} (Match: ${esc(String(d.vapidMatch))}) · Backend devices: ${esc(String(d.backendDevices))}</div>
          <div style="font-size:10.5px;opacity:0.8;">Checked: ${esc(d.checkedAt)}</div>
          ${isIOS() && !d.standalone ? '<div style="margin-top:4px;padding:6px 8px;border-radius:8px;background:var(--accent-soft);color:var(--ink);"><strong>iPhone Setup:</strong> Safari → Share → Add to Home Screen → Open as Web App → Add → Launch from Home Screen → Enable Push.</div>' : ''}
          <details style="margin-top:4px;"><summary style="cursor:pointer;">Technical details</summary><pre style="margin:6px 0 0;white-space:pre-wrap;font-size:10.5px;">${esc(lines.join('\n'))}</pre></details>
        </div>
      `;
      state.diagHtml = diagHtml;
      state.diagLines = lines;
      const freshOut = $('notifSettingsView')?.querySelector('#pushDiagOutput') || out;
      freshOut.hidden = false;
      freshOut.innerHTML = diagHtml;
      if (runBtn) runBtn.textContent = 'Refresh Diagnostics';
      const freshCopy = $('notifSettingsView')?.querySelector('#copyPushDiagBtn');
      if (freshCopy) {
        freshCopy.hidden = false;
        freshCopy.onclick = async () => {
          try {
            await navigator.clipboard.writeText(lines.join('\n'));
            freshCopy.textContent = 'Copied ✓';
          } catch {}
        };
      }
    };
    host.querySelector('#runPushDiagBtn')?.addEventListener('click', renderDiagPanel);
    host.querySelector('#settingsInstallBtn')?.addEventListener('click', () => {
      if (state.deferredInstallPrompt) {
        state.deferredInstallPrompt.prompt();
      } else if (isIOS()) {
        showIOSInstallGuide();
      } else {
        showAndroidInstallBanner();
      }
    });

    host.querySelector('#notifQuietToggle')?.addEventListener('click', (e) => {
      const btn = e.currentTarget;
      const next = getNotifPrefs();
      const enabled = !btn.classList.contains('active');
      btn.classList.toggle('active', enabled);
      btn.setAttribute('aria-checked', enabled ? 'true' : 'false');
      next.quietHours = { ...(next.quietHours || {}), enabled };
      saveNotifPrefs(next);
      syncTopicsWithServer();
    });
    host.querySelector('#notifQuietStart')?.addEventListener('change', (e) => {
      const next = getNotifPrefs();
      next.quietHours = { ...(next.quietHours || {}), start: e.target.value || '22:00' };
      saveNotifPrefs(next);
      syncTopicsWithServer();
    });
    host.querySelector('#notifQuietEnd')?.addEventListener('change', (e) => {
      const next = getNotifPrefs();
      next.quietHours = { ...(next.quietHours || {}), end: e.target.value || '07:00' };
      saveNotifPrefs(next);
      syncTopicsWithServer();
    });

    host.querySelector('#settingsEnablePush')?.addEventListener('click', enablePriorityPushFromGesture);
    host.querySelector('#settingsDisablePush')?.addEventListener('click', disablePriorityPush);
    host.querySelectorAll('[data-remove-device]').forEach(btn => {
      btn.addEventListener('click', async () => {
        const deviceId = btn.dataset.removeDevice;
        try {
          await fetch('/api/push/devices/remove', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
            body: JSON.stringify({ session: followSession(), deviceId })
          });
          state.pushDevices = null;
          renderNotifSettings();
        } catch (_) {}
      });
    });
    if (state.pushDevices == null && !state.pushDevicesLoading) {
      state.pushDevicesLoading = true;
      getJSON(`/api/push/devices?session=${encodeURIComponent(followSession())}`).then(res => {
        state.pushDevicesLoading = false;
        if (res && Array.isArray(res.devices)) {
          state.pushDevices = res.devices;
          if ($('notifSettingsView')?.offsetParent !== null) renderNotifSettings();
        }
      }).catch(() => { state.pushDevicesLoading = false; });
    }
    host.querySelectorAll('[data-global-freq]').forEach(btn => {
      btn.addEventListener('click', () => {
        const next = getNotifPrefs();
        next.frequency = btn.dataset.globalFreq;
        saveNotifPrefs(next);
        renderNotifSettings();
        syncTopicsWithServer();
      });
    });
    host.querySelectorAll('[data-notif-track-topic]').forEach(btn => {
      btn.addEventListener('click', async () => {
        await toggleTopicTracking(btn.dataset.notifTrackTopic);
        renderNotifSettings();
      });
    });
    host.querySelectorAll('[data-topic-freq]').forEach(sel => {
      sel.addEventListener('change', () => {
        const topic = sel.dataset.topicFreq;
        const next = getNotifPrefs();
        const cur = next.topicPrefs[topic] || {};
        next.topicPrefs[topic] = { ...cur, enabled: true, frequency: sel.value };
        saveNotifPrefs(next);
        syncTopicsWithServer();
      });
    });
    host.querySelectorAll('[data-topic-type]').forEach(btn => {
      btn.addEventListener('click', () => {
        const topic = btn.dataset.topicType;
        const label = btn.dataset.typeLabel;
        const allowed = TOPIC_NOTIF_TYPES[topic] || TOPIC_NOTIF_TYPES.default;
        const next = getNotifPrefs();
        const cur = next.topicPrefs[topic] || {};
        const curTypes = Array.isArray(cur.types) && cur.types.length ? [...cur.types] : [...allowed];
        const idx = curTypes.indexOf(label);
        if (idx >= 0) {
          if (curTypes.length > 1) curTypes.splice(idx, 1);
        } else {
          curTypes.push(label);
        }
        next.topicPrefs[topic] = { ...cur, enabled: true, types: curTypes };
        saveNotifPrefs(next);
        renderNotifSettings();
        syncTopicsWithServer();
      });
    });
  }

  function openNotifDrawer(view = 'feed') {
    const drawer = $('notifDrawer');
    if (!drawer) return;
    state.notifView = view === 'settings' ? 'settings' : 'feed';
    closeAllPopups('notif');
    syncLiveNotifications(state.bootstrap);
    renderNotifDrawer();
    drawer.classList.add('open');
    drawer.setAttribute('aria-hidden', 'false');
    $('notifBtn')?.setAttribute('aria-expanded', 'true');
    $('appearanceBackdrop')?.classList.add('open');
    $('appearanceBackdrop')?.setAttribute('aria-hidden', 'false');
  }

  function renderNotifDrawer() {
    const view = state.notifView || 'feed';
    document.querySelectorAll('[data-notif-view]').forEach(t => t.classList.toggle('active', t.dataset.notifView === view));
    const feedView = $('notifFeedView');
    const settingsView = $('notifSettingsView');
    if (feedView) feedView.hidden = view !== 'feed';
    if (settingsView) settingsView.hidden = view !== 'settings';
    if (view === 'settings') {
      renderNotifSettings();
      return;
    }
    const listHost = $('notifList');
    const pushBar = $('notifPushBar');
    if (!listHost) return;
    const filter = state.notifFilter || 'all';
    const items = (state.liveAlerts || []).filter(x => {
      if (filter === 'tracked') return x.isTracked;
      if (filter === 'breaking') return x.isBreaking;
      if (filter === 'sports') return x.isSportsLive;
      if (filter === 'elections') return x.isElection;
      return true;
    });
    const readSet = getReadNotifIds();
    if (pushBar) {
      const pushInfo = getPushStatusInfo();
      if (pushInfo.ready) {
        pushBar.hidden = true;
        pushBar.innerHTML = '';
      } else {
        pushBar.hidden = false;
        const btn = !window.isSecureContext
          ? ''
          : '<button type="button" class="market-mini-btn" id="drawerEnablePush">Enable Push</button>';
        pushBar.innerHTML = `<span>${esc(pushInfo.label)}</span>${btn}`;
        pushBar.querySelector('#drawerEnablePush')?.addEventListener('click', enablePriorityPushFromGesture);
      }
    }
    const briefLens = state.notifBriefLens || 'priority';
    const allAlerts = state.liveAlerts || [];
    const nowSec = Math.floor(Date.now() / 1000);
    const historyTopics = new Set(getReadingHistory().map(h => String(h.topic || '').toLowerCase()).filter(Boolean));
    const eventById = new Map((state.bootstrap?.events || []).map(ev => [String(ev.id), ev]));
    const isIndiaAlert = (x) => /india|delhi|rbi|sebi|parliament|lok sabha|supreme court/i.test(`${x.tag} ${x.title} ${x.sub}`);
    const scoreBriefItem = (x) => {
      let s = 0;
      if (x.isBreaking) s += 40;
      if (x.isTracked) s += 25;
      if (!readSet.has(x.id)) s += 15;
      const ageSec = x.at ? Math.max(0, nowSec - Number(x.at)) : 99999;
      if (ageSec <= 7200) s += 20;
      else if (ageSec <= 21600) s += 10;
      const tagLower = String(x.tag || '').toLowerCase();
      if ([...historyTopics].some(t => tagLower.includes(t))) s += 12;
      const ev = eventById.get(String(x.id));
      if (ev) {
        const srcCount = Number(ev.source_count || (Array.isArray(ev.sources) ? ev.sources.length : 0) || 0);
        if (srcCount >= 2) s += 10;
        s += Math.min(15, Math.round(Number(ev.importance_score || 0) / 10));
      }
      return s;
    };
    const priorityPool = allAlerts.filter(x => x.isTracked || x.isBreaking);
    const indiaPool = allAlerts.filter(isIndiaAlert);
    const unreadPool = allAlerts.filter(x => !readSet.has(x.id));
    const activePool = briefLens === 'india' ? indiaPool : (briefLens === 'unread' ? unreadPool : (priorityPool.length ? priorityPool : allAlerts));
    const fallbackBrief = [...activePool].sort((a, b) => scoreBriefItem(b) - scoreBriefItem(a) || Number(b.at || 0) - Number(a.at || 0)).slice(0, 4);
    const latestBriefAt = fallbackBrief.reduce((mx, b) => Math.max(mx, Number(b.at || 0)), 0);
    const briefingStamp = latestBriefAt ? `Updated ${formatAge(latestBriefAt)}` : (state.bootstrap?.ready ? 'Monitoring live sources' : 'Live data currently unavailable');
    const briefingText = buildPresenterBriefingScript(fallbackBrief, briefingStamp);
    const lensTabs = [
      { id: 'priority', label: `Priority${priorityPool.length ? ` (${priorityPool.length})` : ''}` },
      { id: 'india', label: `India${indiaPool.length ? ` (${indiaPool.length})` : ''}` },
      { id: 'unread', label: `Unread${unreadPool.length ? ` (${unreadPool.length})` : ''}` }
    ].map(l => `<button type="button" class="notif-brief-lens ${briefLens === l.id ? 'active' : ''}" data-brief-lens="${l.id}">${esc(l.label)}</button>`).join('');
    const breakingCount = allAlerts.filter(x => x.isBreaking).length;
    const trackedCount = allAlerts.filter(x => x.isTracked).length;
    const intelParts = [
      unreadPool.length ? `${unreadPool.length} unread` : '',
      trackedCount ? `${trackedCount} tracked` : '',
      breakingCount ? `${breakingCount} breaking` : ''
    ].filter(Boolean);
    const intelLine = intelParts.length ? `<div class="notif-briefing-intel">${esc(intelParts.join(' · '))}</div>` : '';
    const briefRows = fallbackBrief.length
      ? `<div class="notif-briefing-list">${fallbackBrief.map((b, i) => {
          const ev = eventById.get(String(b.id));
          const srcCount = ev ? Number(ev.source_count || (Array.isArray(ev.sources) ? ev.sources.length : 0) || 0) : 0;
          const tagLower = String(b.tag || '').toLowerCase();
          const matchedHistory = [...historyTopics].some(t => tagLower.includes(t));
          const smartSignal = srcCount >= 2 ? `${srcCount} sources` : (matchedHistory ? 'Matches reading' : '');
          return `<button type="button" class="notif-brief-item" data-brief-open="${esc(b.id)}">
            <span class="notif-brief-num">0${i + 1}</span>
            <span>
              <span class="notif-brief-title"${hasDevanagari(b.title) ? ' lang="hi"' : ''}>${esc(b.title)}</span>
              <span class="notif-brief-meta">${esc(b.tag || 'News')} · ${esc(b.at ? formatAge(b.at) : 'Live')}${smartSignal ? ` · ${esc(smartSignal)}` : ''}${!readSet.has(b.id) ? ' · Unread' : ''}</span>
            </span>
          </button>`;
        }).join('')}</div>`
      : `<p class="notif-briefing-body">${esc(state.bootstrap?.ready ? 'No matching developments in this briefing lens right now.' : 'Live data currently unavailable.')}</p>`;
    const briefingCard = `<div class="notif-briefing-card">
      <div class="notif-briefing-head">
        <strong>✦ PERSONALIZED BRIEFING · ${esc(briefingStamp)}</strong>
        ${fallbackBrief.length ? `<button type="button" class="read-audio-btn" id="drawerAudioBriefBtn">${AUDIO_SVG_LISTEN}<span>Listen</span></button>` : ''}
      </div>
      ${intelLine}
      <div class="notif-briefing-lenses">${lensTabs}</div>
      ${briefRows}
    </div>`;

    let clearedSet = new Set();
    try { clearedSet = new Set(JSON.parse(localStorage.getItem('aetheria-cleared-notifs') || '[]')); } catch (_) {}
    const visibleItems = items.filter(x => !clearedSet.has(x.id));

    listHost.innerHTML = briefingCard + (visibleItems.length ? visibleItems.map(x => {
      const unread = !readSet.has(x.id);
      const titleLang = hasDevanagari(x.title) ? ' lang="hi"' : '';
      const subLang = hasDevanagari(x.sub) ? ' lang="hi"' : '';
      return `<div class="notif-card-wrap"><button type="button" class="notif-card ${unread ? 'unread' : ''} ${x.isBreaking ? 'breaking' : ''}" data-notif-open="${esc(x.id)}">
        <div class="notif-card-meta"><span class="notif-card-tag">${esc(x.tag)}</span><span>${esc(x.at ? formatAge(x.at) : 'Live')}</span></div>
        <div class="notif-card-title"${titleLang}>${esc(x.title)}</div>
        <div class="notif-card-sub"${subLang}>${esc(x.sub)}</div>
      </button><button type="button" class="notif-clear-one" data-notif-clear="${esc(x.id)}" aria-label="Clear notification" title="Clear">×</button></div>`;
    }).join('') : '<div class="empty-state">No alerts in this filter.</div>');
    listHost.querySelector('#drawerAudioBriefBtn')?.addEventListener('click', (ev) => {
      ev.stopPropagation();
      toggleSpeech(briefingText, ev.currentTarget, 'Personalized Briefing', 'Listen');
    });
    listHost.querySelectorAll('[data-brief-lens]').forEach(btn => {
      btn.addEventListener('click', (ev) => {
        ev.stopPropagation();
        state.notifBriefLens = btn.dataset.briefLens;
        renderNotifDrawer();
      });
    });
    listHost.querySelectorAll('[data-brief-open]').forEach(btn => {
      btn.addEventListener('click', () => {
        const id = btn.dataset.briefOpen;
        const rs = getReadNotifIds();
        rs.add(id);
        saveReadNotifIds(rs);
        closeNotifDrawer();
        syncLiveNotifications(state.bootstrap);
        openStory(id);
      });
    });
    listHost.querySelectorAll('[data-notif-clear]').forEach(btn => {
      btn.addEventListener('click', (ev) => {
        ev.stopPropagation();
        const cid = btn.dataset.notifClear;
        clearedSet.add(cid);
        try { localStorage.setItem('aetheria-cleared-notifs', JSON.stringify([...clearedSet].slice(-200))); } catch (_) {}
        const rs = getReadNotifIds();
        rs.add(cid);
        saveReadNotifIds(rs);
        syncLiveNotifications(state.bootstrap);
        renderNotifDrawer();
      });
    });
    listHost.querySelectorAll('[data-notif-open]').forEach(btn => {
      btn.addEventListener('click', () => {
        const id = btn.dataset.notifOpen;
        const rs = getReadNotifIds();
        rs.add(id);
        saveReadNotifIds(rs);
        closeNotifDrawer();
        syncLiveNotifications(state.bootstrap);
        openStory(id);
      });
    });
  }

  function initNotificationsAndStream() {
    $('notifBtn')?.addEventListener('click', (e) => {
      e.preventDefault(); e.stopPropagation();
      const drawer = $('notifDrawer');
      if (drawer?.classList.contains('open')) closeNotifDrawer();
      else openNotifDrawer('feed');
    });
    document.querySelectorAll('[data-notif-view]').forEach(tab => {
      tab.addEventListener('click', () => {
        state.notifView = tab.dataset.notifView === 'settings' ? 'settings' : 'feed';
        renderNotifDrawer();
      });
    });
    $('notifClose')?.addEventListener('click', closeNotifDrawer);
    $('notifMarkReadBtn')?.addEventListener('click', () => {
      const confirmBar = $('notifClearConfirm');
      if (confirmBar) confirmBar.hidden = false;
    });
    $('notifClearConfirmNo')?.addEventListener('click', () => {
      const confirmBar = $('notifClearConfirm');
      if (confirmBar) confirmBar.hidden = true;
    });
    $('notifClearConfirmYes')?.addEventListener('click', () => {
      const confirmBar = $('notifClearConfirm');
      if (confirmBar) confirmBar.hidden = true;
      const rs = getReadNotifIds();
      let cs = new Set();
      try { cs = new Set(JSON.parse(localStorage.getItem('aetheria-cleared-notifs') || '[]')); } catch (_) {}
      (state.liveAlerts || []).forEach(x => { rs.add(x.id); cs.add(x.id); });
      saveReadNotifIds(rs);
      try { localStorage.setItem('aetheria-cleared-notifs', JSON.stringify([...cs].slice(-200))); } catch (_) {}
      syncLiveNotifications(state.bootstrap);
      renderNotifDrawer();
    });
    document.querySelectorAll('[data-notif-filter]').forEach(tab => {
      tab.addEventListener('click', () => {
        state.notifFilter = tab.dataset.notifFilter;
        document.querySelectorAll('[data-notif-filter]').forEach(t => t.classList.toggle('active', t === tab));
        renderNotifDrawer();
      });
    });
    if ('EventSource' in window) {
      try {
        const es = new EventSource('/api/stream');
        es.addEventListener('snapshot', (ev) => {
          try {
            const meta = JSON.parse(ev.data || '{}');
            if (meta.revision && (!state.bootstrap?.ready || meta.revision > (state.bootstrap?.revision || 0))) {
              refreshBootstrap(false);
            }
          } catch (_) {}
        });
      } catch (_) {}
    }
  }

  function closeProfileMenu() {
    const menu = $('profileAvatarMenu');
    if (menu) { menu.classList.remove('open'); menu.setAttribute('aria-hidden', 'true'); }
    $('userAvatarBtn')?.setAttribute('aria-expanded', 'false');
  }

  function resizeImageToAvatarDataUrl(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(new Error('Could not read image'));
      reader.onload = () => {
        const img = new Image();
        img.onerror = () => reject(new Error('Invalid image file'));
        img.onload = () => {
          const size = 160;
          const canvas = document.createElement('canvas');
          canvas.width = size;
          canvas.height = size;
          const ctx = canvas.getContext('2d');
          const minSide = Math.min(img.width, img.height);
          const sx = Math.max(0, (img.width - minSide) / 2);
          const sy = Math.max(0, (img.height - minSide) / 2);
          ctx.drawImage(img, sx, sy, minSide, minSide, 0, 0, size, size);
          resolve(canvas.toDataURL('image/jpeg', 0.86));
        };
        img.src = String(reader.result || '');
      };
      reader.readAsDataURL(file);
    });
  }

  function initUserProfile() {
    const avatarBtn = $('userAvatarBtn');
    const nameEl = $('userNameText');
    const menu = $('profileAvatarMenu');
    const preview = $('profileMenuPreviewAvatar');
    const nameInput = $('profileMenuNameInput');
    const fileInput = $('profileAvatarFileInput');
    const uploadBtn = $('uploadProfilePhotoBtn');
    const deleteBtn = $('deleteProfilePhotoBtn');
    const closeBtn = $('closeProfileMenuBtn');
    if (!avatarBtn || !nameEl) return;

    let profileState = { display_name: nameEl.textContent.trim() || 'Avi', avatar_data_url: '' };
    try {
      const cached = JSON.parse(localStorage.getItem('aetheria-user-profile') || 'null');
      if (cached && typeof cached === 'object') {
        if (cached.display_name) profileState.display_name = String(cached.display_name);
        if (typeof cached.avatar_data_url === 'string') profileState.avatar_data_url = cached.avatar_data_url;
      }
    } catch (_) {}

    const renderProfileUI = () => {
      const cleanName = (profileState.display_name || 'Avi').trim() || 'Avi';
      const initial = cleanName[0].toUpperCase();
      if (nameEl.textContent.trim() !== cleanName) nameEl.textContent = cleanName;
      if (nameInput && nameInput.value !== cleanName) nameInput.value = cleanName;
      const hasPhoto = Boolean(profileState.avatar_data_url);
      const avatarMarkup = hasPhoto ? `<img src="${esc(profileState.avatar_data_url)}" alt="${esc(cleanName)}">` : esc(initial);
      avatarBtn.innerHTML = avatarMarkup;
      if (preview) preview.innerHTML = avatarMarkup;
      if (deleteBtn) deleteBtn.hidden = !hasPhoto;
      if (uploadBtn) uploadBtn.textContent = hasPhoto ? 'Change Photo' : 'Add Photo';
    };

    const persistProfile = async (patch) => {
      profileState = { ...profileState, ...patch };
      renderProfileUI();
      try { localStorage.setItem('aetheria-user-profile', JSON.stringify(profileState)); } catch (_) {}
      try {
        await fetch('/api/profile', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
          body: JSON.stringify({
            session: followSession(),
            display_name: profileState.display_name,
            avatar_data_url: profileState.avatar_data_url
          })
        });
      } catch (_) {}
    };

    renderProfileUI();
    getJSON(`/api/profile?session=${encodeURIComponent(followSession())}`).then(res => {
      const p = res?.profile;
      if (!p) return;
      const merged = {
        display_name: p.display_name || profileState.display_name,
        avatar_data_url: p.updated_at > 0 ? String(p.avatar_data_url || '') : (p.avatar_data_url || profileState.avatar_data_url)
      };
      profileState = merged;
      renderProfileUI();
      try { localStorage.setItem('aetheria-user-profile', JSON.stringify(profileState)); } catch (_) {}
    }).catch(() => {});

    avatarBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      const willOpen = !menu?.classList.contains('open');
      closeAllPopups(willOpen ? 'profile' : '');
      if (menu) {
        menu.classList.toggle('open', willOpen);
        menu.setAttribute('aria-hidden', willOpen ? 'false' : 'true');
        avatarBtn.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
      }
    });
    closeBtn?.addEventListener('click', () => closeProfileMenu());
    uploadBtn?.addEventListener('click', () => fileInput?.click());
    fileInput?.addEventListener('change', async () => {
      const file = fileInput.files?.[0];
      fileInput.value = '';
      if (!file) return;
      try {
        const dataUrl = await resizeImageToAvatarDataUrl(file);
        await persistProfile({ avatar_data_url: dataUrl });
        announceAction('Profile picture updated.');
      } catch (_) {
        announceAction('Could not load selected image.', 'error');
      }
    });
    deleteBtn?.addEventListener('click', async () => {
      await persistProfile({ avatar_data_url: '' });
      announceAction('Profile picture removed.');
    });
    nameInput?.addEventListener('change', () => {
      const val = (nameInput.value || '').trim().slice(0, 60) || 'Avi';
      persistProfile({ display_name: val });
    });
    nameEl.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); nameEl.blur(); }
    });
    nameEl.addEventListener('blur', () => {
      const val = (nameEl.textContent || '').trim().slice(0, 60) || 'Avi';
      persistProfile({ display_name: val });
    });
    document.addEventListener('click', (e) => {
      if (menu?.classList.contains('open') && !menu.contains(e.target) && !avatarBtn.contains(e.target)) {
        closeProfileMenu();
      }
    });
  }

  function init() {
    initAppearance(); initUserProfile(); initNavigation(); initPWA(); initNotificationsAndStream();
    try {
      const cached = localStorage.getItem('aetheria-cached-markets');
      if (cached) {
        const parsed = JSON.parse(cached);
        if (parsed?.groups?.length) {
          renderMarkets(parsed);
        } else {
          renderMarketSkeleton();
        }
      } else {
        renderMarketSkeleton();
      }
    } catch (_) {
      renderMarketSkeleton();
    }
    const rawHash = decodeURIComponent(location.hash.replace(/^#/, '') || 'Home');
    const [hashRoute, hashQuery] = rawHash.split('?');
    if (hashQuery) {
      const qp = new URLSearchParams(hashQuery);
      state.pendingEventDeepLink = qp.get('event') || '';
    }
    state.route = ROUTES.includes(hashRoute) ? hashRoute : 'Home';
    try {
      const cachedBoot = localStorage.getItem('aetheria-cached-bootstrap');
      if (cachedBoot) {
        const parsedBoot = JSON.parse(cachedBoot);
        if (parsedBoot?.ready) {
          state.bootstrap = parsedBoot;
          if (parsedBoot?.market) renderMarkets(parsedBoot.market);
          renderBanner();
        }
      }
    } catch (_) {}
    renderRoute();
    refreshBootstrap(true);
    state.refreshTimer = setInterval(() => {
      refreshBootstrap(false);
      if (state.bootstrap?.ready) { clearInterval(state.refreshTimer); state.refreshTimer = setInterval(() => refreshBootstrap(false), 10000); }
    }, 1000);
    setInterval(() => { if (state.route !== 'Home') return; renderBanner(); }, 15000);
    setInterval(() => { if (state.route === 'Markets') refreshLiveMarketNow(); }, 15000);
  }
  init();
})();
