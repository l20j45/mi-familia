// Rule-based intent parser (Spanish). Understands common family commands and
// maps them to app actions — all local, no AI service needed.

import { api, session } from './api.svelte.js';

const WEEKDAYS = {
  lunes: 1, martes: 2, miércoles: 3, miercoles: 3, jueves: 4,
  viernes: 5, sábado: 6, sabado: 6, domingo: 0,
};

const MONTHS = {
  enero: 1, febrero: 2, marzo: 3, abril: 4, mayo: 5, junio: 6,
  julio: 7, agosto: 8, septiembre: 9, setiembre: 9, octubre: 10,
  noviembre: 11, diciembre: 12,
};

function parseWhen(text, base = new Date()) {
  const t = text.toLowerCase();
  let date = null;
  let matched = '';

  // explicit numeric date: "el 15 de enero", "15/3", "20-01"
  const md = t.match(
    /\b(?:el\s+|día\s+)?(\d{1,2})\s+de\s+(enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre)\b/
  );
  const slash = t.match(/\b(\d{1,2})[\/\-](\d{1,2})\b/);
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
  } else if (/\bpasado mañana\b/.test(t)) {
    date = new Date(base); date.setDate(base.getDate() + 2); matched = 'pasado mañana';
  } else if (/\bmañana\b/.test(t)) {
    date = new Date(base); date.setDate(base.getDate() + 1); matched = 'mañana';
  } else if (/\bhoy\b/.test(t)) {
    date = new Date(base); matched = 'hoy';
  } else if (/\bla semana que viene\b|\bpróxima semana\b|\bproxima semana\b/.test(t)) {
    date = new Date(base); date.setDate(base.getDate() + 7); matched = 'la semana que viene';
  } else if (/\bel fin de semana\b|\bel sábado o domingo\b|\bel sabado o domingo\b/.test(t)) {
    let diff = (6 - base.getDay() + 7) % 7;
    if (diff === 0) diff = 7;
    date = new Date(base); date.setDate(base.getDate() + diff); matched = 'el fin de semana';
  } else {
    for (const [name, dow] of Object.entries(WEEKDAYS)) {
      if (new RegExp(`\\b${name}\\b`).test(t)) {
        let diff = (dow - base.getDay() + 7) % 7;
        if (diff === 0) diff = 7;
        date = new Date(base); date.setDate(base.getDate() + diff);
        matched = name;
        break;
      }
    }
  }
  if (!date) return null;
  date.setHours(0, 0, 0, 0);

  // time
  let time = null;
  const m = t.match(/a las?\s+(\d{1,2})(?:[:.](\d{2}))?/);
  if (m) {
    let h = +m[1];
    const min = m[2] ? +m[2] : 0;
    if (/(de la tarde|de la noche|por la tarde|por la noche)/.test(t) && h < 12) h += 12;
    time = `${String(h).padStart(2, '0')}:${String(min).padStart(2, '0')}`;
  } else if (/\bmedio\s?d[ií]a\b/.test(t)) {
    time = '12:00';
  } else if (/(de la tarde|por la tarde)/.test(t)) {
    time = '18:00';
  } else if (/(de la noche|por la noche)/.test(t)) {
    time = '21:00';
  } else if (/(de la mañana|por la mañana)/.test(t)) {
    time = '09:00';
  }

  // recurrence
  let recurrence = '';
  if (/todos los días|todos los dias|cada día|cada dia|a diario/.test(t)) recurrence = 'daily';
  else if (/cada semana|todas las semanas|semanal/.test(t)) recurrence = 'weekly';
  else if (/cada 2 semanas|cada dos semanas|quincenal/.test(t)) recurrence = 'biweekly';
  else if (/cada mes|todos los meses|mensual/.test(t)) recurrence = 'monthly';
  else if (/cada año|cada ano|todos los años|anual/.test(t)) recurrence = 'yearly';
  else if (/todos los (lunes|martes|miércoles|miercoles|jueves|viernes|sábados|sabados|domingos)/.test(t)) recurrence = 'weekly';

  // who: "para <nombre>" — resolved later against the member list
  const pm = text.match(/para\s+([a-záéíóúñ]{3,})\s*$/i);
  const forName = pm ? pm[1].toLowerCase() : null;

  return { date, time, matched, recurrence, forName };
}

