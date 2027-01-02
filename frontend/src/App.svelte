<script>
 import {
 LayoutDashboard, CalendarDays, ListChecks, UtensilsCrossed, MessageSquare,
 Images, Wallet, HandCoins, Package, House, Wrench, Stethoscope, FolderOpen,
 Contact, Users, Monitor, Settings as SettingsIcon, ChevronsLeft, ChevronsRight, ChevronRight, Search as SearchIcon, LogOut, CalendarClock, Map, Menu, X, WifiOff,
 Minimize2, Maximize2,
 Car, Plug, CreditCard, ShieldCheck, PawPrint, BookOpen, ClipboardList, CircleHelp,
 ShoppingCart, ListTodo, Tag, Dices, NotebookPen, BriefcaseMedical, Salad, Award, Pin, Sparkles,
 } from 'lucide-svelte';
 import { api, session, settings, loadSettings, updateSessionMember } from './lib/api.svelte.js';
 import { viewPrefs, loadViewPrefs, resetViewPrefs, isViewHidden, applyViewUpdate } from './lib/viewPrefs.svelte.js';
 import { connectWS, disconnectWS, on, onReconnect } from './lib/realtime.js';
 import { pushLayer, setSectionUrl, hasLayers } from './lib/overlay.js';
 import { setViewBackHandler } from './lib/back.js';
 import { initOutbox, outbox, flushOutbox, onOutboxDropped } from './lib/outbox.svelte.js';
 import { prefetchOffline, resetOfflinePrefetch } from './lib/offline.svelte.js';
 import Search from './components/Search.svelte';
 import ImageZoom from './components/ImageZoom.svelte';
 import VersionModal from './components/VersionModal.svelte';
 import { APP_VERSION, changelogEntry, changesFromNotes, compareVersions } from './lib/changelog.js';
 import Login from './components/Login.svelte';
 import ServerSetup from './components/ServerSetup.svelte';
 // Cada sección se descarga bajo demanda al abrirla (lazy import). El Service
 // Worker y el precargador en segundo plano dejan su trozo listo para offline.
 const VIEW_LOADERS = {
  dashboard: () => import('./components/Dashboard.svelte'),
  calendar: () => import('./components/Calendar.svelte'),
  schedule: () => import('./components/Schedule.svelte'),
  map: () => import('./components/Mapa.svelte'),
  lists: () => import('./components/Lists.svelte'),
  board: () => import('./components/Board.svelte'),
  meals: () => import('./components/Meals.svelte'),
  games: () => import('./components/Games.svelte'),
  chat: () => import('./components/Chat.svelte'),
  gallery: () => import('./components/Gallery.svelte'),
  budget: () => import('./components/Budget.svelte'),
  documents: () => import('./components/Documents.svelte'),
  contacts: () => import('./components/Contacts.svelte'),
  pantry: () => import('./components/Pantry.svelte'),
  casa: () => import('./components/Casa.svelte'),
  debts: () => import('./components/Debts.svelte'),
  maintenance: () => import('./components/Maintenance.svelte'),
  salud: () => import('./components/Salud.svelte'),
  seguimiento: () => import('./components/Seguimiento.svelte'),
  botiquin: () => import('./components/Botiquin.svelte'),
  kiosk: () => import('./components/Kiosk.svelte'),
  points: () => import('./components/Points.svelte'),
  ayudas: () => import('./components/Ayudas.svelte'),
  settings: () => import('./components/Settings.svelte'),
  family: () => import('./components/Members.svelte'),
  changelog: () => import('./components/Changelog.svelte'),
 };
 import { isNativeApp, isDesktopApp, getServerBase } from './lib/server.js';
 import { syncNativePush, initNativeRouting, installNativeUpdate } from './lib/native.js';
 import {
  desktopUpdaterSupported,
  checkDesktopUpdate,
  installDesktopUpdate,
 } from './lib/desktopUpdate.js';
 import { presenceArea, sendPresence } from './lib/presence.js';
 import { locationSharing, bindLocationSharingVisibility } from './lib/locationSharing.svelte.js';
 import { untrack } from 'svelte';

 const HASH_VIEWS = new Set(['dashboard','calendar','schedule','map','lists','board','meals','games','chat','gallery','budget','debts','pantry','casa','maintenance','salud','seguimiento','botiquin','documents','contacts','family','kiosk','ayudas','points','settings','changelog']);
 function initialView() {
 const h = location.hash.replace('#', '');
 return HASH_VIEWS.has(h) ? h : 'dashboard';
 }
 function initialServerSetup() {
 try {
 if (new URLSearchParams(location.search).has('setup')) return true;
 } catch {
 /* sin URLSearchParams */
 }
 return (isNativeApp() || isDesktopApp()) && !getServerBase();
 }
 function finishServerSetup() {
 const target = location.pathname + location.hash;
 if (location.search) location.replace(target);
 else location.reload();
 }
 let serverSetup = $state(initialServerSetup());
 let view = $state(initialView());
 let pendingRoute = $state(null);
 if (isNativeApp()) initNativeRouting((route) => (pendingRoute = route));
 let searchOpen = $state(false);
 let casaCategory = $state(null); // {cat, n} when arriving from a Casa submenu
 let listKind = $state(null); // 'shopping' | 'todo' from the Lists submenu
 let listTargetId = $state(null); // lista concreta a abrir desde el Tablero
 let saludTab = $state(null); // 'appointments' | 'records' from the Salud submenu
 let calendarEventId = $state(null); // evento que se abre al llegar desde el muro o Salud
 let mealSection = $state(null); // 'plan' | 'recetas' from the Comidas submenu
 let pointsTab = $state(null); // 'summary' | 'shop' | … from Inicio / Listas
 const desktopApp = isDesktopApp();
 // Componente de la vista actual cargado con import() dinámico.
 let ViewC = $state(null);
 let viewLoading = $state(false);
 let viewError = $state('');
 let viewLoadToken = 0;
 const loadedViews = {};
 const loadingViews = new Set();

 async function loadViewComponent(v, { force = false } = {}) {
  const loader = VIEW_LOADERS[v];
  if (!loader) return;
  const token = ++viewLoadToken;
  viewError = '';
  if (loadedViews[v] && !force) {
   ViewC = loadedViews[v];
   viewLoading = false;
   return;
  }
  viewLoading = true;
  ViewC = null;
  try {
   const mod = await loader();
   loadedViews[v] = mod.default;
   if (token === viewLoadToken) {
    ViewC = mod.default;
    viewLoading = false;
   }
  } catch {
   if (token === viewLoadToken) {
    viewLoading = false;
    viewError = 'No se pudo cargar esta sección. Comprueba la conexión e inténtalo de nuevo.';
   }
  }
 }

 // Precarga en segundo plano los trozos de las secciones visibles para que
 // sigan disponibles sin conexión, sin bloquear el arranque de la app.
 function warmViews() {
  const keys = Object.keys(VIEW_LOADERS).filter((key) => {
   if (loadedViews[key] || loadingViews.has(key)) return false;
   return key === 'dashboard' || key === 'settings' || !isViewHidden(key);
  });
  for (const key of keys) {
   loadingViews.add(key);
   VIEW_LOADERS[key]()
    .then((mod) => {
     if (!loadedViews[key]) loadedViews[key] = mod.default;
    })
    .catch(() => {
     /* se reintentará al abrir la sección */
    })
    .finally(() => loadingViews.delete(key));
  }
 }

 function addMemberLocal(m) {
  members = members.some((x) => x.id === m.id) ? members : [...members, m];
 }

 function removeMemberLocal(id) {
  members = members.filter((m) => m.id !== id);
 }
 // En la app de escritorio siempre mostramos la barra lateral (nunca drawer móvil);
 // en ventanas estrechas arranca plegada a iconos.
 // svelte-ignore state_referenced_locally
 const storedRail = localStorage.getItem('fw_rail_collapsed') ?? ((desktopApp ? window.innerWidth < 1024 : window.innerWidth < 760) ? '1': '0');
 let railCollapsed = $state(storedRail === '1');
 let mobileMenu = $state(false);
 let releaseMenu = null;

 function openMenu() {
 if (mobileMenu) return;
 mobileMenu = true;
 releaseMenu = pushLayer(() => {
 mobileMenu = false;
 releaseMenu = null;
 });
 }

 function closeMenu({ keepEntry = false } = {}) {
 mobileMenu = false;
 const release = releaseMenu;
 releaseMenu = null;
 release?.({ keepEntry });
 }

 function toggleRail() {
 if (!desktopApp && window.innerWidth <= 900) {
 mobileMenu ? closeMenu() : openMenu();
 return;
 }
 railCollapsed = !railCollapsed;
 localStorage.setItem('fw_rail_collapsed', railCollapsed ? '1': '0');
 }

 // Arrastrar el drawer hacia la izquierda para cerrarlo y deslizar desde el
 // borde izquierdo para abrirlo (siempre en horizontal, sin robar taps ni scroll).
 let dragX = $state(null);
 let touchStart = null;
 let edgeSwipe = null;

 function onRailTouchStart(e) {
 if (!mobileMenu) return;
 const t = e.touches[0];
 touchStart = { x: t.clientX, y: t.clientY, dragging: false };
 }

 function onRailTouchMove(e) {
 if (!touchStart) return;
 const t = e.touches[0];
 const dx = t.clientX - touchStart.x;
 const dy = t.clientY - touchStart.y;
 if (!touchStart.dragging) {
  if (Math.abs(dy) > 12 && Math.abs(dy) >= Math.abs(dx)) {
   // Scroll vertical del menú: no se interviene.
   touchStart = null;
   dragX = null;
   return;
  }
  if (Math.abs(dx) < 10 || dx > 0) return;
  touchStart.dragging = true;
 }
 dragX = Math.min(0, dx);
 }

 function onRailTouchEnd() {
 if (!touchStart) return;
 const dragging = touchStart.dragging;
 const dx = dragX ?? 0;
 touchStart = null;
 dragX = null;
 if (dragging && dx < -60) closeMenu();
 }

 function onEdgeTouchStart(e) {
 if (desktopApp || mobileMenu || !session.member || hasLayers()) return;
 if (typeof window === 'undefined' || window.innerWidth > 900) return;
 const t = e.touches[0];
 if (!t || t.clientX > 28) return;
 edgeSwipe = { x: t.clientX, y: t.clientY };
 }

 function onEdgeTouchMove(e) {
 if (!edgeSwipe) return;
 const t = e.touches[0];
 if (!t) return;
 const dx = t.clientX - edgeSwipe.x;
 const dy = t.clientY - edgeSwipe.y;
 if (dx > 44 && dx > Math.abs(dy) * 1.5) {
  edgeSwipe = null;
  openMenu();
 } else if (Math.abs(dy) > 24 || dx < -12) {
  edgeSwipe = null;
 }
 }

 function onEdgeTouchEnd() {
 edgeSwipe = null;
 }

 $effect(() => {
 if (typeof window === 'undefined' || desktopApp) return;
 window.addEventListener('touchstart', onEdgeTouchStart, { passive: true });
 window.addEventListener('touchmove', onEdgeTouchMove, { passive: true });
 window.addEventListener('touchend', onEdgeTouchEnd, { passive: true });
 window.addEventListener('touchcancel', onEdgeTouchEnd, { passive: true });
 return () => {
  window.removeEventListener('touchstart', onEdgeTouchStart);
  window.removeEventListener('touchmove', onEdgeTouchMove);
  window.removeEventListener('touchend', onEdgeTouchEnd);
  window.removeEventListener('touchcancel', onEdgeTouchEnd);
 };
 });

 // Sin conexión: la app sigue usable con lo cargado, pero hay que decirlo.
 let online = $state(navigator.onLine);
