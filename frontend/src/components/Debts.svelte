<script>
 import { api, money } from '../lib/api.svelte.js';
 import { on } from '../lib/realtime.js';
 import { isTemp } from '../lib/optimistic.js';
 import DebtModal from './DebtModal.svelte';
 import DebtDetail from './DebtDetail.svelte';

 let { members = [] } = $props();

 let debts = $state([]);
 let balances = $state([]);
 let people = $state([]); // personas fuera de la app (prestamistas/deudores)
 let summary = $state({ pending_total: 0, overdue: 0, due_soon: 0, settled: 0 });
 let filter = $state('pending'); // pending | settled | all
 let editing = $state(null); // deuda o {}
 let detail = $state(null);
 let error = $state('');

 async function load() {
 try {
 const res = await api.get('/api/debts');
 debts = res.debts;
 balances = res.balances;
 people = res.people ?? [];
 summary = res.summary;
 // refrescar el detalle abierto con los datos nuevos
 if (detail) detail = debts.find((d) => d.id === detail.id) ?? null;
 } catch { /* 401 handled globally */ }
 }

 $effect(() => {
 load();
 const off = on('*', (m) => {
 if (m.type.startsWith('debt.')) load();
 });
 return off;
 });

 const round2 = (n) => Math.round(n * 100) / 100;

 // Resumen y balances se recalculan con lo que ya está en pantalla: el modal
 // y el detalle mutan este array antes de que conteste el servidor.
 function sync() {
 const bal = new Map();
 let pending = 0;
 let overdue = 0;
 let dueSoon = 0;
 let settled = 0;
 for (const d of debts) {
 if (d.settled) {
 settled += 1;
 continue;
 }
 pending = round2(pending + d.remaining);
 if (d.overdue) overdue += 1;
 if (d.due_soon) dueSoon += 1;
 // Solo las deudas entre miembros entran en el balance interno
 if (!d.debtor_id || !d.lender_id) continue;
 const debtor = bal.get(d.debtor_id) ?? {
 member_id: d.debtor_id,
 name: d.debtor_name,
 color: d.debtor_color,
 amount: 0,
 };
 debtor.amount = round2(debtor.amount - d.remaining);
 bal.set(d.debtor_id, debtor);
 const lender = bal.get(d.lender_id) ?? {
 member_id: d.lender_id,
 name: d.lender_name,
 color: d.lender_color,
 amount: 0,
 };
 lender.amount = round2(lender.amount + d.remaining);
 bal.set(d.lender_id, lender);
 }
 balances = [...bal.values()].filter((b) => Math.abs(b.amount) > 0.005);
 summary = { pending_total: pending, overdue, due_soon: dueSoon, settled };
 // el detalle abierto se refresca sin desmontarse
 if (detail) detail = debts.find((d) => d.id === detail.id) ?? null;
 }

 function fmtDate(iso) {
 return iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}`: '';
 }

 const visible = $derived.by(() => {
 if (filter === 'pending') return debts.filter((d) => !d.settled);
 if (filter === 'settled') return debts.filter((d) => d.settled);
 return debts;
 });
</script>

{#if detail}
 <DebtDetail
 debt={detail}
 {debts}
 onsync={sync}
 onclose={() => (detail = null)}
 onedit={(d) => (editing = d)}
 />
{:else}
 <div class="debts">
 <div class="toolbar">
 <h2>Deudas</h2>
 <span class="spacer"></span>
 <button class="primary" onclick={() => (editing = {})}>+ Deuda</button>
 </div>

 <div class="summary">
 <div class="card stat">
 <span class="label">Pendiente total</span>
 <strong>{money(summary.pending_total)}</strong>
 </div>
 <div class="card stat">
 <span class="label">Vencidas</span>
 <strong class:bad={summary.overdue > 0}>{summary.overdue}</strong>
 </div>
 <div class="card stat">
 <span class="label">Vencen esta semana</span>
 <strong class:amber={summary.due_soon > 0}>{summary.due_soon}</strong>
 </div>
 <div class="card stat">
 <span class="label">Liquidadas</span>
 <strong>{summary.settled}</strong>
 </div>
 </div>

 {#if balances.length}
 <div class="card balances">
 <h3> Balance por miembro</h3>
 {#each balances as b (b.member_id)}
 <div class="row">
 <span class="dot" style={`background:${b.color}`}></span>
 <span class="txt">{b.name}</span>
 <small class="muted" style={b.amount > 0 ? 'color:#22c55e': 'color:#ef4444'}>
 {money(Math.abs(b.amount))} {b.amount > 0 ? 'a favor': 'en deuda'}
 </small>
 </div>
 {/each}
 </div>
 {/if}

 <div class="chips">
 <button class:active={filter === 'pending'} onclick={() => (filter = 'pending')}>Pendientes</button>
 <button class:active={filter === 'settled'} onclick={() => (filter = 'settled')}>Liquidadas</button>
 <button class:active={filter === 'all'} onclick={() => (filter = 'all')}>Todas</button>
 </div>

 {#if error}<p class="error">{error}</p>{/if}

 <div class="grid">
 {#each visible as d (d.id)}
 <button class="card debt" onclick={() => (isTemp(d.id) ? null : (detail = d))}>
 <div class="head">
 <span class="dot" style={`background:${d.debtor_color}`}></span>
 <strong>{d.debtor_name}</strong>
 <span class="muted">→</span>
 <span class="dot" style={`background:${d.lender_color}`}></span>
 <strong>{d.lender_name}</strong>
 <span class="spacer"></span>
 {#if d.settled}<span class="chip green"></span>{/if}
 </div>
 <div class="amount">
 <strong class:struck={d.settled}>{money(d.remaining)}</strong>
 <small class="muted">de {money(d.amount)}</small>
 </div>
 <div class="progress"><div class="fill" style={`width:${d.pct}%`}></div></div>
 <div class="meta">
 <span class="chip">{d.kind_label}</span>
 {#if d.lender_external || d.debtor_external}
 <span class="chip">Fuera de la app</span>
 {/if}
 {#if d.installments}
 <span class="chip">{d.installments_paid}/{d.installments} meses · {money(d.monthly_amount)}/mes</span>
 {/if}
 {#if d.description}<span class="desc">{d.description}</span>{/if}
 {#if d.due_date}
 <span class="chip" class:red={d.overdue} class:amber={d.due_soon}>
 {d.overdue ? '': ''} {fmtDate(d.due_date)}
 </span>
 {/if}
 {#if (d.payments ?? []).length}
 <span class="muted">· {d.payments.length} abono{d.payments.length === 1 ? '': 's'}</span>
 {/if}
 </div>
 </button>
 {:else}
 <p class="empty">
 {filter === 'pending'
 ? 'Sin deudas pendientes — todos a mano '
: 'Nada por aquí.'}
 </p>
 {/each}
 </div>
 </div>
{/if}

{#if editing}
 <DebtModal debt={editing} {members} {people} {debts} onsync={sync} onclose={() => (editing = null)} />
{/if}

<style>
.debts {
 display: flex;
 flex-direction: column;
 gap: 0.75rem;
 max-width: 900px;
 }

.toolbar {
 display: flex;
 align-items: center;
 }

.toolbar h2 {
 margin: 0;
 font-size: 1.1rem;
 }

.spacer {
 flex: 1;
 }

.summary {
 display: grid;
 grid-template-columns: repeat(4, 1fr);
 gap: 0.6rem;
 }

.card {
 background: var(--surface);
 border: 1px solid var(--border);
 border-radius: 14px;
 padding: 0.8rem 0.9rem;
 }

.stat {
 display: flex;
 flex-direction: column;
 gap: 0.15rem;
 }

.stat.label {
 font-size: 0.75rem;
 color: var(--muted);
 }

.stat strong {
 font-size: 1.2rem;
 }

.bad { color: #ef4444; }
.amber { color: #facc15; }

.balances h3 {
 margin: 0 0 0.4rem;
 font-size: 0.95rem;
 }

.balances.row {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 padding: 0.2rem 0;
 font-size: 0.88rem;
 }

.balances.txt {
 flex: 1;
 }

.dot {
 width: 0.65rem;
 height: 0.65rem;
 border-radius: 50%;
 flex-shrink: 0;
 }

.chips {
 display: flex;
 gap: 0.35rem;
 flex-wrap: wrap;
 }

.chips button.active {
 background: var(--primary);
 border-color: var(--primary);
 color: #fff;
 }

.grid {
 display: grid;
 grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
 gap: 0.6rem;
 }

.debt {
 display: flex;
 flex-direction: column;
 gap: 0.4rem;
 text-align: left;
 cursor: pointer;
 }

.debt:hover {
 border-color: var(--primary);
 }

.head {
 display: flex;
 align-items: center;
 gap: 0.35rem;
 font-size: 0.9rem;
 flex-wrap: wrap;
 }

.amount {
 display: flex;
 align-items: baseline;
 gap: 0.4rem;
 }

.amount strong {
 font-size: 1.25rem;
 }

.struck {
 text-decoration: line-through;
 color: var(--muted);
 }

.progress {
 background: var(--surface-2);
 border-radius: 999px;
 height: 0.45rem;
 overflow: hidden;
 }

.fill {
 height: 100%;
 background: var(--primary);
 border-radius: 999px;
 }

.meta {
 display: flex;
 align-items: center;
 gap: 0.35rem;
 flex-wrap: wrap;
 font-size: 0.78rem;
 }

.chip {
 border: 1px solid var(--border);
 background: var(--surface-2);
 border-radius: 999px;
 padding: 0 0.45rem;
 font-size: 0.72rem;
 }

.chip.red { background: rgb(239 68 68 / 0.15); border-color: #ef4444; color: #ef4444; }
.chip.amber { background: rgb(250 204 21 / 0.15); border-color: #facc15; color: #facc15; }
.chip.green { background: rgb(34 197 94 / 0.15); border-color: #22c55e; color: #22c55e; }

.desc {
 overflow: hidden;
 text-overflow: ellipsis;
 white-space: nowrap;
 max-width: 10rem;
 }

.muted {
 color: var(--muted);
 font-size: 0.78rem;
 }

.empty {
 color: var(--muted);
 font-size: 0.9rem;
 grid-column: 1 / -1;
 text-align: center;
 margin: 1.5rem 0;
 }

.error {
 color: #ef4444;
 font-size: 0.88rem;
 }

 @media (max-width: 720px) {
.summary {
 grid-template-columns: repeat(2, 1fr);
 }
 }
</style>