function cleanTitle(text) {
  let t = text.trim();
  t = t.replace(
    /^(agenda|agéndame|agendame|apunta|apúntame|apuntame|apúntate|apúntale|crea|creame|creáme|recuérdame|recordarme|recuerdame|guarda|guárdame|meteme|méteme|anota|anótame|añade|añádeme)\s+/i,
    ''
  );
  t = t.replace(/^(me\s+)?(una\s+|un\s+|el\s+|la\s+)?(cita|evento|reunión|reunion|reserva)\s+/i, '');
  t = t.replace(/\s+(con|de|para)\s*$/i, '');
  t = t.replace(/\b(pasado mañana|mañana|hoy|la semana que viene|próxima semana|proxima semana|el fin de semana)\b/gi, '');
  t = t.replace(/\b(lunes|martes|miércoles|miercoles|jueves|viernes|sábado|sabado|domingo)\b/gi, '');
  t = t.replace(/\bel\s+\d{1,2}\s+de\s+\w+\b/gi, '');
  t = t.replace(/\b\d{1,2}[\/\-]\d{1,2}\b/g, '');
  t = t.replace(/\ba las?\s+\d{1,2}(?:[:.]\d{2})?\b/gi, '');
  t = t.replace(/\b(de la|por la)\s+(mañana|tarde|noche)\b/gi, '');
  t = t.replace(/\bmedio\s?d[ií]a\b/gi, '');
  t = t.replace(/\b(todos los días|todos los dias|cada día|cada dia|a diario|cada semana|todas las semanas|cada 2 semanas|cada dos semanas|cada mes|cada año|cada ano|semanal|mensual|anual)\b/gi, '');
  t = t.replace(/\bpara\s+[a-záéíóúñ]+\s*$/i, '');
  t = t.replace(/\s{2,}/g, ' ').replace(/^[\s,]+|[\s,]+$/g, '');
  return t || text.trim();
}

function parseDebt(raw, t) {
  // "le debo 20 a Juan" / "debo 20 euros a Juan" → yo le debo a Juan
  let m = raw.match(/(?:le\s+)?debo\s+(\d+(?:[.,]\d+)?)\s+a\s+([a-záéíóúñ]{3,})/i);
  if (m) {
    return {
      type: 'debt',
      iOwe: true,
      otherName: m[2].toLowerCase(),
      amount: parseFloat(m[1].replace(',', '.')),
      description: `Deuda: debes ${m[1]} a ${m[2]}`,
    };
  }
  // "Juan me debe 15" → Juan me debe
  m = raw.match(/([a-záéíóúñ]{3,})\s+me\s+debe\s+(\d+(?:[.,]\d+)?)/i);
  if (m) {
    return {
      type: 'debt',
      iOwe: false,
      otherName: m[1].toLowerCase(),
      amount: parseFloat(m[2].replace(',', '.')),
      description: `Deuda: ${m[1]} te debe ${m[2]}`,
    };
  }
  // "me debe 15 Juan"
  m = raw.match(/me\s+debe\s+(\d+(?:[.,]\d+)?)\s+([a-záéíóúñ]{3,})/i);
  if (m) {
    return {
      type: 'debt',
      iOwe: false,
      otherName: m[2].toLowerCase(),
      amount: parseFloat(m[1].replace(',', '.')),
      description: `Deuda: ${m[2]} te debe ${m[1]}`,
    };
  }
  return null;
}