// Toast global de errores: cualquier acción que no se logre lo explica aquí.
let errorToast = $state('');
let errorToastTimer = null;
 let updateReady = $state(false);
 let applyingUpdate = false;
 let versionNotice = $state(null);
 let serverUpdate = $state(null);
 let desktopUpdate = $state(null);
 let desktopUpdateHandle = null;
 let serverUpdateBusy = $state(false);
 let updateProgress = $state('');
 let updateError = $state('');
 let versionCheckDone = false;
 const LAST_SEEN_VERSION_KEY = 'fw_last_seen_version';

 // Al volver a la app tras un rato, los datos pueden estar viejos: se
 // remonta la vista activa para que se recargue (salvo chat y kiosco, que
 // mantienen su propio estado).
 let refreshKey = $state(0);
 let hiddenAt = 0;

 // ---- Menu structure: groups instead of scroll ----
 const MENU_ICONS = {
 dashboard: LayoutDashboard, calendar: CalendarDays, schedule: CalendarClock, map: Map, lists: ListChecks, board: Pin,
 meals: UtensilsCrossed, games: Dices, chat: MessageSquare, gallery: Images, budget: Wallet,
 debts: HandCoins, pantry: Package, casa: House, maintenance: Wrench,
 salud: Stethoscope, seguimiento: NotebookPen, botiquin: BriefcaseMedical, documents: FolderOpen, contacts: Contact, family: Users,
 points: Award, kiosk: Monitor, ayudas: CircleHelp, settings: SettingsIcon, changelog: Sparkles,
 };
 const MENU_LABELS = {
 dashboard: 'Inicio', calendar: 'Calendario', schedule: 'Horario', map: 'Mapa', lists: 'Listas', board: 'Tablero', meals: 'Comidas', games: 'Juegos',
 chat: 'Chat', gallery: 'Fotos', budget: 'Gastos', debts: 'Deudas',
 pantry: 'Despensa', casa: 'Casa', maintenance: 'Mantenim.', salud: 'Salud', seguimiento: 'Seguimiento', botiquin: 'Botiquín', documents: 'Documentos',
 contacts: 'Contactos', family: 'Familia', points: 'Puntos', kiosk: 'Kiosco', ayudas: 'Ayudas', changelog: 'Novedades', settings: 'Ajustes',
 };
 const MENU_GROUPS = [
 { label: 'Día a día', items: ['calendar', 'schedule', 'lists', 'meals', 'chat', 'gallery'] },
 { label: 'Ocio', items: ['games'] },
 { label: 'Finanzas', items: ['budget', 'debts'] },
 { label: 'Hogar', items: ['pantry', 'casa', 'maintenance'] },
 { label: 'Salud', items: ['salud', 'seguimiento', 'botiquin'] },
 { label: 'Más', items: ['points', 'documents', 'contacts', 'family', 'map', 'kiosk', 'ayudas', 'changelog'] },
 ];
 const visibleMenuGroups = $derived(
 MENU_GROUPS.map((g) => ({ ...g, items: g.items.filter((k) => !isViewHidden(k)) })).filter((g) => g.items.length)
 );
 const bottomQuick = $derived(
 ['dashboard', 'calendar', 'lists', 'chat'].filter((k) => k === 'dashboard' || !isViewHidden(k))
 );
 const CASA_SUBS = [
 { cat: 'vehiculo', icon: Car, label: 'Vehículos' },
 { cat: 'electrodomestico', icon: Plug, label: 'Inventario' },
 { cat: 'suscripcion', icon: CreditCard, label: 'Suscripciones' },
 { cat: 'poliza', icon: ShieldCheck, label: 'Pólizas' },
 { cat: 'mascota', icon: PawPrint, label: 'Mascotas' },
 ];
 const MEALS_SUBS = [
 { section: 'plan', icon: CalendarDays, label: 'Plan semanal' },
 { section: 'recetas', icon: BookOpen, label: 'Recetario' },
 ];
 const SALUD_SUBS = [
 { tab: 'appointments', icon: CalendarDays, label: 'Citas médicas' },
 { tab: 'records', icon: ClipboardList, label: 'Expediente' },
 { tab: 'followups', icon: NotebookPen, label: 'Seguimientos' },
 { tab: 'diet', icon: Salad, label: 'Dieta' },
 { tab: 'pending', icon: ListTodo, label: 'Pendientes' },
 ];

 // Categorías de listas dinámicas: Compras/Tareas + las que el usuario cree
 let listKindSubs = $derived.by(() => {
 const kinds = [];
 for (const k of ['shopping', 'todo']) {
 if (lists.some((l) => l.kind === k)) kinds.push(k);
 else kinds.push(k);
 }
 for (const l of lists) {
 if (l && l.kind && !kinds.includes(l.kind)) kinds.push(l.kind);
 }
 const LABELS = {
 shopping: { icon: ShoppingCart, label: 'Compras' },
 todo: { icon: ListTodo, label: 'Tareas' },
 };
 return kinds.map((k) => ({
 kind: k,
 icon: LABELS[k]?.icon ?? Tag,
 label: LABELS[k]?.label ?? k.charAt(0).toUpperCase() + k.slice(1),
 }));
 });

 function subsFor(key) {
 if (key === 'casa') return CASA_SUBS;
 if (key === 'lists') return listKindSubs;
 if (key === 'meals') return MEALS_SUBS;
 if (key === 'salud') return SALUD_SUBS;
 return null;
 }

 function subActive(key, sub) {
 if (key === 'casa') return view === 'casa' && casaCategory?.cat === sub.cat;
 if (key === 'lists') return view === 'lists' && listKind === sub.kind;
 if (key === 'meals') return view === 'meals' && mealSection === sub.section;
 if (key === 'salud') return view === 'salud' && saludTab === sub.tab;
 return false;
 }

 function mainActive(key) {
 if (view !== key) return false;
 const subs = subsFor(key);
 return !subs || !subs.some((s) => subActive(key, s));
 }

 function mainLabel(key) {
 return key === 'casa' ? 'Casa — todo': MENU_LABELS[key];
 }
 const isNarrow = () => typeof window !== 'undefined' && !desktopApp && window.innerWidth <= 900;
 const GROUP_DEFAULTS = () =>
 isNarrow()
 ? { 'Día a día': false, Ocio: false, Finanzas: false, Hogar: false, Salud: false, 'Más': false }
 : { 'Día a día': true, Ocio: true, Finanzas: true, Hogar: true, Salud: true, 'Más': true };

 const storedGroups = JSON.parse(localStorage.getItem('fw_groups_v2') ?? 'null') ?? {};
 const allGroupsClosed = Object.values(storedGroups).length > 0 && Object.values(storedGroups).every((v) => !v);
 let openGroups = $state({
 ...GROUP_DEFAULTS(),
 ...(desktopApp && allGroupsClosed ? {} : storedGroups),
 });

 function toggleGroup(label) {
 const next = { ...openGroups, [label]: !openGroups[label] };
 // En móvil es acordeón: abrir un grupo cierra los demás
 if (isNarrow() && next[label]) {
 for (const key of Object.keys(next)) if (key !== label) next[key] = false;
 }
 openGroups = next;
 localStorage.setItem('fw_groups_v2', JSON.stringify(openGroups));
 }

 // per-parent submenu collapse (Listas, Casa, Salud, Comidas…)
 const subDefaults = { casa: !isNarrow(), lists: !isNarrow(), meals: !isNarrow(), salud: !isNarrow() };
 const storedSubs = JSON.parse(localStorage.getItem('fw_subs_v2') ?? 'null');
 const allSubsClosed = storedSubs && Object.keys(storedSubs).length > 0 && Object.values(storedSubs).every((v) => !v);
 let openSubs = $state(desktopApp && allSubsClosed ? subDefaults : (storedSubs ?? subDefaults));

 function toggleSub(key) {
 openSubs = {...openSubs, [key]: !openSubs[key] };
 localStorage.setItem('fw_subs_v2', JSON.stringify(openSubs));
 }

 function ensureSubOpen(key) {
 if (!openSubs[key]) {
 openSubs = {...openSubs, [key]: true };
 localStorage.setItem('fw_subs_v2', JSON.stringify(openSubs));
 }
 }

 // Modo compacto: todos los grupos plegados y entradas más pequeñas.
 let navCompact = $state(localStorage.getItem('fw_nav_compact') === '1');
 // svelte-ignore state_referenced_locally
 if (navCompact) {
 // svelte-ignore state_referenced_locally
 for (const g of MENU_GROUPS) openGroups[g.label] = false;
 }

 const allGroupsOpen = $derived(visibleMenuGroups.every((g) => !!openGroups[g.label]));

 function toggleCompactNav() {
 const expand = !allGroupsOpen;
 navCompact = !expand;
 localStorage.setItem('fw_nav_compact', navCompact ? '1' : '0');
 const next = {};
 for (const g of visibleMenuGroups) next[g.label] = expand;
 openGroups = next;
 localStorage.setItem('fw_groups_v2', JSON.stringify(next));
 if (!expand) {
 openSubs = {};
 localStorage.setItem('fw_subs_v2', '{}');
 }
 }
 let members = $state([]);

 // Share Target de Android: al abrir la app tras compartir algo, aterrizar en Contactos.
 let sharedContact = $state(null);
 $effect(() => {
 if (!session.member || !('caches' in window)) return;
 caches
.open('share-inbox')
.then(async (cache) => {
 const hit = await cache.match('/share-inbox.json');
 if (!hit) return;
 const data = await hit.json();
 await cache.delete('/share-inbox.json');
 if (data.vcard || data.text || data.url || data.title) {
 sharedContact = data;
 switchView('contacts');
 }
 })
.catch(() => {});
 });

 // Central realtime cache: children read from here.
 let events = $state([]);
 let lists = $state([]);

 // Aviso de versión nueva: el service worker espera a que el usuario recargue.
 function registerServiceWorker() {
 if (isNativeApp() || isDesktopApp() || !('serviceWorker' in navigator)) return;
 navigator.serviceWorker
 .register('/sw.js')
 .then((reg) => {
 const mark = () => {
 if (navigator.serviceWorker.controller) updateReady = true;
 };
 if (reg.waiting) mark();
 reg.addEventListener('updatefound', () => {
 const worker = reg.installing;
 worker?.addEventListener('statechange', () => {
 if (worker.state === 'installed') mark();
 });
 });
 reg.update().catch(() => {});
 })
 .catch(() => {});
 navigator.serviceWorker.addEventListener('controllerchange', () => {
 if (applyingUpdate) location.reload();
 });
 }

 function applyUpdate() {
 applyingUpdate = true;
 navigator.serviceWorker
 .getRegistration()
 .then((reg) => {
 reg?.waiting?.postMessage({ type: 'SKIP_WAITING' });
 setTimeout(() => location.reload(), 1200);
 })
 .catch(() => location.reload());
 }

 function markVersionSeen(version) {
 try {
 if (version) localStorage.setItem(LAST_SEEN_VERSION_KEY, String(version));
 } catch {
 /* sin almacenamiento */
 }
 }

 function dismissVersionNotice() {
 if (versionNotice) markVersionSeen(versionNotice.version);
 versionNotice = null;
 updateError = '';
 }

 function openLatestChangelog() {
 dismissVersionNotice();
 switchView('changelog');
 }

 function noticeForServer(meta) {
 const fromNotes = changesFromNotes(meta.notes);
 const entry = changelogEntry(meta.versionName);
 return {
 version: meta.versionName,
 changes: fromNotes.length ? fromNotes : entry?.changes ?? [],
 server: true,
 };
 }

 function noticeForDesktop(meta) {
 const fromNotes = changesFromNotes(meta.body);
 const entry = changelogEntry(meta.version);
 return {
 version: meta.version,
 changes: fromNotes.length ? fromNotes : entry?.changes ?? [],
 server: true,
 desktop: true,
 };
 }

 function storeDesktopUpdate(found) {
 desktopUpdateHandle = found;
 const meta = {
 version: String(found?.version ?? ''),
 body: String(found?.body ?? ''),
 };
 desktopUpdate = meta;
 return meta;
 }

 function desktopUpdateCheckError(err) {
 const msg = String(err?.message ?? err ?? '');
 if (/404|not found|could not fetch|no se pudo|error sending request/i.test(msg)) {
 return 'Todavía no hay una actualización publicada para esta app. Inténtalo de nuevo en unos minutos.';
 }
 return `No se pudo comprobar la actualización: ${msg}`;
 }

 function showUpdateNotice() {
 if (!desktopUpdate && !serverUpdate) return;
 updateError = '';
 if (desktopUpdate) versionNotice = noticeForDesktop(desktopUpdate);
 else versionNotice = noticeForServer(serverUpdate);
 }

 async function checkVersionOnOpen() {
 if (versionCheckDone || !session.token || !session.member) return;
 versionCheckDone = true;
 const desktopCheck =
 desktopApp && desktopUpdaterSupported()
 ? checkDesktopUpdate().catch(() => null)
 : Promise.resolve(null);
 let server = null;
 try {
 const meta = await api.get('/api/app/version', { silent: true });
 if (meta?.versionName && compareVersions(meta.versionName, APP_VERSION) > 0) {
 server = {
 versionName: String(meta.versionName),
 versionCode: Number(meta.versionCode) || 0,
 notes: String(meta.notes || ''),
 sha256: String(meta.sha256 || ''),
 apkAvailable: !!meta.apkAvailable,
 downloadUrl: String(meta.downloadUrl || ''),
 };
 }
 } catch {
 /* sin APK publicada en este servidor o sin red */
 }
 const desktopFound = await desktopCheck;
 if (!session.token) return;
 if (desktopFound) {
 storeDesktopUpdate(desktopFound);
 versionNotice = noticeForDesktop(desktopUpdate);
 return;
 }
 if (server) {
 serverUpdate = server;
 versionNotice = noticeForServer(server);
 return;
 }
 let seen = '';
 try {
 seen = localStorage.getItem(LAST_SEEN_VERSION_KEY) || '';
 } catch {
 /* sin almacenamiento */
 }
 if (seen === APP_VERSION) return;
 const entry = changelogEntry(APP_VERSION);
 versionNotice = {
 version: APP_VERSION,
 changes: entry?.changes ?? [],
 server: false,
 };
 }

 async function updateFromVersionNotice() {
 if (serverUpdateBusy) return;
 if (isNativeApp()) {
 if (!serverUpdate) return;
 if (!serverUpdate.apkAvailable) {
 dismissVersionNotice();
 switchView('settings');
 return;
 }
 serverUpdateBusy = true;
 errorToast = '';
 try {
 await installNativeUpdate(serverUpdate);
 markVersionSeen(serverUpdate.versionName);
 } catch (err) {
 errorToast = err?.message ?? 'No se pudo descargar la actualización';
 } finally {
 serverUpdateBusy = false;
 }
 return;
 }
 if (desktopApp) {
 if (!desktopUpdaterSupported()) {
 dismissVersionNotice();
 switchView('settings');
 return;
 }
 serverUpdateBusy = true;
 updateError = '';
 errorToast = '';
 updateProgress = 'Buscando…';
 let handle = desktopUpdateHandle;
 let meta = desktopUpdate;
 try {
 if (!handle) {
 try {
 handle = await checkDesktopUpdate();
 } catch (err) {
 updateError = desktopUpdateCheckError(err);
 errorToast = updateError;
 return;
 }
 if (handle) {
 meta = storeDesktopUpdate(handle);
 if (!versionNotice || versionNotice.server) {
 versionNotice = noticeForDesktop(meta);
 }
 }
 }
 if (!handle) {
 updateError =
 'La actualización de la app todavía no está publicada. Inténtalo de nuevo en unos minutos.';
 errorToast = updateError;
 return;
 }
 updateProgress = 'Descargando…';
 let total = 0;
 let downloaded = 0;
 await installDesktopUpdate(handle, (event) => {
 if (!event || typeof event !== 'object') return;
 if (event.event === 'Started') {
 total = Number(event.data?.contentLength ?? 0);
 downloaded = 0;
 updateProgress = total ? 'Descargando 0%' : 'Descargando…';
 } else if (event.event === 'Progress') {
 downloaded += Number(event.data?.chunkLength ?? 0);
 updateProgress = total
 ? `Descargando ${Math.min(99, Math.round((downloaded / total) * 100))}%`
 : 'Descargando…';
 } else if (event.event === 'Finished') {
 updateProgress = 'Instalando…';
 }
 });
 updateProgress = 'Reiniciando…';
 markVersionSeen(meta?.version || serverUpdate?.versionName || desktopUpdate?.version || '');
 } catch (err) {
 updateError = `No se pudo instalar la actualización: ${err?.message ?? err}`;
 errorToast = updateError;
 } finally {
 serverUpdateBusy = false;
 if (updateError) updateProgress = '';
 }
 return;
 }
 if (updateReady) applyUpdate();
 else location.reload();
 }

 // Recarga los datos y la vista activa (al volver la red o si algo se rechazó).
 function refreshData() {
 if (!session.token) return;
 flushOutbox();
 refreshMe();
 loadEvents();
 loadMembers();
 loadLists();
 loadViewPrefs();
 void prefetchOffline();
 if (!hasLayers()) refreshKey += 1;
 }

 // La sesión guardada puede quedarse vieja si la foto o el nombre se cambiaron
 // en otro dispositivo: se refresca desde el servidor.
 async function refreshMe() {
 if (!session.token) return;
 try {
 const me = await api.get('/api/auth/me');
 if (me?.id) updateSessionMember(me);
 } catch {
 /* sesión expirada: api la cierra */
 }
 }

 $effect(() => {
 // Solo debe reaccionar al token: las funciones de arranque leen otros
 // estados reactivos (miembro, versión…) y no deben reiniciar el WebSocket.
 const token = session.token;
 if (token) {
 untrack(() => {
 connectWS();
 refreshMe();
 loadMembers();
 loadEvents();
 loadLists();
 loadViewPrefs();
 loadSettings();
 registerServiceWorker();
 initOutbox();
 void checkVersionOnOpen();
 setTimeout(() => void prefetchOffline(), 1200);
 bindLocationSharingVisibility();
 locationSharing.resume();
 });
 } else {
 resetViewPrefs();
 versionCheckDone = false;
 versionNotice = null;
 serverUpdate = null;
 desktopUpdate = null;
 desktopUpdateHandle = null;
 updateProgress = '';
 updateError = '';
 }
 return () => {
 disconnectWS();
 resetOfflinePrefetch();
 locationSharing.pause();
 };
 });

 // Carga inicial de la vista activa cuando ya hay sesión.
 $effect(() => {
 if (!session.token || !session.member) return;
 if (!ViewC && !viewLoading && !viewError) void loadViewComponent(view);
 });

 // Si el miembro oculta la sección en la que está, vuelve a Inicio.
 $effect(() => {
 if (!viewPrefs.loaded) return;
 if (view !== 'dashboard' && view !== 'settings' && isViewHidden(view)) {
  untrack(() => switchView('dashboard'));
 }
 });

 // Ya cargadas las preferencias, se precargan en segundo plano las secciones visibles.
 $effect(() => {
 if (!session.token || !viewPrefs.loaded) return;
 warmViews();
 });

 // Aviso tocado: abre su pantalla (si todavía no hay sesión, espera al login).
 $effect(() => {
 if (!session.token || !pendingRoute) return;
 const route = pendingRoute;
 pendingRoute = null;
 if (HASH_VIEWS.has(route)) switchView(route);
 });

 // Enlaces, atrás/adelante del navegador y gesto de Android: sincroniza la
 // vista con la entrada del historial (el muro es siempre la base).
 $effect(() => {
 const sync = () => {
 const st = history.state;
 const hash = location.hash.replace('#', '').split('?')[0];
 const route =
 st && HASH_VIEWS.has(st.fwView)
 ? st.fwView
: HASH_VIEWS.has(hash)
? hash
: 'dashboard';
 if (route !== view) untrack(() => switchView(route, { fromHistory: true }));
 };
 window.addEventListener('popstate', sync);
 window.addEventListener('hashchange', sync);
 return () => {
 window.removeEventListener('popstate', sync);
 window.removeEventListener('hashchange', sync);
 };
 });

 // Botón/gesto atrás de la app nativa cuando no hay capas abiertas: vuelve al muro.
 $effect(() => {
 return setViewBackHandler(() => {
 if (!session.member || view === 'dashboard') return false;
 switchView('dashboard');
 return true;
 });
 });

 // Prepara el historial cuando ya hay sesión (también en enlaces profundos).
 $effect(() => {
 if (session.token && session.member) initViewHistory();
 });

 // Latido de pantalla actual para no avisar de lo que ya se está viendo.
 $effect(() => {
 if (!session.token) return;
 const area = presenceArea(view);
 const beat = () => sendPresence(document.visibilityState === 'visible' ? area : '');
 beat();
 const timer = setInterval(beat, 30_000);
 document.addEventListener('visibilitychange', beat);
 return () => {
 clearInterval(timer);
 document.removeEventListener('visibilitychange', beat);
 };
 });

 // Notificaciones nativas autohospedadas: mantiene el servicio al día con la sesión.
 $effect(() => {
 const token = session.token;
 const member = session.member;
 if (!isNativeApp()) return;
 syncNativePush();
 });

 // El diseño VoltAgent es solo oscuro: el lienzo es siempre #101010.
 $effect(() => {
 document.documentElement.dataset.theme = 'dark';
 });

 // Aviso de red: se muestra una banda discreta mientras no haya conexión.
 $effect(() => {
 const up = () => {
 online = true;
 if (viewError) void loadViewComponent(view, { force: true });
 };
 const down = () => (online = false);
 window.addEventListener('online', up);
 window.addEventListener('offline', down);
 return () => {
 window.removeEventListener('online', up);
 window.removeEventListener('offline', down);
 };
 });

 // Aviso global cuando una acción falla (api.svelte.js emite 'fw:error').
 $effect(() => {
 const onError = (e) => {
 errorToast = e.detail || 'No se logró completar la acción';
 clearTimeout(errorToastTimer);
 errorToastTimer = setTimeout(() => (errorToast = ''), 5000);
 };
 window.addEventListener('fw:error', onError);
 return () => {
 window.removeEventListener('fw:error', onError);
 clearTimeout(errorToastTimer);
 };
 });

 // Al desbloquear el móvil se reconecta el WebSocket y se recarga la vista
 // activa si estuvo oculta un rato.
 $effect(() => {
 const onVisibility = () => {
 if (document.hidden) {
 hiddenAt = Date.now();
 return;
 }
 if (!session.token) return;
 connectWS();
 flushOutbox();
 if (hiddenAt && Date.now() - hiddenAt > 60_000 && !hasLayers() && !['chat', 'kiosk'].includes(view)) {
 refreshKey += 1;
 refreshMe();
 loadEvents();
 loadMembers();
 }
 };
 document.addEventListener('visibilitychange', onVisibility);
 return () => document.removeEventListener('visibilitychange', onVisibility);
 });

 // Browser tab shows the family name.
 $effect(() => {
 if (session.member) document.title = settings.family_name;
 });

 // Global search shortcut: Ctrl/Cmd + K
 $effect(() => {
 const onKey = (e) => {
 if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
 e.preventDefault();
 if (session.member) searchOpen = !searchOpen;
 }
 if (e.key === 'Escape') searchOpen = false;
 };
 window.addEventListener('keydown', onKey);
 return () => window.removeEventListener('keydown', onKey);
 });

 function removeEvent(id) {
 events = events.filter((e) => e.id !== id && e.base_id !== id);
 }

 function applyEvent(entry, opts = {}) {
 if (!entry) {
 if (opts.removeId) events = events.filter((e) => e.id !== opts.removeId);
 return;
 }
 if (opts.replaceId) {
 const i = events.findIndex((e) => e.id === opts.replaceId);
 const j = events.findIndex((e) => e.id === entry.id);
 if (i !== -1) {
 events[i] = entry;
 if (j !== -1 && j !== i) events.splice(j, 1);
 } else if (j === -1) {
 events = [...events, entry];
 }
 return;
 }
 if (events.some((e) => e.id === entry.id)) {
 events = events.map((e) => (e.id === entry.id ? entry: e));
 } else {
 events = [...events, entry];
 }
 }

 async function loadEvents() {
 // Wide window around today; the calendar filters client-side.
 const now = new Date();
 const from = new Date(now.getFullYear(), now.getMonth() - 6, 1);
 const to = new Date(now.getFullYear(), now.getMonth() + 12, 1);
 try {
 events = await api.get(
 `/api/events?start=${from.toISOString().slice(0, 10)}&end=${to.toISOString().slice(0, 10)}`
);
 } catch {
 /* handled by 401 redirect */
 }
 }

 on('event.created', loadEvents);
 on('event.updated', loadEvents);
 on('event.deleted', loadEvents);
 on('members.updated', loadMembers);
 on('views.updated', (e) => {
 if (e.payload?.member_id === session.member?.id) applyViewUpdate(e.payload);
 });
 on('settings.updated', (e) => {
 settings.family_name = e.payload.family_name;
 settings.currency = e.payload.currency;
 settings.theme = e.payload.theme;
 settings.allow_registration = e.payload.allow_registration ?? false;
 settings.reminder_days = e.payload.reminder_days ?? 7;
 settings.list_archive_days = e.payload.list_archive_days ?? 7;
 });
 on('list.created', (e) => {
 const l = e.payload;
 if (!l || l.id == null) return;
 if (!lists.some((x) => x.id === l.id)) lists.push(l);
 }); on('list.deleted', (e) => {
 const i = lists.findIndex((l) => l.id === e.payload.id);
 if (i >= 0) lists.splice(i, 1);
 });
 on('list.updated', (e) => {
 const l = e.payload;
 if (!l || l.id == null) return;
 const i = lists.findIndex((x) => x.id === l.id);
 if (i >= 0) lists[i] = l;
 else lists.push(l);
 });
 on('item.created', (e) => {
 const it = e.payload;
 if (!it || it.id == null) return;
 const l = lists.find((x) => x.id === it.list_id);
 if (!l) return;
 if (!l.items) l.items = [];
 if (!l.items.some((x) => x.id === it.id)) l.items.push(it);
 });
 on('item.updated', (e) => {
 const it = e.payload;
 if (!it || it.id == null) return;
 const l = lists.find((x) => x.id === it.list_id);
 if (!l || !l.items) return;
 const i = l.items.findIndex((x) => x.id === it.id);
 if (i >= 0) l.items[i] = it;
 });
 on('item.deleted', (e) => {
 const l = lists.find((x) => x.id === e.payload.list_id);
 if (!l || !l.items) return;
 const i = l.items.findIndex((x) => x.id === e.payload.id);
 if (i >= 0) l.items.splice(i, 1);
 });
 on('lists.reordered', (e) => {
 const ids = e.payload?.ids ?? [];
 if (!ids.length) return;
 const pos = new Map(ids.map((id, i) => [id, i]));
 lists.sort((a, b) => (pos.get(a.id) ?? 1e9) - (pos.get(b.id) ?? 1e9));
 });

 onReconnect(refreshData);
 onOutboxDropped(refreshData);

 async function loadMembers() {
 try {
 members = await api.get('/api/auth/members');
 const self = session.member ? members.find((m) => m.id === session.member.id) : null;
 if (self) updateSessionMember({ ...session.member, ...self });
 } catch {
 /* handled by 401 redirect */
 }
 }

 async function loadLists() {
 try {
 const data = await api.get('/api/lists');
 lists = Array.isArray(data) ? data.filter((l) => l && l.kind) : [];
 } catch {
 /* handled by 401 redirect */
 }
 }

 function viewUrl(v) {
 return v === 'dashboard' ? `${location.pathname}${location.search}` : `#${v}`;
 }

 let historyReady = false;

 // Deja siempre el muro como entrada base: así el botón/gesto atrás de
 // Android o del navegador vuelve al muro desde cualquier otra sección.
 function initViewHistory() {
 if (historyReady) return;
 historyReady = true;
 const cur = view;
 history.replaceState({ ...(history.state ?? {}), fwView: 'dashboard' }, '', viewUrl('dashboard'));
 if (cur !== 'dashboard') history.pushState({ fwView: cur }, '', viewUrl(cur));
 }

 function syncViewHistory(oldView, v, opts = null) {
 if (opts?.fromHistory) return;
 const state = { fwView: v };
 if (history.state?.fwLayer) {
 // El menú móvil o el buscador dejó su entrada encima: al salir de la capa
 // se apila la sección sobre el muro o se sustituye la sección anterior.
 setSectionUrl(viewUrl(v), state, {
 push: oldView === 'dashboard' && v !== 'dashboard',
 collapseHome: v === 'dashboard' && oldView !== 'dashboard',
 });
 return;
 }
 if (v === 'dashboard') {
 if (oldView !== 'dashboard' && history.state?.fwView && history.state.fwView !== 'dashboard') {
 history.back();
 } else {
 history.replaceState({ ...(history.state ?? {}), ...state }, '', viewUrl(v));
 }
 return;
 }
 if (v === oldView) return;
 setSectionUrl(viewUrl(v), state, { push: history.state?.fwView === 'dashboard' });
 }

 function scrollDashboardTop(smooth) {
 if (typeof window === 'undefined') return;
 const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
 window.scrollTo({ top: 0, behavior: smooth && !reduce ? 'smooth': 'auto' });
 }

 function switchView(v, opts = null) {
 if (v !== 'dashboard' && v !== 'settings' && isViewHidden(v)) v = 'dashboard';
 const oldView = view;
 if (!opts?.fromHistory) closeMenu({ keepEntry: true });
 view = v;
 syncViewHistory(oldView, v, opts);
 if (v === 'lists') listTargetId = opts?.listId ?? null;
 if (v === 'casa') {
 casaCategory = opts?.cat
 ? { cat: opts.cat, n: (casaCategory?.n ?? 0) + 1 }
: null;
 }
 if (v === 'lists') listKind = opts?.kind ?? null;
 if (v === 'calendar') calendarEventId = opts?.eventId ?? null;
 if (v === 'salud') saludTab = opts?.tab ?? null;
 if (v === 'meals') mealSection = opts?.section ?? null;
 if (v === 'points') pointsTab = opts?.tab ?? null;
 if (opts && subsFor(v) && !navCompact) ensureSubOpen(v);
 if (v === 'lists' && lists.length === 0) loadLists();
 void loadViewComponent(v);
 // auto-open the group that contains the active section
 if (!navCompact) {
 for (const g of MENU_GROUPS) {
 if (g.items.includes(v) && !openGroups[g.label]) {
 openGroups = {...openGroups, [g.label]: true };
 localStorage.setItem('fw_groups_v2', JSON.stringify(openGroups));
 }
 }
 }
 if (v === 'dashboard') {
 const smooth = oldView === 'dashboard';
 requestAnimationFrame(() => scrollDashboardTop(smooth));
 }
 }

 const viewProps = $derived.by(() => {
  switch (view) {
   case 'dashboard':
    return { events, members, lists, goto: switchView };
   case 'calendar':
    return { events, members, focusEventId: calendarEventId, onsave: applyEvent, ondelete: removeEvent };
   case 'schedule':
    return { members };
   case 'map':
    return {};
   case 'lists':
    return { lists, members, kind: listKind, focusListId: listTargetId, goto: switchView };
   case 'board':
    return { members, goto: switchView };
   case 'changelog':
    return {};
   case 'meals':
    return { section: mealSection };
   case 'games':
    return { members };
   case 'chat':
    return { members };
   case 'gallery':
    return {};
   case 'budget':
    return { members };
   case 'documents':
    return {};
   case 'contacts':
    return { shared: sharedContact, onshared: () => (sharedContact = null) };
   case 'pantry':
    return {};
   case 'casa':
    return { members, category: casaCategory, goto: switchView };
   case 'debts':
    return { members };
   case 'maintenance':
    return {};
   case 'salud':
    return { members, initialTab: saludTab, goto: switchView };
   case 'seguimiento':
    return { members, goto: switchView };
   case 'botiquin':
    return {};
   case 'kiosk':
    return { onexit: () => switchView('dashboard') };
   case 'points':
    return { initialTab: pointsTab };
   case 'ayudas':
    return {};
   case 'settings':
    return { onadded: addMemberLocal, onremoved: removeMemberLocal };
   default:
    return { members, goto: switchView, onadded: addMemberLocal, onremoved: removeMemberLocal };
  }
 });
