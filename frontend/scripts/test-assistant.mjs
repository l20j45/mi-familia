// Pruebas del intérprete de voz/texto (sin navegador ni API).
import assert from 'node:assert/strict';
import { parseIntent as parseRaw } from '../src/lib/assistantParse.js';

const BASE = new Date(2026, 11, 18, 10, 0, 0); // viernes 18 dic 2026
const parseIntent = (text) => parseRaw(text, BASE);

let count = 0;
function eq(actual, expected, msg) {
  count += 1;
  assert.deepEqual(actual, expected, msg);
}
function ok(actual, msg) {
  count += 1;
  assert.equal(actual, true, msg);
}

// Fechas y horas
{
  const i = parseIntent('cita con el dentista el lunes por la mañana');
  eq(i.type, 'appointment');
  eq(i.when.date.getDay(), 1, 'lunes por la mañana debe ser lunes, no mañana');
  eq(i.when.time, '09:00');
  eq(i.title, 'dentista');
}
{
  const i = parseIntent('reunión mañana a las 5 de la tarde');
  eq(i.type, 'event');
  eq(i.when.date.getDate(), 19);
  eq(i.when.time, '17:00');
}
{
  const i = parseIntent('cita médica en 3 días a las 10:30');
  eq(i.type, 'appointment');
  eq(i.when.date.getDate(), 21);
  eq(i.when.time, '10:30');
}
{
  const i = parseIntent('recuérdame pagar el agua el viernes a las 5 y media');
  eq(i.type, 'list');
  eq(i.kind, 'todo');
  eq(i.text, 'pagar el agua');
}

// Gastos
{
  const i = parseIntent('pagué 250 de luz');
  eq(i.type, 'expense');
  eq(i.amount, 250);
  eq(i.category, 'Servicios');
  eq(i.title, 'Luz');
  const f = parseIntent('gasté 45,50 en farmacia');
  eq(f.category, 'Salud');
  eq(f.title, 'Farmacia');
  eq(parseIntent('pagué 120 de super').title, 'Super');
}

// Listas: añadir, hecho, quitar, vaciar
{
  const i = parseIntent('añade leche a la lista de compras');
  eq(i.type, 'list');
  eq(i.kind, 'shopping');
  eq(i.text, 'leche');
  const j = parseIntent('ya compré el pan');
  eq(j.type, 'list_done');
  eq(j.query, 'pan');
  const k = parseIntent('tacha la leche como hecha');
  eq(k.type, 'list_done');
  eq(k.query, 'leche');
  const l = parseIntent('quita el pan de la lista');
  eq(l.type, 'list_remove');
  eq(l.query, 'pan');
  const m = parseIntent('borra los hechos de la lista');
  eq(m.type, 'list_clear_done');
}

// Despensa
{
  const i = parseIntent('añade 2 litros de leche a la nevera');
  eq(i.type, 'pantry');
  eq(i.name, 'leche');
  eq(i.quantity, '2 litros');
  eq(i.location, 'Nevera');
  const j = parseIntent('me comí el yogur');
  eq(j.type, 'pantry_consume');
  eq(j.name, 'yogur');
  const k = parseIntent('quedan 3 huevos en la nevera');
  eq(k.type, 'pantry_update');
  eq(k.name, 'huevos');
  eq(k.locationHint, 'nevera');
  const l = parseIntent('se acabó la leche');
  eq(l.type, 'list');
  eq(l.fromRestock, true);
  eq(l.text, 'comprar leche');
}

// Mensajes
{
  const i = parseIntent('dile a María que llego tarde');
  eq(i.type, 'message');
  eq(i.toName, 'maría');
  eq(i.text, 'llego tarde');
  const j = parseIntent('manda un mensaje a Juan: compra pan');
  eq(j.toName, 'juan');
  eq(j.text, 'compra pan');
  const k = parseIntent('avisa a todos que hay pizza');
  eq(k.toName, null);
  eq(k.text, 'hay pizza');
  const l = parseIntent('avisa en el chat que ya llegué');
  eq(l.toName, null);
  eq(l.text, 'ya llegué');
  const m = parseIntent('avisa a la familia que hay pizza');
  eq(m.toName, null);
  eq(m.text, 'hay pizza');
  const n = parseIntent('dile a la abuela que llamo luego');
  eq(n.toName, 'abuela');
  eq(n.text, 'llamo luego');
}

