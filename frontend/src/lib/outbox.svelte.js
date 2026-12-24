// Cola de peticiones que no pudieron salir por falta de red o de tiempo.
//
// Los metadatos viven en localStorage y se reenvían en orden al volver la
// conexión. Las subidas con ficheros (fotos, PDFs) guardan además sus blobs en
// IndexedDB para que sobrevivan al cierre de la app y no gasten la cuota de
// localStorage.

import { apiUrl } from './server.js';
import { tempId } from './optimistic.js';

const KEY = 'fw_outbox';
const MAX = 200;
const UPLOAD_DB = 'fw_upload_queue';
const UPLOAD_STORE = 'files';
const CHILD_UPLOAD_ACTIONS = new Set(['photo', 'photos', 'image']);

export const outbox = $state({ count: 0, notice: '' });

let dropped = null;
let flushing = false;
let outboxGen = 0;
let noticeTimer = null;
let retryTimer = null;
let uploadDbPromise = null;
let clearingUploads = Promise.resolve();

function scheduleRetry(ms = 10000) {
  if (retryTimer) return;
  retryTimer = setTimeout(() => {
    retryTimer = null;
    if (navigator.onLine) void flushOutbox();
  }, ms);
}

function notify(text, ms = 6000) {
  outbox.notice = text;
  clearTimeout(noticeTimer);
  if (ms > 0) {
    noticeTimer = setTimeout(() => {
      outbox.notice = '';
    }, ms);
  }
}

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
    return false;
  }
  outbox.count = items.length;
  return true;
}

function fileIdsOf(item) {
  if (!item || item.kind !== 'form') return [];
  return (item.entries ?? [])
    .filter((e) => e && e.type === 'file' && e.fileId)
    .map((e) => e.fileId);
}

