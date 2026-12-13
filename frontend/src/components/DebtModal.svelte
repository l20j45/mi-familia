<script>
  import { backguard } from '../lib/backguard.js';
  import Icon from './Icon.svelte';
 import { api } from '../lib/api.svelte.js';
 import { tempId, reconcile, takeById, patchById } from '../lib/optimistic.js';

 let { debt = null, members = [], debts = [], onsync = () => {}, onclose } = $props();

 const KINDS = [
 { key: 'familiar', label: ' Familiar' },
 { key: 'prestamo', label: ' Préstamo' },
 { key: 'tarjeta', label: ' Tarjeta' },
 { key: 'servicio', label: ' Servicio' },
 ];

 let kind = $state(debt?.kind ?? 'familiar');
 let debtorId = $state(debt?.debtor_id ?? '');
 let lenderId = $state(debt?.lender_id ?? '');
 let amount = $state(debt?.amount ?? '');
 let description = $state(debt?.description ?? '');
 let dueDate = $state(debt?.due_date ?? '');
 let notes = $state(debt?.notes ?? '');
 let error = $state('');
 let busy = $state(false);

 const round2 = (n) => Math.round(n * 100) / 100;

 function kindLabel(key) {
 return (KINDS.find((k) => k.key === key)?.label ?? key).trim();
 }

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

 async function save(e) {
 e.preventDefault();
 error = '';
 const value = parseFloat(String(amount).replace(',', '.'));
 if (!debtorId || !lenderId) {
 error = 'Elige quién debe y quién pagó.';
 return;
 }
 if (Number(debtorId) === Number(lenderId)) {
 error = 'El deudor y el prestamista no pueden ser la misma persona.';
 return;
 }
 if (!value || value <= 0) {
 error = 'Pon un importe válido.';
 return;
 }
 const body = {
 description: description.trim(),
 kind,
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
 patchById(debts, debt.id, {
 description: body.description,
 kind: body.kind,
 kind_label: kindLabel(body.kind),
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

 // Optimista: la deuda nueva aparece en el listado antes de la petición
 const lender = members.find((m) => m.id === Number(lenderId));
 const debtor = members.find((m) => m.id === Number(debtorId));
 const tmp = {
 id: tempId('debt'),
 lender_id: Number(lenderId),
 lender_name: lender?.name ?? '?',
 lender_color: lender?.color ?? '#64748b',
 debtor_id: Number(debtorId),
 debtor_name: debtor?.name ?? '?',
 debtor_color: debtor?.color ?? '#64748b',
 amount: body.amount,
 paid: 0,
 remaining: body.amount,
 pct: 0,
 description: body.description,
 kind: body.kind,
 kind_label: kindLabel(body.kind),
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
 lender_id: tmp.lender_id,
 debtor_id: tmp.debtor_id,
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

 {#if !debt?.id}
 <div class="row">
 <label>
 ¿Quién debe?
 <select bind:value={debtorId} required>
 <option value="">—</option>
 {#each members as m (m.id)}<option value={m.id}>{m.name}</option>{/each}
 </select>
 </label>
 <label>
 ¿Quién pagó?
 <select bind:value={lenderId} required>
 <option value="">—</option>
 {#each members as m (m.id)}<option value={m.id}>{m.name}</option>{/each}
 </select>
 </label>
 </div>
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

 <input type="text" placeholder="Concepto (Ej. Cena, gasolina, regalo)" aria-label="Concepto (Ej. Cena, gasolina, regalo)" bind:value={description} />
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
 border-radius: 16px;
 padding: 1.25rem;
 width: min(460px, 100%);
 display: flex;
 flex-direction: column;
 gap: 0.65rem;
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
</style>
