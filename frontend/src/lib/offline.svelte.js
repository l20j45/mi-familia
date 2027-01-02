// Precarga en la base local las respuestas que la app necesita para abrir
// sin conexión (muro, listas, calendario, salud, finanzas, casa…).
//
// Cada GET se guarda por su ruta exacta; las vistas piden las mismas rutas y
// api.svelte.js las sirve desde SQLite local si la red falla.
import { api, session } from './api.svelte.js';

let prefetching = false;
let lastPrefetch = 0;
let prefetchRun = 0;

function localIso(d) {
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function utcIso(d) {
  return d.toISOString().slice(0, 10);
}

function feedLimitValue() {
  try {
    const saved = localStorage.getItem('fw_feed_limit');
    if (['20', '50', '100', 'all'].includes(saved)) return saved;
  } catch {
    /* sin almacenamiento */
  }
  return '50';
}

// Igual que la semana de Meals.svelte (lunes local → ISO).
function weekRange() {
  const now = new Date();
  const monday = new Date(now);
  monday.setDate(now.getDate() - ((now.getDay() + 6) % 7));
  monday.setHours(0, 0, 0, 0);
  const days = [];
  for (let i = 0; i < 7; i++) {
    const d = new Date(monday);
    d.setDate(monday.getDate() + i);
    days.push(d.toISOString().slice(0, 10));
  }
  return days;
}

function corePaths() {
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const tomorrow = new Date(today.getTime() + 86400000);
  const from = new Date(now.getFullYear(), now.getMonth() - 6, 1);
  const to = new Date(now.getFullYear(), now.getMonth() + 12, 1);
  const month = now.getMonth() + 1;
  const year = now.getFullYear();
  const limit = feedLimitValue();
  const feedRequest = limit === 'all' ? 51 : limit;
  const week = weekRange();
  const todayIso = localIso(today);
  const tomorrowIso = localIso(tomorrow);
  const utcToday = utcIso(now);
  const isAdmin = !!session.member?.is_admin;
  return [
    '/api/lists',
    '/api/prefs/views',
    '/api/settings',
    `/api/activity?limit=${feedRequest}&offset=0`,
    '/api/activity?limit=200&offset=0',
    `/api/events?start=${utcIso(from)}&end=${utcIso(to)}`,
    `/api/events?start=${todayIso}&end=${todayIso}`,
    `/api/events?start=${tomorrowIso}&end=${tomorrowIso}`,
    `/api/events?start=${todayIso}&end=${tomorrowIso}`,
    '/api/medical/appointments',
    '/api/medical/overview',
    '/api/medical/followups',
    '/api/medical/pending',
    '/api/medical/firstaid',
    '/api/medical/diets',
    `/api/medical/vitals?member_id=${session.member?.id ?? ''}`,
    `/api/plan?start=${week[0]}&end=${week[6]}`,
    `/api/plan?start=${todayIso}&end=${todayIso}`,
    `/api/plan?start=${tomorrowIso}&end=${tomorrowIso}`,
    `/api/plan?start=${utcToday}&end=${utcToday}`,
    '/api/recipes',
    '/api/schedule?week=all',
    '/api/schedule?week=A',
    '/api/schedule?week=B',
    '/api/auth/me',
    '/api/auth/members',
    '/api/pantry',
    '/api/pantry/history',
    '/api/debts',
    '/api/debts/people',
    '/api/home',
    '/api/maintenance',
    '/api/gallery',
    '/api/gallery?limit=6',
    '/api/games',
    '/api/games/players',
    '/api/games/sessions',
    '/api/points/summary',
    '/api/points/history',
    `/api/points/history?member_id=${session.member?.id ?? ''}`,
    '/api/coupons',
    '/api/coupons/templates',
    ...(isAdmin ? ['/api/coupons/templates?include_inactive=1'] : []),
    '/api/achievements',
    '/api/challenges',
    ...(isAdmin ? ['/api/challenges?include_inactive=1'] : []),
    '/api/gifts',
    '/api/contacts',
    '/api/map',
    '/api/chat?limit=100',
    '/api/papra/documents',
    '/api/papra/status',
    `/api/budget?year=${year}&month=${month}`,
    `/api/finance/summary?year=${year}&month=${month}`,
    `/api/finance/incomes?year=${year}&month=${month}`,
    `/api/finance/year?year=${year}`,
    '/api/budget/categories',
  ];
}

/** Rellena la copia local sin bloquear la interfaz. */
export async function prefetchOffline({ force = false } = {}) {
  if (!session.token || !navigator.onLine || prefetching) return;
  if (!force && Date.now() - lastPrefetch < 5 * 60 * 1000) return;
  const run = ++prefetchRun;
  const token = session.token;
  const active = () =>
    run === prefetchRun && session.token === token && navigator.onLine;
  prefetching = true;
  try {
    const paths = corePaths();
    // Tableros: la lista y el detalle de cada tablero para abrirlo al instante.
    try {
      const boards = await api.get('/api/board/boards', { silent: true });
      if (!active()) return;
      if (Array.isArray(boards)) {
        for (const b of boards) {
          if (b?.id != null) paths.push(`/api/board/boards/${b.id}`);
        }
      }
    } catch {
      if (!active()) return;
      /* sin tableros en caché: la vista lo reintentará */
    }
    // Expediente y mediciones de cada miembro (se piden al abrir su ficha).
    try {
      const members = await api.get('/api/auth/members', { silent: true });
      if (!active()) return;
      if (Array.isArray(members)) {
        for (const m of members) {
          paths.push(
            `/api/medical/records?member_id=${m.id}`,
            `/api/medical/vitals?member_id=${m.id}`,
            `/api/medical/studies?member_id=${m.id}`
          );
        }
      }
    } catch {
      if (!active()) return;
      /* sin copia de miembros: las vistas lo reintentarán al pedirlo */
    }
    // En tandas pequeñas para no competir con las peticiones de la vista.
    for (let i = 0; i < paths.length; i += 6) {
      if (!active()) return;
      await Promise.allSettled(
        paths.slice(i, i + 6).map((p) => api.get(p, { silent: true }))
      );
    }
    if (active()) lastPrefetch = Date.now();
  } finally {
    if (run === prefetchRun) prefetching = false;
  }
}

export function resetOfflinePrefetch() {
  prefetchRun += 1;
  prefetching = false;
  lastPrefetch = 0;
}
