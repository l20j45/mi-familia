// Cola de peticiones que no pudieron salir por falta de red.
//
// Se guardan en localStorage y se reenvían en orden al volver la conexión.
// Solo se encolan escrituras JSON (las subidas con ficheros no se pueden
// guardar en localStorage y fallan como siempre).

import { apiUrl } from './server.js';

const KEY = 'fw_outbox';
const MAX = 200;

export const outbox = $state({ count: 0, notice: '' });

let dropped = null;
let flushing = false;

function read() {
  try {
    const raw = localStorage.getItem(KEY);
    const items = raw ? JSON.parse(raw) : [];
    return Array.isArray(items) ? items : [];
  } catch {
    return [];
  }
}

function write(items) {
  try {
    localStorage.setItem(KEY, JSON.stringify(items));
  } catch {
    /* sin espacio: se pierde la cola, pero la app sigue */
  }
  outbox.count = items.length;
}

export function loadOutbox() {
  outbox.count = read().length;
}

/** Vacía la cola (al cerrar sesión no debe quedar nada de otro miembro). */
export function clearOutbox() {
  try {
    localStorage.removeItem(KEY);
  } catch {
    /* sin almacenamiento */
  }
  outbox.count = 0;
  outbox.notice = '';
}

export function enqueue({ method, path, body }) {
  const items = read();
  if (items.length >= MAX) items.shift();
  items.push({ method, path, body, at: Date.now() });
  write(items);
}

/** Cuando el servidor rechaza una petición encolada, la app debe recargar. */
export function onOutboxDropped(fn) {
  dropped = fn;
}

export async function flushOutbox() {
  if (flushing || !navigator.onLine) return;
  if (!read().length) {
    outbox.count = 0;
    return;
  }
  flushing = true;
  try {
    while (true) {
      const items = read();
      const item = items[0];
      if (!item) break;

      let res;
      try {
        res = await fetch(apiUrl(item.path), {
          method: item.method,
          headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${localStorage.getItem('fw_token') ?? ''}`,
          },
          body: item.body,
        });
      } catch {
        break; // sigue sin red: se reintenta en el próximo intento
      }

      if (res.status === 401) break; // sin sesión válida: no insistir

      if (res.ok || res.status < 500) {
        items.shift();
        write(items);
        if (!res.ok) {
          const body = await res.json().catch(() => ({}));
          outbox.notice = `No se pudo guardar un cambio: ${body.detail ?? res.status}`;
          dropped?.();
          setTimeout(() => (outbox.notice = ''), 6000);
        }
      } else {
        break; // error del servidor: se reintenta más tarde
      }
    }
  } finally {
    flushing = false;
  }
}

let started = false;

export function initOutbox() {
  loadOutbox();
  if (started) return;
  started = true;
  window.addEventListener('online', () => flushOutbox());
  setInterval(() => flushOutbox(), 20000);
}
