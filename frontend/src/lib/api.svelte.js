// Tiny API client + auth state shared across the app.

import { enqueue, enqueueForm, uploadQueueInfo, clearOutbox } from "./outbox.svelte.js";
import { cacheGet, cacheSet, cacheClear } from "./localdb.js";
import { tempId } from "./optimistic.js";
import { apiUrl, rewriteUrls, isNativeApp, isDesktopApp } from "./server.js";

const TOKEN_KEY = "fw_token";
const MEMBER_KEY = "fw_member";

/** Las fotos de citas exigen sesión: un <img> no envía cabeceras, así que va el token en la URL. */
export function mediaUrl(url) {
  if (!url || !session.token) return url;
  // Las fotos médicas y de seguimiento van con token; el resto de /api/media es público.
  if (
    !url.includes('/api/medical/photos/') &&
    !url.includes('/api/medical/followup-photos/') &&
    !url.includes('/api/medical/diet-files/')
  )
    return url;
  return `${url}${url.includes('?') ? '&' : '?'}token=${encodeURIComponent(session.token)}`;
}

export const session = $state({
  token: localStorage.getItem(TOKEN_KEY) ?? "",
  member: JSON.parse(localStorage.getItem(MEMBER_KEY) ?? "null"),
});

export function saveSession(token, member) {
  session.token = token;
  session.member = member;
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(MEMBER_KEY, JSON.stringify(member));
}

export function clearSession() {
  session.token = "";
  session.member = null;
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(MEMBER_KEY);
  // Al cerrar sesión se deja de compartir la ubicación automáticamente.
  localStorage.removeItem("fw_map_periodic");
  // La copia local y la cola pueden contener datos privados: se borran al salir.
  clearOutbox();
  void cacheClear();
}

// Refresh the logged-in member's own data (profile edits) in storage.
export function updateSessionMember(m) {
  session.member = m;
  localStorage.setItem(MEMBER_KEY, JSON.stringify(m));
}

// Family-wide configuration (name, currency, theme).
export const settings = $state({
  family_name: "Mi Familia",
  currency: "$",
  theme: "dark",
  allow_registration: false,
  reminder_days: 7,
  list_archive_days: 7,
});

export async function loadSettings() {
  try {
    const data = await request("/api/settings");
    settings.family_name = data.family_name;
    settings.currency = data.currency;
    settings.theme = data.theme;
    settings.allow_registration = data.allow_registration ?? false;
    settings.reminder_days = data.reminder_days ?? 7;
    settings.list_archive_days = data.list_archive_days ?? 7;
  } catch { /* not logged in yet */ }
}

// Format an amount with the configured currency symbol.
// Prefix for peso-style symbols, suffix for €-style ones.
export function money(amount) {
  const n = Number(amount).toFixed(2).replace(".", ",");
  return settings.currency === "$" || settings.currency.endsWith("$") || settings.currency === "S/"
    ? `${settings.currency}${n}`
    : `${n} ${settings.currency}`;
}

// Cualquier acción que falle avisa también con un toast global (App.svelte
// escucha 'fw:error'); así nunca "no pasa nada" sin explicación.
function reportError(message) {
  try {
    window.dispatchEvent(new CustomEvent("fw:error", { detail: message }));
  } catch {
    /* entorno sin window */
  }
}

function errorFromResponse(res, body) {
  if (typeof body?.detail === "string" && body.detail) return body.detail;
  if (res.status === 413) return "El archivo es demasiado grande";
  return `Error ${res.status}`;
}

function isOfflineResponse(res) {
  return res.status === 503 && res.headers.get("X-FW-Offline") === "1";
}

// Nunca se guardan en la copia local los tokens ni la lista de sesiones.
function shouldCache(path) {
  return (
    !path.startsWith("/api/auth/sessions") &&
    !path.startsWith("/api/calendar/token")
  );
}

// Id numérico de la última parte de la ruta (para conservar el id al encolar
// un PATCH/PUT/DELETE de un registro existente).
function lastIdFromPath(path) {
  const parts = String(path).split("?")[0].split("/").filter(Boolean);
  for (let i = parts.length - 1; i >= 0; i--) {
    if (/^\d+$/.test(parts[i])) return Number(parts[i]);
    if (String(parts[i]).startsWith("tmp-")) return parts[i];
  }
  return null;
}

async function offlineRead(path, silent = false) {
  const cached = await cacheGet(path);
  if (cached !== undefined) return rewriteUrls(cached);
  if (!silent) reportError("Sin conexión y sin copia local de estos datos");
  throw new Error("Sin conexión con el servidor");
}

