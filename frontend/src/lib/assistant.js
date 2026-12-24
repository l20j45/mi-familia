// Ejecutor de las acciones del asistente de voz/ texto.
// El intérprete de frases vive en assistantParse.js; aquí se habla con la API.

import { api, session } from './api.svelte.js';
import { parseIntent, normalize } from './assistantParse.js';

export { parseIntent };

function formatAmount(n) {
  const num = Number(n);
  if (!Number.isFinite(num)) return String(n ?? '');
  return new Intl.NumberFormat('es-ES', { maximumFractionDigits: 2 }).format(num);
}

function localDateIso(d = new Date()) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

function resolveMember(members, forName) {
  const q = normalize(forName);
  if (!q || !members?.length) return null;
  return (
    members.find((m) => normalize(m.name).split(/\s+/)[0] === q) ||
    members.find((m) => normalize(m.name) === q) ||
    members.find((m) => normalize(m.username) === q) ||
    members.find((m) => normalize(m.name).split(/\s+/).includes(q)) ||
    null
  );
}

function tokensOf(text) {
  return normalize(text)
    .split(/\s+/)
    .filter((t) => t.length > 2 && !['del', 'las', 'los', 'con', 'que', 'por', 'para', 'una', 'uno'].includes(t));
}

function matchesQuery(text, query) {
  const q = normalize(query);
  if (!q) return true;
  const target = normalize(text);
  if (target === q || target.includes(q) || q.includes(target)) return true;
  const tokens = tokensOf(query);
  return tokens.length > 0 && tokens.every((t) => target.includes(t));
}

function findListItem(lists, query, kindHint) {
  const q = normalize(query);
  if (!q) return null;
  const candidates = [];
  for (const list of lists ?? []) {
    if (kindHint && list.kind !== kindHint) continue;
    for (const item of list.items ?? []) {
      const text = normalize(item.text);
      let score = 0;
      if (text === q) score = 3;
      else if (text.includes(q) || q.includes(text)) score = 2;
      else {
        const tokens = tokensOf(query);
        if (tokens.length && tokens.every((t) => text.includes(t))) score = 1;
      }
      if (score) candidates.push({ list, item, score });
    }
  }
  if (!candidates.length) return null;
  candidates.sort(
    (a, b) => Number(a.item.done) - Number(b.item.done) || b.score - a.score
  );
  return candidates[0];
}

async function findPantryItem(name, locationHint = '') {
  let items = [];
  try {
    items = await api.get('/api/pantry');
  } catch {
    return null;
  }
  const q = normalize(name);
  const loc = normalize(locationHint);
  const wantsLoc = loc === 'nevera' ? 'Nevera' : loc === 'congelador' ? 'Congelador' : loc === 'despensa' ? 'Despensa' : '';
  const scored = (Array.isArray(items) ? items : [])
    .map((item) => {
      const text = normalize(item.name);
      let score = 0;
      if (text === q) score = 3;
      else if (text.includes(q) || q.includes(text)) score = 2;
      else if (tokensOf(name).length && tokensOf(name).every((t) => text.includes(t))) score = 1;
      if (score && wantsLoc && item.location === wantsLoc) score += 1;
      return { item, score };
    })
    .filter((x) => x.score > 0)
    .sort((a, b) => b.score - a.score);
  return scored[0]?.item ?? null;
}

function findEvent(events, intent) {
  const list = Array.isArray(events) ? events : [];
  const nowIso = new Date().toISOString();
  const candidates = list.filter((e) => {
    if (intent.date && String(e.start || '').slice(0, 10) !== intent.date) return false;
    return matchesQuery(e.title, intent.query);
  });
  if (!candidates.length) return null;
  candidates.sort((a, b) => {
    const aFuture = String(a.start || '') >= nowIso ? 0 : 1;
    const bFuture = String(b.start || '') >= nowIso ? 0 : 1;
    return aFuture - bFuture || String(a.start || '').localeCompare(String(b.start || ''));
  });
  return candidates[0];
}

async function findAppointment(intent) {
  let appts = [];
  try {
    appts = await api.get('/api/medical/appointments');
  } catch {
    return null;
  }
  const nowIso = new Date().toISOString();
  const candidates = (Array.isArray(appts) ? appts : []).filter((a) => {
    if (intent.date && String(a.at || '').slice(0, 10) !== intent.date) return false;
    return matchesQuery(a.title, intent.query);
  });
  if (!candidates.length) return null;
  candidates.sort((a, b) => {
    const aFuture = String(a.at || '') >= nowIso ? 0 : 1;
    const bFuture = String(b.at || '') >= nowIso ? 0 : 1;
    return aFuture - bFuture || String(a.at || '').localeCompare(String(b.at || ''));
  });
  return candidates[0];
}

