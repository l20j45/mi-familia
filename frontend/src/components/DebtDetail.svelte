<script>
 import { api, money } from '../lib/api.svelte.js';
 import { tempId, patchById, isTemp } from '../lib/optimistic.js';

 let { debt, debts = [], onsync = () => {}, onclose, onedit } = $props();

 let error = $state('');
 let busy = $state(false);
 let payAmount = $state('');
 let payDay = $state(new Date().toISOString().slice(0, 10));
 let payNotes = $state('');

 const round2 = (n) => Math.round(n * 100) / 100;

 function pctOf(paid, total) {
 return total ? Math.min(100, Math.round((paid / total) * 1000) / 10) : 0;
 }

 function dueFlags(iso) {
 if (!iso) return { overdue: null, due_soon: null };
 const today = new Date(`${new Date().toISOString().slice(0, 10)}T00:00:00`);
 const days = Math.round((new Date(`${iso}T00:00:00`).getTime() - today.getTime()) / 86400000);
 return { overdue: days < 0, due_soon: days >= 0 && days <= 7 };
 }

 // Aplica el cambio ya sobre el array del padre: el detalle se refresca en el
 // sitio (misma deuda, mismo id) y no parpadea
 function patch(p) {
 patchById(debts, debt.id, p);
 onsync();
 }

 // Sustituye la deuda por la que devolvió el servidor
 function replace(saved) {
 if (!saved || saved.id == null) return;
 const i = debts.findIndex((d) => d.id === saved.id);
 if (i === -1) return;
 debts[i] = saved;
 onsync();
 }

 function snapshot() {
 return {
 payments: debt.payments,
 paid: debt.paid,
 remaining: debt.remaining,
 pct: debt.pct,
 settled: debt.settled,
 overdue: debt.overdue,
 due_soon: debt.due_soon,
 };
 }

 function fmtDate(iso) {
 return iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}`: '';
 }

 async function submitPayment(value, dayVal, notesVal, fromForm = false) {
 error = '';
 if (isTemp(debt.id)) return;
 const body = {
 amount: round2(value),
 day: dayVal || null,
 notes: notesVal,
 };
 const before = snapshot();
 // Optimista: el abono aparece y lo pendiente baja antes de la petición
 const tmp = {
 id: tempId('pay'),
 amount: body.amount,
 day: body.day ?? new Date().toISOString().slice(0, 10),
 notes: body.notes,
 };
 const paid = round2(debt.paid + body.amount);
 const remaining = round2(Math.max(0, debt.amount - paid));
 const closed = debt.settled || remaining <= 0.005;
 patch({
 payments: [tmp, ...(debt.payments ?? [])],
 paid: closed ? debt.amount : paid,
 remaining: closed ? 0 : remaining,
 pct: closed ? 100 : pctOf(paid, debt.amount),
 settled: closed,
 ...(closed ? { overdue: null, due_soon: null } : {}),
 });
 payAmount = '';
 payNotes = '';
 busy = true;
 try {
 const saved = await api.post(`/api/debts/${debt.id}/payments`, body);
 replace(saved);
 } catch (err) {
 error = err.message;
 patch(before);
 if (fromForm) {
 payAmount = String(value);
 payNotes = body.notes;
 }
 } finally {
 busy = false;
 }
 }

 async function addPayment(e) {
 e.preventDefault();
 error = '';
 const value = parseFloat(String(payAmount).replace(',', '.'));
 if (!value || value <= 0) {
 error = 'Pon un importe de abono válido.';
 return;
 }
 await submitPayment(value, payDay || null, payNotes.trim(), true);
 }

 async function payMonth() {
 if (!debt.installments || !debt.monthly_amount) return;
 const amount = round2(Math.min(debt.monthly_amount, debt.remaining));
 if (!amount || amount <= 0) return;
 const nextMonth = Math.min(debt.installments, (debt.installments_paid ?? 0) + 1);
 await submitPayment(
 amount,
 new Date().toISOString().slice(0, 10),
 `Mes ${nextMonth} de ${debt.installments}`,
 false
 );
 }

 async function delPayment(id) {
 if (isTemp(id)) return;
 error = '';
 const payments = debt.payments ?? [];
 const removed = payments.find((p) => p.id === id);
 if (!removed) return;
 const before = snapshot();
 // Optimista: el abono desaparece y la deuda vuelve a estar pendiente
 const paid = round2(Math.max(0, debt.paid - removed.amount));
 const remaining = round2(Math.max(0, debt.amount - paid));
 patch({
 payments: payments.filter((p) => p.id !== id),
 paid,
 remaining,
 pct: pctOf(paid, debt.amount),
 settled: false,
 ...dueFlags(debt.due_date),
 });
 try {
 const saved = await api.del(`/api/debts/payments/${id}`);
 replace(saved);
 } catch (err) {
 error = err.message;
 patch(before);
 }
 }

 async function settle() {
 if (isTemp(debt.id)) return;
 error = '';
 const before = snapshot();
 // Optimista: la deuda queda liquidada ya
 patch({
 settled: true,
 paid: debt.amount,
 remaining: 0,
 pct: 100,
 overdue: null,
 due_soon: null,
 });
 try {
 const saved = await api.post(`/api/debts/${debt.id}/settle`);
 replace(saved);
 } catch (err) {
 error = err.message;
 patch(before);
 }
 }

 async function reopen() {
 if (isTemp(debt.id)) return;
 error = '';
 const before = snapshot();
 const paid = round2((debt.payments ?? []).reduce((sum, p) => sum + p.amount, 0));
 const remaining = round2(Math.max(0, debt.amount - paid));
 // Optimista: vuelve a pendiente ya
 patch({
 settled: false,
 paid,
 remaining,
 pct: pctOf(paid, debt.amount),
 ...dueFlags(debt.due_date),
 });
 try {
 const saved = await api.post(`/api/debts/${debt.id}/reopen`);
 replace(saved);
 } catch (err) {
 error = err.message;
 patch(before);
 }
 }
</script>

<div class="detail">
 <header>
 <button class="ghost back" onclick={onclose}>← Deudas</button>
 <span class="spacer"></span>
 <button class="ghost" onclick={() => onedit(debt)}> Editar</button>
 </header>

 <section class="card profile">
 <div class="who">
 <span class="dot" style={`background:${debt.debtor_color}`}></span>
 <strong>{debt.debtor_name}</strong>
 <span class="muted">debe a</span>
 <span class="dot" style={`background:${debt.lender_color}`}></span>
 <strong>{debt.lender_name}</strong>
 </div>
 <div class="amounts">
 <div>
 <small class="muted">Total</small>
 <strong>{money(debt.amount)}</strong>
 </div>
 <div>
 <small class="muted">Pagado</small>
 <strong class="ok">{money(debt.paid)}</strong>
 </div>
 <div>
 <small class="muted">Pendiente</small>
 <strong class:bad={debt.remaining > 0}>{money(debt.remaining)}</strong>
 </div>
 </div>
 <div class="progress"><div class="fill" style={`width:${debt.pct}%`}></div></div>
 <div class="meta">
 <span class="chip">{debt.kind_label}</span>
 {#if debt.lender_external || debt.debtor_external}
 <span class="chip">Fuera de la app</span>
 {/if}
 {#if debt.installments}
 <span class="chip">{debt.installments_paid}/{debt.installments} meses · {money(debt.monthly_amount)}/mes</span>
 {/if}
 {#if debt.description}<span class="muted">{debt.description}</span>{/if}
 {#if debt.due_date}
 <span class="chip" class:red={debt.overdue} class:amber={debt.due_soon}>
 {debt.overdue ? ' Venció': debt.due_soon ? ' Vence': ' Vence'} {fmtDate(debt.due_date)}
 </span>
 {/if}
 {#if debt.settled}<span class="chip green"> Liquidada</span>{/if}
 </div>
 {#if debt.notes}<p class="muted notes"> {debt.notes}</p>{/if}
 <div class="actions">
 {#if debt.settled}
 <button class="ghost" onclick={reopen}>↩ Reabrir</button>
 {:else}
 <button class="ghost" onclick={settle}> Marcar liquidada</button>
 {/if}
 </div>
 </section>

 {#if !debt.settled}
 <form class="card add" onsubmit={addPayment}>
 <h3>Registrar abono</h3>
 {#if debt.installments && debt.monthly_amount}
 <p class="muted msi-line">
 Mes {(debt.installments_paid ?? 0) + 1} de {debt.installments} · cuota de {money(debt.monthly_amount)}
 </p>
 {/if}
 <div class="row">
 <input type="text" inputmode="decimal" placeholder="Importe" aria-label="Importe" bind:value={payAmount} required />
 <input type="date" bind:value={payDay} />
 </div>
 <input type="text" placeholder="Nota (opcional)" aria-label="Nota (opcional)" bind:value={payNotes} />
 <div class="pay-actions">
 <button class="primary" type="submit" disabled={busy}>Añadir abono</button>
 {#if debt.installments && debt.monthly_amount}
 <button
 class="ghost"
 type="button"
 onclick={payMonth}
 disabled={busy || debt.remaining <= 0}
 title="Registrar la mensualidad de este mes"
 >Pagar mes ({money(Math.min(debt.monthly_amount, debt.remaining))})</button>
 {/if}
 </div>
 </form>
 {/if}

 {#if error}<p class="error">{error}</p>{/if}

 <section class="card list">
 <h3>Abonos</h3>
 {#each debt.payments ?? [] as p (p.id)}
 <div class="rec">
 <div class="rec-main">
 <strong>{money(p.amount)}</strong>
 {#if p.notes}<small class="muted">{p.notes}</small>{/if}
 </div>
 <small class="muted">{fmtDate(p.day)}</small>
 <button class="ghost danger" onclick={() => delPayment(p.id)} disabled={isTemp(p.id)} title="Quitar abono">✕</button>
 </div>
 {:else}
 <p class="empty">Sin abonos todavía.</p>
 {/each}
 </section>
</div>

<style>
.detail {
 display: flex;
 flex-direction: column;
 gap: 0.75rem;
 max-width: 720px;
 }

 header {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 }

.back {
 font-weight: 500;
 }

.spacer {
 flex: 1;
 }

.card {
 background: var(--surface);
 border: 1px solid var(--border);
 border-radius: var(--radius);
 padding: 0.9rem 1rem;
 }

.who {
 display: flex;
 align-items: center;
 gap: 0.45rem;
 font-size: 1rem;
 flex-wrap: wrap;
 }

.dot {
 width: 0.65rem;
 height: 0.65rem;
 border-radius: 50%;
 }

.amounts {
 display: grid;
 grid-template-columns: repeat(3, 1fr);
 gap: 0.6rem;
 margin: 0.7rem 0 0.4rem;
 }

.amounts div {
 display: flex;
 flex-direction: column;
 gap: 0.1rem;
 }

.amounts strong {
 font-size: 1.15rem;
 }

.ok { color: #22c55e; }
.bad { color: #ef4444; }

.progress {
 background: var(--surface-2);
 border-radius: 999px;
 height: 0.55rem;
 overflow: hidden;
 margin: 0.35rem 0 0.6rem;
 }

.fill {
 height: 100%;
 background: var(--primary);
 border-radius: 999px;
 }

.meta {
 display: flex;
 align-items: center;
 gap: 0.45rem;
 flex-wrap: wrap;
 font-size: 0.82rem;
 }

.chip {
 border: 1px solid var(--border);
 background: var(--surface-2);
 border-radius: 999px;
 padding: 0.1rem 0.5rem;
 font-size: 0.75rem;
 }

.chip.red { background: rgb(239 68 68 / 0.15); border-color: #ef4444; color: #ef4444; }
.chip.amber { background: rgb(250 204 21 / 0.15); border-color: #facc15; color: #facc15; }
.chip.green { background: rgb(34 197 94 / 0.15); border-color: #22c55e; color: #22c55e; }

.notes {
 margin: 0.5rem 0 0;
 }

.actions {
 display: flex;
 gap: 0.4rem;
 margin-top: 0.7rem;
 }

.add {
 display: flex;
 flex-direction: column;
 gap: 0.45rem;
 }

.msi-line {
 margin: 0;
 }

.pay-actions {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 flex-wrap: wrap;
 }

.add h3,
.list h3 {
 margin: 0;
 font-size: 0.95rem;
 }

.row {
 display: grid;
 grid-template-columns: 1fr 1fr;
 gap: 0.45rem;
 }

.rec {
 display: flex;
 align-items: center;
 gap: 0.6rem;
 padding: 0.45rem 0;
 border-bottom: 1px solid var(--border);
 }

.rec:last-of-type {
 border-bottom: none;
 }

.rec-main {
 flex: 1;
 display: flex;
 flex-direction: column;
 min-width: 0;
 }

.muted {
 color: var(--muted);
 font-size: 0.8rem;
 }

.empty {
 color: var(--muted);
 font-size: 0.88rem;
 }

.error {
 color: #ef4444;
 font-size: 0.88rem;
 }
</style>