async function request(path, options = {}) {
  const method = (options.method ?? "GET").toUpperCase();
  const { silent = false, ...fetchOptions } = options;
  const headers = { "Content-Type": "application/json", ...options.headers };
  if (session.token) headers.Authorization = `Bearer ${session.token}`;

  if (method === "GET") {
    const tokenAtStart = session.token;
    let res;
    try {
      res = await fetch(apiUrl(path), { ...fetchOptions, headers });
    } catch (err) {
      // Sin red: se sirve la copia local de la última respuesta.
      return offlineRead(path, silent);
    }
    if (isOfflineResponse(res)) return offlineRead(path, silent);
    if (res.status === 401) {
      clearSession();
      throw new Error("Sesión expirada");
    }
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      throw new Error(errorFromResponse(res, body));
    }
    const data = rewriteUrls(await res.json());
    // Guarda la copia local en segundo plano para no frenar la interfaz,
    // salvo que la sesión haya cambiado mientras llegaba la respuesta.
    if (shouldCache(path) && session.token === tokenAtStart) void cacheSet(path, data);
    return data;
  }

  let res;
  try {
    res = await fetch(apiUrl(path), { ...fetchOptions, headers });
  } catch (err) {
    // Sin red: las escrituras JSON se guardan y se reenvían al volver.
    const queueable =
      typeof options.body === "string" &&
      !path.startsWith("/api/auth/");
    if (!queueable) {
      reportError("No se logró: sin conexión con el servidor");
      throw err;
    }
    let body = {};
    try {
      body = JSON.parse(options.body);
    } catch {
      /* cuerpo no JSON */
    }
    const clientId = method === "POST" ? tempId("off") : null;
    enqueue({ method, path, body: options.body, clientId });
    if (method === "DELETE") return { ok: true, queued: true };
    if (clientId) return { ...body, id: clientId, queued: true };
    const existingId = lastIdFromPath(path);
    return {
      ...body,
      ...(existingId != null ? { id: existingId } : {}),
      queued: true,
    };
  }
  if (res.status === 401) {
    clearSession();
    throw new Error("Sesión expirada");
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const message = errorFromResponse(res, body);
    reportError(`No se logró: ${message}`);
    throw new Error(message);
  }
  return rewriteUrls(await res.json());
}

// Un 502/503/504 del backend con detalle JSON es un fallo real del servicio
// (p. ej. Papra no responde), no falta de red: hay que avisarlo, no encolarlo.
async function isApiErrorResponse(res) {
  if (!(res.headers.get("content-type") ?? "").includes("application/json")) return false;
  try {
    const body = await res.clone().json();
    return typeof body?.detail === "string" && body.detail.length > 0;
  } catch {
    return false;
  }
}

function sendFormXhr(method, path, form, opts, queue) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    let done = false;
    xhr.open(method, apiUrl(path));
    if (session.token) xhr.setRequestHeader("Authorization", `Bearer ${session.token}`);
    xhr.timeout = 120000;
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && e.total) {
        opts.onProgress?.(Math.min(1, e.loaded / e.total));
      }
    };
    xhr.upload.onload = () => opts.onProgress?.(1);
    xhr.onerror = () => {
      if (done) return;
      done = true;
      queue().then(resolve, reject);
    };
    xhr.ontimeout = () => {
      if (done) return;
      done = true;
      queue().then(resolve, reject);
    };
    xhr.onabort = () => {
      if (done) return;
      done = true;
      queue().then(resolve, reject);
    };
    xhr.onload = async () => {
      if (done) return;
      done = true;
      const status = xhr.status;
      if (status === 0) {
        try {
          resolve(await queue());
        } catch (err) {
          reject(err);
        }
        return;
      }
      let body = null;
      try {
        body = xhr.responseText ? JSON.parse(xhr.responseText) : null;
      } catch {
        body = null;
      }
      const offlineHeader = xhr.getResponseHeader("X-FW-Offline") === "1";
      const isApiError = typeof body?.detail === "string" && body.detail.length > 0;
      if ((status === 503 && offlineHeader) || ([502, 503, 504].includes(status) && !isApiError)) {
        try {
          resolve(await queue());
        } catch (err) {
          reject(err);
        }
        return;
      }
      if (status === 401) {
        clearSession();
        reject(new Error("Sesión expirada"));
        return;
      }
      if (status < 200 || status >= 300) {
        const message = errorFromResponse({ status }, body ?? {});
        if (!opts.silent) reportError(`No se logró: ${message}`);
        reject(Object.assign(new Error(message), { status, data: body ?? {} }));
        return;
      }
      resolve(rewriteUrls(body ?? {}));
    };
    xhr.send(form);
  });
}

