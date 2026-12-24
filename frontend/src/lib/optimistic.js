// Actualizaciones optimistas.
//
// La interfaz cambia al instante y la petición viaja por detrás. Los ids
// temporales se sustituyen por los del servidor al responder; si el servidor
// falla, quien llama decide si revierte o mantiene el cambio.

let seq = 0;

export function tempId(prefix = 'tmp') {
  seq += 1;
  // Todas las filas temporales empiezan por `tmp-` para reconocerlas con isTemp().
  return `tmp-${prefix}-${Date.now()}-${seq}`;
}

export function isTemp(id) {
  return typeof id === 'string' && id.startsWith('tmp-');
}

/**
 * Sustituye una fila temporal por la que devolvió el servidor. Si el
 * WebSocket ya insertó la fila real (misma id), se elimina la temporal en
 * vez de duplicarla.
 */
export function reconcile(list, temp, saved) {
  if (!saved || saved.id == null) return;
  const i = list.findIndex((x) => x.id === temp);
  if (i === -1) return;
  const j = list.findIndex((x) => x.id === saved.id);
  if (j === -1) {
    list[i] = { ...list[i], ...saved };
    return;
  }
  // El WebSocket ya insertó la fila real: se conserva la posición de la
  // temporal y se quita la copia que llegó después.
  list[i] = list[j];
  list.splice(j, 1);
}

/** Quita una fila y devuelve su posición para poder restaurarla. */
export function takeById(list, id) {
  const i = list.findIndex((x) => x.id === id);
  if (i === -1) return null;
  return { index: i, value: list.splice(i, 1)[0] };
}

export function insertAt(list, index, value) {
  list.splice(Math.min(index, list.length), 0, value);
}

/** Cambia campos de una fila sin esperar al servidor. */
export function patchById(list, id, patch) {
  const i = list.findIndex((x) => x.id === id);
  if (i === -1) return null;
  const before = { ...list[i] };
  list[i] = { ...list[i], ...patch };
  return before;
}