</script>

{#snippet navItem(key)}
 {@const Icon = MENU_ICONS[key]}
 <button
 class:active={view === key}
 onclick={() => switchView(key)}
 title={MENU_LABELS[key]}
 aria-current={view === key ? 'page': undefined}
 >
 <span class="ic"><Icon size={18} strokeWidth={1.5} /></span><span class="label">{MENU_LABELS[key]}</span>
 </button>
{/snippet}

{#if serverSetup}
 <ServerSetup ondone={finishServerSetup} />
{:else if !session.member}
 <Login />
{:else}
 <div class="layout" class:desktop={desktopApp} class:collapsed={railCollapsed} class:menu-open={mobileMenu}>
    <button class="menu-toggle" onclick={() => (mobileMenu ? closeMenu() : openMenu())} aria-label={mobileMenu ? 'Cerrar menú': 'Abrir menú'} aria-expanded={mobileMenu} title="Menú">
      {#if mobileMenu}<X size={18} strokeWidth={1.5} />{:else}<Menu size={18} strokeWidth={1.5} />{/if}
    </button>
    {#if mobileMenu}
      <div class="scrim" role="presentation" onclick={() => closeMenu()}></div>
    {/if}
 <aside
 class="rail"
 class:dragging={dragX !== null}
 style={dragX !== null ? `transform: translateX(${dragX}px); transition: none;`: ''}
 ontouchstart={onRailTouchStart}
 ontouchmove={onRailTouchMove}
 ontouchend={onRailTouchEnd}
 ontouchcancel={onRailTouchEnd}
 >
 <div
 class="logo-row"
 title={railCollapsed ? 'Desplegar menú': 'Plegar menú'}
 role="button"
 tabindex="0"
 onclick={toggleRail}
 onkeydown={(e) => e.key === 'Enter' && toggleRail()}
 >
 <span class="logo"><House size={20} strokeWidth={1.5} /></span>
 <span class="family-name">{settings.family_name}</span>
 <span class="chev">
 {#if mobileMenu}<X size={16} strokeWidth={1.5} />{:else if railCollapsed}<ChevronsRight size={16} strokeWidth={1.5} />{:else}<ChevronsLeft size={16} strokeWidth={1.5} />{/if}
 </span>
 </div>
 <nav class:compact={navCompact}>
 {#if !isViewHidden('board')}{@render navItem('board')}{/if}
 {@render navItem('dashboard')}
 <button
 type="button"
 class="compact-toggle"
 class:active={navCompact}
 onclick={toggleCompactNav}
 aria-expanded={allGroupsOpen}
 title={allGroupsOpen ? 'Colapsar todos los grupos y reducir el menú': 'Desplegar todos los grupos'}
 >
 <span class="ic">{#if allGroupsOpen}<Minimize2 size={18} strokeWidth={1.5} />{:else}<Maximize2 size={18} strokeWidth={1.5} />{/if}</span>
 <span class="label">{allGroupsOpen ? 'Colapsar todo': 'Desplegar todo'}</span>
 </button>

 {#if railCollapsed && !isNarrow()}
 {#each visibleMenuGroups.flatMap((g) => g.items) as key (key)}
 {@render navItem(key)}
 {/each}
 {:else}
 {#each visibleMenuGroups as group (group.label)}
 <button
 class="group-head"
 class:open={openGroups[group.label]}
 class:has-active={group.items.includes(view)}
 onclick={() => toggleGroup(group.label)}
 aria-expanded={!!openGroups[group.label]}
 >
 <span>{group.label}</span>
 <span class="chev" class:open={!!openGroups[group.label]}><ChevronRight size={14} strokeWidth={1.5} /></span>
 </button>
 {#if openGroups[group.label]}
 <div class="group-items">
 {#each group.items as key (key)}
 {#if subsFor(key)}
 {@const Icon = MENU_ICONS[key]}
 <div class="item-row">
 <button
 class:active={mainActive(key)}
 onclick={() => switchView(key)}
 title={MENU_LABELS[key]}
 >
 <span class="ic"><Icon size={18} strokeWidth={1.5} /></span><span class="label">{mainLabel(key)}</span>
 </button>
 <button
 class="sub-toggle"
 class:open={openSubs[key]}
 onclick={() => toggleSub(key)}
 aria-expanded={!!openSubs[key]}
 aria-label={`${openSubs[key] ? 'Ocultar': 'Mostrar'} submenú de ${MENU_LABELS[key]}`}
 title={openSubs[key] ? 'Ocultar submenú': 'Mostrar submenú'}
 >
 <span class="chev" class:open={!!openSubs[key]}><ChevronRight size={14} strokeWidth={1.5} /></span>
 </button>
 </div>
 {#if openSubs[key]}
 <div class="subitems">
 {#each subsFor(key) as sub (sub.label)}
 {@const SubIcon = sub.icon}
 <button
 class:active={subActive(key, sub)}
 onclick={() => switchView(key, sub)}
 title={sub.label}
 >
 <span class="ic"><SubIcon size={15} strokeWidth={1.5} /></span><span class="label">{sub.label}</span>
 </button>
 {/each}
 </div>
 {/if}
 {:else}
 {@render navItem(key)}
 {/if}
 {/each}
 </div>
 {/if}
 {/each}
 {/if}

 {@render navItem('settings')}
 </nav>
 <div class="rail-user">
 <button class="search-btn" onclick={() => (searchOpen = true)} title="Buscar (Ctrl+K)">
 <span class="ic"><SearchIcon size={18} strokeWidth={1.5} /></span><span class="label">Buscar</span>
 </button>
 <div class="user-row">
 <button
 class="avatar"
 style={session.member.avatar ? '': `background:${session.member.color}`}
 title="Mi perfil — clic para editar"
 onclick={() => switchView('family')}
 >
 {#if session.member.avatar}
 <img src={session.member.avatar} alt={session.member.name} />
 {:else}
 {session.member.name.slice(0, 1).toUpperCase()}
 {/if}
 </button>
 <span class="who">
 <span class="uname">{session.member.name}{session.member.last_name ? ` ${session.member.last_name}`: ''}</span>
 <button class="ghost" onclick={() => api.logout()} title="Cerrar sesión">Cerrar sesión</button>
 </span>
 <button class="ghost logout-icon" onclick={() => api.logout()} title="Cerrar sesión"><LogOut size={15} strokeWidth={1.5} /></button>
 </div>
 </div>
 </aside>

 <main>
 <div class="page" class:wide={view === 'dashboard'}>
 {#key refreshKey}
 {#if viewLoading}
 <p class="view-loading" role="status">Cargando…</p>
 {:else if viewError}
 <div class="view-loading" role="alert">
 <p>{viewError}</p>
 <button type="button" class="primary" onclick={() => loadViewComponent(view, { force: true })}>Reintentar</button>
 </div>
 {:else if ViewC}
 <ViewC {...viewProps} />
 {/if}
 {/key}
 </div>
 </main>

 {#if !online || updateReady || serverUpdate || desktopUpdate || outbox.notice || errorToast}
 <div class="notices" aria-live="polite">
 {#if updateReady || serverUpdate || desktopUpdate}
 <div class="notice update" role="status">
 {#if desktopUpdate && !updateReady}Hay una versión nueva: {desktopUpdate.version}{:else if serverUpdate && !updateReady}Hay una versión nueva: {serverUpdate.versionName}{:else}Hay una versión nueva{/if}
 {#if updateReady}<button class="ghost" onclick={applyUpdate}>Recargar</button>{/if}
 {#if desktopUpdate || serverUpdate}
 <button class="ghost" onclick={showUpdateNotice}>Ver cambios</button>
 {#if (isNativeApp() && serverUpdate?.apkAvailable) || (desktopApp && desktopUpdaterSupported())}
 <button class="ghost" onclick={updateFromVersionNotice} disabled={serverUpdateBusy}>
 {serverUpdateBusy ? updateProgress || 'Descargando…': 'Actualizar'}
 </button>
 {/if}
 {/if}
 </div>
 {/if}
 {#if !online}
 <div class="notice" role="status">
 <WifiOff size={14} strokeWidth={1.5} />
 Sin conexión{outbox.count ? ` · ${outbox.count} cambios en espera`: ' · reintentando…'}
 </div>
 {/if}
 {#if outbox.notice}
 <div class="notice error" role="alert">{outbox.notice}</div>
 {/if}
 {#if errorToast}
 <div class="notice error" role="alert">{errorToast}</div>
 {/if}
 </div>
 {/if}

 {#if view !== 'kiosk'}
 <nav class="bottom-nav" aria-label="Accesos rápidos">
 <button
 class:active={view === 'dashboard'}
 onclick={() => switchView('dashboard')}
 aria-current={view === 'dashboard' ? 'page': undefined}
 >
 <LayoutDashboard size={20} strokeWidth={1.5} /><span>Inicio</span>
 </button>
 {#if !isViewHidden('calendar')}
 <button
 class:active={view === 'calendar'}
 onclick={() => switchView('calendar')}
 aria-current={view === 'calendar' ? 'page': undefined}
 >
 <CalendarDays size={20} strokeWidth={1.5} /><span>Calendario</span>
 </button>
 {/if}
 {#if !isViewHidden('lists')}
 <button
 class:active={view === 'lists'}
 onclick={() => switchView('lists')}
 aria-current={view === 'lists' ? 'page': undefined}
 >
 <ListChecks size={20} strokeWidth={1.5} /><span>Listas</span>
 </button>
 {/if}
 {#if !isViewHidden('chat')}
 <button
 class:active={view === 'chat'}
 onclick={() => switchView('chat')}
 aria-current={view === 'chat' ? 'page': undefined}
 >
 <MessageSquare size={20} strokeWidth={1.5} /><span>Chat</span>
 </button>
 {/if}
 <button
 class:active={mobileMenu || !bottomQuick.includes(view)}
 onclick={() => (mobileMenu ? closeMenu() : openMenu())}
 aria-expanded={mobileMenu}
 >
 <Menu size={20} strokeWidth={1.5} /><span>Más</span>
 </button>
 </nav>
 {/if}
 </div>

 {#if searchOpen}
 <Search onclose={() => (searchOpen = false)} goto={switchView} />
 {/if}
 <ImageZoom />
{#if versionNotice}
 <VersionModal
 notice={versionNotice}
 updating={serverUpdateBusy}
 updateLabel={isNativeApp()
 ? serverUpdate?.apkAvailable
 ? 'Descargar e instalar'
 : 'Ver en Ajustes'
 : desktopApp
 ? desktopUpdaterSupported()
 ? 'Descargar e instalar'
 : 'Ir a Ajustes'
 : 'Recargar'}
 progress={updateProgress}
 error={updateError}
 onupdate={versionNotice.server ? updateFromVersionNotice : null}
 onclose={dismissVersionNotice}
 onviewall={openLatestChangelog}
 />
{/if}
{/if}

<style>
.view-loading {
 display: flex;
 flex-direction: column;
 align-items: center;
 gap: 0.7rem;
 padding: 2rem 1rem;
 color: var(--muted);
 text-align: center;
}
.layout {
 min-height: 100dvh;
 }

/* Barra inferior: solo existe en móvil (ver media query) */
.bottom-nav {
 display: none;
 }

.notices {
 position: fixed;
 left: 50%;
 transform: translateX(-50%);
 bottom: calc(1rem + env(safe-area-inset-bottom));
 z-index: 46;
 display: flex;
 flex-direction: column;
 align-items: center;
 gap: 0.4rem;
 width: max-content;
 max-width: calc(100vw - 2rem);
 }

.notice {
 display: flex;
 align-items: center;
 gap: 6px;
 padding: 0.35rem 0.85rem;
 border: 1px solid var(--border-strong);
 border-radius: 999px;
 background: var(--surface);
 color: var(--warn);
 font-size: 0.8rem;
 box-shadow: var(--shadow);
 white-space: nowrap;
 }

.notice.update {
 color: var(--text);
 }

.notice.error {
 color: var(--danger);
 }

.notice button {
 padding: 0.15rem 0.5rem;
 font-size: 0.78rem;
 color: var(--primary);
 border-color: transparent;
 background: var(--primary-soft);
 }

.rail {
 position: fixed;
 top: 0;
 left: 0;
 bottom: 0;
 width: 312px;
 background: var(--surface);
 border-right: 1px solid var(--border);
 display: flex;
 flex-direction: column;
 padding: 0.9rem 0.85rem;
 gap: 0.3rem;
 z-index: 30;
 }

.logo-row {
 display: flex;
 align-items: center;
 gap: 0.55rem;
 padding: 0.25rem 0.35rem;
 margin-bottom: 0.5rem;
 min-width: 0;
 cursor: pointer;
 border-radius: var(--radius);
 }

.logo-row:hover {
 background: var(--surface-2);
 }

.logo {
 width: 36px;
 height: 36px;
 min-width: 36px;
 border-radius: var(--radius);
 background: var(--primary-soft);
 border: 1px solid var(--border);
 color: var(--primary);
 display: grid;
 place-items: center;
 }

.family-name {
 font-weight: 600;
 font-size: 1rem;
 flex: 1;
 line-height: 1.2;
 word-break: break-word;
 white-space: normal;
 }

.chev {
 color: var(--muted);
 font-size: 0.95rem;
 flex-shrink: 0;
 }

.group-head .chev,
.sub-toggle .chev {
 display: inline-flex;
 align-items: center;
 transition: transform 0.15s ease;
 }

.group-head .chev.open,
.sub-toggle .chev.open {
 transform: rotate(90deg);
 }

 nav {
 display: flex;
 flex-direction: column;
 gap: 0.1rem;
 flex: 1;
 /* all groups open by default; the scrollbar only appears on short screens */
 overflow-y: auto;
 scrollbar-width: thin;
 scrollbar-color: var(--border) transparent;
 }

 nav::-webkit-scrollbar {
 width: 4px;
 }

 nav::-webkit-scrollbar-thumb {
 background: var(--border);
 border-radius: 999px;
 }

 nav > button,
.group-items button {
 display: flex;
 align-items: center;
 gap: 10px;
 border: none;
 background: transparent;
 border-radius: var(--radius-sm);
 padding: 6px 8px;
 font-size: 0.92rem;
 color: var(--muted);
 text-align: left;
 transition: background 0.12s, color 0.12s;
 min-width: 0;
 position: relative;
 }

.group-items button {
 padding-left: 10px;
 font-size: 0.92rem;
 }

 nav > button:hover,
.group-items button:hover {
 background: var(--surface-2);
 color: var(--text);
 }

 nav > button.active,
.group-items button.active {
 background: var(--primary-soft);
 color: var(--text);
 font-weight: 500;
 }

 /* firma: subrayado fino bajo la sección activa */
 nav > button.active::after,
.group-items button.active::after {
 content: '';
 position: absolute;
 left: 34px;
 right: 10px;
 bottom: 3px;
 height: 1px;
 background: var(--primary);
 opacity: 0.55;
 }

.group-head {
 display: flex;
 align-items: center;
 justify-content: space-between;
 border: none;
 background: transparent;
 color: var(--muted);
 font-size: 0.68rem;
 font-weight: 600;
 letter-spacing: 0.14em;
 text-transform: uppercase;
 padding: 8px 8px 3px;
 text-align: left;
 border-radius: var(--radius-sm);
 }

.group-head:hover {
 color: var(--text);
 background: var(--surface-2);
 }

.group-head.has-active {
 color: var(--text);
 }

.group-items {
 display: flex;
 flex-direction: column;
 gap: 0.1rem;
 }

/* Botón "Colapsar todo": junto a Inicio, pliega los grupos y reduce el menú */
.compact-toggle {
 margin: 0.1rem 0 0.3rem;
 border: 1px solid var(--border);
 color: var(--muted);
 font-size: 0.8rem;
 padding: 4px 8px;
}

.compact-toggle:hover {
 color: var(--text);
 background: var(--surface-2);
}

.compact-toggle.active {
 color: var(--primary);
 border-color: var(--primary);
 background: var(--primary-soft);
}

nav.compact > button,
nav.compact .group-items button {
 font-size: 0.8rem;
 padding: 3px 8px;
 gap: 7px;
}

nav.compact .group-head {
 font-size: 0.66rem;
 padding: 4px 8px 2px;
}

nav.compact .subitems button {
 font-size: 0.76rem;
 padding: 2px 8px 2px 30px;
}

nav.compact :global(svg) {
 width: 15px;
 height: 15px;
}

.item-row {
 display: flex;
 align-items: center;
 gap: 0.2rem;
 min-width: 0;
 }

.item-row > button:first-child {
 flex: 1;
 min-width: 0;
 }

.sub-toggle {
 border: none;
 background: transparent;
 color: var(--muted);
 font-size: 0.75rem;
 padding: 0.3rem 0.25rem;
 border-radius: 6px;
 flex-shrink: 0;
 }

.sub-toggle:hover {
 color: var(--text);
 background: var(--surface-2);
 }

.sub-toggle.open {
 color: var(--primary);
 }

.subitems {
 display: flex;
 flex-direction: column;
 gap: 0.1rem;
 }

.subitems button {
 display: flex;
 align-items: center;
 gap: 8px;
 border: none;
 background: transparent;
 border-radius: var(--radius-sm);
 padding: 3px 8px 3px 34px;
 font-size: 0.85rem;
 color: var(--muted);
 text-align: left;
 min-width: 0;
 }

.subitems button:hover {
 background: var(--surface-2);
 color: var(--text);
 }

.subitems button.active {
 background: var(--primary-soft);
 color: var(--text);
 font-weight: 500;
 }

.search-btn {
 display: flex;
 align-items: center;
 gap: 0.7rem;
 border: none;
 background: transparent;
 color: var(--muted);
 border-radius: var(--radius);
 padding: 0.6rem 0.65rem;
 font-size: 1rem;
 width: 100%;
 text-align: left;
 }

.search-btn:hover {
 background: var(--surface-2);
 color: var(--text);
 }

.rail-user {
 display: flex;
 flex-direction: column;
 border-top: 1px solid var(--border);
 margin-top: 0.5rem;
 padding: 0.85rem 0.1rem 0.2rem;
 min-width: 0;
 }

.user-row {
 display: flex;
 align-items: center;
 gap: 0.7rem;
 padding: 0 0.3rem;
 min-width: 0;
 }

.avatar {
 width: 38px;
 height: 38px;
 min-width: 38px;
 border-radius: 50%;
 display: grid;
 place-items: center;
 color: #fff;
 font-weight: 600;
 font-size: 1rem;
 border: none;
 padding: 0;
 cursor: pointer;
 overflow: hidden;
 }

.avatar:hover {
 box-shadow: 0 0 0 3px var(--primary-soft);
 }

.avatar img {
 width: 100%;
 height: 100%;
 object-fit: cover;
 border-radius: 50%;
 display: block;
 }

.who {
 display: flex;
 flex-direction: column;
 flex: 1;
 min-width: 0;
 }

.uname {
 font-size: 0.95rem;
 font-weight: 600;
 overflow: hidden;
 text-overflow: ellipsis;
 white-space: nowrap;
 }

.logout-icon {
 display: none;
 border: none;
 background: transparent;
 color: var(--muted);
 font-size: 1rem;
 padding: 0.2rem;
 }

.logout-icon:hover {
 color: var(--danger);
 background: transparent;
 }

 main {
 margin-left: 312px;
 padding: 1.5rem 2rem 3rem;
 min-height: 100dvh;
 }

 /* Collapsed rail: icons only */
.collapsed .rail {
 width: 76px;
 padding: 0.9rem 0.5rem;
 }

.collapsed .family-name,
.collapsed nav button .label,
.collapsed .who {
 display: none;
 }

.collapsed .logo-row {
 justify-content: center;
 padding: 0;
 gap: 0.15rem;
 }

.collapsed nav button {
 justify-content: center;
 padding: 7px 0;
 }

.collapsed .compact-toggle {
 padding: 4px 0;
 }

.collapsed .rail-user {
 align-items: center;
 gap: 0.45rem;
 padding: 0.7rem 0 0;
 }

.collapsed .search-btn {
 justify-content: center;
 padding: 0.55rem 0;
 }

.collapsed .user-row {
 justify-content: center;
 padding: 0;
 gap: 0;
 }

.collapsed main {
 margin-left: 76px;
 }

 /* en modo colapsado la firma no cabe: se marca con el fondo del activo */
.collapsed nav > button.active::after {
 display: none;
 }

.page {
 max-width: 1180px;
 margin: 0 auto;
 }

/* El muro aprovecha pantallas anchas: muro + widgets con más respiro */
.page.wide {
 max-width: 1520px;
 }

 /* Móvil: el menú es un drawer; el contenido ocupa todo el ancho */
 .menu-toggle {
 display: none;
 }

 .scrim {
 display: none;
 }

 @media (max-width: 900px) {
 .layout {
 overflow-x: clip;
 }

 .menu-toggle {
 display: inline-flex;
 position: fixed;
 top: calc(10px + env(safe-area-inset-top));
 left: calc(10px + env(safe-area-inset-left));
 z-index: 45;
 padding: 7px;
 border-radius: var(--radius);
 background: var(--surface);
 border: 1px solid var(--border);
 color: var(--text);
 }

 .scrim {
 display: block;
 position: fixed;
 inset: 0;
 background: rgb(0 0 0 / 0.45);
 z-index: 35;
 }

 .rail {
 width: 282px;
 max-width: 86vw;
 visibility: hidden;
 transform: translateX(-100%);
 transition: transform 0.18s ease;
 z-index: 40;
 box-shadow: none;
 padding-top: calc(0.9rem + env(safe-area-inset-top));
 padding-bottom: calc(0.9rem + env(safe-area-inset-bottom));
 overscroll-behavior: contain;
 }

 .layout.menu-open .menu-toggle {
 display: none;
 }

 .layout .rail-user {
 flex-direction: column;
 align-items: flex-start;
 gap: 8px;
 }

 .layout .rail-user .who {
 align-items: flex-start;
 }

 .layout .rail-user .who .ghost {
 white-space: nowrap;
 }

 .rail-user {
 flex-direction: column;
 align-items: flex-start;
 gap: 8px;
 padding-top: 8px;
 }

 .rail-user .user-row {
 width: 100%;
 }

 .layout.menu-open .rail {
 visibility: visible;
 transform: none;
 box-shadow: 0 10px 40px rgb(0 0 0 / 0.45);
 }

 .collapsed .rail {
 width: 282px;
 max-width: 86vw;
 padding: 0.9rem 0.85rem;
 }

 .collapsed .family-name,
 .collapsed nav button .label,
 .collapsed .chev,
 .collapsed .who {
 display: revert;
 }

 .collapsed nav button,
 .collapsed .logo-row {
 justify-content: flex-start;
 }

 .collapsed nav button {
 padding: 6px 8px;
 }

 .collapsed .rail-user {
 flex-direction: row;
 padding: 0;
 }

 main,
 .collapsed main {
 margin-left: 0;
 padding:
 calc(3.6rem + env(safe-area-inset-top))
 max(0.9rem, env(safe-area-inset-right))
 calc(5.4rem + env(safe-area-inset-bottom))
 max(0.9rem, env(safe-area-inset-left));
 }

 /* Zonas táctiles de 44 px: en el móvil se toca con el pulgar, no con el ratón */
 .rail nav > button,
 .rail .group-items button {
 min-height: 44px;
 padding: 10px 8px;
 }

 .rail .group-head {
 min-height: 44px;
 padding: 8px 8px 6px;
 }

 .rail .sub-toggle {
 min-width: 44px;
 min-height: 44px;
 display: inline-flex;
 align-items: center;
 justify-content: center;
 }

 .rail .subitems button {
 min-height: 40px;
 padding: 8px 8px 8px 34px;
 }

 .rail .search-btn,
 .rail .rail-user .ghost {
 min-height: 44px;
 }

 .rail .avatar {
 width: 44px;
 height: 44px;
 min-width: 44px;
 }

 /* Barra inferior con los accesos de cada día */
 .bottom-nav {
 display: grid;
 grid-template-columns: repeat(5, 1fr);
 position: fixed;
 left: 0;
 right: 0;
 bottom: 0;
 z-index: 34;
 background: var(--surface);
 border-top: 1px solid var(--border);
 padding: 0.3rem 0.25rem calc(0.3rem + env(safe-area-inset-bottom));
 }

 .bottom-nav button {
 display: flex;
 flex-direction: column;
 align-items: center;
 gap: 3px;
 min-height: 46px;
 padding: 5px 2px;
 border: none;
 border-radius: var(--radius);
 background: transparent;
 color: var(--muted);
 font-size: 0.68rem;
 line-height: 1.1;
 }

 .bottom-nav button.active {
 color: var(--primary);
 background: var(--primary-soft);
 }

 .notices {
 bottom: calc(4.9rem + env(safe-area-inset-bottom));
 }

 .page,
 .page.wide {
 max-width: 100%;
 }
 }
 @media (max-width: 899px) {
 .rail .rail-user {
 display: flex;
 flex-direction: column;
 align-items: stretch;
 gap: 10px;
 }
 .rail .rail-user .search-btn {
 justify-content: flex-start;
 width: 100%;
 }
 .rail .rail-user .user-row {
 display: flex;
 align-items: center;
 gap: 10px;
 width: 100%;
 border-top: 1px solid var(--border);
 padding-top: 10px;
 }
 .rail .rail-user .who {
 display: flex;
 flex-direction: column;
 align-items: flex-start;
 gap: 2px;
 flex: 1;
 min-width: 0;
 }
 .rail .rail-user .who .uname {
 max-width: 100%;
 overflow: hidden;
 text-overflow: ellipsis;
 white-space: nowrap;
 }
 .rail .rail-user .who .ghost {
 font-size: 0.8rem;
 padding: 0;
 color: var(--muted);
 }
 .rail .rail-user .logout-icon {
 display: none;
 }
 }

/* App de escritorio Tauri: barra lateral fija y plegable aunque la ventana sea estrecha */
@media (max-width: 900px) {
 .layout.desktop .menu-toggle,
 .layout.desktop .scrim,
 .layout.desktop .bottom-nav {
 display: none;
 }

 .layout.desktop .rail {
 position: fixed;
 top: 0;
 left: 0;
 bottom: 0;
 width: 312px;
 max-width: none;
 visibility: visible;
 transform: none !important;
 transition: none;
 box-shadow: none;
 z-index: 30;
 padding: 0.9rem 0.85rem;
 }

 .layout.desktop.collapsed .rail {
 width: 76px;
 padding: 0.9rem 0.5rem;
 }

 .layout.desktop main {
 margin-left: 312px;
 padding: 1.5rem 2rem 3rem;
 }

 .layout.desktop.collapsed main {
 margin-left: 76px;
 }

 .layout.desktop .notices {
 bottom: calc(1rem + env(safe-area-inset-bottom));
 }

 .layout.desktop .rail nav > button,
 .layout.desktop .rail .group-items button {
 min-height: 0;
 padding: 6px 8px;
 }

 .layout.desktop .rail .group-head {
 min-height: 0;
 padding: 8px 8px 3px;
 }

 .layout.desktop .rail .sub-toggle {
 min-width: 0;
 min-height: 0;
 padding: 0.3rem 0.25rem;
 }

 .layout.desktop .rail .subitems button {
 min-height: 0;
 padding: 3px 8px 3px 34px;
 }

 .layout.desktop .rail .search-btn {
 min-height: 0;
 }

 .layout.desktop .rail .avatar {
 width: 38px;
 height: 38px;
 min-width: 38px;
 }
}

@media (max-width: 899px) {
 .layout.desktop .rail .rail-user {
 align-items: center;
 gap: 0.45rem;
 padding: 0.7rem 0 0;
 }

 .layout.desktop .rail .rail-user .search-btn {
 width: 100%;
 justify-content: center;
 }

 .layout.desktop .rail .rail-user .user-row {
 flex-direction: column;
 align-items: center;
 gap: 0.3rem;
 padding-top: 0;
 border-top: none;
 }

 .layout.desktop .rail .rail-user .who {
 display: none;
 }
}
</style>
