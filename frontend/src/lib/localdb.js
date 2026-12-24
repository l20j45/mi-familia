// Copia local de los datos para uso sin conexión.
//
// Es una base SQLite embebida (sql.js / WebAssembly) guardada como blob en
// IndexedDB: las respuestas GET se escriben aquí y se sirven cuando no hay
// red. Los cambios que no salen se encolan en outbox.svelte.js.
import initSqlJs from 'sql.js';
import wasmUrl from 'sql.js/dist/sql-wasm.wasm?url';

const IDB_NAME = 'fw_localdb';
const IDB_STORE = 'kv';
const IDB_KEY = 'sqlite';
const SCHEMA =
  'CREATE TABLE IF NOT EXISTS cache (path TEXT PRIMARY KEY, body TEXT NOT NULL, updated_at TEXT NOT NULL)';

let sqlPromise = null;
let db = null;
let memory = new Map();
let generation = 0;
let persistTimer = null;
let persistChain = Promise.resolve();
let clearing = Promise.resolve();
let idbPromise = null;

function openIdb() {
  if (!idbPromise) {
    idbPromise = new Promise((resolve, reject) => {
      if (typeof indexedDB === 'undefined') {
        reject(new Error('IndexedDB no disponible'));
        return;
      }
      const req = indexedDB.open(IDB_NAME, 1);
      req.onupgradeneeded = () => {
        if (!req.result.objectStoreNames.contains(IDB_STORE)) {
          req.result.createObjectStore(IDB_STORE);
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
      req.onblocked = () => reject(new Error('IndexedDB bloqueada'));
    });
    idbPromise.catch(() => {
      idbPromise = null;
    });
  }
  return idbPromise;
}

async function readBlob() {
  try {
    const idb = await openIdb();
    return await new Promise((resolve) => {
      const tx = idb.transaction(IDB_STORE, 'readonly');
      const req = tx.objectStore(IDB_STORE).get(IDB_KEY);
      req.onsuccess = () => resolve(req.result instanceof Uint8Array ? req.result : null);
      req.onerror = () => resolve(null);
    });
  } catch {
    return null;
  }
}

async function writeBlob(bytes) {
  try {
    const idb = await openIdb();
    await new Promise((resolve, reject) => {
      const tx = idb.transaction(IDB_STORE, 'readwrite');
      tx.objectStore(IDB_STORE).put(bytes, IDB_KEY);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
      tx.onabort = () => reject(tx.error);
    });
  } catch {
    /* sin IndexedDB: la copia vive solo en memoria mientras la pestaña sigue abierta */
  }
}

async function deleteBlob() {
  try {
    const idb = await openIdb();
    await new Promise((resolve) => {
      const tx = idb.transaction(IDB_STORE, 'readwrite');
      tx.objectStore(IDB_STORE).delete(IDB_KEY);
      tx.oncomplete = () => resolve();
      tx.onerror = () => resolve();
      tx.onabort = () => resolve();
    });
  } catch {
    /* sin IndexedDB */
  }
}

async function ready() {
  if (db) return db;
  if (!sqlPromise) {
    const gen = generation;
    const promise = (async () => {
      const SQL = await initSqlJs({ locateFile: () => wasmUrl });
      // Espera a que termine un borrado en curso antes de leer el blob viejo.
      await clearing;
      if (gen !== generation) return new SQL.Database();
      const blob = await readBlob();
      if (gen !== generation) return new SQL.Database();
      const fresh = blob && blob.length ? new SQL.Database(blob) : new SQL.Database();
      fresh.run(SCHEMA);
      if (!db) db = fresh;
      return db;
    })().catch((err) => {
      if (sqlPromise === promise) sqlPromise = null;
      throw err;
    });
    sqlPromise = promise;
  }
  return sqlPromise;
}

async function persistNow() {
  if (!db) return;
  try {
    await writeBlob(db.export());
  } catch {
    /* cuota o navegador sin almacenamiento persistente */
  }
}

function schedulePersist(gen = generation) {
  clearTimeout(persistTimer);
  persistTimer = setTimeout(() => {
    persistTimer = null;
    persistChain = persistChain
      .then(() => {
        if (gen === generation) return persistNow();
      })
      .catch(() => {});
  }, 200);
  return persistChain;
}

if (typeof window !== 'undefined') {
  window.addEventListener('pagehide', () => {
    if (persistTimer) {
      clearTimeout(persistTimer);
      persistTimer = null;
      void persistNow();
    }
  });
}

/** Devuelve el JSON cacheado o `undefined` si no hay copia local. */
export async function cacheGet(path) {
  const gen = generation;
  try {
    const database = await ready();
    if (gen !== generation) return undefined;
    const res = database.exec('SELECT body FROM cache WHERE path = ?', [path]);
    const raw = res[0]?.values?.[0]?.[0];
    return typeof raw === 'string' ? JSON.parse(raw) : undefined;
  } catch {
    return gen === generation ? memory.get(path) : undefined;
  }
}

export async function cacheSet(path, value) {
  const gen = generation;
  memory.set(path, value);
  try {
    const database = await ready();
    if (gen !== generation) return;
    database.run(
      'INSERT OR REPLACE INTO cache (path, body, updated_at) VALUES (?, ?, ?)',
      [path, JSON.stringify(value ?? null), new Date().toISOString()]
    );
    schedulePersist(gen);
  } catch {
    /* la copia en memoria sigue sirviendo en esta sesión */
  }
}

export async function cacheClear() {
  generation += 1;
  memory = new Map();
  clearTimeout(persistTimer);
  persistTimer = null;
  db = null;
  sqlPromise = null;
  const pending = persistChain.catch(() => {});
  persistChain = pending.then(deleteBlob).catch(() => {});
  clearing = persistChain;
  await persistChain;
}
