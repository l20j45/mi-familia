<script>
  import { backguard } from '../lib/backguard.js';
  import Icon from './Icon.svelte';
 import { api, money } from '../lib/api.svelte.js';
 import { tempId, reconcile, takeById, patchById } from '../lib/optimistic.js';

 let { debt = null, members = [], people = [], debts = [], onsync = () => {}, onclose } = $props();

 const KINDS = [
  { key: 'familiar', label: 'Familiar' },
  { key: 'prestamo', label: 'Préstamo' },
  { key: 'tarjeta', label: 'Tarjeta de crédito' },
  { key: 'meses', label: 'Meses sin intereses' },
  { key: 'servicio', label: 'Servicio' },
 ];
 const EXTERNAL_COLOR = '#64748b';

 // svelte-ignore state_referenced_locally
 let kind = $state(debt?.kind ?? 'familiar');
 let debtorSel = $state('');
 let lenderSel = $state('');
 let debtorOther = $state('');
 let lenderOther = $state('');
 // svelte-ignore state_referenced_locally
 let amount = $state(debt?.amount ?? '');
 // svelte-ignore state_referenced_locally
 let description = $state(debt?.description ?? '');
 // svelte-ignore state_referenced_locally
 let dueDate = $state(debt?.due_date ?? '');
 // svelte-ignore state_referenced_locally
 let installments = $state(debt?.installments ? String(debt.installments) : '');
 // svelte-ignore state_referenced_locally
 let notes = $state(debt?.notes ?? '');
 let error = $state('');
 let busy = $state(false);

 const round2 = (n) => Math.round(n * 100) / 100;

 function kindLabel(key) {
 return KINDS.find((k) => k.key === key)?.label ?? key;
 }

 const monthlyPreview = $derived.by(() => {
 if (kind !== 'meses') return null;
 const total = parseFloat(String(amount).replace(',', '.'));
 const n = parseInt(String(installments), 10);
 if (!total || !n || n < 2) return null;
 return round2(total / n);
 });

 function pctOf(paid, total) {
 return total ? Math.min(100, Math.round((paid / total) * 1000) / 10) : 0;
 }

 function dueFlags(iso) {
 if (!iso) return { overdue: null, due_soon: null };
 const today = new Date(`${new Date().toISOString().slice(0, 10)}T00:00:00`);
 const days = Math.round((new Date(`${iso}T00:00:00`).getTime() - today.getTime()) / 86400000);
 return { overdue: days < 0, due_soon: days >= 0 && days <= 7 };
 }

 // Sustituye la deuda guardada en el array del padre y refresca su resumen
 function replace(saved) {
 if (!saved || saved.id == null) return;
 const i = debts.findIndex((d) => d.id === saved.id);
 if (i !== -1) debts[i] = saved;
 onsync();
 }

 // Resuelve el selector de una parte: miembro, persona externa existente o nueva
 async function resolveParty(sel, otherName, role) {
 if (!sel) throw new Error(role === 'debtor' ? 'Elige quién debe.' : 'Elige quién prestó.');
 if (sel === 'other') {
  const name = otherName.trim();
  if (!name) {
   throw new Error(
    role === 'debtor'
     ? 'Escribe el nombre de quien debe.'
     : 'Escribe el nombre de quien prestó o del banco/tarjeta.'
   );
  }
  let person = people.find((p) => p.name.toLowerCase() === name.toLowerCase());
  if (!person) {
   person = await api.post('/api/debts/people', { name });
   people.push(person);
  }
  return { id: null, person_id: person.id, name: person.name, color: EXTERNAL_COLOR, external: true };
 }
 const [type, rawId] = String(sel).split(':');
 const id = Number(rawId);
 if (type === 'm') {
  const m = members.find((x) => x.id === id);
  return { id, person_id: null, name: m?.name ?? '?', color: m?.color ?? EXTERNAL_COLOR, external: false };
 }
 const p = people.find((x) => x.id === id);
 return { id: null, person_id: id, name: p?.name ?? '?', color: EXTERNAL_COLOR, external: true };
 }

 async function save(e) {
 e.preventDefault();
 error = '';
 const value = parseFloat(String(amount).replace(',', '.'));
 if (!value || value <= 0) {
  error = 'Pon un importe válido.';
  return;
 }
 let months = 0;
 if (kind === 'meses') {
  months = parseInt(String(installments), 10);
  if (!months || months < 2 || months > 120) {
   error = 'Indica el número de meses (entre 2 y 120).';
   return;
  }
 }
 const body = {
  description: description.trim(),
  kind,
  installments: months,
  notes: notes.trim(),
  due_date: dueDate || null,
  amount: round2(value),
 };
 busy = true;

 if (debt?.id) {
  // Optimista: la ficha y el listado cambian ya; si falla se restaura
  const before = { ...debt };
  const paid = round2(before.paid ?? 0);
  const remaining = before.settled ? 0 : round2(Math.max(0, body.amount - paid));
  const monthly = kind === 'meses' ? round2(body.amount / months) : null;
  const monthsPaid = kind === 'meses'
   ? (before.settled ? months : Math.min(months, Math.floor((paid + 0.005) / (body.amount / months))))
   : 0;
  patchById(debts, debt.id, {
   description: body.description,
   kind: body.kind,
   kind_label: kindLabel(body.kind),
   installments: kind === 'meses' ? months : 0,
   monthly_amount: monthly,
   installments_paid: monthsPaid,
   installments_left: kind === 'meses' ? Math.max(0, months - monthsPaid) : 0,
   notes: body.notes,
   due_date: body.due_date,
   amount: body.amount,
   remaining,
   pct: pctOf(paid, body.amount),
   ...(before.settled ? { overdue: null, due_soon: null } : dueFlags(body.due_date)),
  });
  onsync();
  try {
   const saved = await api.patch(`/api/debts/${debt.id}`, body);
   replace(saved);
   onclose();
  } catch (err) {
   error = err.message;
   patchById(debts, debt.id, before);
   onsync();
  } finally {
   busy = false;
  }
  return;
 }

 let lender;
 let debtor;
 try {
  debtor = await resolveParty(debtorSel, debtorOther, 'debtor');
  lender = await resolveParty(lenderSel, lenderOther, 'lender');
 } catch (err) {
  error = err.message;
  busy = false;
  if (!String(err.message).includes('Elige') && !String(err.message).includes('Escribe')) {
   // p. ej. persona duplicada creada desde otro dispositivo: recargar lista
   try {
    const fresh = await api.get('/api/debts/people');
    people.splice(0, people.length, ...(fresh ?? []));
   } catch { /* sin red */ }
  }
  return;
 }
 if (lender.id != null && lender.id === debtor.id) {
  error = 'El deudor y el prestamista no pueden ser la misma persona.';
  busy = false;
  return;
 }
 if (lender.person_id != null && lender.person_id === debtor.person_id) {
  error = 'El deudor y el prestamista no pueden ser la misma persona.';
  busy = false;
  return;
 }

 // Optimista: la deuda nueva aparece en el listado antes de la petición
 const monthly = kind === 'meses' ? round2(body.amount / months) : null;
 const tmp = {
  id: tempId('debt'),
  lender_id: lender.id,
  lender_person_id: lender.person_id,
  lender_name: lender.name,
  lender_color: lender.color,
  lender_external: lender.external,
  debtor_id: debtor.id,
  debtor_person_id: debtor.person_id,
  debtor_name: debtor.name,
  debtor_color: debtor.color,
  debtor_external: debtor.external,
  amount: body.amount,
  paid: 0,
  remaining: body.amount,
  pct: 0,
  description: body.description,
  kind: body.kind,
  kind_label: kindLabel(body.kind),
  installments: kind === 'meses' ? months : 0,
  monthly_amount: monthly,
  installments_paid: 0,
  installments_left: kind === 'meses' ? months : 0,
  notes: body.notes,
  due_date: body.due_date,
  settled: false,
  day: new Date().toISOString().slice(0, 10),
  payments: [],
  ...dueFlags(body.due_date),
 };
 debts.unshift(tmp);
 onsync();
 try {
  const saved = await api.post('/api/debts', {
   lender_id: lender.id,
   lender_person_id: lender.person_id,
   debtor_id: debtor.id,
   debtor_person_id: debtor.person_id,
   ...body,
  });
  reconcile(debts, tmp.id, saved);
  onsync();
  onclose();
 } catch (err) {
  error = err.message;
  takeById(debts, tmp.id);
  onsync();
 } finally {
  busy = false;
 }
 }

 async function remove() {
 if (!confirm('¿Eliminar esta deuda y todos sus abonos?')) return;
 error = '';
 busy = true;
 // Optimista: desaparece del listado y del resumen ya
 const gone = takeById(debts, debt.id);
 onsync();
 try {
  await api.del(`/api/debts/${debt.id}`);
  onclose();
 } catch (err) {
  error = err.message;
  busy = false;
  if (gone) {
   debts.splice(Math.min(gone.index, debts.length), 0, gone.value);
   onsync();
  }
 }
 }
