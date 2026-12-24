// Utilidades de la app Android (Capacitor). En web no hacen nada.

import { registerPlugin } from '@capacitor/core';
import { isNativeApp, getServerBase } from './server.js';
import { api, session } from './api.svelte.js';
import { hasLayers } from './overlay.js';
import { runViewBackHandler } from './back.js';

const NativePush = registerPlugin('NativePush');
const AppUpdater = registerPlugin('AppUpdater');
const NATIVE_PUSH_KEY = 'fw_native_push';
const PUSH_MODE_KEY = 'fw_push_mode';

export async function initNative() {
  if (!isNativeApp()) return;
  try {
    const { App } = await import('@capacitor/app');
    await App.addListener('backButton', async () => {
      // El gesto/botón atrás cierra primero modales, buscador y menú; después
      // vuelve al muro desde cualquier sección y solo sale si ya está en él.
      if (hasLayers()) {
        window.history.back();
        return;
      }
      if (runViewBackHandler()) return;
      try {
        await App.exitApp();
      } catch {
        /* sin app nativa */
      }
    });
  } catch {
    /* sin plugin nativo: comportamiento por defecto */
  }
}

/**
 * Geolocalización compatible con web y con la app Android (permisos nativos).
 * Misma firma de callbacks que navigator.geolocation.getCurrentPosition.
 */
export function getCurrentPositionCompat(success, error, options = {}) {
  if (isNativeApp()) {
    (async () => {
      try {
        const { Geolocation } = await import('@capacitor/geolocation');
        let perm = await Geolocation.checkPermissions();
        if (perm.location !== 'granted' && perm.coarseLocation !== 'granted') {
          perm = await Geolocation.requestPermissions();
        }
        if (perm.location !== 'granted' && perm.coarseLocation !== 'granted') {
          error?.({ code: 1 });
          return;
        }
        const pos = await Geolocation.getCurrentPosition({
          enableHighAccuracy: options.enableHighAccuracy ?? true,
          timeout: options.timeout ?? 10000,
          maximumAge: options.maximumAge ?? 60000,
        });
        success(pos);
      } catch (err) {
        error?.({ code: 2, message: String(err?.message ?? err) });
      }
    })();
    return;
  }
  if (typeof navigator === 'undefined' || !navigator.geolocation) {
    error?.({ code: 2 });
    return;
  }
  navigator.geolocation.getCurrentPosition(success, error, options);
}

// ---------- Enrutado desde avisos (mifamilia://open/<pantalla>) ----------

function routeFromUrl(url) {
  const m = /^mifamilia:\/\/open\/([a-z]+)/i.exec(String(url ?? ''));
  return m ? m[1].toLowerCase() : '';
}

/** Llama a onRoute con la pantalla indicada por un aviso tocado (en frío o en caliente). */
export async function initNativeRouting(onRoute) {
  if (!isNativeApp()) return;
  try {
    const { App } = await import('@capacitor/app');
    App.addListener('appUrlOpen', (event) => {
      const route = routeFromUrl(event?.url);
      if (route) onRoute(route);
    });
    const launch = await App.getLaunchUrl();
    const route = routeFromUrl(launch?.url);
    if (route) onRoute(route);
  } catch {
    /* sin plugin nativo */
  }
}

// ---------- Notificaciones nativas ----------
// Dos modos:
//   'fcm'  → Firebase Cloud Messaging (sin servicio propio; requiere google-services.json)
//   'self' → servicio en primer plano dentro de la app conectado al WebSocket
//            del servidor familiar (sin Firebase ni apps extra).

export function getNativePushMode() {
  try {
    const mode = localStorage.getItem(PUSH_MODE_KEY);
    if (mode === 'fcm' || mode === 'self') return mode;
    if (localStorage.getItem(NATIVE_PUSH_KEY) === '1') return 'self';
    return '';
  } catch {
    return '';
  }
}

export function nativePushEnabled() {
  return getNativePushMode() === 'self';
}

function setNativePushMode(mode) {
  try {
    if (mode) localStorage.setItem(PUSH_MODE_KEY, mode);
    else localStorage.removeItem(PUSH_MODE_KEY);
    localStorage.setItem(NATIVE_PUSH_KEY, mode === 'self' ? '1' : '0');
  } catch {
    /* sin almacenamiento */
  }
}