function openUploadDb() {
  if (!uploadDbPromise) {
    uploadDbPromise = new Promise((resolve, reject) => {
      if (typeof indexedDB === 'undefined') {
        reject(new Error('IndexedDB no disponible'));
        return;
      }
      const req = indexedDB.open(UPLOAD_DB, 1);
      req.onupgradeneeded = () => {
        if (!req.result.objectStoreNames.contains(UPLOAD_STORE)) {
          req.result.createObjectStore(UPLOAD_STORE);
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
      req.onblocked = () => reject(new Error('IndexedDB bloqueada'));
    });
    uploadDbPromise.catch(() => {
      uploadDbPromise = null;
    });
  }
  return uploadDbPromise;
}

async function putUploadBlob(id, blob) {
  const db = await openUploadDb();
  await new Promise((resolve, reject) => {
    const tx = db.transaction(UPLOAD_STORE, 'readwrite');
    tx.objectStore(UPLOAD_STORE).put(blob, id);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error ?? new Error('Error guardando archivo'));
    tx.onabort = () => reject(tx.error ?? new Error('Error guardando archivo'));
  });
}

async function getUploadBlob(id) {
  try {
    const db = await openUploadDb();
    return await new Promise((resolve) => {
      const tx = db.transaction(UPLOAD_STORE, 'readonly');
      const req = tx.objectStore(UPLOAD_STORE).get(id);
      req.onsuccess = () => resolve(req.result instanceof Blob ? req.result : null);
      req.onerror = () => resolve(null);
    });
  } catch {
    return null;
  }
}

async function deleteUploadBlobs(ids) {
  if (!ids?.length) return;
  try {
    const db = await openUploadDb();
    await new Promise((resolve) => {
      const tx = db.transaction(UPLOAD_STORE, 'readwrite');
      const store = tx.objectStore(UPLOAD_STORE);
      for (const id of ids) store.delete(id);
      tx.oncomplete = () => resolve();
      tx.onerror = () => resolve();
      tx.onabort = () => resolve();
    });
  } catch {
    /* sin IndexedDB */
  }
}

async function clearUploadStore() {
  try {
    const db = await openUploadDb();
    await new Promise((resolve) => {
      const tx = db.transaction(UPLOAD_STORE, 'readwrite');
      tx.objectStore(UPLOAD_STORE).clear();
      tx.oncomplete = () => resolve();
      tx.onerror = () => resolve();
      tx.onabort = () => resolve();
    });
  } catch {
    /* sin IndexedDB */
  }
}

export function loadOutbox() {
  outbox.count = read().length;
}

/** Vacía la cola y los archivos adjuntos (al cerrar sesión no debe quedar nada). */
export function clearOutbox() {
  outboxGen += 1;
  try {
    localStorage.removeItem(KEY);
  } catch {
    /* sin almacenamiento */
  }
  clearTimeout(noticeTimer);
  clearTimeout(retryTimer);
  retryTimer = null;
  outbox.count = 0;
  outbox.notice = '';
  clearingUploads = clearingUploads.then(clearUploadStore).catch(() => {});
}

function rewriteQueuedPaths(oldId, newId) {
  const oldStr = String(oldId);
  const newStr = String(newId);
  if (!oldStr || !newStr || oldStr === newStr) return;
  const items = read();
  let changed = false;
  for (const item of items) {
    if (typeof item?.path === 'string' && item.path.includes(oldStr)) {
      item.path = item.path.split(oldStr).join(newStr);
      changed = true;
    }
  }
  if (changed) write(items);
}

export function enqueue({ method, path, body, clientId = null }) {
  const item = { method, path, body, at: Date.now() };
  if (clientId) item.clientId = clientId;
  const items = read();
  while (items.length >= MAX) {
    const old = items.shift();
    void deleteUploadBlobs(fileIdsOf(old));
  }
  items.push(item);
  write(items);
}

/** Guarda una subida multipart (con o sin archivos) para reenviarla después. */
export async function enqueueForm({ method, path, form, clientId = null }) {
  const tokenAtStart = localStorage.getItem('fw_token') ?? '';
  await clearingUploads;
  if (!tokenAtStart || localStorage.getItem('fw_token') !== tokenAtStart) {
    throw new Error('La sesión se cerró antes de guardar el archivo');
  }
  const entries = [];
  const fileIds = [];
  try {
    for (const [name, value] of form.entries()) {
      if (typeof value === 'string') {
        entries.push({ type: 'text', name, value });
      } else {
        const fileId = tempId('file');
        const blob = value instanceof Blob ? value : new Blob([value]);
        await putUploadBlob(fileId, blob);
        fileIds.push(fileId);
        entries.push({
          type: 'file',
          name,
          fileId,
          filename: value.name || 'archivo',
          mime: blob.type || '',
        });
      }
    }
  } catch {
    await deleteUploadBlobs(fileIds);
    throw new Error('No se pudo guardar el archivo para enviarlo más tarde');
  }
  const item = { kind: 'form', method, path, entries, at: Date.now() };
  if (clientId) item.clientId = clientId;
  const items = read();
  while (items.length >= MAX) {
    const old = items.shift();
    void deleteUploadBlobs(fileIdsOf(old));
  }
  items.push(item);
  if (!write(items)) {
    await deleteUploadBlobs(fileIds);
    throw new Error('No se pudo guardar el archivo para enviarlo más tarde');
  }
  if (navigator.onLine) {
    notify('El archivo se enviará en cuanto mejore la conexión.', 5000);
    scheduleRetry(4000);
  }
  return item;
}

export function uploadQueueInfo(method, path) {
  const parts = String(path).split('?')[0].split('/').filter(Boolean);
  const last = parts[parts.length - 1] ?? '';
  if ((method === 'PATCH' || method === 'PUT') && /^\d+$/.test(last)) {
    return { id: Number(last), clientId: null };
  }
  if (method === 'POST' && CHILD_UPLOAD_ACTIONS.has(last) && parts.length >= 2) {
    const parent = parts[parts.length - 2];
    if (parent && parent !== 'profile') {
      return { id: /^\d+$/.test(parent) ? Number(parent) : parent, clientId: null };
    }
  }
  const id = tempId('off');
  return { id, clientId: method === 'POST' ? id : null };
}

/** Cuando el servidor rechaza una petición encolada, la app debe recargar. */
export function onOutboxDropped(fn) {
  dropped = fn;
}

async function buildQueuedForm(item) {
  const form = new FormData();
  for (const e of item.entries ?? []) {
    if (!e || e.type === 'text') {
      form.append(e.name, e.value ?? '');
      continue;
    }
    const blob = await getUploadBlob(e.fileId);
    if (!blob) throw new Error('archivo no disponible');
    const typedBlob =
      e.mime && blob.type !== e.mime ? new Blob([blob], { type: e.mime }) : blob;
    form.append(e.name, typedBlob, e.filename || 'archivo');
  }
  return form;
}

async function sendQueued(item, token) {
  if (item.kind === 'form') {
    const form = await buildQueuedForm(item);
    return fetch(apiUrl(item.path), {
      method: item.method,
      headers: { Authorization: `Bearer ${token}` },
      body: form,
    });
  }
  return fetch(apiUrl(item.path), {
    method: item.method,
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`,
    },
    body: item.body,
  });
}

export async function flushOutbox() {
  if (flushing || !navigator.onLine) return;
  const gen = outboxGen;
  if (!read().length) {
    outbox.count = 0;
    return;
  }
  flushing = true;
  try {
    while (gen === outboxGen) {
      const items = read();
      const item = items[0];
      if (!item) break;
      const token = localStorage.getItem('fw_token') ?? '';
      let res;
      try {
        res = await sendQueued(item, token);
      } catch (err) {
        if (err?.message === 'archivo no disponible') {
          items.shift();
          write(items);
          void deleteUploadBlobs(fileIdsOf(item));
          notify('No se pudo recuperar un archivo en cola.');
          dropped?.();
          continue;
        }
        break; // sigue sin red: se reintenta en el próximo intento
      }
      if (gen !== outboxGen) break;
      if (res.status === 401) break; // sin sesión válida: no insistir
      const data = await res.json().catch(() => null);
      const papraDuplicate =
        res.status === 409 &&
        item.path === '/api/papra/documents' &&
        data &&
        (data.document || data.id);
      if (res.ok || papraDuplicate || res.status < 500) {
        items.shift();
        write(items);
        void deleteUploadBlobs(fileIdsOf(item));
        if (res.ok && item.clientId && data && data.id != null) {
          rewriteQueuedPaths(item.clientId, data.id);
        }
        if (!res.ok && !papraDuplicate) {
          const detail =
            typeof data?.detail === 'string' && data.detail ? data.detail : res.status;
          notify(`No se pudo guardar un cambio: ${detail}`);
          dropped?.();
        }
      } else {
        break; // error del servidor: se reintenta más tarde
      }
    }
  } finally {
    flushing = false;
    if (gen === outboxGen) {
      const pending = read();
      outbox.count = pending.length;
      if (pending.length && navigator.onLine) scheduleRetry(10000);
    }
  }
}

let started = false;

export function initOutbox() {
  loadOutbox();
  if (navigator.onLine) void flushOutbox();
  if (started) return;
  started = true;
  window.addEventListener('online', () => flushOutbox());
  setInterval(() => flushOutbox(), 20000);
}

