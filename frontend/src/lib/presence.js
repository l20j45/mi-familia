// Latido de "pantalla actual": el servidor no manda un aviso de una sección
// que la familia ya está viendo (el cambio aparece en vivo).

import { api, session } from './api.svelte.js';

const AREA_BY_VIEW = {
  chat: 'chat',
  lists: 'lists',
  points: 'points',
  budget: 'budget',
  calendar: 'calendar',
  gallery: 'gallery',
  casa: 'casa',
  salud: 'salud',
  seguimiento: 'salud',
  map: 'map',
};

export function presenceArea(view) {
  return AREA_BY_VIEW[view] ?? '';
}

export function sendPresence(area) {
  if (!session.token) return;
  if (typeof navigator !== 'undefined' && navigator.onLine === false) return;
  api.post('/api/push/presence', { area }).catch(() => {});
}