async function sendForm(method, path, form, opts = {}) {
  // Sin red o con una subida que no termina: el archivo (foto, PDF…) queda
  // guardado en IndexedDB y se reenvía en orden al volver la conexión.
  const queue = async () => {
    try {
      const info = uploadQueueInfo(method, path);
      await enqueueForm({ method, path, form, clientId: info.clientId });
      return { id: info.id, queued: true };
    } catch (err) {
      reportError(
        `No se logró: ${err?.message || "no se pudo guardar el archivo para enviarlo después"}`
      );
      throw new Error(err?.message || "Sin conexión con el servidor");
    }
  };
  if (opts.onProgress) return sendFormXhr(method, path, form, opts, queue);
  const controller =
    typeof AbortController !== "undefined" ? new AbortController() : null;
  const timer = controller
    ? setTimeout(() => controller.abort(), 120000)
    : null;
  let res;
  try {
    res = await fetch(apiUrl(path), {
      method,
      headers: { Authorization: `Bearer ${session.token}` },
      body: form,
      ...(controller ? { signal: controller.signal } : {}),
    });
  } catch {
    if (timer) clearTimeout(timer);
    return queue();
  }
  if (timer) clearTimeout(timer);
  if (isOfflineResponse(res)) return queue();
  if ([502, 503, 504].includes(res.status)) {
    if (!(await isApiErrorResponse(res))) return queue();
  }
  if (res.status === 401) {
    clearSession();
    throw new Error("Sesión expirada");
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const message = errorFromResponse(res, body);
    if (!opts.silent) reportError(`No se logró: ${message}`);
    throw Object.assign(new Error(message), { status: res.status, data: body });
  }
  return rewriteUrls(await res.json());
}

export const api = {
  get: (path, opts = {}) => request(path, { ...opts, method: "GET" }),
  post: (path, body) => request(path, { method: "POST", body: JSON.stringify(body) }),
  put: (path, body) => request(path, { method: "PUT", body: JSON.stringify(body) }),
  patch: (path, body) => request(path, { method: "PATCH", body: JSON.stringify(body) }),
  del: (path) => request(path, { method: "DELETE" }),

  // Multipart upload (photos, documents); se encola si falla la red o tarda.
  async postForm(path, form, opts = {}) {
    return sendForm('POST', path, form, opts);
  },

  async patchForm(path, form, opts = {}) {
    return sendForm('PATCH', path, form, opts);
  },

  // Descarga autenticada (PDF, exporter…). Devuelve el nombre del archivo.
  async download(path, fallbackName = 'descarga') {
    let res;
    try {
      res = await fetch(apiUrl(path), {
        headers: session.token ? { Authorization: `Bearer ${session.token}` } : {},
      });
    } catch {
      reportError('No se logró: sin conexión con el servidor');
      throw new Error('Sin conexión con el servidor');
    }
    if (res.status === 401) {
      clearSession();
      throw new Error('Sesión expirada');
    }
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      const message = errorFromResponse(res, body);
      reportError(`No se logró: ${message}`);
      throw new Error(message);
    }
    const blob = await res.blob();
    const disposition = res.headers.get('Content-Disposition') ?? '';
    const match = /filename="?([^";]+)"?/i.exec(disposition);
    const name = match ? decodeURIComponent(match[1]) : fallbackName;
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = name;
    a.click();
    URL.revokeObjectURL(url);
    return name;
  },

  async login(username, password) {
    const form = new URLSearchParams({ username, password });
    const res = await fetch(apiUrl("/api/auth/token"), {
      method: "POST",
      headers: {
        "Content-Type": "application/x-www-form-urlencoded",
        "X-Device-Name": deviceLabel(),
      },
      body: form,
    });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      throw new Error(body.detail ?? "Credenciales incorrectas");
    }
    const data = rewriteUrls(await res.json());
    saveSession(data.access_token, data.member);
    return data.member;
  },

  // Cierra la sesión actual en el servidor (si hay red) y borra la local.
  async logout() {
    try {
      if (session.token) {
        await fetch(apiUrl("/api/auth/logout"), {
          method: "POST",
          headers: { Authorization: `Bearer ${session.token}` },
        });
      }
    } catch {
      /* sin conexión: se cierra igualmente en este dispositivo */
    }
    clearSession();
  },
};

// Etiqueta legible del dispositivo para la lista de sesiones (solo ASCII).
function deviceLabel() {
  if (isNativeApp()) return "App Android";
  if (isDesktopApp()) return "App de escritorio";
  const ua = typeof navigator !== 'undefined' ? navigator.userAgent : '';
  const browser = /Edg\//.test(ua)
    ? 'Edge'
    : /Firefox\//.test(ua)
      ? 'Firefox'
      : /Chrome\//.test(ua)
        ? 'Chrome'
        : /Safari\//.test(ua)
          ? 'Safari'
          : 'Navegador';
  const system = /Android/i.test(ua)
    ? 'Android'
    : /iPhone|iPod/i.test(ua)
      ? 'iPhone'
      : /iPad/i.test(ua)
        ? 'iPad'
        : /Mac/i.test(ua)
          ? 'macOS'
          : /Windows/i.test(ua)
            ? 'Windows'
            : /Linux/i.test(ua)
              ? 'Linux'
              : '';
  return [browser, system].filter(Boolean).join(' / ') || 'Este dispositivo';
}
