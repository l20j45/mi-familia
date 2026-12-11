# Chart

Stack: Svelte 5 (runes) + Vite 8, FastAPI detrás (`/api`)
Platforms: web instalable como PWA (Android primero), escritorio en navegador
Visits: on

## Top tasks
1. Ver el día de la familia en el muro (Inicio): quién come qué, citas y compras
2. Apuntar algo rápido: ítem de lista, gasto, evento o cita (composer del muro)
3. Consultar el registro del hogar: vehículos, inventario, pólizas y mascotas

## Users and context
Una familia, varios miembros con color propio. Se usa sobre todo desde el móvil,
en casa, muchas veces con una mano y con prisa (cocina, salida al colegio).

## Brand
- Color: azul tinta `#6b8afd` (dark) / `#3355d1` (light) — acento único para
  acción primaria y selección; los datos llevan su propio color.
- Type: system UI; cifras en `tabular-nums`.
- Keep: los emojis de **contenido** (categorías de Casa, tipos de estudio,
  tipos de deuda, tipos de vital) representan datos elegidos por el usuario y
  mantienen su color: no se sustituyen por iconos de línea.
- Keep: los puntos de color junto a miembros (avatares, calendario, balances)
  son semánticos: identifican a una persona.
- Style: none (dirección propia: neutros grafito cálidos, un acento, iconos
  lucide 1.5)

## Accepted
- default-lucide: lucide es el set elegido para toda la app (trazo 1.5); los
  nombres genéricos son intencionales — 2026-12-11.
- emoji-icon en campos de contenido (categorías/tipos de usuario): el emoji es
  el dato, no el chrome — decidido por el autor, 2026-12-11.
- status-dot en miembros y calendario: el color identifica a la persona —
  decidido por el autor, 2026-12-11.
- clickable-div en overlays de diálogo: el overlay ya usa `role="dialog"`,
  `aria-modal`, `tabindex="-1"` y Escape para cerrar; la regla asume un div
  que hace de botón — 2026-12-11.
- hover-no-focus en archivos sueltos: el foco está definido globalmente en
  `app.css` (`button:focus-visible`) — 2026-12-11.

## Off limits
- Datos de la familia (eventos, gastos, documentos): no se inventan cifras ni
  nombres de ejemplo en pantallas reales.
