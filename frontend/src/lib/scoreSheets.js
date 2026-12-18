// Hojas de puntos por juego (plantillas).
//
// Para añadir una hoja nueva basta con agregar otra definición a SCORE_SHEETS:
//   id: identificador corto que se guarda en BoardGame.score_sheet y
//       GameSession.sheet
//   name: nombre visible
//   match: (game) => boolean para detectarla automáticamente por título o bgg_id
//   categories: [{ key, label, divisor? }] — cada categoría suma sus puntos;
//       si lleva divisor (p. ej. 3 para monedas) se divide y se redondea abajo
//   instantWins: [{ key, label }] — casillas de victoria inmediata que ganan
//       aunque la puntuación sea menor; se guardan en details.instant_win
//
// El desglose se guarda en GameScore.details:
//   { sheet: '<id>', categories: { civil: 12, ... }, instant_win: '' | key }

export const SCORE_SHEETS = [
  {
    id: 'seven-wonders-duel',
    name: '7 Wonders Duel',
    bgg_ids: [173346],
    match: (game) =>
      game?.bgg_id === 173346 ||
      /7\s*wonders\s*[:\-–]?\s*duel/i.test(String(game?.title ?? '')),
    winnerRule: 'highest',
    categories: [
      { key: 'civil', label: 'Civil (azul)', color: '#3b82f6' },
      { key: 'science', label: 'Ciencia (verde)', color: '#22c55e' },
      { key: 'commerce', label: 'Comercio (amarillo)', color: '#eab308' },
      { key: 'military', label: 'Militar (rojo)', color: '#ef4444' },
      { key: 'guilds', label: 'Gremios (morado)', color: '#a855f7' },
      { key: 'wonders', label: 'Maravillas', color: '#f59e0b' },
      { key: 'coins', label: 'Monedas (1 pt por cada 3)', color: '#d4a017', divisor: 3 },
      { key: 'progress', label: 'Fichas de progreso', color: '#14b8a6' },
    ],
    instantWins: [
      { key: 'military', label: 'Victoria militar' },
      { key: 'science', label: 'Victoria científica' },
    ],
  },
];

export function getScoreSheet(id) {
  if (!id) return null;
  return SCORE_SHEETS.find((s) => s.id === id) ?? null;
}

export function detectScoreSheet(game) {
  if (!game) return null;
  if (game.score_sheet) {
    return getScoreSheet(game.score_sheet);
  }
  return SCORE_SHEETS.find((s) => s.match?.(game)) ?? null;
}

export function categoryPoints(cat, rawValue) {
  const n = Number(String(rawValue ?? '').replace(',', '.'));
  if (!Number.isFinite(n) || n === 0) return 0;
  if (cat.divisor) return Math.floor(n / cat.divisor);
  return n;
}

export function sheetValuesTotal(sheet, values = {}) {
  if (!sheet) return 0;
  let total = 0;
  for (const cat of sheet.categories) {
    total += categoryPoints(cat, values?.[cat.key]);
  }
  return total;
}

export function sheetWinnerRule(sheet) {
  return sheet?.winnerRule === 'lowest' ? 'lowest' : 'highest';
}
