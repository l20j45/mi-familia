// Utilidades de la app Android (Capacitor). En web no hacen nada.

import { isNativeApp } from './server.js';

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
