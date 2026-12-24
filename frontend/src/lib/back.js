// Quién atiende el botón/gesto "atrás" cuando no hay capas abiertas
// (modales, buscador o menú). App registra aquí su vuelta al muro.

let viewHandler = null;

export function setViewBackHandler(fn) {
  viewHandler = fn;
  return () => {
    if (viewHandler === fn) viewHandler = null;
  };
}

export function runViewBackHandler() {
  return viewHandler ? !!viewHandler() : false;
}