// Navegación
for (const [text, view] of [
  ['abre el calendario', 'calendar'],
  ['ve a las listas', 'lists'],
  ['abre los gastos', 'budget'],
  ['muéstrame el mapa', 'map'],
  ['abre ajustes', 'settings'],
  ['abre la despensa', 'pantry'],
  ['llévame al chat', 'chat'],
  ['abre la lista de la compra', 'lists'],
]) {
  const i = parseIntent(text);
  eq(i?.type, 'navigate', text);
  eq(i.view, view, text);
}
eq(parseIntent('abre la puerta'), null);

// Deudas
{
  const i = parseIntent('le debo 20 a Juan');
  eq(i.type, 'debt');
  eq(i.iOwe, true);
  eq(i.amount, 20);
  eq(parseIntent('Juan me debe 15').iOwe, false);
  eq(parseIntent('le presté 30 a María').iOwe, false);
  const p = parseIntent('pagué 10 de la deuda con Juan');
  eq(p.type, 'debt_payment');
  eq(p.amount, 10);
  eq(p.otherName, 'juan');
  const q = parseIntent('aboné 25 a la deuda de María');
  eq(q.type, 'debt_payment');
  eq(q.otherName, 'maria');
}

// Vitales
{
  const p = parseIntent('mi peso es 72 kilos');
  eq(p.type, 'vital');
  eq(p.kind, 'peso');
  eq(p.value, 72);
  const t = parseIntent('tensión 120/80');
  eq(t.kind, 'presion');
  eq(t.value, 120);
  eq(t.value2, 80);
  eq(parseIntent('glucosa 95').kind, 'glucosa');
  eq(parseIntent('temperatura 37.5').kind, 'temperatura');
  eq(parseIntent('pulso 70').kind, 'pulso');
  eq(parseIntent('saturación 98').kind, 'saturacion');
  const talla = parseIntent('mido 1.75 m');
  eq(talla.kind, 'talla');
  eq(talla.value, 175);
}

// Menú
{
  const i = parseIntent('pon paella el jueves para comer');
  eq(i.type, 'plan');
  eq(i.slot, 'lunch');
  eq(i.dish, 'paella');
  eq(i.date, '2026-12-24');
  const j = parseIntent('apunta sopa para cenar mañana');
  eq(j.type, 'plan');
  eq(j.slot, 'dinner');
  eq(j.dish, 'sopa');
  eq(j.date, '2026-12-19');
  const k = parseIntent('quita la cena del viernes');
  eq(k.type, 'plan_remove');
  eq(k.slot, 'dinner');
}

// Cancelar
{
  const i = parseIntent('cancela la cita del dentista');
  eq(i.type, 'cancel');
  eq(i.kind, 'appointment');
  eq(i.query, 'dentista');
  const j = parseIntent('cancela mi cita médica de mañana');
  eq(j.kind, 'appointment');
  eq(j.date, '2026-12-19');
  const k = parseIntent('borra el evento reunión de vecinos');
  eq(k.type, 'cancel');
  eq(k.kind, 'event');
  ok(/reunion/.test(k.query));
}

// Ubicación, muro, expediente
eq(parseIntent('comparte mi ubicación').type, 'location');
eq(parseIntent('publica en el muro que ya llegamos').type, 'note');
{
  const i = parseIntent('anota alergia a la penicilina para daniel');
  eq(i.type, 'record');
  eq(i.kind, 'alergia');
  eq(i.forName, 'daniel');
}

// Sin intención → se publica como nota simple
eq(parseIntent('hola familia, qué tal el día'), null);

console.log(`OK: ${count} comprobaciones`);
