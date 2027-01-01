// Secciones del menú que cada miembro decide ocultar o mostrar.
// La preferencia vive en el servidor, así se comparte entre sus dispositivos.
import { api } from './api.svelte.js';

export const VIEW_GROUPS = [
  {
    label: 'Principal',
    items: [{ key: 'board', label: 'Tablero' }],
  },
  {
    label: 'Día a día',
    items: [
      { key: 'calendar', label: 'Calendario' },
      { key: 'schedule', label: 'Horario' },
      { key: 'lists', label: 'Listas' },
      { key: 'meals', label: 'Comidas' },
      { key: 'chat', label: 'Chat' },
      { key: 'gallery', label: 'Fotos' },
    ],
  },
  { label: 'Ocio', items: [{ key: 'games', label: 'Juegos' }] },
  {
    label: 'Finanzas',
    items: [
      { key: 'budget', label: 'Gastos' },
      { key: 'debts', label: 'Deudas' },
    ],
  },
  {
    label: 'Hogar',
    items: [
      { key: 'pantry', label: 'Despensa' },
      { key: 'casa', label: 'Casa' },
      { key: 'maintenance', label: 'Mantenimiento' },
    ],
  },
  {
    label: 'Salud',
    items: [
      { key: 'salud', label: 'Salud' },
      { key: 'seguimiento', label: 'Seguimiento' },
      { key: 'botiquin', label: 'Botiquín' },
    ],
  },
  {
    label: 'Más',
    items: [
      { key: 'points', label: 'Puntos' },
      { key: 'documents', label: 'Documentos' },
      { key: 'contacts', label: 'Contactos' },
      { key: 'family', label: 'Familia' },
      { key: 'map', label: 'Mapa' },
      { key: 'kiosk', label: 'Kiosco' },
      { key: 'ayudas', label: 'Ayudas' },
      { key: 'changelog', label: 'Novedades' },
    ],
  },
];

export const viewPrefs = $state({ hidden: [], loaded: false });

let loadSeq = 0;

export async function loadViewPrefs() {
  const seq = ++loadSeq;
  try {
    const data = await api.get('/api/prefs/views', { silent: true });
    if (seq === loadSeq) {
      viewPrefs.hidden = Array.isArray(data?.hidden) ? data.hidden.filter((x) => typeof x === 'string') : [];
    }
  } catch {
    /* sin red y sin copia local: se mantiene lo que hubiera */
  } finally {
    if (seq === loadSeq) viewPrefs.loaded = true;
  }
}

export function resetViewPrefs() {
  loadSeq += 1;
  viewPrefs.hidden = [];
  viewPrefs.loaded = false;
}

export function isViewHidden(view) {
  return viewPrefs.hidden.includes(view);
}

export function applyViewUpdate(payload) {
  if (Array.isArray(payload?.hidden_views)) {
    viewPrefs.hidden = payload.hidden_views.filter((x) => typeof x === 'string');
  }
}

export async function setViewHidden(view, hidden) {
  const before = viewPrefs.hidden;
  viewPrefs.hidden = hidden
    ? [...new Set([...before, view])]
    : before.filter((v) => v !== view);
  try {
    const data = await api.put('/api/prefs/views', { view, hidden });
    if (Array.isArray(data?.hidden)) viewPrefs.hidden = data.hidden;
    viewPrefs.loaded = true;
  } catch (err) {
    viewPrefs.hidden = before;
    throw err;
  }
}

export function showAllViews() {
  return Promise.all(
    [...viewPrefs.hidden].map((view) => setViewHidden(view, false))
  );
}
