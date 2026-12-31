<script>
  import { backguard } from '../lib/backguard.js';
 import { api, session, settings, money, mediaUrl } from '../lib/api.svelte.js';
 import { on } from '../lib/realtime.js';
 import { createRecorder } from '../lib/voice.js';
 import { parseIntent, executeIntent } from '../lib/assistant.js';
 import { tempId } from '../lib/optimistic.js';
 import { isViewHidden } from '../lib/viewPrefs.svelte.js';
 import { whenOverlaysClosed } from '../lib/overlay.js';
 import { getCurrentPositionCompat } from '../lib/native.js';
 import { isNativeApp } from '../lib/server.js';
 import { onDestroy, onMount } from 'svelte';
 import {
  Mic, Square, Loader2, MapPin, MessageSquare, Send, Trash2, CalendarPlus, Dices, Search, X, Award,
 } from 'lucide-svelte';
  import Icon from './Icon.svelte';
 import EventModal from './EventModal.svelte';
 import ActivityModal from './ActivityModal.svelte';
 import ReactionBar from './ReactionBar.svelte';

 let { events, members, lists, goto } = $props();

 // ---------- week summary card ----------
 const in7 = new Date(Date.now() + 7 * 86400000).toISOString().slice(0, 10);
 const todayIso = new Date().toISOString().slice(0, 10);

 const weekEvents = $derived(
 events
.filter((e) => e.start.slice(0, 10) >= todayIso && e.start.slice(0, 10) <= in7)
.sort((a, b) => a.start.localeCompare(b.start))
.slice(0, 5)
);

 let weekAppointments = $state([]);
 let expiring = $state([]);

 async function loadWeek() {
 try {
 const appts = await api.get('/api/medical/appointments');
 weekAppointments = appts
.filter((a) => (a.status === 'scheduled' || a.status === 'rescheduled') && a.at.slice(0, 10) <= in7 && a.at.slice(0, 10) >= todayIso)
.sort((a, b) => a.at.localeCompare(b.at))
.slice(0, 3);
 const home = await api.get('/api/home');
 expiring = home
.filter((i) => i.day_expires && i.day_expires <= in7 && i.day_expires >= todayIso)
.sort((a, b) => a.day_expires.localeCompare(b.day_expires))
.slice(0, 3);
 } catch { /* 401 handled globally */ }
 }

 $effect(() => {
 loadWeek();
 const off = on('*', (m) => {
 if (m.type.startsWith('appointment.') || m.type.startsWith('home.')) loadWeek();
 });
 return off;
 });

 // ---------- feed ----------
 let feed = $state([]);
 let draft = $state('');
 let posting = $state(false);
 let viewer = $state(null); // photo url for lightbox
 let viewerZoom = $state(false);
 $effect(() => {
  if (viewer) viewerZoom = false;
 });
 let recorder = createRecorder();
 let recording = $state(false);
 let transcribing = $state(false);
 let transcribeElapsed = $state(0);

 $effect(() => {
 if (!transcribing) {
  transcribeElapsed = 0;
  return;
 }
 const started = Date.now();
 transcribeElapsed = 0;
 const timer = setInterval(() => {
  transcribeElapsed = Math.floor((Date.now() - started) / 1000);
 }, 500);
 return () => clearInterval(timer);
 });
 let intentBusy = $state(false);
 let intentResult = $state('');
 let openThreads = $state({}); // actividades con comentarios abiertos
 let commentDrafts = $state({});
 let commentBusy = $state({});
 let commentErrors = $state({});
 let groupOpen = $state({});
 let detailId = $state(null);
 let calendarItem = $state(null); // actividad que se convertirá en evento
 let calendarToast = $state('');
 let calendarTimer = null;
 let resultTimer = null;
 let filterTimer = null;

 // ---------- filtros y búsqueda del muro ----------
 const FEED_FILTERS = [
 { id: 'all', label: 'Todo', types: null },
 { id: 'photo', label: 'Fotos', types: ['photo'] },
 { id: 'event', label: 'Eventos', types: ['event'] },
 { id: 'expense', label: 'Gastos', types: ['expense'] },
 { id: 'debt', label: 'Deudas', types: ['debt', 'debt_payment'] },
 { id: 'list', label: 'Listas', types: ['list_item', 'list_created'] },
 { id: 'coupon', label: 'Cupones', types: ['coupon'] },
 { id: 'achievement', label: 'Logros', types: ['achievement'] },
 { id: 'challenge', label: 'Retos', types: ['challenge'] },
 { id: 'gift', label: 'Regalos', types: ['gift'] },
 { id: 'recipe', label: 'Recetas', types: ['recipe'] },
 { id: 'medical', label: 'Salud', types: ['medical'] },
 { id: 'pantry', label: 'Despensa', types: ['pantry'] },
 { id: 'schedule', label: 'Horario', types: ['schedule'] },
 { id: 'location', label: 'Ubicación', types: ['location'] },
 ];
 let feedFilter = $state('all');
 let feedSearch = $state('');
 const FEED_LIMIT_KEY = 'fw_feed_limit';
 const FEED_PAGE = 50;
 const FEED_FILTER_FETCH = 200;
 function initialFeedLimit() {
  try {
   const saved = localStorage.getItem(FEED_LIMIT_KEY);
   if (['20', '50', '100', 'all'].includes(saved)) return saved;
  } catch {
   /* sin almacenamiento */
  }
  return '50';
 }
 let feedLimit = $state(initialFeedLimit());
 let feedHasMore = $state(false);
 let feedLoadingMore = $state(false);
 let feedSentinel = $state(null);
 let feedSeq = 0;
 let feedRefreshTimer = null;

 const normalizeText = (value) =>
 String(value ?? '')
 .toLowerCase()
 .normalize('NFD')
 .replace(/[\u0300-\u036f]/g, '');

 function feedItemText(item) {
 const action =
 item.type === 'list_item' ? (item.action === 'done' ? 'hecho' : 'añadido') : '';
 return normalizeText(
 [
 item.member_name,
 item.title,
 item.text,
 item.patient_name,
 item.doctor,
 item.provider,
 item.caption,
 item.label,
 item.list_name,
 item.name,
 item.location,
 item.category,
 item.recipient_name,
 item.message,
 item.debtor_name,
 item.lender_name,
 item.reason,
 item.target_name,
 action,
 ...(item.comments ?? []).map((c) => c.text),
 ]
 .filter(Boolean)
 .join(' ')
 );
 }

 const feedFiltered = $derived.by(() => {
 const def = FEED_FILTERS.find((f) => f.id === feedFilter) ?? FEED_FILTERS[0];
 const term = normalizeText(feedSearch.trim());
 return feed.filter((item) => {
 if (def.types && !def.types.includes(item.type)) return false;
 if (term && !feedItemText(item).includes(term)) return false;
 return true;
 });
 });

 const feedIsFiltered = $derived(feedFilter !== 'all' || !!feedSearch.trim());

 // Agrupa ráfagas de una misma persona en la misma lista/acción (5 min):
 // p. ej. varias tareas completadas o varios productos añadidos seguidos.
 const GROUP_WINDOW_MS = 5 * 60 * 1000;

 function groupCategory(item) {
  if (!item?.member_id || !item?.created_at || item.type === 'photo') return '';
  switch (item.type) {
   case 'list_item':
    return `list_item:${item.action}:${item.list_id}`;
   case 'list_created':
    return 'list_created';
   case 'coupon':
    return `coupon:${item.action}`;
   case 'medical':
    return `medical:${item.medical_kind}`;
   default:
    return item.type;
  }
 }

 function groupSummary(items) {
  const n = items.length;
  const first = items[0];
  switch (first.type) {
   case 'list_item': {
    const what = first.list_kind === 'shopping' ? 'productos' : 'tareas';
    return first.action === 'done'
     ? `completó ${n} ${what} en ${first.list_name}`
     : `añadió ${n} ${what} a ${first.list_name}`;
   }
   case 'list_created':
    return `creó ${n} listas`;
   case 'expense':
    return `registró ${n} gastos`;
   case 'event':
    return `creó ${n} eventos en el calendario`;
   case 'medical':
    if (first.medical_kind === 'appointment') return `registró ${n} citas médicas`;
    if (first.medical_kind === 'followup') return `actualizó ${n} seguimientos médicos`;
    return `añadió ${n} registros de salud`;
   case 'pantry':
    return `añadió ${n} productos a la despensa`;
   case 'recipe':
    return `añadió ${n} recetas`;
   case 'coupon':
    return `movió ${n} cupones`;
   case 'points':
    return `ajustó puntos ${n} veces`;
   case 'gift':
    return `hizo ${n} regalos de puntos`;
   case 'achievement':
    return `desbloqueó ${n} logros`;
   case 'challenge':
    return `superó ${n} retos`;
   case 'debt':
    return `registró ${n} deudas`;
   case 'debt_payment':
    return `registró ${n} abonos de deuda`;
   case 'schedule':
    return `añadió ${n} entradas al horario`;
   default:
    return `registró ${n} acciones`;
  }
 }

 const feedGroups = $derived.by(() => {
  const groups = [];
  let current = null;
  for (const item of feedFiltered) {
   const cat = groupCategory(item);
   const ts = item.created_at ? new Date(item.created_at).getTime() : 0;
   if (
    current &&
    cat &&
    cat === current.cat &&
    item.member_id === current.member_id &&
    ts &&
    current.firstTime &&
    Math.abs(current.firstTime - ts) <= GROUP_WINDOW_MS
   ) {
    current.items.push(item);
    continue;
   }
   current = {
    member_id: item.member_id,
    cat,
    items: [item],
    firstTime: ts,
   };
   groups.push(current);
  }
  const out = [];
  for (const g of groups) {
   const threshold = g.items[0]?.type === 'list_item' ? 2 : 3;
   if (g.cat && g.items.length >= threshold) {
    out.push({
     kind: 'group',
     key: `group-${g.items[0].id}`,
     items: g.items,
     summary: groupSummary(g.items),
     member_name: g.items[0].member_name,
     member_avatar: g.items[0].member_avatar,
     member_color: g.items[0].member_color,
    });
   } else {
    for (const item of g.items) {
     out.push({ kind: 'single', key: item.id, item });
    }
   }
  }
  return out;
 });

 function toggleGroup(key) {
  groupOpen[key] = !groupOpen[key];
 }

 function clearFeedFilters() {
 feedFilter = 'all';
 feedSearch = '';
 }

 // Al buscar o filtrar se recarga la vista (se piden más publicaciones para
 // encontrar también las antiguas); con el muro normal se respeta el límite.
 let filtersReady = false;
 $effect(() => {
  const filter = feedFilter;
  const search = feedSearch;
  void filter;
  void search;
  if (!filtersReady) {
   filtersReady = true;
   return;
  }
  clearTimeout(filterTimer);
  filterTimer = setTimeout(() => loadFeed(), 220);
  return () => clearTimeout(filterTimer);
 });

 onDestroy(() => {
 clearTimeout(calendarTimer);
 clearTimeout(resultTimer);
 clearTimeout(filterTimer);
 });

 function flashResult(message) {
 clearTimeout(resultTimer);
 intentResult = message;
 resultTimer = setTimeout(() => (intentResult = ''), 5000);
 }

 const intent = $derived(parseIntent(draft));

 async function runIntent() {
 if (!intent || intentBusy) return;
 intentBusy = true;
 try {
 const message = await executeIntent(intent, draft, lists, members, { events, goto });
 draft = '';
 flashResult(message);
 } catch (err) {
 alert(err.message);
 } finally {
 intentBusy = false;
 }
 }

 async function publishText() {
 const t = draft.trim();
 if (!t) return;
 draft = '';
 posting = true;
 try {
 await api.post('/api/chat', { text: t });
 flashResult('Mensaje enviado al chat');
 } catch (err) {
 draft = t;
 alert(err.message);
 } finally {
 posting = false;
 }
 }

 async function toggleMic() {
 if (recording) {
 recording = false;
 transcribing = true;
 try {
 const text = await recorder.stop();
 if (text) draft = draft ? `${draft} ${text}`.trim(): text;
 } catch (err) {
 alert(err.message);
 } finally {
 transcribing = false;
 }
 return;
 }
 try {
 await recorder.start();
 recording = true;
 } catch (err) {
 alert(err.message);
 }
 }

 function sortFeed(rows) {
  return [...rows].sort((a, b) => {
   const da = a.created_at || '';
   const db = b.created_at || '';
   if (da !== db) return da < db ? 1 : -1;
   return String(b.id || '').localeCompare(String(a.id || ''));
  });
 }

 async function loadFeed() {
  const seq = ++feedSeq;
  const filtered = feedFilter !== 'all' || !!feedSearch.trim();
  const allMode = feedLimit === 'all' && !filtered;
  const pageSize = filtered
   ? FEED_FILTER_FETCH
   : feedLimit === 'all'
     ? FEED_PAGE
     : Number(feedLimit);
  const requestLimit = allMode ? pageSize + 1 : pageSize;
  feedLoadingMore = false;
  try {
   const data = await api.get(`/api/activity?limit=${requestLimit}&offset=0`);
   if (seq !== feedSeq) return;
   const rows = data.filter((item) => item.type !== 'message');
   feed = rows.slice(0, pageSize);
   feedHasMore = allMode && data.length > pageSize;
  } catch {
   /* 401 handled globally */
  }
 }

 async function refreshFeedHead() {
  // Con «Todo» y páginas ya cargadas, refresca la cabecera sin perder lo antiguo.
  const filtered = feedFilter !== 'all' || !!feedSearch.trim();
  if (feedLimit !== 'all' || filtered || feed.length <= FEED_PAGE) {
   await loadFeed();
   return;
  }
  const seq = ++feedSeq;
  try {
   const data = await api.get(`/api/activity?limit=${FEED_PAGE}&offset=0`);
   if (seq !== feedSeq) return;
   const fresh = data.filter((item) => item.type !== 'message');
   const seen = new Set();
   const merged = [...fresh, ...feed].filter((item) => {
    if (seen.has(item.id)) return false;
    seen.add(item.id);
    return true;
   });
   feed = sortFeed(merged);
  } catch {
   /* 401 handled globally */
  }
 }

 function scheduleFeedRefresh() {
  clearTimeout(feedRefreshTimer);
  feedRefreshTimer = setTimeout(() => refreshFeedHead(), 250);
 }

 async function loadMoreFeed() {
  if (feedLoadingMore || !feedHasMore) return;
  if (feedLimit !== 'all' || feedFilter !== 'all' || feedSearch.trim()) return;
  feedLoadingMore = true;
  const seq = feedSeq;
  const offset = feed.length;
  try {
   const data = await api.get(`/api/activity?limit=${FEED_PAGE + 1}&offset=${offset}`);
   if (seq !== feedSeq) return;
   const rows = data.filter((item) => item.type !== 'message');
   const page = rows.slice(0, FEED_PAGE);
   const seen = new Set(feed.map((item) => item.id));
   feed = [...feed, ...page.filter((item) => !seen.has(item.id))];
   feedHasMore = data.length > FEED_PAGE;
  } catch {
   /* 401 handled globally */
  } finally {
   feedLoadingMore = false;
  }
 }

 function changeFeedLimit(e) {
  const value = e.currentTarget.value;
  if (!['20', '50', '100', 'all'].includes(value)) return;
  feedLimit = value;
  try {
   localStorage.setItem(FEED_LIMIT_KEY, value);
  } catch {
   /* sin almacenamiento */
  }
  loadFeed();
 }

 // Al acercarse al final con «Todo», carga la siguiente página por scroll.
 $effect(() => {
  const hasItems = feed.length > 0;
  const filtered = feedFilter !== 'all' || !!feedSearch.trim();
  if (
   !hasItems ||
   !feedSentinel ||
   !feedHasMore ||
   feedLoadingMore ||
   feedLimit !== 'all' ||
   filtered
  ) {
   return;
  }
  if (typeof IntersectionObserver === 'undefined') return;
  const observer = new IntersectionObserver(
   (entries) => {
    if (entries.some((entry) => entry.isIntersecting)) loadMoreFeed();
   },
   { rootMargin: '500px 0px' }
  );
  observer.observe(feedSentinel);
  return () => observer.disconnect();
 });

 // ---------- reacciones del muro ----------
 function applyReactionEvent(p) {
  if (!p?.activity_key) return;
  const item = findFeedItem(p.activity_key);
  if (!item) return;
  const current = item.reactions ?? [];
  if (p.action === 'deleted') {
   item.reactions = current.filter((r) => r.id !== p.id);
   return;
  }
  const r = p.reaction;
  if (!r || !r.activity_key) return;
  if (current.some((x) => x.id === r.id)) return;
  const temp = current.find(
   (x) => String(x.id).startsWith('tmp-') && x.member_id === r.member_id && x.emoji === r.emoji
  );
  if (temp) item.reactions = current.map((x) => (x.id === temp.id ? r : x));
  else item.reactions = [...current, r];
 }

 async function toggleReaction(item, emoji) {
  if (!item || !emoji || String(item.id).startsWith('tmp-') || !session.member) return;
  const live = findFeedItem(item.id) ?? item;
  const before = [...(live.reactions ?? [])];
  const mine = before.find(
   (r) => r.member_id === session.member.id && r.emoji === emoji
  );
  if (mine) {
   live.reactions = before.filter((r) => r.id !== mine.id);
  } else {
   live.reactions = [
    ...before,
    {
     id: tempId('reaction'),
     activity_key: live.id,
     member_id: session.member.id,
     member_name: `${session.member.name ?? ''} ${session.member.last_name ?? ''}`.trim(),
     member_color: session.member.color ?? '#64748b',
     emoji,
     created_at: new Date().toISOString(),
    },
   ];
  }
  try {
   const res = await api.post(
    `/api/activity/${encodeURIComponent(live.id)}/reactions`,
    { emoji }
   );
   if (res?.action === 'created' && res.reaction) {
    applyReactionEvent({
     action: 'created',
     reaction: res.reaction,
     activity_key: res.reaction.activity_key ?? live.id,
    });
   } else if (res?.action === 'deleted') {
    applyReactionEvent({ ...res, activity_key: res.activity_key ?? live.id });
   }
  } catch {
   const cur = findFeedItem(live.id) ?? live;
   cur.reactions = before;
  }
 }

 // ---------- detalle de una actividad ----------
 const detailItem = $derived(detailId ? findFeedItem(detailId) : null);

 function detailRoute(item) {
  if (!item) return null;
  switch (item.type) {
   case 'location':
    return { view: 'map', opts: null, label: 'Abrir en el mapa' };
   case 'debt':
   case 'debt_payment':
    return { view: 'debts', opts: null, label: 'Ver deudas' };
   case 'list_item':
   case 'list_created':
    return { view: 'lists', opts: { kind: item.list_kind || null }, label: 'Ver lista' };
   case 'coupon':
    return { view: 'points', opts: { tab: 'coupons' }, label: 'Ver cupones' };
   case 'achievement':
    return { view: 'points', opts: { tab: 'achievements' }, label: 'Ver logros' };
   case 'challenge':
    return { view: 'points', opts: { tab: 'challenges' }, label: 'Ver retos' };
   case 'gift':
    return { view: 'points', opts: { tab: 'gifts' }, label: 'Ver regalos' };
   case 'recipe':
    return { view: 'meals', opts: { section: 'recetas' }, label: 'Ver recetas' };
   case 'medical':
    return {
     view: 'salud',
     opts: {
      tab:
       item.medical_kind === 'appointment'
        ? 'appointments'
        : item.medical_kind === 'followup'
          ? 'followups'
          : 'records',
     },
     label: 'Ver en Salud',
    };
   case 'pantry':
    return { view: 'pantry', opts: null, label: 'Ver despensa' };
   case 'schedule':
    return { view: 'schedule', opts: null, label: 'Ver horario' };
   default:
    return null;
  }
 }

 const detailAction = $derived(detailItem ? detailRoute(detailItem) : null);

 function openDetail(item) {
  if (!item) return;
  detailId = item.id;
 }

 function openDetailTarget() {
  const target = detailAction;
  detailId = null;
  if (!target) return;
  goto(target.view, target.opts);
 }

 function openCalendarEvent(eventId) {
  detailId = null;
  if (eventId) whenOverlaysClosed(() => goto('calendar', { eventId }));
 }

 // ---------- comentarios del muro ----------
 function toggleThread(item) {
 openThreads[item.id] = !openThreads[item.id];
 if (openThreads[item.id] && !item.comments) item.comments = [];
 }

 function canDeleteComment(c) {
 return !!session.member && (c.member_id === session.member.id || !!session.member.is_admin);
 }

 function findFeedItem(key) {
 return feed.find((f) => f.id === key) ?? null;
 }

 function reconcileComment(item, temp, saved) {
 if (!item.comments) item.comments = [];
 const realIndex = item.comments.findIndex((c) => c.id === saved.id);
 const tempIndex = item.comments.findIndex((c) => c.id === temp);
 if (realIndex !== -1) {
 // el WebSocket pudo añadir ya el comentario real: solo quita el temporal
 if (tempIndex !== -1 && tempIndex !== realIndex) item.comments.splice(tempIndex, 1);
 return;
 }
 if (tempIndex !== -1) item.comments[tempIndex] = saved;
 else item.comments.push(saved);
 }

 function applyCommentEvent(p) {
 if (!p) return;
 if (p.action === 'deleted') {
 const item = findFeedItem(p.activity_key);
 if (item?.comments) item.comments = item.comments.filter((c) => c.id !== p.id);
 return;
 }
 const c = p.comment;
 if (!c || !c.activity_key) return;
 const item = findFeedItem(c.activity_key);
 if (!item) return;
 if (!item.comments) item.comments = [];
 if (item.comments.some((x) => x.id === c.id)) return;
 item.comments.push(c);
 }

 async function addComment(item) {
 const text = (commentDrafts[item.id] ?? '').trim();
 if (!text || commentBusy[item.id] || String(item.id).startsWith('tmp-')) return;
 commentErrors[item.id] = '';
 commentDrafts[item.id] = '';
 commentBusy[item.id] = true;
 const temp = {
 id: tempId('comment'),
 activity_key: item.id,
 member_id: session.member.id,
 member_name: `${session.member.name ?? ''} ${session.member.last_name ?? ''}`.trim(),
 member_color: session.member.color,
 member_avatar: session.member.avatar ?? '',
 text,
 created_at: new Date().toISOString(),
 };
 if (!item.comments) item.comments = [];
 item.comments.push(temp);
 openThreads[item.id] = true;
 try {
 const saved = await api.post(
 `/api/activity/${encodeURIComponent(item.id)}/comments`,
 { text }
 );
 const live = findFeedItem(item.id) ?? item;
 reconcileComment(live, temp.id, saved);
 } catch (err) {
 const live = findFeedItem(item.id) ?? item;
 live.comments = (live.comments ?? []).filter((c) => c.id !== temp.id);
 commentDrafts[item.id] = text;
 commentErrors[item.id] = err.message;
 } finally {
 commentBusy[item.id] = false;
 }
 }

 async function removeComment(item, c) {
 if (commentBusy[item.id] || String(c.id).startsWith('tmp-')) return;
 const live = findFeedItem(item.id) ?? item;
 const before = live.comments ?? [];
 live.comments = before.filter((x) => x.id !== c.id);
 commentErrors[item.id] = '';
 try {
 await api.del(`/api/activity/comments/${c.id}`);
 } catch (err) {
 live.comments = before;
 commentErrors[item.id] = err.message;
 }
 }

 // ---------- convertir una actividad en evento ----------
 function localDayIso() {
 const d = new Date();
 const pad = (n) => String(n).padStart(2, '0');
 return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
 }

 function askCalendar(item) {
 if (!item || item.type === 'event') return;
 calendarItem = item;
 }

 function calendarPresetFor(item) {
 let title = '';
 if (item.type === 'photo') title = item.caption || `Foto de ${item.member_name || 'la familia'}`;
 else if (item.type === 'location') title = `Ubicación de ${item.member_name ?? 'la familia'}`;
 else if (item.type === 'list_item') title = item.text ?? '';
 else if (item.type === 'list_created') title = item.list_name ?? '';
 else if (item.type === 'pantry') title = item.name ?? '';
 else title = item.title ?? item.text ?? '';
 const memberId = members.some((m) => m.id === item.member_id) ? item.member_id : null;
 return {
 title: String(title).slice(0, 160),
 date: localDayIso(),
 memberId,
 };
 }

 const calendarPreset = $derived(calendarItem ? calendarPresetFor(calendarItem) : null);

 function showCalendarToast(text) {
 clearTimeout(calendarTimer);
 calendarToast = text;
 calendarTimer = setTimeout(() => (calendarToast = ''), 4000);
 }

 function fmtDayLong(iso) {
 if (!iso) return '';
 const d = new Date(`${iso.slice(0, 10)}T00:00:00`);
 return d.toLocaleDateString('es-ES', { day: 'numeric', month: 'long' });
 }

 onMount(() => {
  loadFeed();
  const off = on('*', (m) => {
   if (m.type === 'activity.comment') {
    applyCommentEvent(m.payload);
    return;
   }
   if (m.type === 'activity.reaction') {
    applyReactionEvent(m.payload);
    return;
   }
   scheduleFeedRefresh();
  });
  return () => {
   off();
   clearTimeout(feedRefreshTimer);
  };
 });

 async function post(e) {
 e.preventDefault();
 await publishText();
 }

 function ago(iso) {
 const diff = (Date.now() - new Date(iso).getTime()) / 1000;
 if (diff < 60) return 'ahora';
 if (diff < 3600) return `hace ${Math.floor(diff / 60)} min`;
 if (diff < 86400) return `hace ${Math.floor(diff / 3600)} h`;
 const d = Math.floor(diff / 86400);
 if (d === 1) return 'ayer';
 if (d < 7) return `hace ${d} días`;
 return new Date(iso).toLocaleDateString('es-ES', { day: 'numeric', month: 'short' });
 }

 function initials(name) {
 return (name ?? '').trim().slice(0, 1).toUpperCase() || '·';
 }

 function fmtEventDate(iso) {
 return new Date(iso).toLocaleDateString('es-ES', {
 weekday: 'short', day: 'numeric', month: 'short',
 });
 }

 // Frase corta de qué hizo el miembro, para la cabecera de una sola línea del muro
 function summaryText(item) {
 switch (item.type) {
 case 'photo':
 return item.is_video ? 'compartió un vídeo' : 'compartió una foto';
 case 'location':
 return item.label ? `compartió su ubicación · ${item.label}` : 'compartió su ubicación';
 case 'event':
 return `creó el evento «${item.title}» · ${fmtEventDate(item.start)}`;
 case 'expense':
 return `registró el gasto «${item.title}» · ${money(item.amount)} · ${item.category}${item.member_name ? ` · pagó ${item.member_name}` : ''}`;
 case 'debt':
 return (
 `registró la deuda «${item.title}» · ${item.debtor_name} → ${item.lender_name} · ${money(item.amount)}` +
 (item.settled ? ' · liquidada' : item.remaining < item.amount ? ` · quedan ${money(item.remaining)}` : '')
 );
 case 'debt_payment':
 return `registró un abono de ${money(item.amount)} · ${item.debtor_name} → ${item.lender_name}${item.title ? ` · ${item.title}` : ''}`;
 case 'list_item':
 return item.action === 'done'
 ? `completó «${item.text}» en ${item.list_name}${item.points > 0 ? ` · +${item.points} pts` : ''}`
 : `añadió «${item.text}» a ${item.list_name}`;
 case 'points': {
 const sign = item.delta > 0 ? '+' : '';
 return `ajustó ${sign}${item.delta} pts a ${item.target_name}${item.reason ? ` · ${item.reason}` : ''}`;
 }
 case 'achievement':
 return `desbloqueó el logro «${item.title}»${item.points > 0 ? ` · +${item.points} pts` : ''}`;
 case 'challenge':
 return `superó el reto «${item.title}»${item.points > 0 ? ` · +${item.points} pts` : ''}`;
 case 'gift':
 return `regaló ${item.amount} pts a ${item.recipient_name}${item.message ? ` · ${item.message}` : ''}`;
 case 'coupon': {
  const what = item.is_custom
   ? `el cupón a medida «${item.title}»`
   : item.coupon_kind === 'favor'
    ? `el favor «${item.title}»`
    : `«${item.title}»`;
  if (item.action === 'requested') {
   return `solicitó ${what}${item.cost ? ` · ${item.cost} pts retenidos` : ''}${item.fulfiller_name ? ` · lo cumple ${item.fulfiller_name}` : ''}`;
  }
  if (item.action === 'fulfilled') {
   return `cumplió ${what}`;
  }
  if (item.action === 'completed') {
   return `completó ${what}`;
  }
  return `canjeó ${what}${item.cost ? ` · ${item.cost} pts` : ''}`;
 }
 case 'list_created':
 return `creó la lista «${item.list_name}»`;
 case 'recipe':
 return `añadió la receta «${item.title}»`;
 case 'medical': {
 const who =
 item.patient_name && item.patient_name !== item.member_name
 ? ` para ${item.patient_name}`
 : '';
 if (item.medical_kind === 'appointment') {
 const when = item.at ? fmtEventDate(item.at) : '';
 const verb =
 item.status === 'done'
 ? 'asistió a la cita médica'
 : item.status === 'missed'
 ? 'faltó a la cita médica'
 : item.status === 'cancelled'
 ? 'canceló la cita médica'
 : item.status === 'rescheduled'
 ? 'reagendó la cita médica'
 : 'agendó la cita médica';
 return `${verb} «${item.title}»${who}${when ? ` · ${when}` : ''}${item.doctor ? ` · ${item.doctor}` : ''}`;
 }
 if (item.medical_kind === 'followup') {
 const label =
 item.kind === 'receta'
 ? 'la receta médica'
 : item.kind === 'tratamiento'
 ? 'el tratamiento'
 : item.kind === 'control'
 ? 'el control'
 : 'el seguimiento';
 return `compartió ${label} «${item.title}»${who}${item.day ? ` · ${fmtEventDate(item.day)}` : ''}`;
 }
 if (item.medical_kind === 'study') {
 return `compartió el estudio «${item.title}»${who}${item.provider ? ` · ${item.provider}` : ''}`;
 }
 return `añadió «${item.title}» al expediente${who}`;
 }
 case 'pantry':
 return `añadió «${item.name}» a ${item.location}`;
 case 'schedule': {
 const day = DAY_NAMES[item.weekday] ?? '';
 return `añadió «${item.title}» al horario${day ? ` del ${day.toLowerCase()}` : ''}${item.start_time ? ` · ${item.start_time}` : ''}`;
 }
 default:
 return '';
 }
 }

 // ---------- sidebar ----------
 const upcoming = $derived(
 events
.filter((e) => e.start.slice(0, 10) >= todayIso)
.sort((a, b) => a.start.localeCompare(b.start))
.slice(0, 5)
);

 function badge(iso) {
 const d = new Date(iso);
 const months = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
 return { day: d.getDate(), month: months[d.getMonth()] };
 }

 function eventWhen(ev) {
 const d = new Date(ev.start);
 const when = d.toLocaleDateString('es-ES', { weekday: 'short', day: 'numeric', month: 'short' });
 return ev.all_day ? `${when} · todo el día`: `${when} · ${ev.start.slice(11, 16)}`;
 }

 function nextBirthday(member) {
 if (!member.birthday) return null;
 const [, m, d] = member.birthday.split('-').map(Number);
 const now = new Date();
 let next = new Date(now.getFullYear(), m - 1, d);
 if (next < new Date(now.getFullYear(), now.getMonth(), now.getDate())) {
 next = new Date(now.getFullYear() + 1, m - 1, d);
 }
 return {
 days: Math.round(
 (next.getTime() - new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()) / 86400000
),
 };
 }

 const birthdays = $derived(
 members
.map((m) => ({ m, b: nextBirthday(m) }))
.filter((x) => x.b)
.sort((a, b) => a.b.days - b.b.days)
.slice(0, 3)
);

 const shopping = $derived(
 lists
.filter((l) => l && l.kind === 'shopping')
.flatMap((l) => (l.items ?? []).filter((i) => !i.done).map((i) => ({...i, list_name: l.name })))
);

 let monthTotal = $state(null);
 let spending = $state(null);

 async function loadBudget() {
 const d = new Date();
 try {
 const r = await api.get(`/api/budget?year=${d.getFullYear()}&month=${d.getMonth() + 1}`);
 monthTotal = r.total;
 spending = r;
 } catch { /* 401 handled globally */ }
 }

 $effect(() => {
 loadBudget();
 const off = on('*', (m) => {
 if (m.type.startsWith('expense.') || m.type.startsWith('income.')) loadBudget();
 });
 return off;
 });

 // ---------- última partida de juegos de mesa ----------
 let lastGameSession = $state(null);

 async function loadLastGame() {
 try {
 const list = await api.get('/api/games/sessions');
 lastGameSession = Array.isArray(list) && list.length ? list[0] : null;
 } catch { /* 401 handled globally */ }
 }

 $effect(() => {
 loadLastGame();
 const off = on('*', (m) => {
 if (m.type.startsWith('game.')) loadLastGame();
 });
 return off;
 });

 function fmtGameWhen(iso) {
 if (!iso) return '';
 const m = String(iso).match(/^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})?/);
 const d = m
 ? new Date(+m[1], +m[2] - 1, +m[3], +(m[4] ?? 0), +(m[5] ?? 0))
 : new Date(iso);
 if (Number.isNaN(d.getTime())) return '';
 const date = d.toLocaleDateString('es-ES', { weekday: 'short', day: 'numeric', month: 'short' });
 const hh = String(d.getHours()).padStart(2, '0');
 const mm = String(d.getMinutes()).padStart(2, '0');
 return `${date} · ${hh}:${mm}`;
 }

 function fmtGameScore(score) {
 const n = Number(score);
 if (!Number.isFinite(n)) return '—';
 return String(Math.round(n * 100) / 100).replace('.', ',');
 }

 const spendingPeople = $derived.by(() => {
 if (!spending) return [];
 const groups = new Map();
 for (const e of spending.expenses ?? []) {
 const name = e.member_name || 'Sin asignar';
 let g = groups.get(name);
 if (!g) {
 g = {
 name,
 color: e.member_color || '#94a3b8',
 total: 0,
 expenses: [],
 };
 groups.set(name, g);
 }
 g.total = Math.round((g.total + (e.amount ?? 0)) * 100) / 100;
 g.expenses.push(e);
 }
 return [...groups.values()].sort((a, b) => b.total - a.total);
 });

 // ---------- ubicación ----------
 let locBusy = $state(false);
 let locMsg = $state('');
 let locErr = $state('');

 function shareLocation() {
 locMsg = '';
 locErr = '';
 if (!isNativeApp() && !navigator.geolocation) {
 locErr = 'Este navegador no permite geolocalización.';
 return;
 }
 locBusy = true;
 getCurrentPositionCompat(
 async (pos) => {
 try {
 await api.post('/api/map/me', {
 lat: pos.coords.latitude,
 lng: pos.coords.longitude,
 label: '',
 });
 locMsg = 'Ubicación enviada al mapa';
 setTimeout(() => {
 if (locMsg === 'Ubicación enviada al mapa') locMsg = '';
 }, 4000);
 } catch (err) {
 locErr = err.message;
 } finally {
 locBusy = false;
 }
 },
 (err) => {
 locErr =
 err.code === 1
 ? 'Permiso de ubicación denegado. En Android suele exigir HTTPS.'
 : 'No se pudo obtener la ubicación.';
 locBusy = false;
 },
 { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 }
 );
 }

 // ---------- widgets configurables ----------
 const WIDGET_VIEW = {
  week: 'calendar',
  upcoming: 'calendar',
  birthdays: 'family',
  lists: 'lists',
  points: 'points',
  budget: 'budget',
  spending: 'budget',
  lastgame: 'games',
  todos: 'lists',
  appointments: 'salud',
  menu: 'meals',
  pantry: 'pantry',
  debts: 'debts',
  photos: 'gallery',
 };
 const WIDGETS = [
 { id: 'week', label: 'Esta semana' },
 { id: 'upcoming', label: 'Próximos eventos' },
 { id: 'birthdays', label: 'Cumpleaños' },
 { id: 'lists', label: 'Últimas listas' },
 { id: 'points', label: 'Puntos y cupones' },
 { id: 'budget', label: 'Gasto del mes' },
 { id: 'spending', label: 'Gastos por persona' },
 { id: 'lastgame', label: 'Última partida' },
 { id: 'todos', label: 'Tareas pendientes' },
 { id: 'appointments', label: 'Citas médicas' },
 { id: 'menu', label: 'Menú de hoy' },
 { id: 'pantry', label: 'Despensa (caducan)' },
 { id: 'debts', label: 'Deudas' },
 { id: 'photos', label: 'Últimas fotos' },
 ];

 function loadWidgetConf() {
 try {
 const saved = JSON.parse(localStorage.getItem('fw_widgets') ?? 'null') ?? {};
 const valid = WIDGETS.map((w) => w.id);
 let order = null;
 if (Array.isArray(saved.order)) {
 // conserva el orden guardado y añade al final los widgets nuevos
 const kept = saved.order.filter((id) => valid.includes(id));
 order = [...new Set([...kept, ...valid.filter((id) => !kept.includes(id))])];
 }
 return {
 order,
 hidden: Array.isArray(saved.hidden) ? saved.hidden.filter((id) => valid.includes(id)): [],
 };
 } catch {
 return { order: null, hidden: [] };
 }
 }
 const _conf = loadWidgetConf();
 let widgetOrder = $state(_conf.order); // null = orden por defecto
 let widgetHidden = $state(_conf.hidden);
 let widgetCfgOpen = $state(false);

 function persistWidgets() {
 localStorage.setItem(
 'fw_widgets',
 JSON.stringify({ order: widgetOrder, hidden: widgetHidden })
);
 }
 function toggleWidget(id) {
 widgetHidden = widgetHidden.includes(id)
 ? widgetHidden.filter((w) => w !== id)
: [...widgetHidden, id];
 persistWidgets();
 }
 function moveWidget(id, dir) {
 const cur = [...(widgetOrder ?? WIDGETS.map((w) => w.id))];
 const i = cur.indexOf(id);
 const j = i + dir;
 if (i < 0 || j < 0 || j >= cur.length) return;
 [cur[i], cur[j]] = [cur[j], cur[i]];
 widgetOrder = cur;
 persistWidgets();
 }
 const widgetIds = $derived(widgetOrder ?? WIDGETS.map((w) => w.id));
 const activeWidgets = $derived(
 widgetIds.filter((id) => !widgetHidden.includes(id) && !isViewHidden(WIDGET_VIEW[id] ?? ''))
 );

 function showAllWidgets() {
 widgetHidden = [];
 persistWidgets();
 }

 function hideAllWidgets() {
 widgetHidden = [...widgetIds];
 persistWidgets();
 }

 // ---------- datos de widgets nuevos ----------
 let appointmentsUpcoming = $state([]);
 let menuToday = $state([]);
 let pantrySoon = $state([]);
 let pendingDebts = $state([]);
 let debtTotal = $state(0);
 let recentPhotos = $state([]);
 let pointsSummary = $state(null);

 const pointsMembers = $derived(
  [...(pointsSummary?.members ?? [])].sort((a, b) => (b.week ?? 0) - (a.week ?? 0))
 );
 const pointsMaxWeek = $derived(
  Math.max(1, ...pointsMembers.map((m) => Math.max(0, m.week ?? 0)))
 );

 function pointsBar(value) {
  if (!value || value <= 0) return '0%';
  return `${Math.max(4, Math.round((value / pointsMaxWeek) * 100))}%`;
 }

 async function loadPoints() {
  try {
   pointsSummary = await api.get('/api/points/summary');
  } catch {
   /* 401 handled globally */
  }
 }

 $effect(() => {
  loadPoints();
  const off = on('*', (m) => {
   if (m.type === 'points.updated') loadPoints();
  });
  return off;
 });

 const todos = $derived(
 lists
.filter((l) => l && l.kind === 'todo')
.flatMap((l) => (l.items ?? []).filter((i) => !i.done).map((i) => ({...i, list_name: l.name })))
);

 const in3 = new Date(Date.now() + 3 * 86400000).toISOString().slice(0, 10);

 $effect(() => {
 // citas futuras (para el widget de citas)
 api.get('/api/medical/appointments')
.then((appts) => {
 appointmentsUpcoming = appts
.filter((a) => (a.status === 'scheduled' || a.status === 'rescheduled') && a.at.slice(0, 10) >= todayIso)
.sort((a, b) => a.at.localeCompare(b.at))
.slice(0, 5);
 })
.catch(() => {});
 // menú de hoy
 api.get(`/api/plan?start=${todayIso}&end=${todayIso}`)
.then((r) => (menuToday = r))
.catch(() => {});
 // despensa: caducan pronto o vencidos (últimos 3 días / próximos 5)
 const soonFrom = new Date(Date.now() - 2 * 86400000).toISOString().slice(0, 10);
 api.get('/api/pantry')
.then((items) => {
 pantrySoon = items
.filter((i) => i.expires && i.expires >= soonFrom && i.expires <= in3 + 2)
.sort((a, b) => a.expires.localeCompare(b.expires))
.slice(0, 6);
 })
.catch(() => {});
 // últimas fotos
 api.get('/api/gallery?limit=6')
.then((photos) => (recentPhotos = photos.filter((p) => p.thumb || p.url).slice(0, 6)))
.catch(() => {});
 });

 async function loadDebts() {
 try {
 const r = await api.get('/api/debts');
 pendingDebts = (r.debts ?? []).filter((d) => !d.settled && Number(d.remaining) > 0);
 debtTotal = r.summary?.pending_total ?? 0;
 } catch { /* 401 handled globally */ }
 }

 $effect(() => {
 loadDebts();
 const off = on('*', (m) => {
 if (m.type.startsWith('debt.')) loadDebts();
 });
 return off;
 });

 const mealLabels = { breakfast: '', lunch: '', dinner: '' };
 const DAY_NAMES = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo'];
