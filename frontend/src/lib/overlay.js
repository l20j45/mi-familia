// Capas superpuestas (drawer, buscador y modales).
//
// El botón atrás de Android debe cerrar la capa de arriba en vez de salir de
// la app, así que cada capa empuja una entrada de historial y se cierra con
// `popstate`. Si se cierra desde la interfaz (X, scrim, Escape) se retira esa
// entrada con `history.back()` para no dejar pasos muertos.
//
// Mientras haya alguna capa abierta, el fondo no hace scroll.

const stack = [];
const closedByPop = new WeakSet();
let lockCount = 0;
let pending = null;
let backInFlight = false;

function lock() {
  lockCount += 1;
  if (lockCount === 1) document.body.classList.add('fw-lock');
}

function unlock() {
  lockCount = Math.max(0, lockCount - 1);
  if (!lockCount) document.body.classList.remove('fw-lock');
}

function onLayerEntry() {
  return history.state?.fwLayer === true;
}

/** Abre una capa. Devuelve la función para cerrarla. */
export function pushLayer(close) {
  history.pushState({ fwLayer: true }, '');
  stack.push(close);
  lock();

  return function release({ keepEntry = false } = {}) {
    // La capa ya se cerró con el botón atrás: no hay nada que deshacer.
    if (closedByPop.has(close)) {
      closedByPop.delete(close);
      return;
    }
    const i = stack.lastIndexOf(close);
    if (i === -1) return;
    const wasTop = i === stack.length - 1;
    stack.splice(i, 1);
    unlock();
    if (wasTop && !keepEntry && !pending && !backInFlight && onLayerEntry()) {
      backInFlight = true;
      history.back();
    }
  };
}

export function hasLayers() {
  return stack.length > 0;
}

function applyPending(entry) {
  if (entry.push) {
    history.pushState(entry.state ?? history.state, '', entry.url);
  } else {
    history.replaceState({ ...(history.state ?? {}), ...(entry.state ?? {}) }, '', entry.url);
  }
  // Al volver al muro desde otra sección con el menú abierto, la entrada de la
  // sección anterior se reescribe; se salta esa duplicada para que atrás salga.
  if (entry.collapseHome) {
    setTimeout(() => {
      if (history.state?.fwView === 'dashboard') history.back();
    }, 0);
  }
}

/**
 * Cambia la URL de la sección sin dejar atrás la entrada de una capa abierta:
 * primero se sale de ella y, al llegar, se reescribe la entrada con la URL
 * (y el estado de navegación) nueva.
 */
export function setSectionUrl(url, state = null, { push = false, collapseHome = false } = {}) {
  const entry = { url, state, push, collapseHome };
  if (onLayerEntry()) {
    pending = entry;
    if (!backInFlight) {
      backInFlight = true;
      history.back();
    }
    return;
  }
  applyPending(entry);
}

window.addEventListener('popstate', () => {
  backInFlight = false;

  if (stack.length) {
    const close = stack.pop();
    unlock();
    closedByPop.add(close);
    close();
    return;
  }

  if (pending !== null) {
    const entry = pending;
    pending = null;
    applyPending(entry);
    return;
  }

  // Entrada de una capa cerrada desde la interfaz: se salta sola para no
  // gastar un botón atrás del usuario.
  if (onLayerEntry()) setTimeout(() => history.back(), 0);
});