async function findDebt(otherName) {
  let data = null;
  try {
    data = await api.get('/api/debts');
  } catch {
    return null;
  }
  const debts = Array.isArray(data?.debts) ? data.debts : [];
  const q = normalize(otherName);
  const matches = (d) =>
    normalize(d.lender_name).split(/\s+/)[0] === q ||
    normalize(d.debtor_name).split(/\s+/)[0] === q ||
    normalize(d.lender_name).includes(q) ||
    normalize(d.debtor_name).includes(q);
  const pending = debts.filter((d) => !d.settled && matches(d));
  // Primero mis deudas (yo soy quien debe); si no, las que me deben.
  return (
    pending.find((d) => d.debtor_id === session.member?.id) ||
    pending.find((d) => d.lender_id === session.member?.id) ||
    pending[0] ||
    null
  );
}

async function shareLocation() {
  const { getCurrentPositionCompat } = await import('./native.js');
  const pos = await new Promise((resolve, reject) => {
    getCurrentPositionCompat(resolve, () => reject(new Error('No se pudo obtener la ubicación')), {
      enableHighAccuracy: true,
      timeout: 12000,
      maximumAge: 60000,
    });
  });
  await api.post('/api/map/me', {
    lat: pos.coords.latitude,
    lng: pos.coords.longitude,
    label: 'Compartida por voz',
  });
}