async function registerFcmToken() {
  const res = await NativePush.getFcmToken();
  const token = res?.token;
  if (!token) throw new Error('Firebase no devolvió un token para este dispositivo.');
  const reg = await api.post('/api/push/fcm/register', { token });
  return { token, fcmConfigured: !!reg?.fcm_configured };
}

export async function syncNativePush() {
  if (!isNativeApp()) return { enabled: false };
  const mode = getNativePushMode();
  if (mode === 'fcm') {
    if (!session.token || !session.member) return { enabled: false };
    try {
      const info = await registerFcmToken();
      try {
        await NativePush.stop();
      } catch {
        /* servicio propio no estaba activo */
      }
      return { enabled: true, mode: 'fcm', ...info };
    } catch (err) {
      return { enabled: false, mode: 'fcm', error: err?.message ?? String(err) };
    }
  }
  if (mode === 'self') {
    if (!session.token || !session.member) {
      try {
        await NativePush.stop();
      } catch {
        /* plugin no disponible */
      }
      return { enabled: false };
    }
    const base = getServerBase();
    if (!base) return { enabled: false, error: 'Elige primero el servidor en Ajustes.' };
    try {
      const res = await NativePush.start({
        serverUrl: base,
        token: session.token,
        memberId: session.member.id,
      });
      return { ...res, mode: 'self' };
    } catch (err) {
      return { enabled: false, mode: 'self', error: err?.message ?? String(err) };
    }
  }
  return { enabled: false };
}

export async function enableFirebasePush() {
  const info = await registerFcmToken();
  setNativePushMode('fcm');
  try {
    await NativePush.stop();
  } catch {
    /* sin servicio propio */
  }
  return { enabled: true, mode: 'fcm', ...info };
}

export async function enableSelfHostedPush() {
  setNativePushMode('self');
  return syncNativePush();
}

export async function disableNativePush() {
  const mode = getNativePushMode();
  if (mode === 'fcm' && isNativeApp()) {
    try {
      const res = await NativePush.getFcmToken();
      const token = res?.token;
      if (token) {
        await api.del(`/api/push/fcm/register?token=${encodeURIComponent(token)}`);
      }
    } catch {
      /* sin configuración de Firebase: igual se limpia localmente */
    }
  }
  setNativePushMode('');
  if (isNativeApp()) {
    try {
      await NativePush.stop();
    } catch {
      /* plugin no disponible */
    }
  }
}

export async function nativePushStatus() {
  if (!isNativeApp()) return null;
  try {
    return await NativePush.status();
  } catch {
    return null;
  }
}

// ---------- Actualizaciones de la APK ----------

export async function getNativeAppInfo() {
  if (!isNativeApp()) return null;
  try {
    const { App } = await import('@capacitor/app');
    const info = await App.getInfo();
    return {
      version: String(info?.version ?? ''),
      build: Number(info?.build) || 0,
    };
  } catch {
    return null;
  }
}

export async function checkNativeUpdate() {
  if (!isNativeApp()) return null;
  const current = await getNativeAppInfo();
  let meta;
  try {
    meta = await api.get('/api/app/version');
  } catch (err) {
    throw new Error(
      err?.message === 'No hay actualización publicada en el servidor'
        ? 'No hay actualización publicada en el servidor.'
        : err?.message ?? String(err)
    );
  }
  const latestCode = Number(meta?.versionCode) || 0;
  return {
    current,
    latest: meta,
    available: latestCode > (current?.build ?? 0) && !!meta?.apkAvailable,
  };
}

export async function installNativeUpdate(meta) {
  if (!isNativeApp()) throw new Error('Solo disponible en la app Android');
  if (!meta?.downloadUrl) throw new Error('El servidor no indicó dónde descargar la actualización.');
  let url = String(meta.downloadUrl);
  if (!/^https?:\/\//i.test(url)) {
    const base = getServerBase();
    url = base ? `${base}${url.startsWith('/') ? '' : '/'}${url}` : url;
  }
  if (!meta?.sha256) throw new Error('El servidor no publicó la huella de la actualización.');
  return await AppUpdater.downloadAndInstall({ url, sha256: meta.sha256 });
}
