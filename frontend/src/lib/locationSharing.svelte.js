// Compartición periódica de ubicación mientras la app está abierta.
// El intervalo y si está activa se recuerdan en el dispositivo.

import { getCurrentPositionCompat } from './native.js';
import { api, session } from './api.svelte.js';
import { isNativeApp } from './server.js';

const INTERVAL_KEY = 'fw_map_interval_min';
const ENABLED_KEY = 'fw_map_periodic';
export const DEFAULT_INTERVAL = 5;
export const MIN_INTERVAL = 1;
export const MAX_INTERVAL = 1440;

export function clampInterval(value) {
  const n = Math.round(Number(value));
  if (!Number.isFinite(n) || n < MIN_INTERVAL) return DEFAULT_INTERVAL;
  return Math.min(MAX_INTERVAL, n);
}

function readInterval() {
  try {
    return clampInterval(localStorage.getItem(INTERVAL_KEY) ?? DEFAULT_INTERVAL);
  } catch {
    return DEFAULT_INTERVAL;
  }
}

function readEnabled() {
  try {
    return localStorage.getItem(ENABLED_KEY) === '1';
  } catch {
    return false;
  }
}

export function locationErrorMessage(err) {
  if (err?.code === 1) {
    return 'Permiso de ubicación denegado. Actívalo en los ajustes del navegador o de la app.';
  }
  if (err?.code === 3) {
    return 'No se pudo obtener la ubicación a tiempo. Inténtalo de nuevo.';
  }
  if (err?.code === 2) {
    const detail = err?.message && !/^\d+$/.test(String(err.message)) ? String(err.message) : '';
    return detail ? `No se pudo obtener la ubicación: ${detail}` : 'No se pudo obtener la ubicación.';
  }
  return 'No se pudo obtener la ubicación.';
}

class LocationSharing {
  interval = $state(readInterval());
  enabled = $state(false);
  busy = $state(false);
  error = $state('');
  lastSharedAt = $state(0);
  nextAt = $state(0);
  #timer = null;

  get supported() {
    return isNativeApp() || (typeof navigator !== 'undefined' && !!navigator.geolocation);
  }

  setInterval(minutes) {
    const value = clampInterval(minutes);
    this.interval = value;
    try {
      localStorage.setItem(INTERVAL_KEY, String(value));
    } catch {
      /* sin almacenamiento */
    }
    if (this.enabled) this.schedule();
    return value;
  }

  #clearTimer() {
    if (this.#timer !== null) {
      clearTimeout(this.#timer);
      this.#timer = null;
    }
  }

  schedule() {
    this.#clearTimer();
    if (!this.enabled || !session.token) {
      this.nextAt = 0;
      return;
    }
    const ms = this.interval * 60_000;
    this.nextAt = Date.now() + ms;
    this.#timer = setTimeout(() => {
      this.#tick();
    }, ms);
  }

  async #tick() {
    if (!this.enabled) return;
    if (!session.token) {
      this.pause();
      return;
    }
    try {
      await this.share({ notify: false });
    } catch {
      /* el motivo queda en this.error; se reintenta en el siguiente ciclo */
    }
    if (this.enabled) this.schedule();
  }

  share({ notify = true, label = '' } = {}) {
    if (this.busy) return Promise.resolve(null);
    if (!this.supported) {
      this.error = 'Este navegador no permite geolocalización.';
      return Promise.reject(new Error(this.error));
    }
    const token = session.token;
    this.busy = true;
    this.error = '';
    return new Promise((resolve, reject) => {
      getCurrentPositionCompat(
        async (pos) => {
          try {
            if (!session.token || session.token !== token) {
              resolve(null);
              return;
            }
            const lat = pos.coords.latitude;
            const lng = pos.coords.longitude;
            const saved = await api.post('/api/map/me', { lat, lng, label, notify });
            this.lastSharedAt = Date.now();
            resolve(saved);
          } catch (err) {
            this.error = err?.message ?? String(err);
            reject(err);
          } finally {
            this.busy = false;
          }
        },
        (err) => {
          this.busy = false;
          this.error = locationErrorMessage(err);
          reject(new Error(this.error));
        },
        { enableHighAccuracy: true, timeout: 10000, maximumAge: 30000 }
      );
    });
  }

  async start() {
    if (this.enabled) return;
    this.error = '';
    this.enabled = true;
    try {
      localStorage.setItem(ENABLED_KEY, '1');
    } catch {
      /* sin almacenamiento */
    }
    try {
      const saved = await this.share({ notify: true });
      if (this.enabled) this.schedule();
      return saved;
    } catch (err) {
      this.stopPeriodic();
      throw err;
    }
  }

  stopPeriodic() {
    this.enabled = false;
    this.#clearTimer();
    this.nextAt = 0;
    try {
      localStorage.removeItem(ENABLED_KEY);
    } catch {
      /* sin almacenamiento */
    }
  }

  async stopSharing() {
    this.stopPeriodic();
    this.error = '';
    await api.del('/api/map/me');
  }

  pause() {
    this.enabled = false;
    this.#clearTimer();
    this.nextAt = 0;
  }

  async resume() {
    if (!session.token || !readEnabled()) return;
    this.enabled = true;
    const elapsed = Date.now() - this.lastSharedAt;
    if (!this.lastSharedAt || elapsed >= this.interval * 60_000) {
      try {
        await this.share({ notify: false });
      } catch {
        /* se reintenta en el siguiente ciclo */
      }
    }
    if (this.enabled && session.token) this.schedule();
  }

  onVisible() {
    if (!this.enabled || !session.token) return;
    if (!this.lastSharedAt || Date.now() - this.lastSharedAt >= this.interval * 60_000) {
      this.#clearTimer();
      this.#tick();
    }
  }
}

export const locationSharing = new LocationSharing();

let visibilityBound = false;
export function bindLocationSharingVisibility() {
  if (visibilityBound || typeof document === 'undefined') return;
  visibilityBound = true;
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') locationSharing.onVisible();
  });
}
