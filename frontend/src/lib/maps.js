// Enlaces a Google Maps para direcciones y lugares.
// Si el campo ya contiene una URL (p. ej. un enlace de Maps), se respeta;
// si es una dirección de texto, se abre la búsqueda de Google Maps.

function looksLikeUrl(value) {
  return /^(https?:\/\/|(?:www\.)?(?:maps\.google\.[a-z.]+|google\.[a-z.]+|maps\.app\.goo\.gl|goo\.gl\/maps)\/)/i.test(
    value
  );
}

export function mapsHref(value) {
  const raw = String(value ?? '').trim();
  if (!raw) return '';
  if (/^https?:\/\//i.test(raw)) return raw;
  if (looksLikeUrl(raw)) return `https://${raw}`;
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(raw)}`;
}

export function mapsLabel(value) {
  const raw = String(value ?? '').trim();
  if (!raw) return '';
  return looksLikeUrl(raw) ? 'Ver en Google Maps' : raw;
}