export function parseIntent(text) {
  const raw = text.trim();
  if (!raw) return null;
  const t = raw.toLowerCase();

  // --- medical record: "anota alergia a la penicilina para daniel" ---
  if (
    /(alergia|alérgic|alergic|vacuna|medicamento|medicación|medicacion|pastilla|expediente|asma|diabetes|hipertensión|hipertension)/.test(t)
    && /(anota|añade|agrega|apunta|apúntame|guarda|registrar|registra|expediente|toma|es alérgic|es alergic|es alerg)/.test(t)
  ) {
    let kind = 'nota';
    if (/alergia|alérgic|alergic/.test(t)) kind = 'alergia';
    else if (/vacuna/.test(t)) kind = 'vacuna';
    else if (/medicamento|medicación|medicacion|pastilla/.test(t)) kind = 'medicacion';
    else if (/asma|diabetes|hipertensión|hipertension|condición|condicion/.test(t)) kind = 'condicion';
    const detailM = raw.match(/cada\s+\d+\s+horas?|cada\s+\d+\s+días?|dosis[:\s].*/i);
    return {
      type: 'record',
      kind,
      title: cleanTitle(raw),
      detail: detailM ? detailM[0] : '',
      forName: raw.match(/para\s+([a-záéíóúñ]+)\s*$/i)?.[1]?.toLowerCase() ?? null,
      description: `Expediente (${kind}): ${cleanTitle(raw)}`,
    };
  }

  // --- expense ---
  if (/(pagué|pague|gasto|compré|compre|costó|costo|factura)/.test(t)) {
    const num = t.match(/(\d+(?:[.,]\d+)?)/);
    if (num) {
      const amount = parseFloat(num[1].replace(',', '.'));
      let category = '';
      const catMap = [
        ['super', 'Supermercado'], ['gasolin', 'Coche'], ['combustibl', 'Coche'],
        ['taller', 'Coche'], ['mecánic', 'Coche'], ['mecanic', 'Coche'],
        ['farmacia', 'Salud'], ['médic', 'Salud'], ['medic', 'Salud'],
        ['restaur', 'Ocio'], ['cine', 'Ocio'], ['cumpleaños', 'Regalos'],
        ['regalo', 'Regalos'], ['colegio', 'Colegio'], ['cole ', 'Colegio'],
      ];
      for (const [k, cat] of catMap) {
        if (t.includes(k)) { category = cat; break; }
      }
      return {
        type: 'expense',
        title: cleanTitle(raw),
        amount,
        category,
        description: `Registrar gasto de ${amount}${category ? ` (${category})` : ''}`,
      };
    }
  }

  // --- debt: "le debo 20 a Juan", "Juan me debe 15" ---
  const debt = parseDebt(raw, t);
  if (debt) return debt;

  // --- list item ---
  const lm = raw.match(
    /(?:añade|añádeme|apunta|apúntame|anota|méteme|mete)\s+(?:que\s+)?(?:comprar\s+)?(.+?)\s+(?:a\s+la\s+lista|en\s+la\s+lista|al\s+carrito|a\s+las?\s+compras)/i
  );
  if (lm) {
    const kind = /(tareas?|quehacer)/.test(t) ? 'todo' : 'shopping';
    return {
      type: 'list',
      text: lm[1].trim(),
      kind,
      forName: raw.match(/para\s+([a-záéíóúñ]+)\s*$/i)?.[1]?.toLowerCase() ?? null,
      description: `Añadir "${lm[1].trim()}" a ${kind === 'todo' ? 'Tareas' : 'Compras'}`,
    };
  }

  // --- pantry: "mete 2 litros de leche en la nevera" ---
  const pm = raw.match(
    /(?:mete|méteme|añade|añádeme|apunta|apúntame|anota)\s+(?:que\s+)?(.+?)\s+(?:en|a|al)\s+(?:la\s+|el\s+)?(despensa|nevera|congelador)/i
  );
  if (pm) {
    let name = pm[1].trim();
    let quantity = '';
    const qm = name.match(/^(\d+(?:[.,]\d+)?)\s*(l\b|kg\b|g\b|ml\b|litros?|kilos?|gramos?|paquetes?|cajas?|latas?|botellas?|uds?|unidades?)\s+(?:de\s+)?(.+)$/i);
    if (qm) {
      quantity = `${qm[1]} ${qm[2]}`.trim();
      name = qm[3].trim();
    }
    const loc = pm[2].toLowerCase();
    const location = loc === 'nevera' ? 'Nevera' : loc === 'congelador' ? 'Congelador' : 'Despensa';
    return {
      type: 'pantry',
      name,
      quantity,
      location,
      description: `Despensa: ${name}${quantity ? ` (${quantity})` : ''} → ${location}`,
    };
  }

  // --- event / appointment ---
  if (/(cita|agenda|agendar|reunión|reunion|reserva|evento|quedo|partido|entrenamiento|turno|recuérdame el|recordar el)/.test(t)) {
    const when = parseWhen(t);
    const title = cleanTitle(raw);
    if (title) {
      const isMedical = /(médic|medic|doctor|doctora|dentista|pediatr|analítica|analitica|revisión médica|revision medica|médica)/.test(t);
      const whenTxt = when ? `${when.matched}${when.time ? ` a las ${when.time}` : ''}` : '';
      return {
        type: isMedical ? 'appointment' : 'event',
        title,
        when,
        recurrence: when?.recurrence ?? '',
        description: isMedical
          ? `Cita médica: ${title}${whenTxt ? ` — ${whenTxt}` : ''}`
          : `Evento: ${title}${whenTxt ? ` — ${whenTxt}` : ''}`,
      };
    }
  }

  // --- task: "recuérdame llamar al fontanero", "tengo que pagar el agua" ---
  const tm = raw.match(
    /^(?:recuérdame|recuerdame|acuérdame|acuerdame|no olvidar(?:me)?|tengo que|hay que)\s+(?:de\s+)?(.{3,80})$/i
  );
  if (tm) {
    const text = tm[1].replace(/\s*[,;.]$/, '').trim();
    if (text) {
      return {
        type: 'list',
        kind: 'todo',
        text,
        forName: raw.match(/para\s+([a-záéíóúñ]+)\s*$/i)?.[1]?.toLowerCase() ?? null,
        description: `Nueva tarea: ${text}`,
      };
    }
  }

  // --- restock: "se acabó la leche", "ya no hay papel" → Compras ---
  const sm = raw.match(
    /(?:se acab[oó]|se termin[oó]|ya no hay|no queda)\s+(?:el|la|los|las|del|de la)?\s*([a-záéíóúñ][a-záéíóúñ\s]{2,40}?)(?:\s+(?:ni|porque|y ya|,))?\s*$/i
  );
  if (sm) {
    const text = sm[1].toLowerCase();
    return {
      type: 'list',
      kind: 'shopping',
      text: `comprar ${text}`,
      forName: null,
      description: `Reponer "${text}" en Compras`,
    };
  }

  // --- direct shopping: "compra pan" (sin cifras ni fechas) ---
  const cm = raw.match(/^compra(?:r)?\s+([a-záéíóúñ][a-záéíóúñ\s]{1,50})$/i);
  if (cm && !/\d/.test(cm[1]) && !/(mañana|hoy|lunes|martes|miércoles|miercoles|jueves|viernes|sábado|sabado|domingo|a las|cita)/.test(cm[1])) {
    const text = cm[1].replace(/\s{2,}/g, ' ').trim();
    return {
      type: 'list',
      kind: 'shopping',
      text,
      forName: null,
      description: `Añadir "${text}" a Compras`,
    };
  }

  return null; // plain note → publish as message
}

