// Acción de Svelte para modales: `use:backguard={onclose}` hace que el botón
// atrás del móvil cierre el modal en vez de salir de la app.
import { pushLayer } from './overlay.js';

export function backguard(_node, onclose) {
  const release = pushLayer(onclose);
  return {
    destroy() {
      release();
    },
  };
}