</script>

<div class="dash">
 <div class="feed-col">
 <div class="hero">
 <h1>
 {new Date().toLocaleDateString('es-ES', { weekday: 'long', day: 'numeric', month: 'long' })}
 </h1>
 </div>

 <div class="loc-row">
 <button class="ghost loc-btn" onclick={shareLocation} disabled={locBusy}>
 {#if locBusy}<Loader2 size={15} strokeWidth={1.5} class="spin" />{:else}<MapPin size={15} strokeWidth={1.5} />{/if}
 <span>{locBusy ? 'Buscando ubicación…': 'Mandar ubicación'}</span>
 </button>
 {#if locMsg}<span class="loc-msg ok">{locMsg}</span>{/if}
 {#if locErr}<span class="loc-msg err">{locErr}</span>{/if}
 </div>

 <!-- Composer -->
 <form class="composer" onsubmit={post}>
 <span class="avatar" style={session.member.avatar ? '' : `background:${session.member.color}`}>
 {#if session.member.avatar}
 <img src={mediaUrl(session.member.avatar)} alt={session.member.name} />
 {:else}
 {initials(session.member.name)}
 {/if}
 </span>
 <input type="text" placeholder="Escribe un mensaje o una orden" aria-label="Escribe un mensaje o una orden" bind:value={draft} maxlength="2000" />
 <button
 type="button"
 class="mic"
 class:recording
 onclick={toggleMic}
 disabled={transcribing}
 title={recording ? 'Parar y transcribir': 'Dictar por voz'}
 >
 {#if transcribing}<Loader2 size={16} strokeWidth={1.5} class="spin" />{:else if recording}<Square size={14} strokeWidth={1.5} />{:else}<Mic size={16} strokeWidth={1.5} />{/if}
 </button>
 <button class="primary pub" type="submit" disabled={posting || !draft.trim()}><Icon name="send" size={15} /><span class="pub-label">Enviar</span></button>
 </form>

 {#if !recording && !transcribing && intent}
 <div class="intent-card">
 <span class="bot"></span>
 <span class="intent-text">{intent.description}</span>
 <div class="intent-actions">
 <button class="primary sm" onclick={runIntent} disabled={intentBusy}>
 {intentBusy ? 'Creando…': 'Crear'}
 </button>
 <button class="ghost sm" onclick={publishText} disabled={posting}>Enviar al chat</button>
 </div>
 </div>
 {/if}

 {#if intentResult}
 <p class="voice-status ok-status">{intentResult}</p>
 {/if}

 {#if calendarToast}
 <p class="voice-status ok-status">{calendarToast}</p>
 {/if}

 {#if recording || transcribing}
 <p class="voice-status">
 {#if recording}
 Escuchando… pulsa el botón de parar cuando termines de hablar y lo transcribiré aquí para que lo revises
 {:else}
 Transcribiendo tu voz…{#if transcribeElapsed > 0} · {transcribeElapsed} s{/if}
 {/if}
 </p>
 {/if}

 <!-- Filtros y búsqueda del muro -->
 <div class="feed-tools">
 <div class="feed-toolbar">
 <div class="feed-search">
 <Search size={16} strokeWidth={1.5} />
 <input
 type="search"
 placeholder="Buscar en el muro…"
 aria-label="Buscar en el muro"
 bind:value={feedSearch}
 />
 {#if feedSearch}
 <button
 type="button"
 class="ghost clear-search"
 onclick={() => (feedSearch = '')}
 aria-label="Borrar búsqueda"
 title="Borrar búsqueda"
 >
 <X size={15} strokeWidth={1.5} />
 </button>
 {/if}
 </div>
 <div class="feed-controls">
 <label class="feed-filter-mobile">
 <select
 value={feedFilter}
 onchange={(e) => (feedFilter = e.currentTarget.value)}
 aria-label="Filtrar publicaciones por tipo"
 title="Filtrar por tipo"
 >
 {#each FEED_FILTERS as f (f.id)}
 <option value={f.id}>{f.label}</option>
 {/each}
 </select>
 </label>
 <label class="feed-limit">
 <span>Mostrar</span>
 <select
 value={feedLimit}
 onchange={changeFeedLimit}
 aria-label="Entradas visibles del muro"
 >
 <option value="20">20 últimas</option>
 <option value="50">50 últimas</option>
 <option value="100">100 últimas</option>
 <option value="all">Todo</option>
 </select>
 </label>
 </div>
 </div>
 <div class="feed-chips" role="group" aria-label="Filtrar publicaciones por tipo">
 {#each FEED_FILTERS as f (f.id)}
 <button
 type="button"
 class="feed-chip"
 class:active={feedFilter === f.id}
 aria-pressed={feedFilter === f.id}
 onclick={() => (feedFilter = f.id)}
 >
 {f.label}
 </button>
 {/each}
 </div>
 {#if feedIsFiltered}
 <div class="feed-meta">
 <span>
 {feedFiltered.length} {feedFiltered.length === 1 ? 'publicación' : 'publicaciones'} de {feed.length}
 </span>
 <button type="button" class="link" onclick={clearFeedFilters}>Quitar filtros</button>
 </div>
 {:else if feed.length}
 <div class="feed-meta">
 <span>
 {feed.length} {feed.length === 1 ? 'publicación' : 'publicaciones'} ·
 {feedLimit === 'all' ? 'todo el muro' : `últimas ${feedLimit}`}
 </span>
 </div>
 {/if}
 </div>

 <!-- Feed -->
 {#if feed.length === 0}
 <div class="card center">
 <p>Tu familia aún no ha publicado nada.</p>
 </div>
 {:else if feedFiltered.length === 0}
 <div class="card center">
 <p>
 No hay publicaciones que coincidan con {feedSearch.trim() ? 'tu búsqueda' : 'este filtro'}.
 </p>
 <button type="button" class="ghost" onclick={clearFeedFilters}>Quitar filtros</button>
 </div>
 {/if}

 {#each feedGroups as group (group.key)}
 {#if group.kind === 'group'}
 <article class="card post group-post">
  <div class="head">
   <span class="avatar" style={group.member_avatar ? '': `background:${group.member_color}`}>
    {#if group.member_avatar}
     <img src={group.member_avatar} alt={group.member_name} />
    {:else}
     {initials(group.member_name)}
    {/if}
   </span>
   <p class="summary">
    <strong>{group.member_name}</strong>
    <button
     type="button"
     class="what summary-btn"
     onclick={() => toggleGroup(group.key)}
     aria-expanded={!!groupOpen[group.key]}
     title="Ver qué hizo"
    >{group.summary}</button>
    <small class="when">{ago(group.items[0].created_at)}</small>
    <button
     type="button"
     class="link inline-link group-toggle"
     onclick={() => toggleGroup(group.key)}
     aria-expanded={!!groupOpen[group.key]}
    >{groupOpen[group.key] ? 'Ocultar detalle' : `Ver detalle · ${group.items.length}`}</button>
   </p>
  </div>

  {#if groupOpen[group.key]}
   <div class="group-detail">
    {#each group.items as child (child.id)}
     <div class="group-child">
      <button type="button" class="group-row" onclick={() => openDetail(child)} title="Ver detalle">
       <span class="group-row-text">{summaryText(child)}</span>
       <small class="when">{ago(child.created_at)}</small>
      </button>
      <ReactionBar item={child} onreact={toggleReaction} compact />
     </div>
    {/each}
   </div>
  {/if}
 </article>
 {:else}
 {@const item = group.item}
 <article class="card post">
  <div class="head">
   <span class="avatar" style={item.member_avatar ? '': `background:${item.member_color}`}>
    {#if item.member_avatar}
     <img src={item.member_avatar} alt={item.member_name} />
    {:else}
     {initials(item.member_name)}
    {/if}
   </span>
   <p class="summary">
    <strong>{item.member_name}</strong>
    <button
     type="button"
     class="what summary-btn"
     onclick={() => openDetail(item)}
     title="Ver detalle"
    >{summaryText(item)}</button>
    <small class="when">{ago(item.created_at)}</small>
    {#if item.type === 'event' || item.calendar_event_id}
     <button
      type="button"
      class="link inline-link"
      onclick={() => openCalendarEvent(item.type === 'event' ? item.event_id : item.calendar_event_id)}
     >En calendario</button>
    {/if}
    {#if item.type === 'location'}
     <button type="button" class="link inline-link" onclick={() => goto('map')}>Ver en el mapa</button>
    {:else if item.type === 'debt' || item.type === 'debt_payment'}
     <button type="button" class="link inline-link" onclick={() => goto('debts')}>Ver deudas</button>
    {:else if item.type === 'list_item' || item.type === 'list_created'}
     <button type="button" class="link inline-link" onclick={() => goto('lists')}>Ver lista</button>
    {:else if item.type === 'coupon'}
     <button type="button" class="link inline-link" onclick={() => goto('points', { tab: 'coupons' })}>Ver cupones</button>
    {:else if item.type === 'achievement'}
     <button type="button" class="link inline-link" onclick={() => goto('points', { tab: 'achievements' })}>Ver logros</button>
    {:else if item.type === 'challenge'}
     <button type="button" class="link inline-link" onclick={() => goto('points', { tab: 'challenges' })}>Ver retos</button>
    {:else if item.type === 'gift'}
     <button type="button" class="link inline-link" onclick={() => goto('points', { tab: 'gifts' })}>Ver regalos</button>
    {:else if item.type === 'recipe'}
     <button type="button" class="link inline-link" onclick={() => goto('meals', { section: 'recetas' })}>Ver recetas</button>
    {:else if item.type === 'medical'}
     <button
      type="button"
      class="link inline-link"
      onclick={() =>
       goto('salud', {
        tab:
         item.medical_kind === 'appointment'
          ? 'appointments'
          : item.medical_kind === 'followup'
           ? 'followups'
           : 'records',
       })
      }
     >Ver en Salud</button>
    {/if}
   </p>
  </div>

  {#if item.type === 'photo'}
   <div class="body">
    {#if item.caption}<p class="msg">{item.caption}</p>{/if}
    {#if item.is_video}
     <video src={mediaUrl(item.url)} controls preload="metadata" class="media">
      <track kind="captions" src="data:text/vtt;charset=utf-8,WEBVTT%0A" label="Sin subtítulos" />
     </video>
    {:else}
     <button
      type="button"
      class="media-btn"
      aria-label={item.caption || 'Ver foto'}
      onclick={() => { viewerZoom = false; viewer = mediaUrl(item.url); }}
     >
      <img src={mediaUrl(item.thumb)} alt={item.caption || 'Foto'} class="media" loading="lazy" />
     </button>
    {/if}
   </div>
  {/if}

  <div class="post-actions">
   <button
    type="button"
    class="post-action"
    class:active={openThreads[item.id]}
    onclick={() => toggleThread(item)}
    aria-expanded={!!openThreads[item.id]}
    title="Comentar"
   >
    <MessageSquare size={15} strokeWidth={1.5} />
    Comentar
    {#if (item.comments ?? []).length}
     <span class="post-count">{(item.comments ?? []).length}</span>
    {/if}
   </button>
   {#if item.type !== 'event'}
    <button
     type="button"
     class="post-action"
     onclick={() => askCalendar(item)}
     title="Añadir al calendario"
    >
     <CalendarPlus size={15} strokeWidth={1.5} />
     Calendario
    </button>
   {/if}
  </div>

  <ReactionBar {item} onreact={toggleReaction} />

  {#if openThreads[item.id]}
   <div class="comments">
    {#each (item.comments ?? []) as c (c.id)}
     <div class="comment">
      <span class="comment-avatar" style={c.member_avatar ? '': `background:${c.member_color || 'var(--muted)'}`}>
       {#if c.member_avatar}
        <img src={c.member_avatar} alt={c.member_name} />
       {:else}
        {initials(c.member_name)}
       {/if}
      </span>
      <div class="comment-main">
       <div class="comment-head">
        <strong>{c.member_name}</strong>
        <small>{ago(c.created_at)}</small>
       </div>
       <p class="comment-text">{c.text}</p>
      </div>
      {#if canDeleteComment(c) && !String(c.id).startsWith('tmp-')}
       <button
        type="button"
        class="ghost comment-del"
        onclick={() => removeComment(item, c)}
        title="Borrar comentario"
        aria-label="Borrar comentario"
       ><Trash2 size={14} strokeWidth={1.5} /></button>
      {/if}
     </div>
    {:else}
     <p class="comments-empty">Sin comentarios todavía. Escribe el primero.</p>
    {/each}
    <form class="comment-form" onsubmit={(e) => { e.preventDefault(); addComment(item); }}>
     <input
      type="text"
      placeholder="Escribe un comentario…"
      aria-label="Escribe un comentario"
      maxlength="1000"
      bind:value={commentDrafts[item.id]}
     />
     <button
      class="primary comment-send"
      type="submit"
      disabled={commentBusy[item.id] || !(commentDrafts[item.id] ?? '').trim()}
      title="Enviar comentario"
      aria-label="Enviar comentario"
     ><Send size={15} strokeWidth={1.5} /></button>
    </form>
    {#if commentErrors[item.id]}<p class="comment-error">{commentErrors[item.id]}</p>{/if}
   </div>
  {/if}
 </article>
 {/if}
 {/each}

 {#if feedLimit === 'all' && !feedIsFiltered && feed.length}
 <div class="feed-more" bind:this={feedSentinel}>
 {#if feedHasMore}
 <button type="button" class="ghost" onclick={loadMoreFeed} disabled={feedLoadingMore}>
 {feedLoadingMore ? 'Cargando más…' : 'Cargar más publicaciones'}
 </button>
 {:else}
 <p class="feed-end">No hay más publicaciones.</p>
 {/if}
 </div>
 {/if}
 </div>

 <!-- Sidebar -->
 <aside class="side">
 <div class="side-tools">
 <span></span>
 <button class="link" onclick={() => (widgetCfgOpen = !widgetCfgOpen)} title="Configurar widgets">
 Widgets
 </button>
 </div>

 {#if widgetCfgOpen}
 <section class="card cfg">
 <div class="cfg-actions">
 <button
 type="button"
 class="ghost"
 onclick={showAllWidgets}
 disabled={!widgetHidden.length}
 title="Mostrar todos los widgets"
 >
 Mostrar todo
 </button>
 <button
 type="button"
 class="ghost"
 onclick={hideAllWidgets}
 disabled={!activeWidgets.length}
 title="Ocultar todos los widgets"
 >
 Ocultar todo
 </button>
 </div>
 {#each widgetIds as id, i (id)}
 <div class="cfg-row" class:off={widgetHidden.includes(id)}>
 <label>
 <input
 type="checkbox"
 checked={!widgetHidden.includes(id)}
 onchange={() => toggleWidget(id)}
 />
 {WIDGETS.find((w) => w.id === id)?.label ?? id}
 </label>
 <span class="cfg-btns">
 <button disabled={i === 0} onclick={() => moveWidget(id, -1)} title="Subir">↑</button>
 <button disabled={i === widgetIds.length - 1} onclick={() => moveWidget(id, 1)} title="Bajar">↓</button>
 </span>
 </div>
 {/each}
 </section>
 {/if}

 {#each activeWidgets as wid (wid)}
 {@render widget(wid)}
 {/each}
 </aside>
</div>

{#snippet widget(id)}
 {#if id === 'week'}
 {#if weekEvents.length || weekAppointments.length || expiring.length}
 <section class="card">
 <header><h2>Esta semana</h2></header>
 {#each weekEvents as ev (ev.id)}
 <div class="row">
 <span class="dot" style={`background:${ev.member_color}`}></span>
 <span class="text"> {ev.title}</span>
 <small class="muted">{ev.start.slice(5, 10).replace('-', '/')}</small>
 </div>
 {/each}
 {#each weekAppointments as a (a.id)}
 <div class="row">
 <span class="dot" style={`background:${a.member_color}`}></span>
 <span class="text"> {a.title}</span>
 <small class="muted">{a.at.slice(5, 10).replace('-', '/')}</small>
 </div>
 {/each}
 {#each expiring as h (h.id)}
 <div class="row">
 <span class="text">{h.icon} {h.title} — vence</span>
 <small class="muted">{h.day_expires.slice(5, 10).replace('-', '/')}</small>
 </div>
 {/each}
 </section>
 {/if}
 {:else if id === 'upcoming'}
 <section class="card">
 <header>
 <h2>Próximos eventos</h2>
 <button class="link" onclick={() => goto('calendar')}>Calendario</button>
 </header>
 {#each upcoming as ev (ev.id)}
 <div class="ev-row">
 <span class="date-badge" style={`background:${ev.member_color}`}>
 <b>{badge(ev.start).day}</b>
 <small>{badge(ev.start).month}</small>
 </span>
 <div class="ev-info">
 <strong>{ev.title}</strong>
 <small>{eventWhen(ev)} · {ev.member_name}</small>
 </div>
 </div>
 {:else}
 <p class="empty">Sin eventos</p>
 {/each}
 </section>
 {:else if id === 'birthdays'}
 {#if birthdays.length}
 <section class="card">
 <header><h2>Cumpleaños</h2></header>
 {#each birthdays as x (x.m.id)}
 <div class="row">
 <span class="dot" style={`background:${x.m.color}`}></span>
 <span class="text">{x.m.name}</span>
 <span class="badge">{x.b.days === 0 ? 'Hoy': x.b.days === 1 ? 'Mañana': `${x.b.days}d`}</span>
 </div>
 {/each}
 </section>
 {/if}
 {:else if id === 'lists'}
 <section class="card">
 <header>
 <h2>Últimos artículos de las listas</h2>
 <button class="link" onclick={() => goto('lists')}>Ir a las listas</button>
 </header>
 {#each shopping.slice(0, 5) as item (item.id)}
 <div class="row">
 <span class="circle"></span>
 <span class="text">{item.text}</span>
 </div>
 {:else}
 <p class="empty">Nada pendiente</p>
 {/each}
 {#if shopping.length > 5}
 <p class="more">…y {shopping.length - 5} más</p>
 {/if}
 </section>
 {:else if id === 'points'}
 <section class="card points-widget">
 <header>
 <h2><Award size={16} strokeWidth={1.5} /> Puntos y cupones</h2>
 <button class="link" onclick={() => goto('points')}>Ver puntos</button>
 </header>
 {#if pointsSummary}
 <div class="pw-total">
 <span class="muted">Total familiar semanal</span>
 <strong>{pointsSummary.family?.week ?? 0} pts</strong>
 </div>
 <div class="pw-list">
 {#each pointsMembers.slice(0, 5) as m (m.member_id)}
 <div class="pw-row">
 <span class="dot" style={`background:${m.color}`}></span>
 <span class="pw-name">{m.name}</span>
 <span class="pw-bar" aria-hidden="true">
 <span class="pw-fill" style={`width:${pointsBar(m.week)};background:${m.color}`}></span>
 </span>
 <strong class="pw-pts">{m.week ?? 0}</strong>
 </div>
 {/each}
 </div>
 <div class="pw-actions">
 <button class="link" onclick={() => goto('points', { tab: 'shop' })}>Tienda</button>
 <button class="link" onclick={() => goto('points', { tab: 'challenges' })}>Retos</button>
 <button class="link" onclick={() => goto('points', { tab: 'gifts' })}>Regalos</button>
 </div>
 {:else}
 <p class="empty">Cargando puntos…</p>
 {/if}
 </section>
 {:else if id === 'budget'}
 {#if monthTotal !== null}
 <section class="card">
 <header>
 <h2>Gasto del mes</h2>
 <button class="link" onclick={() => goto('budget')}>Detalles</button>
 </header>
 <p class="big">{money(monthTotal)}</p>
 </section>
 {/if}
 {:else if id === 'spending'}
 <section class="card">
 <header>
 <h2>Gastos por persona</h2>
 <button class="link" onclick={() => goto('budget')}>Detalles</button>
 </header>
 {#if spendingPeople.length === 0}
 <p class="empty">Sin gastos este mes</p>
 {:else}
 {#each spendingPeople as person (person.name)}
 <div class="sp-person">
 <div class="row sp-head">
 <span class="dot" style={`background:${person.color}`}></span>
 <span class="text">{person.name}</span>
 <span class="sp-total">{money(person.total)}</span>
 </div>
 {#each person.expenses.slice(0, 4) as exp (exp.id)}
 <p class="sp-exp">
 {exp.title} — {money(exp.amount)}
 </p>
 {/each}
 </div>
 {/each}
 {/if}
 </section>
 {:else if id === 'lastgame'}
 <section class="card">
 <header>
 <h2>Última partida</h2>
 <button class="link" onclick={() => goto('games')}>Juegos</button>
 </header>
 {#if lastGameSession}
 <div class="lg-head">
 {#if lastGameSession.game_image}
 <img class="lg-thumb" src={lastGameSession.game_image} alt="" loading="lazy" />
 {:else}
 <span class="lg-thumb placeholder" aria-hidden="true"><Dices size={18} strokeWidth={1.5} /></span>
 {/if}
 <div class="lg-info">
 <strong>{lastGameSession.game_title || 'Juego'}</strong>
 <small class="muted">
 {fmtGameWhen(lastGameSession.played_at)}{#if lastGameSession.location}{` · ${lastGameSession.location}`}{/if}
 </small>
 </div>
 </div>
 {#if lastGameSession.players?.length}
 <div class="lg-players">
 {#each lastGameSession.players as p (p.player_id)}
 <div class="row lg-row" class:lg-won={p.won}>
 <span class="dot" style={`background:${p.member_color || '#94a3b8'}`}></span>
 <span class="text">{p.name}{#if p.details?.instant_win}<small class="muted">{' · victoria inmediata'}</small>{/if}</span>
 <small class="lg-score">{fmtGameScore(p.score)} pts{#if p.won}{' · ganó'}{/if}</small>
 </div>
 {/each}
 </div>
 {/if}
 {:else}
 <p class="empty">Aún no hay partidas registradas</p>
 {/if}
 </section>
 {:else if id === 'todos'}
 <section class="card">
 <header>
 <h2>Tareas pendientes</h2>
 <button class="link" onclick={() => goto('lists', { kind: 'todo' })}>Ver</button>
 </header>
 {#each todos.slice(0, 5) as item (item.id)}
 <div class="row">
 <span class="dot" style={`background:${item.member_color ?? '#94a3b8'}`}></span>
 <span class="text">{item.text}</span>
 </div>
 {:else}
 <p class="empty">Todo hecho</p>
 {/each}
 {#if todos.length > 5}
 <p class="more">…y {todos.length - 5} más</p>
 {/if}
 </section>
 {:else if id === 'appointments'}
 <section class="card">
 <header>
 <h2>Próximas citas</h2>
 <button class="link" onclick={() => goto('salud', { tab: 'appointments' })}>Salud</button>
 </header>
 {#each appointmentsUpcoming as a (a.id)}
 <div class="row">
 <span class="dot" style={`background:${a.member_color}`}></span>
 <span class="text">{a.title}</span>
 <small class="muted">{a.at.slice(5, 10).replace('-', '/')}{a.at.length > 10 ? ` ${a.at.slice(11, 16)}`: ''}</small>
 </div>
 {:else}
 <p class="empty">Sin citas programadas</p>
 {/each}
 </section>
 {:else if id === 'menu'}
 <section class="card">
 <header>
 <h2>Menú de hoy</h2>
 <button class="link" onclick={() => goto('meals', { section: 'plan' })}>Plan</button>
 </header>
 {#each menuToday as entry (entry.id)}
 <div class="row">
 <span class="text">{mealLabels[entry.slot] ?? ''} {entry.label}</span>
 </div>
 {:else}
 <p class="empty">Sin planificar</p>
 {/each}
 </section>
 {:else if id === 'pantry'}
 {#if pantrySoon.length}
 <section class="card">
 <header>
 <h2>Despensa</h2>
 <button class="link" onclick={() => goto('pantry')}>Ver</button>
 </header>
 {#each pantrySoon as item (item.id)}
 <div class="row">
 <span class="text">
 {item.expires < todayIso ? '': ''} {item.name}{item.quantity ? ` (${item.quantity})`: ''}
 </span>
 <small class="muted">
 {item.expires < todayIso ? 'vencido': item.expires === todayIso ? 'hoy': item.expires.slice(5, 10).replace('-', '/')}
 </small>
 </div>
 {/each}
 </section>
 {/if}
 {:else if id === 'debts'}
 {#if pendingDebts.length}
 <section class="card">
 <header>
 <h2>Deudas</h2>
 <button class="link" onclick={() => goto('debts')}>Detalles</button>
 </header>
 {#each pendingDebts.slice(0, 5) as d (d.id)}
 <div class="row">
 <span class="dot" style={`background:${d.debtor_color}`}></span>
 <span class="text">{d.debtor_name} → {d.lender_name}</span>
 <small class="muted" style={d.overdue ? 'color:#ef4444' : ''}>
 {money(d.remaining)}
 </small>
 </div>
 {/each}
 {#if pendingDebts.length > 5}
 <p class="more">…y {pendingDebts.length - 5} más · total {money(debtTotal)}</p>
 {/if}
 </section>
 {/if}
 {:else if id === 'photos'}
 {#if recentPhotos.length}
 <section class="card">
 <header>
 <h2>Últimas fotos</h2>
 <button class="link" onclick={() => goto('gallery')}>Galería</button>
 </header>
 <div class="photo-strip">
 {#each recentPhotos as p (p.uid ?? p.id)}
 <button class="photo-thumb" onclick={() => { viewerZoom = false; viewer = mediaUrl(p.thumb || p.url); }} title={p.caption || 'Foto'}>
 <img src={mediaUrl(p.thumb || p.url)} alt={p.caption || 'Foto'} loading="lazy" />
 </button>
 {/each}
 </div>
 </section>
 {/if}
 {/if}
{/snippet}

{#if detailItem}
 <ActivityModal
  item={detailItem}
  summary={summaryText(detailItem)}
  onclose={() => (detailId = null)}
  onreact={toggleReaction}
  onopencalendar={openCalendarEvent}
  onopen={detailAction ? openDetailTarget : null}
  openLabel={detailAction?.label ?? ''}
 />
{/if}

{#if calendarItem && calendarPreset}
 <EventModal
 date={calendarPreset.date}
 presetDate={calendarPreset.date}
 presetTitle={calendarPreset.title}
 presetMemberId={calendarPreset.memberId}
 {members}
 onclose={() => (calendarItem = null)}
 onsaved={(entry) => {
 const day = entry?.start?.slice(0, 10) ?? calendarPreset.date;
 calendarItem = null;
 showCalendarToast(`Evento añadido al calendario: ${fmtDayLong(day)}`);
 }}
 />
{/if}

{#if viewer}
 <!-- unslop-anything-ignore clickable-div -->
 <div class="lightbox" use:backguard={() => (viewer = null)} role="dialog" aria-modal="true" tabindex="-1" onclick={(e) => e.target === e.currentTarget && (viewer = null)} onkeydown={(e) => e.key === 'Escape' && (viewer = null)}>
 <button
 type="button"
 class="lightbox-zoom"
 onclick={() => (viewerZoom = !viewerZoom)}
 title={viewerZoom ? 'Reducir foto' : 'Ampliar foto'}
 aria-label={viewerZoom ? 'Reducir foto' : 'Ampliar foto'}
 >
 <img class:zoomed={viewerZoom} src={viewer} alt="Foto ampliada" />
 </button>
 <button class="ghost close" onclick={() => (viewer = null)}>✕</button>
 </div>
{/if}

<style>
.dash {
 display: grid;
 grid-template-columns: minmax(0, 1fr);
 gap: 1rem;
 max-width: 100%;
 min-width: 0;
 }

 /* En móvil los widgets se apilan debajo del muro, a ancho completo */

 @media (min-width: 900px) {
.dash {
 grid-template-columns: minmax(0, 1fr) 320px;
 align-items: start;
 }
.side {
 display: flex;
 position: sticky;
 top: 70px;
 }
 }

.feed-col {
 display: flex;
 flex-direction: column;
 gap: 0.75rem;
 min-width: 0;
 }

.hero h1 {
 margin: 0 0 0.25rem;
 font-size: 1.4rem;
 }

.composer {
 background: var(--surface);
 border: 1px solid var(--border);
 border-radius: var(--radius);
 box-shadow: var(--shadow);
 padding: 0.75rem;
 display: flex;
 align-items: center;
 gap: 0.6rem;
 }

.composer input {
 background: var(--bg);
 min-width: 0;
 flex: 1 1 auto;
 }

.voice-status {
 margin: -0.4rem 0 0;
 padding: 0.5rem 0.8rem;
 border-radius: var(--radius);
 background: var(--primary-soft);
 border: 1px solid var(--primary);
 color: var(--text);
 font-size: 0.85rem;
 }

.ok-status {
 background: rgb(34 197 94 / 0.12);
 border-color: rgb(34 197 94 / 0.4);
 }

.intent-card {
 display: flex;
 align-items: center;
 gap: 0.6rem;
 padding: 0.6rem 0.8rem;
 border-radius: var(--radius);
 background: rgb(168 85 247 / 0.10);
 border: 1px solid rgb(168 85 247 / 0.4);
 }

.bot {
 font-size: 1.2rem;
 }

.intent-text {
 flex: 1;
 font-size: 0.88rem;
 min-width: 0;
 }

.intent-actions {
 display: flex;
 gap: 0.35rem;
 flex-shrink: 0;
 }

.sm {
 padding: 0.35rem 0.65rem;
 font-size: 0.8rem;
 }

.mic {
 font-size: 1.05rem;
 border-radius: 50%;
 width: 40px;
 height: 40px;
 display: grid;
 place-items: center;
 flex-shrink: 0;
 }

.mic.recording {
 background: rgb(239 68 68 / 0.9);
 border-color: rgb(239 68 68 / 0.9);
 color: #fff;
 box-shadow: 0 0 0 3px rgb(239 68 68 / 0.25);
 }

.avatar {
 width: 38px;
 height: 38px;
 border-radius: 50%;
 display: grid;
 place-items: center;
 color: #fff;
 font-weight: 600;
 flex-shrink: 0;
 overflow: hidden;
 }

.avatar img {
 width: 100%;
 height: 100%;
 object-fit: cover;
 display: block;
 }

.card {
 background: var(--surface);
 border: 1px solid var(--border);
 border-radius: var(--radius);
 box-shadow: var(--shadow);
 padding: 1rem 1.1rem;
 }

.center {
 text-align: center;
 color: var(--muted);
 }

 .post {
 padding: 0.8rem 0.95rem;
 }

 .post .head {
 display: flex;
 align-items: flex-start;
 gap: 0.55rem;
 }

 .post .avatar {
 width: 30px;
 height: 30px;
 font-size: 0.78rem;
 margin-top: 1px;
 }

 .summary {
 flex: 1;
 min-width: 0;
 margin: 0;
 font-size: 0.9rem;
 line-height: 1.45;
 overflow-wrap: anywhere;
 }

 .summary strong {
 font-weight: 600;
 margin-right: 0.28rem;
 }

 .summary .when {
 color: var(--muted);
 font-size: 0.78rem;
 margin-left: 0.35rem;
 white-space: nowrap;
 }

 .summary .inline-link {
 padding: 0;
 margin-left: 0.35rem;
 border: none;
 background: none;
 font-size: 0.82rem;
 }

 .summary-btn {
  display: inline;
  padding: 0;
  border: none;
  background: none;
  color: inherit;
  font: inherit;
  text-align: left;
  line-height: inherit;
  cursor: pointer;
  text-decoration: underline;
  text-decoration-color: transparent;
  text-underline-offset: 2px;
  transition: text-decoration-color 0.15s ease;
 }

 .summary-btn:hover,
 .summary-btn:focus-visible {
  text-decoration-color: var(--primary);
 }

 .group-toggle {
  font-size: 0.8rem;
 }

 .group-detail {
  margin-top: 0.55rem;
  display: flex;
  flex-direction: column;
  gap: 0.45rem;
  padding-left: 2.35rem;
 }

 .group-child {
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
  padding: 0.45rem 0.55rem;
  background: var(--bg);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm, 6px);
 }

 .group-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 0.5rem;
  width: 100%;
  padding: 0;
  border: none;
  background: transparent;
  color: var(--text);
  text-align: left;
  font-size: 0.84rem;
  line-height: 1.4;
  cursor: pointer;
 }

 .group-row:hover .group-row-text {
  color: var(--primary);
 }

 .group-row-text {
  min-width: 0;
  overflow-wrap: anywhere;
 }

 .group-row .when {
  flex: 0 0 auto;
  color: var(--muted);
  font-size: 0.72rem;
  white-space: nowrap;
 }

 .post .body {
 min-width: 0;
 margin-top: 0.5rem;
 }

 .msg {
 margin: 0;
 white-space: pre-wrap;
 word-break: break-word;
 }

 .media-btn {
 display: block;
 width: 100%;
 padding: 0;
 border: 0;
 background: none;
 }

.media {
 width: 100%;
 max-height: 420px;
 object-fit: cover;
 border-radius: var(--radius);
 margin-top: 0.5rem;
 display: block;
 cursor: zoom-in;
 }

 video.media {
 cursor: default;
 }

.post-actions {
 display: flex;
 align-items: center;
 gap: 0.25rem;
 margin-top: 0.55rem;
 padding-top: 0.35rem;
 border-top: 1px solid var(--border);
}

.post-action {
 display: inline-flex;
 align-items: center;
 gap: 0.3rem;
 border: none;
 background: transparent;
 color: var(--muted);
 font-size: 0.8rem;
 padding: 0.3rem 0.5rem;
 border-radius: 8px;
}

.post-action:hover {
 background: var(--surface-2);
 color: var(--text);
}

.post-action.active {
 color: var(--primary);
 background: var(--primary-soft);
}

.post-count {
 font-size: 0.7rem;
 line-height: 1;
 background: var(--primary-soft);
 color: var(--primary);
 border-radius: 999px;
 padding: 0.14rem 0.34rem;
 font-variant-numeric: tabular-nums;
}

.comments {
 margin-top: 0.45rem;
 display: flex;
 flex-direction: column;
 gap: 0.5rem;
}

.comment {
 display: flex;
 align-items: flex-start;
 gap: 0.45rem;
}

.comment-avatar {
 width: 26px;
 height: 26px;
 border-radius: 50%;
 display: grid;
 place-items: center;
 color: #fff;
 font-size: 0.68rem;
 font-weight: 600;
 flex-shrink: 0;
 overflow: hidden;
}

.comment-avatar img {
 width: 100%;
 height: 100%;
 object-fit: cover;
 display: block;
}

.comment-main {
 flex: 1;
 min-width: 0;
 background: var(--bg);
 border-radius: var(--radius);
 padding: 0.35rem 0.55rem;
}

.comment-head {
 display: flex;
 align-items: baseline;
 gap: 0.4rem;
}

.comment-head strong {
 font-size: 0.78rem;
 font-weight: 600;
}

.comment-head small {
 font-size: 0.7rem;
 color: var(--muted);
}

.comment-text {
 margin: 0.1rem 0 0;
 font-size: 0.84rem;
 white-space: pre-wrap;
 overflow-wrap: anywhere;
}

.comment-del {
 padding: 0.22rem;
 min-width: 1.7rem;
 min-height: 1.7rem;
 display: inline-flex;
 align-items: center;
 justify-content: center;
 flex-shrink: 0;
}

.comments-empty {
 margin: 0;
 font-size: 0.8rem;
 color: var(--muted);
}

.comment-form {
 display: flex;
 align-items: center;
 gap: 0.35rem;
}

.comment-form input {
 min-width: 0;
 flex: 1;
}

.comment-send {
 display: inline-flex;
 align-items: center;
 justify-content: center;
 padding: 0.42rem 0.6rem;
 flex-shrink: 0;
}

.comment-error {
 margin: 0;
 color: #ef4444;
 font-size: 0.8rem;
}

.loc-row {
 display: flex;
 align-items: center;
 flex-wrap: wrap;
 gap: 0.5rem;
 }

.loc-btn {
 display: inline-flex;
 align-items: center;
 gap: 0.4rem;
 font-size: 0.84rem;
 }

.loc-msg {
 font-size: 0.82rem;
 }

.loc-msg.ok {
 color: var(--ok);
 }

.loc-msg.err {
 color: #ef4444;
 }

.side {
 display: flex;
 flex-direction: column;
 gap: 0.75rem;
 min-width: 0;
 }

.side-tools {
 display: flex;
 align-items: center;
 justify-content: flex-end;
 }

.cfg {
 display: flex;
 flex-direction: column;
 gap: 0.15rem;
 font-size: 0.9rem;
 }

.cfg-actions {
 display: flex;
 gap: 0.35rem;
 padding-bottom: 0.4rem;
 margin-bottom: 0.15rem;
 border-bottom: 1px solid var(--border);
}

.cfg-actions button {
 flex: 1;
 font-size: 0.78rem;
 padding: 0.28rem 0.45rem;
}

.cfg-actions button:disabled {
 opacity: 0.45;
}

.cfg-row {
 display: flex;
 align-items: center;
 justify-content: space-between;
 gap: 0.4rem;
 padding: 0.2rem 0;
 }

.cfg-row.off label {
 color: var(--muted);
 text-decoration: line-through;
 }

.cfg-row label {
 display: flex;
 align-items: center;
 gap: 0.45rem;
 cursor: pointer;
 }

.cfg-btns {
 display: flex;
 gap: 0.2rem;
 }

.cfg-btns button {
 border: 1px solid var(--border);
 background: var(--surface-2);
 border-radius: 6px;
 width: 1.6rem;
 height: 1.4rem;
 line-height: 1;
 font-size: 0.75rem;
 cursor: pointer;
 }

.cfg-btns button:disabled {
 opacity: 0.3;
 cursor: default;
 }

.photo-strip {
 display: grid;
 grid-template-columns: repeat(3, 1fr);
 gap: 0.3rem;
 }

.photo-thumb {
 border: none;
 padding: 0;
 background: none;
 cursor: pointer;
 border-radius: 8px;
 overflow: hidden;
 aspect-ratio: 1;
 }

.photo-thumb img {
 width: 100%;
 height: 100%;
 object-fit: cover;
 display: block;
 }

.side header {
 display: flex;
 align-items: center;
 justify-content: space-between;
 gap: 0.5rem;
 }

.side h2 {
 margin: 0;
 font-size: 0.86rem;
 font-weight: 500;
 letter-spacing: 0;
 color: var(--text);
 }

.link {
 border: none;
 background: none;
 color: var(--primary);
 font-size: 0.78rem;
 padding: 0;
 white-space: nowrap;
 }

.ev-row {
 display: flex;
 align-items: center;
 gap: 0.6rem;
 padding: 0.35rem 0;
 min-width: 0;
 }

.date-badge {
 width: 42px;
 min-width: 42px;
 height: 42px;
 border-radius: var(--radius);
 display: flex;
 flex-direction: column;
 align-items: center;
 justify-content: center;
 color: #fff;
 line-height: 1;
 }

.date-badge b {
 font-size: 1.05rem;
 }

.date-badge small {
 font-size: 0.62rem;
 opacity: 0.9;
 }

.ev-info {
 display: flex;
 flex-direction: column;
 min-width: 0;
 }

.ev-info strong {
 font-size: 0.92rem;
 overflow: hidden;
 text-overflow: ellipsis;
 white-space: nowrap;
 }

.ev-info small {
 color: var(--muted);
 font-size: 0.78rem;
 }

.circle {
 width: 14px;
 height: 14px;
 border-radius: 50%;
 border: 2px solid var(--muted);
 flex-shrink: 0;
 }

.row {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 font-size: 0.9rem;
 padding: 0.18rem 0;
 min-width: 0;
 }

.dot {
 width: 10px;
 height: 10px;
 border-radius: 50%;
 flex-shrink: 0;
 }

.text {
 flex: 1;
 overflow: hidden;
 text-overflow: ellipsis;
 white-space: nowrap;
 }

.badge {
 background: rgb(232 163 61 / 0.16);
 color: var(--warn);
 font-size: 0.72rem;
 font-weight: 600;
 padding: 0.12rem 0.5rem;
 border-radius: 999px;
 }

.big {
 margin: 0;
 font-size: 1.5rem;
 font-weight: 600;
 }

.more,
.empty {
 color: var(--muted);
 font-size: 0.85rem;
 margin: 0.2rem 0 0;
 }

.sp-person {
 padding: 0.4rem 0;
 border-top: 1px solid var(--border);
 }

.sp-person:first-of-type {
 border-top: none;
 padding-top: 0.15rem;
 }

.sp-head {
 padding: 0;
 }

.sp-total {
 display: inline-flex;
 align-items: baseline;
 gap: 0.3rem;
 flex-shrink: 0;
 font-size: 0.86rem;
 font-weight: 600;
 }

.sp-exp {
 margin: 0.2rem 0 0 1rem;
 font-size: 0.78rem;
 overflow-wrap: anywhere;
 }

.lg-head {
 display: flex;
 align-items: center;
 gap: 0.55rem;
 margin-bottom: 0.35rem;
}

.lg-thumb {
 width: 42px;
 height: 42px;
 border-radius: var(--radius);
 object-fit: cover;
 border: 1px solid var(--border);
 flex-shrink: 0;
}

.lg-thumb.placeholder {
 display: grid;
 place-items: center;
 background: var(--bg);
 color: var(--muted);
}

.lg-info {
 display: flex;
 flex-direction: column;
 min-width: 0;
}

.lg-info strong {
 font-size: 0.9rem;
 overflow: hidden;
 text-overflow: ellipsis;
 white-space: nowrap;
}

.lg-info small {
 font-size: 0.75rem;
}

.lg-players {
 margin-top: 0.2rem;
}

.lg-row {
 padding: 0.2rem 0;
}

.lg-row.lg-won .text {
 font-weight: 600;
}

.lg-score {
 font-size: 0.76rem;
 color: var(--muted);
 white-space: nowrap;
 font-variant-numeric: tabular-nums;
}

.lg-row.lg-won .lg-score {
 color: var(--primary);
}

.lightbox-zoom {
 padding: 0;
 border: 0;
 background: none;
 border-radius: var(--radius);
 overflow: hidden;
 max-width: 94vw;
 max-height: 86dvh;
 display: flex;
 cursor: zoom-in;
}

.lightbox-zoom img {
 max-width: 94vw;
 max-height: 86dvh;
 border-radius: var(--radius);
 display: block;
 transition: transform 0.28s cubic-bezier(0.22, 0.61, 0.36, 1);
 transform-origin: center center;
 animation: dashZoomIn 0.26s cubic-bezier(0.22, 0.61, 0.36, 1);
}

.lightbox-zoom img.zoomed {
 transform: scale(1.8);
 cursor: zoom-out;
}

@keyframes dashZoomIn {
 from {
  opacity: 0;
  transform: scale(0.86);
 }
 to {
  opacity: 1;
  transform: scale(1);
 }
}

.lightbox {
 position: fixed;
 inset: 0;
 background: rgb(15 23 42 / 0.85);
 display: grid;
 place-items: center;
 padding: 1rem;
 z-index: 60;
 }

.lightbox img {
 max-width: 100%;
 max-height: 85dvh;
 border-radius: var(--radius);
 }

.close {
 position: absolute;
 top: 1rem;
 right: 1rem;
 color: #fff;
 font-size: 1.1rem;
 }
 @media (max-width: 520px) {
 .composer {
 display: grid;
 grid-template-columns: 1fr auto auto;
 gap: 6px;
 padding: 8px;
 }
 .composer .avatar {
 display: none;
 }
 .composer input {
 grid-column: 1 / -1;
 }
 .composer .mic {
 grid-column: 2;
 }
 .pub-label {
 display: none;
 }
 .composer .pub {
 grid-column: 3;
 width: 40px;
 min-width: 40px;
 height: 40px;
 padding: 0;
 }
 }

 .feed-tools {
 display: flex;
 flex-direction: column;
 gap: 0.5rem;
 min-width: 0;
 max-width: 100%;
 }

 .feed-toolbar {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 flex-wrap: wrap;
 min-width: 0;
 }

 .feed-toolbar .feed-search {
 flex: 1 1 180px;
 min-width: 0;
 }

 .feed-controls {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 flex-shrink: 0;
 flex-wrap: wrap;
 min-width: 0;
 }

 .feed-filter-mobile {
 display: none;
 }

 .feed-limit {
 display: inline-flex;
 align-items: center;
 gap: 0.4rem;
 color: var(--muted);
 font-size: 0.8rem;
 white-space: nowrap;
 flex-shrink: 0;
 }

 .feed-limit select {
 width: auto;
 padding: 0.45rem 1.8rem 0.45rem 0.65rem;
 font-size: 0.82rem;
 }

 @media (max-width: 639px) {
 .feed-toolbar {
 flex-direction: column;
 align-items: stretch;
 gap: 0.45rem;
 }

 .feed-toolbar .feed-search {
 flex: 0 0 auto;
 width: 100%;
 }

 .feed-controls {
 display: grid;
 grid-template-columns: minmax(0, 1fr) auto;
 align-items: center;
 gap: 0.45rem;
 }

 .feed-filter-mobile {
 display: block;
 min-width: 0;
 }

 .feed-filter-mobile select {
 width: 100%;
 min-width: 0;
 padding: 0.45rem 1.8rem 0.45rem 0.65rem;
 font-size: 0.82rem;
 }

 .feed-limit > span {
 display: none;
 }

 .feed-tools .feed-chips {
 display: none;
 }
 }

 .feed-more {
 display: flex;
 justify-content: center;
 padding: 0.35rem 0 0.2rem;
 }

 .feed-more button {
 min-height: 40px;
 }

 .feed-end {
 margin: 0;
 color: var(--muted);
 font-size: 0.82rem;
 }

 .feed-search {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 background: var(--surface);
 border: 1px solid var(--border);
 border-radius: var(--radius);
 padding: 0 0.65rem;
 color: var(--muted);
 }

 .feed-search:focus-within {
 border-color: var(--primary);
 }

 .feed-search input {
 flex: 1;
 min-width: 0;
 background: transparent;
 border: none;
 padding: 0.55rem 0;
 outline: none;
 box-shadow: none;
 color: var(--text);
 }

 .feed-search input::-webkit-search-cancel-button {
 display: none;
 }

 .clear-search {
 padding: 0.25rem;
 min-width: 0;
 min-height: 0;
 display: inline-flex;
 align-items: center;
 justify-content: center;
 border: none;
 color: var(--muted);
 }

 .feed-chips {
 display: flex;
 gap: 0.35rem;
 overflow-x: auto;
 padding-bottom: 0.1rem;
 scrollbar-width: none;
 }

 @media (min-width: 640px) {
 .feed-chips {
 flex-wrap: wrap;
 overflow: visible;
 padding-bottom: 0;
 }
 }

 .feed-chips::-webkit-scrollbar {
 display: none;
 }

 .feed-chip {
 flex: 0 0 auto;
 white-space: nowrap;
 border: 1px solid var(--border);
 background: var(--surface);
 color: var(--muted);
 border-radius: 999px;
 padding: 0.3rem 0.7rem;
 font-size: 0.82rem;
 line-height: 1.2;
 min-height: 32px;
 }

 .feed-chip:hover {
 color: var(--text);
 background: var(--surface-2);
 }

 .feed-chip.active {
 border-color: var(--primary);
 background: var(--primary-soft);
 color: var(--text);
 font-weight: 500;
 }

 .feed-meta {
 display: flex;
 align-items: center;
 justify-content: space-between;
 gap: 0.5rem;
 font-size: 0.8rem;
 color: var(--muted);
 }

 .feed-meta .link {
 background: none;
 border: none;
 color: var(--primary);
 padding: 0;
 font-size: 0.8rem;
 }

.points-widget header h2 {
 display: inline-flex;
 align-items: center;
 gap: 0.35rem;
 margin: 0;
 font-size: 0.95rem;
 }

.points-widget .link {
 background: none;
 border: none;
 color: var(--primary);
 padding: 0;
 font-size: 0.8rem;
 }

.pw-total {
 display: flex;
 align-items: baseline;
 justify-content: space-between;
 gap: 0.5rem;
 margin: 0.35rem 0 0.6rem;
 font-size: 0.82rem;
 }

.pw-total strong {
 font-size: 1.15rem;
 font-weight: 600;
 font-variant-numeric: tabular-nums;
 }

.pw-list {
 display: flex;
 flex-direction: column;
 gap: 0.4rem;
 }

.pw-row {
 display: flex;
 align-items: center;
 gap: 0.45rem;
 font-size: 0.84rem;
 }

.pw-name {
 flex: 0 1 30%;
 min-width: 0;
 overflow: hidden;
 text-overflow: ellipsis;
 white-space: nowrap;
 }

.pw-bar {
 flex: 1;
 height: 6px;
 border-radius: 999px;
 background: var(--bg);
 border: 1px solid var(--border);
 overflow: hidden;
 }

.pw-fill {
 display: block;
 height: 100%;
 border-radius: 999px;
 }

.pw-pts {
 min-width: 1.6rem;
 text-align: right;
 font-weight: 600;
 font-variant-numeric: tabular-nums;
 }

.pw-actions {
 display: flex;
 justify-content: flex-end;
 margin-top: 0.55rem;
 padding-top: 0.45rem;
 border-top: 1px solid var(--border);
 }

.pw-actions .link {
 background: none;
 border: none;
 color: var(--primary);
 padding: 0;
 font-size: 0.82rem;
 }
</style>