function resolveMember(members, forName) {
  if (!forName || !members?.length) return null;
  return members.find(
    (m) => m.name.toLowerCase().split(' ')[0] === forName
      || m.username.toLowerCase() === forName
  ) ?? null;
}

export async function executeIntent(intent, text, lists, members = []) {
  const todayIso = new Date().toISOString().slice(0, 10);

  if (intent.type === 'expense') {
    // Las categorías las define la familia: se elige una existente según la pista
    let cats = [];
    try {
      cats = await api.get('/api/budget/categories');
    } catch { /* el aviso de error sale al registrar */ }
    if (!cats.length) {
      return 'Primero crea una categoría de gasto en Gastos.';
    }
    const wanted = (intent.category || '').toLowerCase();
    const hit =
      cats.find((c) => c.name.toLowerCase() === wanted) ||
      (wanted
        ? cats.find(
            (c) =>
              c.name.toLowerCase().includes(wanted) ||
              wanted.includes(c.name.toLowerCase())
          )
        : null) ||
      cats[0];
    await api.post('/api/budget', {
      title: intent.title,
      amount: intent.amount,
      category: hit.name,
      day: todayIso,
      member_id: null,
    });
    return `Gasto registrado: ${intent.title} (${intent.amount}) — ${hit.name}`;
  }

  if (intent.type === 'list') {
    let target = lists.find((l) => l.kind === intent.kind);
    if (!target) {
      target = await api.post('/api/lists', {
        name: intent.kind === 'todo' ? 'Tareas' : 'Compras',
        kind: intent.kind,
      });
    }
    const member = resolveMember(members, intent.forName);
    await api.post(`/api/lists/${target.id}/items`, {
      text: intent.text,
      member_id: member?.id ?? null,
    });
    return `Añadido a ${target.name}${member ? ` (para ${member.name})` : ''}: ${intent.text}`;
  }

  if (intent.type === 'debt') {
    const other = resolveMember(members, intent.otherName);
    if (!other) {
      return `No encontré a ningún miembro llamado "${intent.otherName}"`;
    }
    const [lender, debtor] = intent.iOwe ? [other, session.member] : [session.member, other];
    await api.post('/api/debts', {
      lender_id: lender.id,
      debtor_id: debtor.id,
      amount: intent.amount,
      description: intent.description.replace(/^Deuda: /, ''),
      day: todayIso,
    });
    return intent.iOwe
      ? `Anotado: le debes ${intent.amount} a ${other.name}`
      : `Anotado: ${other.name} te debe ${intent.amount}`;
  }

  if (intent.type === 'pantry') {
    await api.post('/api/pantry', {
      name: intent.name,
      location: intent.location,
      quantity: intent.quantity,
      expires: null,
    });
    return `Despensa: ${intent.name}${intent.quantity ? ` (${intent.quantity})` : ''} — ${intent.location}`;
  }

  if (intent.type === 'record') {
    const member = resolveMember(members, intent.forName) ?? session.member;
    await api.post('/api/medical/records', {
      member_id: member.id,
      kind: intent.kind,
      title: intent.title,
      detail: intent.detail,
      day: todayIso,
    });
    return `Añadido al expediente de ${member.name}: ${intent.title}`;
  }

  if (intent.type === 'event') {
    const when = intent.when;
    const d = when?.date ?? new Date();
    const dateIso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
    const time = when?.time ?? null;
    const start = time ? `${dateIso}T${time}` : dateIso;
    await api.post('/api/events', {
      title: intent.title,
      all_day: !time,
      start,
      end: start,
      member_id: null,
      recurrence: intent.recurrence ?? '',
    });
    return `Evento creado: ${intent.title} — ${dateIso}${time ? ` ${time}` : ' (todo el día)'}${intent.recurrence ? ` (se repite)` : ''}`;
  }

  if (intent.type === 'appointment') {
    const when = intent.when;
    const d = when?.date ?? new Date();
    const dateIso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
    const time = when?.time ?? '10:00';
    const member = resolveMember(members, intent.forName) ?? session.member;
    await api.post('/api/medical/appointments', {
      member_id: member.id,
      title: intent.title,
      at: `${dateIso}T${time}`,
      status: 'scheduled',
    });
    return `Cita médica creada para ${member.name}: ${intent.title} — ${dateIso} ${time}`;
  }

  return null;
}