export async function executeIntent(intent, text, lists, members = [], opts = {}) {
  const todayIso = localDateIso();

  if (intent.type === 'note') {
    await api.post('/api/chat', { text: intent.text });
    return 'Publicado en el muro';
  }

  if (intent.type === 'message') {
    let toMember = null;
    if (intent.toName) {
      toMember = resolveMember(members, intent.toName);
      if (!toMember) return `No encontré a ningún miembro llamado "${intent.toName}"`;
    }
    await api.post('/api/chat', {
      text: intent.text,
      to_id: toMember?.id ?? null,
    });
    return toMember
      ? `Mensaje enviado a ${toMember.name}`
      : 'Mensaje enviado al chat familiar';
  }

  if (intent.type === 'navigate') {
    if (typeof opts.goto === 'function') opts.goto(intent.view);
    return `Abriendo ${intent.label}`;
  }

  if (intent.type === 'location') {
    await shareLocation();
    return 'Ubicación compartida con la familia';
  }

  if (intent.type === 'vital') {
    const member = resolveMember(members, intent.forName) ?? session.member;
    await api.post('/api/medical/vitals', {
      member_id: member.id,
      kind: intent.kind,
      value: intent.value,
      value2: intent.value2,
      day: todayIso,
      notes: '',
    });
    return `Registrado ${intent.label}: ${intent.value}${intent.value2 ? `/${intent.value2}` : ''} ${intent.unit} (${member.name})`;
  }

  if (intent.type === 'debt_payment') {
    const debt = await findDebt(intent.otherName);
    if (!debt) return `No encontré una deuda pendiente con "${intent.otherName}"`;
    const updated = await api.post(`/api/debts/${debt.id}/payments`, {
      amount: intent.amount,
      day: todayIso,
      notes: 'Abono por voz',
    });
    const rest = updated?.remaining ?? Math.max(0, Number(debt.remaining || 0) - intent.amount);
    const label = debt.description || `Deuda con ${debt.lender_name === debt.debtor_name ? 'la persona' : ''}`.trim();
    return `Abono de ${intent.amount} registrado${label ? ` (${label})` : ''}. Queda ${Number(rest).toFixed(2)}`;
  }

  if (intent.type === 'list_done') {
    const found = findListItem(lists, intent.query, intent.kindHint);
    if (!found) return `No encontré "${intent.query}" en las listas`;
    if (found.item.done) return `Ya estaba hecho: ${found.item.text}`;
    await api.patch(`/api/lists/items/${found.item.id}`, { done: true });
    return `Hecho: ${found.item.text}`;
  }

  if (intent.type === 'list_remove') {
    const found = findListItem(lists, intent.query, intent.kindHint);
    if (!found) return `No encontré "${intent.query}" en las listas`;
    await api.del(`/api/lists/items/${found.item.id}`);
    return `Quitado de ${found.list.name}: ${found.item.text}`;
  }

  if (intent.type === 'list_clear_done') {
    let removed = 0;
    for (const list of lists ?? []) {
      if (intent.kindHint && list.kind !== intent.kindHint) continue;
      for (const item of list.items ?? []) {
        if (item.done) {
          await api.del(`/api/lists/items/${item.id}`);
          removed += 1;
        }
      }
    }
    return removed ? `Eliminados ${removed} hechos de la lista` : 'No había hechos que eliminar';
  }

  if (intent.type === 'pantry_consume') {
    const item = await findPantryItem(intent.name, intent.locationHint);
    if (!item) return `No encontré "${intent.name}" en la despensa`;
    await api.post(`/api/pantry/${item.id}/consume`, { member_id: session.member.id });
    return `Consumido: ${item.name} (${item.location})`;
  }

  if (intent.type === 'pantry_update') {
    const item = await findPantryItem(intent.name, intent.locationHint);
    if (!item) return `No encontré "${intent.name}" en la despensa`;
    await api.patch(`/api/pantry/${item.id}`, {
      name: item.name,
      location: item.location,
      quantity: intent.quantity,
      expires: item.expires ?? null,
    });
    return `Despensa: ${item.name} → ${intent.quantity}`;
  }

  if (intent.type === 'plan') {
    let recipes = [];
    try {
      recipes = await api.get('/api/recipes');
    } catch {
      /* la nota libre no necesita recetario */
    }
    const q = normalize(intent.dish);
    const recipe = (Array.isArray(recipes) ? recipes : []).find((r) => {
      const title = normalize(r.title);
      return title === q || title.includes(q) || q.includes(title);
    });
    await api.post('/api/plan', {
      date: intent.date,
      slot: intent.slot,
      recipe_id: recipe?.id ?? null,
      note: recipe ? '' : intent.dish,
    });
    return `Menú anotado: ${recipe?.title ?? intent.dish} — ${intent.date}`;
  }

  if (intent.type === 'plan_remove') {
    await api.post('/api/plan', {
      date: intent.date,
      slot: intent.slot,
      recipe_id: null,
      note: '',
    });
    return `Quitado del menú: ${intent.date}`;
  }

  if (intent.type === 'cancel') {
    if (intent.kind === 'appointment') {
      const appt = await findAppointment(intent);
      if (!appt) return 'No encontré esa cita médica';
      await api.del(`/api/medical/appointments/${appt.id}`);
      return `Cita médica eliminada: ${appt.title}`;
    }
    const event = findEvent(opts.events ?? [], intent);
    if (!event) return 'No encontré ese evento';
    await api.del(`/api/events/${event.base_id ?? event.id}`);
    return `Evento eliminado: ${event.title}`;
  }

  if (intent.type === 'income') {
    const member = resolveMember(members, intent.forName);
    await api.post('/api/finance/incomes', {
      title: intent.title,
      amount: intent.amount,
      day: todayIso,
      member_id: member?.id ?? null,
    });
    const who = member ? ` — ${member.name}` : '';
    const title = intent.title && intent.title !== 'Ingreso' ? `${intent.title} ` : '';
    return `Ingreso registrado: ${title}(${formatAmount(intent.amount)})${who}`;
  }

  if (intent.type === 'expense') {
    // Las categorías las define la familia: se elige una existente según la pista
    let cats = [];
    try {
      cats = await api.get('/api/budget/categories');
    } catch { /* el aviso de error sale al registrar */ }
    if (!cats.length) {
      return 'Primero crea una categoría de gasto en Gastos.';
    }
    const wanted = normalize(intent.category || '');
    const hit =
      cats.find((c) => normalize(c.name) === wanted) ||
      (wanted
        ? cats.find((c) => {
            const name = normalize(c.name);
            return name.includes(wanted) || wanted.includes(name);
          })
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
    if (intent.fromRestock) {
      try {
        const name = intent.text.replace(/^comprar\s+/i, '');
        const item = await findPantryItem(name);
        if (item) await api.post(`/api/pantry/${item.id}/consume`, { member_id: session.member.id });
      } catch {
        /* si no estaba en la despensa, igual se añade a Compras */
      }
    }
    let target = lists.find((l) => l.kind === intent.kind);
    if (!target) {
      target = await api.post('/api/lists', {
        name: intent.kind === 'todo' ? 'Tareas' : 'Compras',
        kind: intent.kind,
      });
    }
    const member = resolveMember(members, intent.forName);
    const known = [...(target.items ?? [])];
    const added = [];
    const repeated = [];
    for (const text of intent.items?.length ? intent.items : [intent.text]) {
      const duplicate = known.find((i) => !i.done && normalize(i.text) === normalize(text));
      if (duplicate) {
        repeated.push(duplicate.text);
        continue;
      }
      const created = await api.post(`/api/lists/${target.id}/items`, {
        text,
        member_id: member?.id ?? null,
      });
      known.push(created ?? { text, done: false });
      added.push(text);
    }
    const who = member ? ` (para ${member.name})` : '';
    if (!added.length) return `Ya estaba en ${target.name}: ${repeated.join(', ')}`;
    const repeatedTxt = repeated.length ? `. Ya estaban: ${repeated.join(', ')}` : '';
    return `Añadido a ${target.name}${who}: ${added.join(', ')}${repeatedTxt}`;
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
    const dateIso = localDateIso(d);
    const time = when?.time ?? null;
    const start = time ? `${dateIso}T${time}` : dateIso;
    const member = resolveMember(members, intent.forName ?? when?.forName);
    await api.post('/api/events', {
      title: intent.title,
      all_day: !time,
      start,
      end: start,
      member_id: member?.id ?? null,
      recurrence: intent.recurrence ?? '',
    });
    return `Evento creado: ${intent.title} — ${dateIso}${time ? ` ${time}` : ' (todo el día)'}${intent.recurrence ? ` (se repite)` : ''}${member ? ` · ${member.name}` : ''}`;
  }

  if (intent.type === 'appointment') {
    const when = intent.when;
    const d = when?.date ?? new Date();
    const dateIso = localDateIso(d);
    const time = when?.time ?? '10:00';
    const member = resolveMember(members, intent.forName ?? when?.forName) ?? session.member;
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
