// Utilidades de la app Android (Capacitor). En web no hacen nada.

import { registerPlugin } from '@capacitor/core';
import { isNativeApp, getServerBase } from './server.js';
import { session } from './api.svelte.js';

const NativePush = registerPlugin('NativePush');
const NATIVE_PUSH_KEY = 'fw_native_push';

export async function initNative() {
  if (!isNativeApp()) return;
  try {
    const { App } = await import('@capacitor/app');
    await App.addListener('backButton', ({ canGoBack }) => {
      // El botón atrás cierra modales/capas (historial) antes de salir.
      if (canGoBack || window.history.length > 1) {
        window.history.back();
      } else {
        App.exitApp();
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

// ---------- Notificaciones nativas sin Firebase ----------
// Servicio en primer plano dentro de la propia app conectado al WebSocket del
// servidor familiar (el backend manda eventos "notify").

export function nativePushEnabled() {
  try {
    return localStorage.getItem(NATIVE_PUSH_KEY) === '1';
  } catch {
    return false;
  }
}

export async function syncNativePush() {
  if (!isNativeApp()) return { enabled: false };
  if (!nativePushEnabled() || !session.token || !session.member) {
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
    return await NativePush.start({
      serverUrl: base,
      token: session.token,
      memberId: session.member.id,
    });
  } catch (err) {
    return { enabled: false, error: err?.message ?? String(err) };
  }
}

export async function enableNativePush() {
  try {
    localStorage.setItem(NATIVE_PUSH_KEY, '1');
  } catch {
    /* sin almacenamiento */
  }
  return syncNativePush();
}

export async function disableNativePush() {
  try {
    localStorage.setItem(NATIVE_PUSH_KEY, '0');
  } catch {
    /* sin almacenamiento */
  }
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