</script>

<!-- unslop-anything-ignore clickable-div -->
<div class="overlay" use:backguard={onclose} role="dialog" aria-modal="true" tabindex="-1" onclick={(e) => e.target === e.currentTarget && onclose()} onkeydown={(e) => e.key === 'Escape' && onclose()}>
 <form class="modal" onsubmit={save}>
 <h3>{debt?.id ? 'Editar deuda': 'Nueva deuda'}</h3>

 <label>
 Tipo
 <select bind:value={kind}>
 {#each KINDS as k (k.key)}<option value={k.key}>{k.label}</option>{/each}
 </select>
 </label>

 {#if kind === 'tarjeta'}
 <p class="hint">Deuda de tarjeta: elige a quién se le debe (banco o tarjeta) y anota el importe total.</p>
 {/if}
 {#if kind === 'meses'}
 <p class="hint">Compra a meses sin intereses: anota el importe total y en cuántos meses la pagas.</p>
 {/if}

 {#if !debt?.id}
 <div class="row">
 <label>
 ¿Quién debe?
 <select bind:value={debtorSel} required>
 <option value="">—</option>
 {#each members as m (m.id)}<option value={`m:${m.id}`}>{m.name}</option>{/each}
 {#each people as p (p.id)}<option value={`p:${p.id}`}>{p.name}</option>{/each}
 <option value="other">Otra persona…</option>
 </select>
 </label>
 <label>
 {kind === 'tarjeta' ? '¿A quién le debe? (banco/tarjeta)' : kind === 'prestamo' ? '¿Quién le prestó?' : kind === 'meses' ? '¿A quién le debe?' : '¿Quién prestó?'}
 <select bind:value={lenderSel} required>
 <option value="">—</option>
 {#each members as m (m.id)}<option value={`m:${m.id}`}>{m.name}</option>{/each}
 {#each people as p (p.id)}<option value={`p:${p.id}`}>{p.name}</option>{/each}
 <option value="other">Otra persona…</option>
 </select>
 </label>
 </div>
 {#if debtorSel === 'other'}
 <input
 type="text"
 placeholder="Nombre de quien debe (fuera de la app)"
 aria-label="Nombre de quien debe"
 maxlength="60"
 bind:value={debtorOther}
 required
 />
 {/if}
 {#if lenderSel === 'other'}
 <input
 type="text"
 placeholder="Nombre de quien prestó, banco o tarjeta"
 aria-label="Nombre de quien prestó, banco o tarjeta"
 maxlength="60"
 bind:value={lenderOther}
 required
 />
 {/if}
 <p class="hint">Puedes elegir a alguien de la familia u «Otra persona» que no use la app.</p>
 {/if}

 <div class="row">
 <label>
 Importe total
 <input type="text" inputmode="decimal" placeholder="0,00" aria-label="0,00" bind:value={amount} required />
 </label>
 <label>
 Vence (opcional)
 <input type="date" bind:value={dueDate} />
 </label>
 </div>

 {#if kind === 'meses'}
 <label>
 Número de meses
 <input
 type="number"
 inputmode="numeric"
 min="2"
 max="120"
 placeholder="12"
 aria-label="Número de meses"
 bind:value={installments}
 required
 />
 </label>
 <p class="hint">
 {monthlyPreview ? `${money(monthlyPreview)} al mes durante ${installments} meses` : 'Elige cuántos meses (entre 2 y 120).'}
 </p>
 {/if}

 <input type="text" placeholder="Concepto (Ej. Cena, gasolina, televisor)" aria-label="Concepto (Ej. Cena, gasolina, televisor)" bind:value={description} />
 <textarea rows="2" placeholder="Notas: condiciones, cuotas acordadas…" aria-label="Notas: condiciones, cuotas acordadas…" bind:value={notes}></textarea>

 {#if error}<p class="error">{error}</p>{/if}

 <div class="actions">
 {#if debt?.id}
 <button type="button" class="danger" onclick={remove} disabled={busy}><Icon name="trash" size={15} /></button>
 {/if}
 <span class="spacer"></span>
 <button type="button" onclick={onclose}>Cancelar</button>
 <button type="submit" class="primary" disabled={busy}>{debt?.id ? 'Guardar': 'Añadir'}</button>
 </div>
 </form>
</div>

<style>
.overlay {
 position: fixed;
 inset: 0;
 background: rgb(0 0 0 / 0.5);
 display: grid;
 place-items: center;
 padding: 1rem;
 z-index: 60;
 }

.modal {
 background: var(--surface);
 border: 1px solid var(--border);
 border-radius: var(--radius);
 padding: 1.25rem;
 width: min(460px, 100%);
 max-height: 90dvh;
 overflow-y: auto;
 display: flex;
 flex-direction: column;
 gap: 0.65rem;
 }

.modal > * {
  flex-shrink: 0;
}

 h3 {
 margin: 0;
 }

.row {
 display: grid;
 grid-template-columns: 1fr 1fr;
 gap: 0.6rem;
 }

 label {
 display: flex;
 flex-direction: column;
 gap: 0.3rem;
 font-size: 0.85rem;
 }

.hint {
 margin: 0;
 font-size: 0.78rem;
 color: var(--muted);
 line-height: 1.4;
 }

.error {
 color: #ef4444;
 font-size: 0.88rem;
 }

.actions {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 }

.spacer {
 flex: 1;
 }

@media (max-width: 420px) {
 .row {
 grid-template-columns: 1fr;
 }
 }
</style>
