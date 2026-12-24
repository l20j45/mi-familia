// Intérprete local de frases en español (sin IA ni red).
// Convierte una frase dictada o escrita en una acción concreta de la app.
// Módulo puro: sin Svelte ni API, fácil de probar con Node.

const WEEKDAYS = {
  lunes: 1, martes: 2, miércoles: 3, miercoles: 3, jueves: 4,
  viernes: 5, sábado: 6, sabado: 6, domingo: 0,
};

const MONTHS = {
  enero: 1, febrero: 2, marzo: 3, abril: 4, mayo: 5, junio: 6,
  julio: 7, agosto: 8, septiembre: 9, setiembre: 9, octubre: 10,
  noviembre: 11, diciembre: 12,
};

const NUMBER_WORDS = {
  un: 1, una: 1, uno: 1, dos: 2, tres: 3, cuatro: 4, cinco: 5,
  seis: 6, siete: 7, ocho: 8, nueve: 9, diez: 10, quince: 15,
};

const NAME_STOP = new Set([
  'el', 'la', 'los', 'las', 'mi', 'su', 'un', 'una', 'de', 'del', 'que',
  'por', 'con', 'para', 'al', 'a', 'en', 'lo', 'le', 'se', 'y', 'o',
]);

export function normalize(text) {
  return String(text ?? '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim();
}

const SPOKEN_NUMBERS = {
  cero: 0, dos: 2, tres: 3, cuatro: 4, cinco: 5, seis: 6, siete: 7, ocho: 8,
  nueve: 9, diez: 10, once: 11, doce: 12, trece: 13, catorce: 14, quince: 15,
  dieciseis: 16, diecisiete: 17, dieciocho: 18, diecinueve: 19, veinte: 20,
  veintiuno: 21, veintiuna: 21, veintidos: 22, veintitres: 23, veinticuatro: 24,
  veinticinco: 25, veintiseis: 26, veintisiete: 27, veintiocho: 28, veintinueve: 29,
  treinta: 30, cuarenta: 40, cincuenta: 50, sesenta: 60, setenta: 70, ochenta: 80,
  noventa: 90, cien: 100, ciento: 100, doscientos: 200, doscientas: 200,
  trescientos: 300, trescientas: 300, cuatrocientos: 400, quinientos: 500,
  seiscientos: 600, setecientos: 700, ochocientos: 800, novecientos: 900, mil: 1000,
  uno: 1, una: 1, un: 1,
};
const SINGULAR_ARTICLES = new Set(['uno', 'una', 'un']);

function wordParts(token) {
  if (!token || /^\s/.test(token)) return null;
  const m = token.match(/^([^\p{L}\p{N}]*)(\p{L}+)([^\p{L}\p{N}]*)$/u);
  return m ? { lead: m[1], word: normalize(m[2]), tail: m[3] } : null;
}

/** "veinte euros" → "20 euros"; "a las diez y media" → "a las 10 y media". "un/una" sueltos se mantienen. */
function spokenNumbersToDigits(text) {
  const toks = text.match(/\s+|\S+/g) ?? [];
  const out = [];
  let i = 0;
  while (i < toks.length) {
    const first = wordParts(toks[i]);
    if (!first || !(first.word in SPOKEN_NUMBERS)) {
      out.push(toks[i]);
      i += 1;
      continue;
    }
    let total = 0;
    let cur = 0;
    let count = 0;
    let onlySingular = true;
    let k = i;
    let last = i;
    let lastTail = first.tail;
    for (;;) {
      const w = wordParts(toks[k]);
      if (!w || !(w.word in SPOKEN_NUMBERS)) break;
      const v = SPOKEN_NUMBERS[w.word];
      if (v === 1000) {
        total += (cur || 1) * 1000;
        cur = 0;
      } else {
        cur += v;
      }
      count += 1;
      if (!SINGULAR_ARTICLES.has(w.word)) onlySingular = false;
      last = k;
      lastTail = w.tail;
      // seguir con "treinta y dos" o "dos mil doscientos"
      const sp = toks[k + 1];
      if (sp === undefined || !/^\s+$/.test(sp)) break;
      const nx = wordParts(toks[k + 2]);
      if (nx && nx.word in SPOKEN_NUMBERS && !nx.lead && !SINGULAR_ARTICLES.has(nx.word)) {
        k += 2;
        continue;
      }
      if (nx && nx.word === 'y' && !nx.lead && !nx.tail && /^\s+$/.test(toks[k + 3] ?? '')) {
        const nn = wordParts(toks[k + 4]);
        if (nn && nn.word in SPOKEN_NUMBERS && !SINGULAR_ARTICLES.has(nn.word)) {
          k += 4;
          continue;
        }
      }
      break;
    }
    if (onlySingular && count === 1) {
      out.push(toks.slice(i, last + 1).join(''));
    } else {
      out.push(`${first.lead}${total + cur}${lastTail}`);
    }
    i = last + 1;
  }
  return out.join('');
}

/** Pasa la transcripción de voz a la forma que entiende el intérprete. */
export function cleanSpeech(text) {
  let s = String(text ?? '').replace(/\s+/g, ' ').trim();
  s = s.replace(/(\d+)\s+coma\s+(\d+)/gi, '$1,$2');
  s = s.replace(/\s+punto\s+y\s+coma\b/gi, ';').replace(/\s+punto\b/gi, '.').replace(/\s+coma\b/gi, ',');
  while (/,\s*,/.test(s)) s = s.replace(/,\s*,/g, ',');
  let prev;
  do {
    prev = s;
    s = s.replace(/^(?:oye|eh+|ehm+|mm+|hmm+|mira|pues|ok|okay|por favor|porfa)[,.;:!?]*\s+/i, '');
  } while (s !== prev);
  do {
    prev = s;
    s = s.replace(/\s*(?:por favor|porfa|gracias)[\s.,;:!?]*$/i, '').replace(/[\s.,;:!?]+$/, '');
  } while (s !== prev);
  return s;
}

/** Números escritos en letras, decimales hablados y fechas relativas en forma de dígitos. */
export function toDigits(text) {
  let s = spokenNumbersToDigits(String(text ?? ''));
  s = s.replace(/(\d+) y medio\b/gi, '$1,5');
  s = s.replace(/\bdentro de (?:una?|1)\s+(d[ií]a|semana|mes)\b/gi, 'en 1 $1');
  s = s.replace(/\bdentro de (\d+)\s+(d[ií]as?|semanas?|meses)\b/gi, 'en $1 $2');
  return s;
}

/** Unifica "la compra", "lista de la compra" y "tareas" en la forma canónica de lista. */
function canonicalLists(n) {
  return n
    .replace(/\blista\s+de\s+(?:la\s+|las\s+)?compras?\b/g, 'lista de compras')
    .replace(/(?<!lista )\b(de|en|a|al)\s+(?:la\s+|las\s+)?compras?\b/g, '$1 la lista de compras')
    .replace(/\blista\s+de\s+(?:la\s+|las\s+)?tareas?\b/g, 'lista de tareas')
    .replace(/(?<!lista )\b(de|en|a|al)\s+(?:la\s+|las\s+)?tareas?\b/g, '$1 la lista de tareas');
}

/** "leche, huevos y pan" → ["leche", "huevos", "pan"]. */
function splitItems(text) {
  return String(text ?? '')
    .split(/\s*,\s*|\s+y\s+/i)
    .map((s) => s.trim())
    .filter((s) => s.length > 1);
}

function extractForName(text) {
  const re = /\b(?:para|a\s+nombre\s+de|al\s+nombre\s+de)\s+([a-záéíóúüñ]{2,})\b/gi;
  let m;
  while ((m = re.exec(String(text ?? '')))) {
    const name = normalize(m[1]);
    if (!NAME_STOP.has(name)) return name;
  }
  return null;
}

/**
 * Interpreta un importe en formato español o llano:
 * "10.000" → 10000, "1.250,75" → 1250.75, "45,50" → 45.5, "10,50" → 10.5.
 */
export function parseAmount(value) {
  const m = String(value ?? '').match(/\d+(?:[.,]\d+)*/);
  if (!m) return null;
  let raw = m[0];
  const lastDot = raw.lastIndexOf('.');
  const lastComma = raw.lastIndexOf(',');
  if (lastDot >= 0 && lastComma >= 0) {
    const decimal = lastComma > lastDot ? ',' : '.';
    const thousands = decimal === ',' ? /\./g : /,/g;
    raw = raw.replace(thousands, '').replace(decimal, '.');
  } else if (lastDot >= 0) {
    // Puntos de miles: 10.000, 1.250.000 (no 10.50, que es decimal).
    if (/^\d{1,3}(?:\.\d{3})+$/.test(raw)) raw = raw.replace(/\./g, '');
  } else if (lastComma >= 0) {
    raw = raw.replace(',', '.');
  }
  const num = Number(raw);
  return Number.isFinite(num) ? num : null;
}

export function parseWhen(text, base = new Date()) {
  const t = text.toLowerCase();
  // "por la mañana/tarde/noche" es una hora, no la fecha de mañana.
  // "esta mañana/tarde/noche" es hoy.
  const dateText = t
    .replace(/\besta\s+(?:mañana|tarde|noche)\b/g, ' hoy ')
    .replace(/\b(?:de la|por la|a la|en la)\s+(?:mañana|tarde|noche)\b/g, ' ');
  let date = null;
  let matched = '';

  // fecha numérica explícita: "el 15 de enero", "15/3", "20-01"
  const md = dateText.match(
    /\b(?:el\s+|día\s+)?(\d{1,2})\s+de\s+(enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre)\b/
  );
  const slash = dateText.match(/\b(\d{1,2})[\/\-](\d{1,2})\b/);
  if (md) {
    const day = +md[1];
    const month = MONTHS[md[2]];
    let year = base.getFullYear();
    date = new Date(year, month - 1, day);
    if (date < new Date(base.getFullYear(), base.getMonth(), base.getDate())) {
      date = new Date(year + 1, month - 1, day);
    }
    matched = `${day} de ${md[2]}`;
  } else if (slash) {
    const day = +slash[1];
    const month = +slash[2];
    if (day >= 1 && day <= 31 && month >= 1 && month <= 12) {
      let year = base.getFullYear();
      date = new Date(year, month - 1, day);
      if (date < new Date(base.getFullYear(), base.getMonth(), base.getDate())) {
        date = new Date(year + 1, month - 1, day);
      }
      matched = `${day}/${month}`;
    }
  } else if (/\bpasado mañana\b/.test(dateText)) {
    date = new Date(base); date.setDate(base.getDate() + 2); matched = 'pasado mañana';
  } else if (/\bmañana\b/.test(dateText)) {
    date = new Date(base); date.setDate(base.getDate() + 1); matched = 'mañana';
  } else if (/\bhoy\b/.test(dateText)) {
    date = new Date(base); matched = 'hoy';
  } else if (/\bpasado\s+manana\b/.test(dateText)) {
    date = new Date(base); date.setDate(base.getDate() + 2); matched = 'pasado mañana';
  } else if (/\bmanana\b/.test(dateText)) {
    date = new Date(base); date.setDate(base.getDate() + 1); matched = 'mañana';
  } else {
    const rel = dateText.match(
      /\ben\s+(\d{1,2}|un|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|quince)\s+(d[ií]as?|semanas?|mes(?:es)?)\b/
    );
    if (rel) {
      const n = /^\d+$/.test(rel[1]) ? +rel[1] : (NUMBER_WORDS[normalize(rel[1])] ?? 1);
      const unit = normalize(rel[2]);
      date = new Date(base);
      if (unit.startsWith('dia')) date.setDate(base.getDate() + n);
      else if (unit.startsWith('semana')) date.setDate(base.getDate() + 7 * n);
      else date.setMonth(base.getMonth() + n);
      matched = `en ${n} ${unit}`;
    } else if (/\bla semana que viene\b|\bpróxima semana\b|\bproxima semana\b/.test(dateText)) {
      date = new Date(base); date.setDate(base.getDate() + 7); matched = 'la semana que viene';
    } else if (/\bel fin de semana\b|\bel sábado o domingo\b|\bel sabado o domingo\b/.test(dateText)) {
      let diff = (6 - base.getDay() + 7) % 7;
      if (diff === 0) diff = 7;
      date = new Date(base); date.setDate(base.getDate() + diff); matched = 'el fin de semana';
    } else {
      for (const [name, dow] of Object.entries(WEEKDAYS)) {
        if (new RegExp(`\\b${name}\\b`).test(dateText)) {
          let diff = (dow - base.getDay() + 7) % 7;
          if (diff === 0) diff = 7;
          date = new Date(base); date.setDate(base.getDate() + diff);
          matched = name;
          break;
        }
      }
    }
  }
  if (!date) return null;
  date.setHours(0, 0, 0, 0);

  // hora
  let time = null;
  const menos = t.match(/\ba\s+las?\s+(\d{1,2})\s+menos\s+(cuarto|veinticinco|veinte|diez|cinco|\d{1,2})\b/);
  const m = t.match(/\ba\s+las?\s+(\d{1,2})(?:[:.](\d{2})|\s+y\s+(media|cuarto))?/);
  const pm = /(de la tarde|de la noche|por la tarde|por la noche|esta tarde|esta noche)/.test(t);
  if (menos) {
    const minutesBefore = { cuarto: 15, veinticinco: 25, veinte: 20, diez: 10, cinco: 5 }[menos[2]] ?? +menos[2];
    let h = +menos[1] - 1;
    if (pm && h < 12) h += 12;
    const min = 60 - minutesBefore;
    if (h >= 0 && h <= 23) {
      time = `${String(h).padStart(2, '0')}:${String(min).padStart(2, '0')}`;
    }
  } else if (m) {
    let h = +m[1];
    const min = m[2] ? +m[2] : m[3] === 'media' ? 30 : m[3] === 'cuarto' ? 15 : 0;
    if (pm && h < 12) h += 12;
    if (h >= 0 && h <= 23) {
      time = `${String(h).padStart(2, '0')}:${String(min).padStart(2, '0')}`;
    }
  } else if (/\bmedio\s?d[ií]a\b/.test(t)) {
    time = '12:00';
  } else if (/\bmedianoche\b/.test(t)) {
    time = '00:00';
  } else if (/(de la tarde|por la tarde|esta tarde)/.test(t)) {
    time = '18:00';
  } else if (/(de la noche|por la noche|esta noche)/.test(t)) {
    time = '21:00';
  } else if (/(de la mañana|por la mañana|esta mañana)/.test(t)) {
    time = '09:00';
  }

  // repetición
  let recurrence = '';
  if (/todos los días|todos los dias|cada día|cada dia|a diario/.test(t)) recurrence = 'daily';
  else if (/cada semana|todas las semanas|semanal/.test(t)) recurrence = 'weekly';
  else if (/cada 2 semanas|cada dos semanas|quincenal/.test(t)) recurrence = 'biweekly';
  else if (/cada mes|todos los meses|mensual/.test(t)) recurrence = 'monthly';
  else if (/cada año|cada ano|todos los años|anual/.test(t)) recurrence = 'yearly';
  else if (/todos los (lunes|martes|miércoles|miercoles|jueves|viernes|sábados|sabados|domingos)/.test(t)) recurrence = 'weekly';

  return { date, time, matched, recurrence, forName: extractForName(text) };
}

export function cleanTitle(text) {
  let t = text.trim();
  t = t.replace(/\b(?:todos los|cada)\s+(?:lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bados?|domingos?)\b/gi, '');
  t = t.replace(
    /^(agenda|agéndame|agendame|apunta|apúntame|apuntame|apúntate|apúntale|crea|creame|creáme|recuérdame|recordarme|recuerdame|guarda|guárdame|meteme|méteme|anota|anótame|añade|añádeme)\s+/i,
    ''
  );
  t = t.replace(/^(me\s+)?(una\s+|un\s+|el\s+|la\s+)?(cita|evento|reunión|reunion|reserva)\s+/i, '');
  t = t.replace(/^m[eé]dica\s+/i, '');
  t = t.replace(/^(?:con|del)\s+(?:el|la|los|las|mi|su)?\s*/i, '');
  t = t.replace(/\s+(con|de|para)\s*$/i, '');
  t = t.replace(/\b(?:de la|por la)\s+(mañana|tarde|noche)\b/gi, '');
  t = t.replace(/\b(pasado mañana|mañana|hoy|la semana que viene|próxima semana|proxima semana|el fin de semana)\b/gi, '');
  t = t.replace(/\ben\s+(?:\d{1,2}|un|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)\s+(?:días?|dias?|semanas?|meses?)\b/gi, '');
  t = t.replace(/\b(?:el\s+)?(lunes|martes|miércoles|miercoles|jueves|viernes|sábado|sabado|domingo)\b/gi, '');
  t = t.replace(/\b(el\s+)?(próximo|proximo|próxima|proxima)\s+/gi, '');
  t = t.replace(/\bel\s+\d{1,2}\s+de\s+\w+\b/gi, '');
  t = t.replace(/\b\d{1,2}[\/\-]\d{1,2}\b/g, '');
  t = t.replace(/\ba\s+las?\s+\d{1,2}(?:[:.]\d{2}|\s+y\s+(?:media|cuarto))?\b/gi, '');
  t = t.replace(/\b(medio\s?d[ií]a|medianoche)\b/gi, '');
  t = t.replace(/\b(todos los días|todos los dias|cada día|cada dia|a diario|cada semana|todas las semanas|cada 2 semanas|cada dos semanas|cada mes|cada año|cada ano|semanal|mensual|anual)\b/gi, '');
  t = t.replace(/\bpara\s+[a-záéíóúñ]+\s*$/i, '');
  t = t.replace(/\s{2,}/g, ' ').replace(/^[\s,]+|[\s,]+$/g, '');
  t = t.replace(/\s+(?:el|la|los|las|de|del|por|a|en)\s*$/i, '').trim();
  return t;
}

function parseDebt(raw, t) {
  // "le debo 20 a Juan" / "debo 20 euros a Juan" → yo le debo a Juan
  let m = raw.match(/(?:le\s+)?debo\s+(\d+(?:[.,]\d+)*)(?:\s*(?:euros?|€))?\s+a\s+([a-záéíóúüñ]{3,})/i);
  if (m) {
    return {
      type: 'debt',
      iOwe: true,
      otherName: m[2].toLowerCase(),
      amount: parseAmount(m[1]),
      description: `Deuda: debes ${m[1]} a ${m[2]}`,
    };
  }
  // "Juan me debe 15" → Juan me debe
  m = raw.match(/([a-záéíóúüñ]{3,})\s+me\s+debe\s+(\d+(?:[.,]\d+)*)/i);
  if (m) {
    return {
      type: 'debt',
      iOwe: false,
      otherName: m[1].toLowerCase(),
      amount: parseAmount(m[2]),
      description: `Deuda: ${m[1]} te debe ${m[2]}`,
    };
  }
  // "me debe 15 Juan"
  m = raw.match(/me\s+debe\s+(\d+(?:[.,]\d+)*)(?:\s*(?:euros?|€))?\s+([a-záéíóúüñ]{3,})/i);
  if (m) {
    return {
      type: 'debt',
      iOwe: false,
      otherName: m[2].toLowerCase(),
      amount: parseAmount(m[1]),
      description: `Deuda: ${m[2]} te debe ${m[1]}`,
    };
  }
  // "le presté 20 a Juan" → Juan me debe
  m = raw.match(/(?:le\s+)?prest[eé]\s+(\d+(?:[.,]\d+)*)(?:\s*(?:euros?|€))?\s+a\s+([a-záéíóúüñ]{3,})/i);
  if (m) {
    return {
      type: 'debt',
      iOwe: false,
      otherName: m[2].toLowerCase(),
      amount: parseAmount(m[1]),
      description: `Deuda: ${m[2]} te debe ${m[1]}`,
    };
  }
  // "Juan me prestó 20" → yo le debo a Juan
  m = raw.match(/([a-záéíóúüñ]{3,})\s+me\s+prest[oó]\s+(\d+(?:[.,]\d+)*)/i);
  if (m) {
    return {
      type: 'debt',
      iOwe: true,
      otherName: m[1].toLowerCase(),
      amount: parseAmount(m[2]),
      description: `Deuda: debes ${m[2]} a ${m[1]}`,
    };
  }
  return null;
}

function parseDebtPayment(raw, n) {
  // "pagué 20 de la deuda con Juan" / "aboné 10 a la deuda de Juan" / "pagué 20 a Juan de la deuda"
  const patterns = [
    /\b(?:pague|abone|abono|pago)\s+(\d+(?:[.,]\d+)*)\s+(?:a\s+|de\s+)?(?:la\s+)?deuda\s+(?:de\s+|a\s+|con\s+)?([a-z]{3,})\b/,
    /\b(?:pague|abone|abono|pago)\s+(\d+(?:[.,]\d+)*)\s+a\s+([a-z]{3,})\s+de(?: la)?\s+deuda\b/,
    /\b(?:pague|abone|abono|pago)\s+(\d+(?:[.,]\d+)*)\s+(?:de\s+)?lo\s+que\s+le\s+debo\s+a\s+([a-z]{3,})\b/,
  ];
  for (const re of patterns) {
    const m = n.match(re);
    if (m) {
      const amount = parseAmount(m[1]);
      const name = m[2];
      if (NAME_STOP.has(name)) continue;
      return {
        type: 'debt_payment',
        amount,
        otherName: name,
        description: `Abonar ${m[1]} a la deuda con ${name}`,
      };
    }
  }
  return null;
}

function tailFrom(raw, lower, match, group) {
  const start = lower.indexOf(match[group].toLowerCase(), match.index);
  return start >= 0 ? raw.slice(start).trim() : match[group].trim();
}

function parseMessage(raw) {
  const lower = raw.toLowerCase();
  let m = lower.match(
    /^(?:dile|decirle|mándale|mandale|envíale|enviale|escríbele|escribele|avísale|avisale|avisa|avisale|pregúntale|preguntale)\s+(?:a\s+(?:(?:la|el)\s+)?|al\s+)([a-záéíóúüñ]+)(?:\s+que)?\s*[:,]?\s+(.+)$/i
  );
  if (m) {
    const name = m[1].toLowerCase();
    const family = ['todos', 'familia', 'casa', 'grupo'].includes(name);
    const body = tailFrom(raw, lower, m, 2);
    return {
      type: 'message',
      toName: family ? null : name,
      text: body || m[2].trim(),
      description: family
        ? `Enviar al chat familiar: "${(body || m[2]).slice(0, 60)}"`
        : `Enviar a ${m[1]}: "${(body || m[2]).slice(0, 60)}"`,
    };
  }
  m = lower.match(
    /^(?:manda|envía|envia|escribe)\s+(?:un\s+)?mensaje\s+(?:a\s+(?:(?:la|el)\s+)?|al\s+)([a-záéíóúüñ]+)\s*(?:que|:)?\s*(.+)$/i
  );
  if (m) {
    const name = m[1].toLowerCase();
    const family = ['todos', 'familia', 'casa', 'grupo'].includes(name);
    const body = tailFrom(raw, lower, m, 2);
    return {
      type: 'message',
      toName: family ? null : name,
      text: body || m[2].trim(),
      description: family
        ? `Enviar al chat familiar: "${(body || m[2]).slice(0, 60)}"`
        : `Enviar a ${m[1]}: "${(body || m[2]).slice(0, 60)}"`,
    };
  }
  m = lower.match(/^(?:mensaje|mensaje\s+directo)\s+(?:para|a)\s+([a-záéíóúüñ]+)\s*[:,]\s*(.+)$/i);
  if (m) {
    const body = tailFrom(raw, lower, m, 2);
    return {
      type: 'message',
      toName: m[1].toLowerCase(),
      text: body || m[2].trim(),
      description: `Enviar a ${m[1]}: "${(body || m[2]).slice(0, 60)}"`,
    };
  }
  m = lower.match(
    /^(?:avisa|avisale|avísale|manda|envía|envia|escribe|publica|di)\s+(?:en\s+el\s+chat|al\s+chat|a\s+todos|a\s+la\s+familia)\s*(?:que)?\s*[:,]?\s+(.+)$/i
  );
  if (m) {
    const body = tailFrom(raw, lower, m, 1);
    return {
      type: 'message',
      toName: null,
      text: body || m[1].trim(),
      description: `Enviar al chat familiar: "${(body || m[1]).slice(0, 60)}"`,
    };
  }
  return null;
}

/** @type {Array<[RegExp, string, string]>} */
const NAV_TARGETS = [
  [/^(?:inicio|muro|tablero|principal|dashboard)$/, 'dashboard', 'Inicio'],
  [/^(?:calendario|agenda|eventos?)$/, 'calendar', 'Calendario'],
  [/^(?:horario|horarios)$/, 'schedule', 'Horario'],
  [/^mapa$/, 'map', 'Mapa'],
  [/^(?:listas?|compras?|tareas?|lista de (?:la )?compras?|lista de tareas)$/, 'lists', 'Listas'],
  [/^(?:comidas?|menu|menus|recetas?|planificador)$/, 'meals', 'Comidas'],
  [/^(?:juegos?|juegos de mesa)$/, 'games', 'Juegos'],
  [/^(?:chat|mensajes?)$/, 'chat', 'Chat'],
  [/^(?:galeria|fotos?|albumes?)$/, 'gallery', 'Galería'],
  [/^(?:gastos?|presupuesto|finanzas?)$/, 'budget', 'Gastos'],
  [/^deudas?$/, 'debts', 'Deudas'],
  [/^(?:despensa|inventario de despensa)$/, 'pantry', 'Despensa'],
  [/^(?:casa|hogar|inventario del hogar)$/, 'casa', 'Casa'],
  [/^mantenimiento$/, 'maintenance', 'Mantenimiento'],
  [/^(?:salud|medico|medica|expediente|expediente medico|citas medicas)$/, 'salud', 'Salud'],
  [/^(?:seguimientos?|recetas? medicas?)$/, 'seguimiento', 'Seguimiento'],
  [/^(?:botiquin|primeros auxilios)$/, 'botiquin', 'Botiquín'],
  [/^(?:documentos?|papra)$/, 'documents', 'Documentos'],
  [/^contactos?$/, 'contacts', 'Contactos'],
  [/^(?:familia|miembros|ajustes de familia)$/, 'family', 'Familia'],
  [/^(?:ajustes|configuracion|opciones)$/, 'settings', 'Ajustes'],
  [/^kiosco$/, 'kiosk', 'Kiosco'],
  [/^(?:ayudas?|manual|ayuda de la app|comandos de voz)$/, 'ayudas', 'Ayudas'],
];

function parseNavigate(raw, n) {
  const m = n.match(
    /^(?:abre|abrir|abreme|ve|ir|muestrame|muéstrame|llévame|llevame|entra|vamos|navega|muestra|ensename|enseñame|ensena|enseña|quiero\s+(?:ver|abrir|ir)|quiero\s+ir\s+a|pasame\s+a|pásame\s+a|vete\s+a)\s+(?:a\s+)?(?:al\s+|a\s+la\s+|a\s+los\s+|a\s+las\s+|el\s+|la\s+|los\s+|las\s+|mi\s+|mis\s+)?(.+?)[.?!]*$/
  );
  if (!m) return null;
  const target = m[1].replace(/^(?:la|el|los|las|mi|mis)\s+/, '').trim();
  for (const [re, view, label] of NAV_TARGETS) {
    if (re.test(target)) {
      return {
        type: 'navigate',
        view,
        label,
        description: `Abrir ${label}`,
      };
    }
  }
  return null;
}

function isMedicalPhrase(n) {
  return /\b(?:medic[ao]?s?|doctor(?:a)?|dentista|pediatra|analitica|analisis|enfermera|fisioterapeuta|psicolog[oa]|cardiolog[oa]|dermatolog[oa]|ginecolog[oa]|oftalmolog[oa]|otorrino|veterinari[oa]|cita medica|revision medica|vacuna|hospital|clinica)\b/.test(n);
}

function parseCancel(raw, n, base) {
  const m = n.match(/^(?:cancela|cancelar|borra|borrar|elimina|eliminar|quita|quitar|anula|anular)\s+(.+)$/);
  if (!m) return null;
  const rest = m[1];
  if (!/\b(?:cita|evento|reunion|reserva|turno|medic[ao]?s?|doctor(?:a)?|dentista|pediatra|analitica|consulta)\b/.test(rest)) {
    return null;
  }
  const kind = isMedicalPhrase(rest) ? 'appointment' : 'event';
  let query = rest
    .replace(/^(?:la|el|los|las|mi|mis|una|un)\s+/, '')
    .replace(/^(?:cita(?:\s+medica)?|evento|reunion|reserva|turno|consulta)\s*/, '')
    .replace(/\b(?:del?|con|a|para)\s+/g, ' ')
    .replace(/\b(?:hoy|mañana|manana|pasado manana|pasado mañana|esta tarde|esta manana|esta mañana|proxima|próxima|siguiente|el|la|los|las|de|del)\b/g, ' ')
    .replace(/\b(?:lunes|martes|miercoles|miércoles|jueves|viernes|sabado|sábado|domingo)\b/g, ' ')
    .replace(/\s{2,}/g, ' ')
    .trim();
  const when = parseWhen(raw, base);
  const dateIso = when ? `${when.date.getFullYear()}-${String(when.date.getMonth() + 1).padStart(2, '0')}-${String(when.date.getDate()).padStart(2, '0')}` : '';
  const label = kind === 'appointment' ? 'cita médica' : 'evento';
  return {
    type: 'cancel',
    kind,
    query,
    date: dateIso,
    description: `Cancelar ${label}${query ? `: ${query}` : ' (la próxima)'}`,
  };
}

function kindFromWord(word) {
  if (word === 'compras') return 'shopping';
  if (word === 'tareas') return 'todo';
  return '';
}

function parseListDone(raw, n) {
  let m = n.match(
    /^(?:marca|marcar|tacha|tachar|completa|completar|termina|terminar|hecho|listo|done)\s+(?:como\s+)?(?:hecho|completado|terminado|listo)?\s*(?:el|la|los|las)?\s*(.+?)(?:\s+de\s+la\s+lista(?:\s+de\s+(compras|tareas))?)?$/
  );
  if (!m) {
    m = n.match(
      /^ya\s+(?:compre|compre|hice|termine|complete|acabe|pague|saque|use)\s+(?:el|la|los|las)?\s*(.+?)(?:\s+de\s+la\s+lista(?:\s+de\s+(compras|tareas))?)?$/
    );
  }
  if (!m) return null;
  const query = m[1]
    .replace(/^(?:de\s+)?(?:la\s+|el\s+)?lista\s+de\s+/, '')
    .replace(/^(?:el\s+|la\s+|los\s+|las\s+|un\s+|una\s+)/, '')
    .replace(/\s+como\s+(?:hecho|hecha|completado|completada|terminado|terminada|listo|lista|comprado|comprada)$/, '')
    .trim();
  if (!query || query.length < 2) return null;
  const kindHint = kindFromWord(m[2]) || (/\bcompras\b/.test(n) ? 'shopping' : /\btareas\b/.test(n) ? 'todo' : '');
  return {
    type: 'list_done',
    query,
    kindHint,
    description: `Marcar como hecho: "${query}"`,
  };
}

function parseListRemove(raw, n) {
  let m = n.match(
    /^(?:quita|quitar|saca|sacar|borra|borrar|elimina|eliminar|remueve|remover)\s+(.+?)\s+de\s+la\s+lista(?:\s+de\s+(compras|tareas))?$/
  );
  if (!m) return null;
  const query = m[1].replace(/^(?:el\s+|la\s+|los\s+|las\s+|un\s+|una\s+)/, '').trim();
  const kindHint = kindFromWord(m[2]) || (/\bcompras\b/.test(n) ? 'shopping' : /\btareas\b/.test(n) ? 'todo' : '');
  if (/^(?:los\s+|las\s+)?(?:hechos|completados|tachados|todos)$/.test(query)) {
    return {
      type: 'list_clear_done',
      kindHint,
      description: `Vaciar los hechos de ${kindHint === 'todo' ? 'Tareas' : 'Compras'}`,
    };
  }
  if (query.length < 2) return null;
  return {
    type: 'list_remove',
    query,
    kindHint,
    description: `Quitar de la lista: "${query}"`,
  };
}

function parseVital(raw, n) {
  let kind = '';
  let value = null;
  let value2 = null;
  let unit = '';
  let label = '';

  let m = n.match(/\b(?:presion|tension)(?:\s+arterial)?\s*(?:es|de|:)?\s*(\d{2,3})\s*(?:\/|sobre|y|,)\s*(\d{2,3})\b/);
  if (m) {
    kind = 'presion'; value = +m[1]; value2 = +m[2]; unit = 'mmHg'; label = 'Presión';
  } else if ((m = n.match(/\b(?:mi\s+)?peso\s*(?:es|de|:)?\s*(\d+(?:[.,]\d+)?)\s*(?:kg|kilos?)?/)) || (m = n.match(/\b(?:me\s+)?pese\s+(\d+(?:[.,]\d+)?)\s*(?:kg|kilos?)?/))) {
    kind = 'peso'; value = parseFloat(m[1].replace(',', '.')); unit = 'kg'; label = 'Peso';
  } else if ((m = n.match(/\bglucosa(?:\s+en\s+sangre)?\s*(?:es|de|:)?\s*(\d+(?:[.,]\d+)?)/))) {
    kind = 'glucosa'; value = parseFloat(m[1].replace(',', '.')); unit = 'mg/dL'; label = 'Glucosa';
  } else if ((m = n.match(/\b(?:temperatura|fiebre)\s*(?:es|de|:)?\s*(\d{2}(?:[.,]\d)?)/)) || (m = n.match(/\btengo\s+(\d{2}(?:[.,]\d)?)\s*(?:de\s+)?fiebre/))) {
    kind = 'temperatura'; value = parseFloat(m[1].replace(',', '.')); unit = '°C'; label = 'Temperatura';
  } else if ((m = n.match(/\b(?:pulso|frecuencia cardiaca|latidos)\s*(?:es|de|:)?\s*(\d{2,3})/))) {
    kind = 'pulso'; value = +m[1]; unit = 'lpm'; label = 'Pulso';
  } else if ((m = n.match(/\b(?:saturacion(?:\s+de\s+oxigeno)?|oxigeno|spo2)\s*(?:es|de|:)?\s*(\d{2,3})\s*%?/))) {
    kind = 'saturacion'; value = +m[1]; unit = '%'; label = 'Saturación';
  } else if ((m = n.match(/\b(?:talla|altura)\s*(?:es|de|:)?\s*(\d{2,3})\s*(?:cm|centimetros)?/))) {
    kind = 'talla'; value = +m[1]; unit = 'cm'; label = 'Talla';
  } else if ((m = n.match(/\bmido\s+(\d(?:[.,]\d{1,2}))\s*(?:m|metros)\b/))) {
    kind = 'talla'; value = Math.round(parseFloat(m[1].replace(',', '.')) * 100); unit = 'cm'; label = 'Talla';
  }
  if (!kind) return null;
  const who = extractForName(raw) || extractForName(n);
  return {
    type: 'vital',
    kind,
    label,
    value,
    value2,
    unit,
    forName: who,
    description: `${label}: ${value}${value2 ? `/${value2}` : ''} ${unit}${who ? ` para ${who}` : ''}`,
  };
}

function parsePantry(raw, n) {
  // "mete 2 litros de leche en la nevera"
  let m = raw.match(
    /(?:mete|méteme|añade|añádeme|apunta|apúntame|anota|guarda|guárdame)\s+(?:que\s+)?(.+?)\s+(?:en|a|al)\s+(?:la\s+|el\s+)?(despensa|nevera|congelador)/i
  );
  if (m) {
    let name = m[1].trim();
    let quantity = '';
    const qm = name.match(/^(\d+(?:[.,]\d+)?)\s*(l\b|kg\b|g\b|ml\b|litros?|kilos?|gramos?|paquetes?|cajas?|latas?|botellas?|uds?|unidades?)\s+(?:de\s+)?(.+)$/i);
    if (qm) {
      quantity = `${qm[1]} ${qm[2]}`.trim();
      name = qm[3].trim();
    }
    const loc = normalize(m[2]);
    const location = loc === 'nevera' ? 'Nevera' : loc === 'congelador' ? 'Congelador' : 'Despensa';
    return {
      type: 'pantry',
      name,
      quantity,
      location,
      description: `Despensa: ${name}${quantity ? ` (${quantity})` : ''} → ${location}`,
    };
  }

  // "quedan 2 litros de leche" / "quedan 3 huevos en la nevera"
  let locM = n.match(/\s+en\s+(?:la\s+|el\s+)?(despensa|nevera|congelador)\s*$/);
  const updateBody = locM ? n.slice(0, locM.index).trim() : n;
  const updateLoc = locM ? locM[1] : '';
  m = updateBody.match(
    /^(?:quedan|queda|me\s+quedan|hay)\s+(\d+(?:[.,]\d+)?)\s*([a-z]+)?\s+(?:de\s+)?(.+)$/
  );
  if (m) {
    const qty = `${m[1]}${m[2] ? ` ${m[2]}` : ''}`;
    const itemName = m[3].trim();
    return {
      type: 'pantry_update',
      name: itemName,
      quantity: qty,
      locationHint: updateLoc,
      description: `Despensa: quedan ${qty} de ${itemName}`,
    };
  }
  // "actualiza la cantidad de leche a 2 litros"
  m = n.match(
    /^(?:actualiza|actualizar|cambia|cambiar|pon|poner)\s+(?:la\s+cantidad\s+de\s+)?(.+?)\s+a\s+(\d+(?:[.,]\d+)?)\s*([a-z]+)?$/
  );
  if (m) {
    const qty = `${m[2]}${m[3] ? ` ${m[3]}` : ''}`;
    return {
      type: 'pantry_update',
      name: m[1].trim(),
      quantity: qty,
      locationHint: '',
      description: `Despensa: ${m[1].trim()} → ${qty}`,
    };
  }

  // "me comí el yogur" / "usé leche de la nevera"
  locM = n.match(/\s+(?:de|en)\s+(?:la\s+|el\s+)?(despensa|nevera|congelador)\s*$/);
  const consumeBody = locM ? n.slice(0, locM.index).trim() : n;
  const consumeLoc = locM ? locM[1] : '';
  m = consumeBody.match(
    /^(?:ya\s+)?(?:me\s+)?(?:comi|tome|bebi|use|consumi|acabe|termine)\s+(?:el\s+|la\s+|los\s+|las\s+|un\s+|una\s+)?(.+)$/
  );
  if (!m) {
    m = consumeBody.match(/^(?:tira|bota|desecha)\s+(?:el\s+|la\s+|los\s+|las\s+)?(.+?)\s+a\s+la\s+basura$/);
  }
  if (m) {
    const name = m[1].trim();
    if (name.length >= 2 && !/^\d/.test(name)) {
      return {
        type: 'pantry_consume',
        name,
        locationHint: consumeLoc,
        description: `Despensa: consumir ${name}${consumeLoc ? ` (${consumeLoc})` : ''}`,
      };
    }
  }
  return null;
}

function parsePlan(raw, n, base) {
  // "quita la cena del viernes"
  let m = n.match(
    /^(?:quita|quitar|borra|borrar|elimina|eliminar|limpia|vaciar)\s+(?:el\s+|la\s+)?(desayuno|comida|almuerzo|cena)\s+(?:del?\s+)?(.+)$/
  );
  if (m) {
    const slot = m[1] === 'desayuno' ? 'breakfast' : m[1] === 'cena' ? 'dinner' : 'lunch';
    const when = parseWhen(raw, base);
    const d = when?.date ?? base;
    const dateIso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
    return {
      type: 'plan_remove',
      date: dateIso,
      slot,
      description: `Quitar ${m[1]} del ${dateIso}`,
    };
  }

  if (!/^(?:pon|poner|apunta|apuntar|anota|anotar|anade|anadir|agenda|agendar|prepara|preparar)\b/.test(n)) return null;
  const slotMatch = n.match(/\b(desayuno|desayunar|cena|cenar|comida|comer|almuerzo|almorzar)\b/);
  const hasDate = /\b(?:hoy|mañana|manana|pasado\s+manana|lunes|martes|miercoles|jueves|viernes|sabado|domingo|semana)\b/.test(n);
  if (!slotMatch && !(hasDate && /\bmenu\b/.test(n))) return null;
  const slot = !slotMatch ? 'lunch'
    : /^(desayuno|desayunar)$/.test(slotMatch[1]) ? 'breakfast'
      : /^(cena|cenar)$/.test(slotMatch[1]) ? 'dinner'
        : 'lunch';
  const when = parseWhen(raw, base);
  const d = when?.date ?? base;
  const dateIso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  let dish = n
    .replace(/^(?:pon|poner|apunta|apuntar|anota|anotar|anade|anadir|agenda|agendar|prepara|preparar)\s+/, '')
    .replace(/\b(?:en\s+)?(?:el\s+)?menu\b/g, ' ')
    .replace(/\b(?:para\s+)?(?:el\s+|la\s+)?(?:desayuno|desayunar|cena|cenar|comida|comer|almuerzo|almorzar)\b/g, ' ')
    .replace(/\b(?:hoy|mañana|manana|pasado\s+manana|la\s+semana\s+que\s+viene|lunes|martes|miercoles|jueves|viernes|sabado|domingo|el|la|los|las|del|de|para|que\s+viene|proximo|proxima)\b/g, ' ')
    .replace(/\b(?:de\s+la|por\s+la)\s+(?:manana|tarde|noche)\b/g, ' ')
    .replace(/\s{2,}/g, ' ')
    .trim();
  if (!dish || dish.length < 2) return null;
  const slotLabel = slot === 'breakfast' ? 'desayuno' : slot === 'dinner' ? 'cena' : 'comida';
  return {
    type: 'plan',
    date: dateIso,
    slot,
    dish,
    description: `Menú del ${dateIso} (${slotLabel}): ${dish}`,
  };
}

function cleanExpenseTitle(raw) {
  let t = raw.trim();
  t = t.replace(/^(?:hoy\s+|ayer\s+)?(?:(?:he|hemos)\s+)?(?:pagu[eé]|pagad[oa]|pagamos|gast[eé]|gastad[oa]|gastamos|compr[eé]|cost[oó]|factura(?: de)?)\s+/i, '');
  t = t.replace(/^(?:de\s+)?(?:\$|€)?\s*\d+(?:[.,]\d+)*\s*(?:€|\$|euros?|pesos?|d[oó]lares?)?\s*/i, '');
  t = t.replace(/^(?:de|en|por|para)\s+/i, '');
  t = t.replace(/\s{2,}/g, ' ').trim();
  if (!t) return 'Gasto';
  return t.charAt(0).toUpperCase() + t.slice(1);
}

function cleanIncomeTitle(raw) {
  let t = String(raw ?? '').trim();
  t = t.replace(
    /^(?:(?:agrega|agregar|añade|añadir|anota|anotar|apunta|apuntar|registra|registrar|mete|meteme|agrégame)\s+)?(?:(?:un|una|el|la|mi|nuevo|nueva)\s+)*(?:ingreso|ganancia|cobro)(?:\s+de)?\s*/i,
    ''
  );
  t = t.replace(
    /^(?:recib[ií]|cobr[eé]|gan[eé]|me\s+pagaron|nos\s+pagaron|me\s+entr[oó]|entr[oó])\s+(?:un\s+|una\s+|el\s+|la\s+|dinero\s+|plata\s+)?/i,
    ''
  );
  t = t.replace(/(?:[$€]\s*)?\d+(?:[.,]\d+)*(?:\s*(?:€|euros?|pesos?|d[oó]lares?|usd|mxn))?/i, ' ');
  t = t.replace(/\b(?:que\s+es\s+|que\s+)?(?:al?\s+nombre\s+de|para)\s+[a-záéíóúüñ]+\b/gi, ' ');
  t = t.replace(/\b(?:que|es|son|nuevo|nueva|un|una|unos|unas|el|la|los|las|al|del|de|por|en|concepto)\b/gi, ' ');
  t = t.replace(/\s{2,}/g, ' ').trim();
  t = t.replace(/^(?:su|mi|nuestro|nuestra)\s+/i, '');
  t = t.replace(/[.,;:]+$/g, '').replace(/\s{2,}/g, ' ').trim();
  if (!t) return 'Ingreso';
  return t.charAt(0).toUpperCase() + t.slice(1);
}

function parseIncome(raw, n) {
  // Un gasto o compra con la palabra "ingreso" (entrada al museo) no es un ingreso.
  if (/(?:pague|pago|pagado|pagamos|gaste|gastado|gastamos|compre|comprado|comprar|costo|factura)/.test(n)) {
    return null;
  }
  const signal =
    /(?:\bingres(?:e|o|ar|ado|aron|a)\b|\brecib(?:i|io|ir|ido)\b|\bcobr(?:e|o|ar|ado)\b|\bme\s+pagaron\b|\bnos\s+pagaron\b|\bme\s+entr(?:o|aron)\s+(?:dinero|plata)\b|\bentr(?:o|aron)\s+(?:dinero|plata)\b|\bgan(?:e|o|amos|ancia|ado)\b)/;
  if (!signal.test(n)) return null;
  const amount = parseAmount(raw);
  if (amount === null || amount <= 0) return null;
  const forName = extractForName(raw);
  const title = cleanIncomeTitle(raw);
  const forTxt = forName ? ` para ${forName}` : '';
  const titleTxt = title !== 'Ingreso' ? ` (${title})` : '';
  return {
    type: 'income',
    title,
    amount,
    forName,
    description: `Registrar ingreso de ${amount}${forTxt}${titleTxt}`,
  };
}

export function parseIntent(text, base = new Date()) {
  const spoken = cleanSpeech(text);
  if (!spoken) return null;
  const raw = toDigits(spoken);
  const n = canonicalLists(normalize(raw));

  // --- cancelar cita médica o evento ---
  const cancel = parseCancel(raw, n, base);
  if (cancel) return cancel;

  // --- completar / quitar elemento de una lista ---
  if (/(?:^|\s)de\s+la\s+lista\b/.test(n)) {
    const remove = parseListRemove(raw, n);
    if (remove) return remove;
  }
  const done = parseListDone(raw, n);
  if (done) return done;

  // --- abonar a una deuda (antes que gasto, porque empieza por "pagué") ---
  const payment = parseDebtPayment(raw, n);
  if (payment) return payment;

  // --- mensajes directos o al chat familiar ---
  const msg = parseMessage(spoken);
  if (msg) return msg;

  // --- ingreso ---
  const inc = parseIncome(raw, n);
  if (inc) return inc;

  // --- navegar por voz ---
  const nav = parseNavigate(raw, n);
  if (nav) return nav;

  // --- compartir ubicación ---
  if (
    /^(?:comparte|compartir|comparteme|comparteme\s+mi|envia|envía|manda|publica|actualiza)\s+(?:mi\s+|la\s+)?ubicacion\b/.test(n)
    || /^(?:donde\s+estoy|estoy\s+aqui|comparte\s+donde\s+estoy)\b/.test(n)
  ) {
    return { type: 'location', description: 'Compartir mi ubicación con la familia' };
  }

  // --- signos vitales ---
  const vital = parseVital(raw, n);
  if (vital) return vital;

  // --- expediente médico ---
  if (
    /(alergia|alérgic|alergic|vacuna|medicamento|medicación|medicacion|pastilla|expediente|asma|diabetes|hipertensión|hipertension)/.test(n)
    && /(anota|añade|agrega|apunta|apúntame|guarda|registrar|registra|expediente|toma|es alérgic|es alergic|es alerg)/.test(n)
  ) {
    let kind = 'nota';
    if (/alergia|alérgic|alergic/.test(n)) kind = 'alergia';
    else if (/vacuna/.test(n)) kind = 'vacuna';
    else if (/medicamento|medicación|medicacion|pastilla/.test(n)) kind = 'medicacion';
    else if (/asma|diabetes|hipertensión|hipertension|condición|condicion/.test(n)) kind = 'condicion';
    const detailM = raw.match(/cada\s+\d+\s+horas?|cada\s+\d+\s+días?|dosis[:\s].*/i);
    return {
      type: 'record',
      kind,
      title: cleanTitle(raw) || raw.trim(),
      detail: detailM ? detailM[0] : '',
      forName: extractForName(raw),
      description: `Expediente (${kind}): ${cleanTitle(raw) || raw.trim()}`,
    };
  }

  // --- menú / comidas ---
  const plan = parsePlan(raw, n, base);
  if (plan) return plan;

  // --- despensa: añadir, consumir, actualizar cantidad ---
  const pantry = parsePantry(raw, n);
  if (pantry) return pantry;

  // --- gasto ---
  if (/(pagué|pague|pagado|pagamos|gasté|gaste|gastado|gastamos|gasto|compré|compre|costó|costo|factura)/.test(n)) {
    const num = n.match(/(\d+(?:[.,]\d+)*)/);
    if (num) {
      const amount = parseAmount(num[1]);
      let category = '';
      const catMap = [
        ['super', 'Supermercado'], ['mercado', 'Supermercado'], ['fruter', 'Supermercado'],
        ['carnicer', 'Supermercado'], ['panader', 'Supermercado'],
        ['gasolin', 'Coche'], ['combustibl', 'Coche'], ['taller', 'Coche'],
        ['mecanic', 'Coche'], ['coche', 'Coche'], ['taxi', 'Coche'],
        ['autobus', 'Coche'], ['estacionamiento', 'Coche'], ['peaje', 'Coche'],
        ['farmacia', 'Salud'], ['medic', 'Salud'], ['doctor', 'Salud'],
        ['dentista', 'Salud'], ['hospital', 'Salud'], ['optica', 'Salud'],
        ['restaur', 'Ocio'], ['cine', 'Ocio'], ['cafe', 'Ocio'], ['helado', 'Ocio'],
        ['cumpleanos', 'Regalos'], ['regalo', 'Regalos'],
        ['colegio', 'Colegio'], ['escuela', 'Colegio'], ['libro', 'Colegio'],
        ['luz', 'Servicios'], ['agua', 'Servicios'], ['gas', 'Servicios'],
        ['internet', 'Servicios'], ['telefono', 'Servicios'],
        ['electricidad', 'Servicios'], ['renta', 'Hogar'], ['alquiler', 'Hogar'],
        ['mueble', 'Hogar'], ['ferreter', 'Hogar'], ['casa', 'Hogar'],
        ['ropa', 'Ropa'], ['zapato', 'Ropa'], ['mascota', 'Mascotas'], ['veterinar', 'Mascotas'],
      ];
      for (const [k, cat] of catMap) {
        if (n.includes(k)) { category = cat; break; }
      }
      return {
        type: 'expense',
        title: cleanExpenseTitle(raw),
        amount,
        category,
        description: `Registrar gasto de ${amount}${category ? ` (${category})` : ''}`,
      };
    }
  }

  // --- deuda nueva ---
  const debt = parseDebt(raw, n);
  if (debt) return debt;

  // --- añadir a lista ---
  const lm = raw.match(
    /(?:añade|añádeme|añademe|apunta|apúntame|apuntame|anota|méteme|meteme|mete|ponme|pon|agrega|agrégame|agregame)\s+(?:que\s+)?(?:comprar\s+)?(.+?)\s+(?:a|en|al)\s+(?:la\s+|las\s+)?(?:lista\s+de\s+)?(?:la\s+|las\s+)?(?:lista|compras?|carrito|tareas?)\b(?:\s+de\s+(compras|tareas))?/i
  );
  if (lm) {
    const rest = raw.slice(lm.index + lm[0].length).trim();
    const extra = /^(?:y|,)\s+/i.test(rest) ? splitItems(rest.replace(/^(?:y|,)\s+/i, '')) : [];
    const items = [...splitItems(lm[1]), ...extra];
    const kind = /(?:tareas?|quehacer)/.test(n) || lm[1] === 'tareas' ? 'todo' : 'shopping';
    return {
      type: 'list',
      text: items[0] ?? lm[1].trim(),
      items: items.length ? items : [lm[1].trim()],
      kind,
      forName: extractForName(raw),
      description: `Añadir ${items.length > 1 ? `${items.length} cosas` : `"${lm[1].trim()}"`} a ${kind === 'todo' ? 'Tareas' : 'Compras'}`,
    };
  }

  // --- falta algo: "necesitamos huevos", "falta leche" → Compras ---
  const need = raw.match(/^(?:necesitamos|necesito|nos falta|me falta|falta|faltan|hace falta|hacen falta)\s+(.+)$/i);
  if (need) {
    const body = need[1].replace(/^(?:comprar\s+)?(?:el\s+|la\s+|los\s+|las\s+|unos\s+|unas\s+)?/i, '').trim();
    const words = body.split(/\s+/);
    const hasDateOrPurpose = /\b(?:de|que|a|para|en|con|por|mañana|manana|hoy|lunes|martes|miercoles|miércoles|jueves|viernes|sabado|sábado|domingo|cita|las|hacer)\b/i.test(body);
    if (words.length <= 3 && body.length >= 2 && !hasDateOrPurpose && !/(?:ar|er|ir)$/i.test(words[0])) {
      const items = splitItems(body);
      return {
        type: 'list',
        text: items[0],
        items,
        kind: 'shopping',
        forName: null,
        description: `Añadir ${items.length > 1 ? `${items.length} cosas` : `"${items[0]}"`} a Compras`,
      };
    }
  }

  // --- cita médica o evento ---
  if (/(cita|agenda|agendar|reunión|reunion|reserva|evento|quedo|partido|entrenamiento|turno|recuérdame el|recordar el)/.test(n)) {
    const when = parseWhen(raw, base);
    const isMedical = /(médic|medic|doctor|doctora|dentista|pediatr|analítica|analitica|revisión médica|revision medica|médica|medica)/.test(n);
    const title = cleanTitle(raw) || (isMedical ? 'Cita médica' : 'Evento');
    {
      const whenTxt = when ? `${when.matched}${when.time ? ` a las ${when.time}` : ''}` : '';
      return {
        type: isMedical ? 'appointment' : 'event',
        title,
        when,
        forName: when?.forName ?? extractForName(raw),
        recurrence: when?.recurrence ?? '',
        description: isMedical
          ? `Cita médica: ${title}${whenTxt ? ` — ${whenTxt}` : ''}`
          : `Evento: ${title}${whenTxt ? ` — ${whenTxt}` : ''}`,
      };
    }
  }

  // --- tarea: "recuérdame llamar al fontanero" ---
  const tm = raw.match(
    /^(?:recuérdame|recuerdame|acuérdame|acuerdame|no olvidar(?:me)?|tengo que|hay que)\s+(?:de\s+)?(.{3,80})$/i
  );
  if (tm) {
    let text = cleanTitle(tm[1]).replace(/\s*[,;.]$/, '').trim();
    const forName = extractForName(text);
    if (forName) text = text.replace(new RegExp(`\\s+para\\s+${forName}\\s*$`, 'i'), '').trim();
    const buy = text.match(/^comprar\s+(.{2,})$/i);
    if (buy) {
      const items = splitItems(buy[1]);
      return {
        type: 'list',
        kind: 'shopping',
        text: items[0],
        items,
        forName: forName || extractForName(raw),
        description: `Añadir ${items.length > 1 ? `${items.length} cosas` : `"${items[0]}"`} a Compras`,
      };
    }
    if (text) {
      return {
        type: 'list',
        kind: 'todo',
        text,
        forName: forName || extractForName(raw),
        description: `Nueva tarea: ${text}`,
      };
    }
  }

  // --- reponer: "se acabó la leche" → Compras (y consume en despensa si existe) ---
  const sm = raw.match(
    /(?:se (?:nos )?acab[oó]|se termin[oó]|ya no hay|no (?:nos |me )?queda|no hay m[aá]s)\s+(?:el|la|los|las|del|de la)?\s*([a-záéíóúñ][a-záéíóúñ\s]{2,40}?)(?:\s+(?:ni|porque|y ya|,))?\s*$/i
  );
  if (sm) {
    const text = sm[1].toLowerCase();
    return {
      type: 'list',
      kind: 'shopping',
      text: `comprar ${text}`,
      forName: null,
      fromRestock: true,
      description: `Reponer "${text}" en Compras`,
    };
  }

  // --- compra directa: "compra pan" ---
  const cm = raw.match(/^compra(?:r)?\s+([a-záéíóúñ][a-záéíóúñ\s,]{1,50})$/i);
  if (cm && !/\d/.test(cm[1]) && !/(mañana|hoy|lunes|martes|miércoles|miercoles|jueves|viernes|sábado|sabado|domingo|a las|cita)/.test(n)) {
    const items = splitItems(cm[1].replace(/\s{2,}/g, ' ').trim());
    const text = items[0];
    return {
      type: 'list',
      kind: 'shopping',
      text,
      items,
      forName: null,
      description: `Añadir ${items.length > 1 ? `${items.length} cosas` : `"${text}"`} a Compras`,
    };
  }

  // --- "añade pan" sin destino → Compras (sin fechas ni cifras, para no tragarse otras órdenes) ---
  const bare = raw.match(/^(?:añade|añademe|añádeme|agrega|agregame|agrégame|apunta|apúntame|apuntame|ponme|mete|méteme|meteme)\s+(?:un\s+|una\s+|unos\s+|unas\s+|el\s+|la\s+|los\s+|las\s+)?(.{2,60})$/i);
  if (bare && !/\d/.test(bare[1]) && !/\b(?:mañana|manana|hoy|lunes|martes|miércoles|miercoles|jueves|viernes|sábado|sabado|domingo|semana|mes|cita|reunión|reunion|evento|cumpleaños|cumpleanos|de|que|para|en|a)\b/i.test(bare[1])) {
    const items = splitItems(bare[1]);
    return {
      type: 'list',
      kind: 'shopping',
      text: items[0],
      items,
      forName: null,
      description: `Añadir ${items.length > 1 ? `${items.length} cosas` : `"${items[0]}"`} a Compras`,
    };
  }

  // --- publicar en el muro ---
  const wm = spoken.match(/^(?:publica|publicar|anuncia|escribe\s+en\s+el\s+muro|pon\s+en\s+el\s+muro)\s+(?:que\s+)?(.{3,})$/i);
  if (wm) {
    const text = wm[1].trim();
    return {
      type: 'note',
      text,
      description: `Publicar en el muro: "${text.slice(0, 60)}"`,
    };
  }

  return null; // nota simple → publicar como mensaje
}
