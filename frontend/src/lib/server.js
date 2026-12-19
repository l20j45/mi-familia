// Servidor configurable (app Android con Capacitor y también web).
//
// En la web normal la API vive en el mismo origen (base vacía). En la app
// Android los archivos web van empaquetados y el usuario elige al arrancar a
// qué servidor (Pi / dominio) conectar. Todas las llamadas /api pasan por
// apiUrl() y las URLs /api/... que devuelve el backend se reescriben.

import { Capacitor } from '@capacitor/core';

const SERVER_KEY = 'fw_server';

export function isNativeApp() {
  try {
    return Capacitor.isNativePlatform();
  } catch {
    return false;
  }
}

/** App de escritorio Tauri (macOS, Windows, Linux). */
export function isDesktopApp() {
  try {
    if (typeof window === 'undefined') return false;
    if ('__TAURI_INTERNALS__' in window || 'isTauri' in window) return true;
    return location.protocol === 'tauri:' || location.hostname === 'tauri.localhost';
  } catch {
    return false;
  }
}

export function getServerBase() {
  try {
    return (localStorage.getItem(SERVER_KEY) ?? '').trim().replace(/\/+$/, '');
  } catch {
    return '';
  }
}

export function clearServerBase() {
  try {
    localStorage.removeItem(SERVER_KEY);
  } catch {
    /* sin almacenamiento */
  }
}

export function normalizeServerUrl(input) {
  let raw = String(input ?? '').trim();
  if (!raw) return '';
  if (!/^https?:\/\//i.test(raw)) {
    const host = raw.split('/')[0];
    const isLocal =
      /^(localhost|127\.|192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.)/.test(host) ||
      /:\d+$/.test(host);
    raw = `${isLocal ? 'http' : 'https'}://${raw}`;
  }
  return raw.replace(/\/+$/, '');
}

export function setServerBase(url) {
  const clean = normalizeServerUrl(url);
  try {
    if (clean) localStorage.setItem(SERVER_KEY, clean);
    else localStorage.removeItem(SERVER_KEY);
  } catch {
    /* sin almacenamiento */
  }
  return clean;
}

/** Prefija una ruta /api/... con el servidor elegido. */
export function apiUrl(path) {
  if (typeof path !== 'string' || !path.startsWith('/api')) return path;
  const base = getServerBase();
  return base ? `${base}${path}` : path;
}

/** Reescribe recursivamente URLs /api/... que vienen del backend. */
export function rewriteUrls(value) {
  if (typeof value === 'string') {
    return value.startsWith('/api/') ? apiUrl(value) : value;
  }
  if (Array.isArray(value)) return value.map(rewriteUrls);
  if (value && typeof value === 'object') {
    for (const key of Object.keys(value)) value[key] = rewriteUrls(value[key]);
    return value;
  }
  return value;
}

export function serverHostLabel() {
  const base = getServerBase();
  return base || '';
}
