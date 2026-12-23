<script>
 import { api, session } from '../lib/api.svelte.js';
 import { tempId } from '../lib/optimistic.js';
 import { on } from '../lib/realtime.js';
 import { Award, TrendingUp, History, Info } from 'lucide-svelte';

 let { initialTab = null } = $props();

 const TABS = [
  { key: 'summary', label: 'Resumen' },
  { key: 'shop', label: 'Tienda' },
  { key: 'coupons', label: 'Mis cupones' },
  { key: 'admin', label: 'Administrar' },
 ];

 let tab = $state('summary');
 $effect(() => {
  if (initialTab) tab = initialTab;
 });

 let summary = $state(null);
 let summaryLoading = $state(true);
 let error = $state('');
 let toast = $state('');
 let toastTimer = null;

 let selectedId = $state(null);
 let history = $state(null);
 let historyLoading = $state(false);

 let adjustMemberId = $state(session.member?.id ?? '');
 let adjustDelta = $state('');
 let adjustReason = $state('');
 let adjustBusy = $state(false);
 let adjustError = $state('');

 let summaryBeforeAdjust = null;
 let historyBeforeAdjust = null;

 function showToast(text) {
  clearTimeout(toastTimer);
  toast = text;
  toastTimer = setTimeout(() => (toast = ''), 2600);
 }

 function fmtNumber(n) {
  return Number(n ?? 0).toLocaleString('es-ES');
 }

 function fmtDelta(n) {
  const value = Number(n ?? 0);
  return `${value > 0 ? '+' : ''}${fmtNumber(value)}`;
 }

 function fmtDate(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleDateString('es-ES', {
   day: 'numeric',
   month: 'short',
   hour: '2-digit',
   minute: '2-digit',
  });
 }

 function kindLabel(entry) {
  if (entry.kind === 'task_done') return 'Tarea completada';
  if (entry.kind === 'task_reopen') return 'Tarea reabierta';
  if (entry.kind === 'adjustment') return 'Ajuste manual';
  return 'Movimiento';
 }

 async function loadSummary() {
  try {
   const data = await api.get('/api/points/summary');
   summary = data;
   error = '';
   if (!selectedId) selectedId = session.member?.id ?? data.members?.[0]?.member_id ?? null;
   if (!adjustMemberId) adjustMemberId = session.member?.id ?? '';
  } catch (err) {
   error = err.message;
  } finally {
   summaryLoading = false;
  }
 }

 async function loadHistory(memberId) {
  if (!memberId) return;
  historyLoading = true;
  try {
   history = await api.get(`/api/points/history?member_id=${memberId}`);
  } catch (err) {
   error = err.message;
  } finally {
   historyLoading = false;
  }
 }

 $effect(() => {
  const id = selectedId;
  if (id) loadHistory(id);
 });

 $effect(() => {
  loadSummary();
  const off = on('points.updated', () => {
   loadSummary();
   const id = selectedId;
   if (id) loadHistory(id);
  });
  return () => {
   off();
   clearTimeout(toastTimer);
  };
 });

 const membersList = $derived(summary?.members ?? []);
 const maxWeek = $derived(Math.max(1, ...membersList.map((m) => Math.max(0, m.week ?? 0))));
 const selectedMember = $derived(
  membersList.find((m) => m.member_id === selectedId) ?? history?.member ?? null
 );
 const me = $derived(membersList.find((m) => m.member_id === session.member?.id) ?? null);

 function pickMember(memberId) {
  selectedId = memberId;
 }

 function barWidth(value) {
  if (!value || value <= 0) return '0%';
  return `${Math.max(4, Math.round((value / maxWeek) * 100))}%`;
 }

 async function submitAdjust(e) {
  e.preventDefault();
  adjustError = '';
  if (!session.member?.is_admin) {
   adjustError = 'Solo el administrador puede ajustar puntos.';
   return;
  }
  const targetId = Number(adjustMemberId);
  const delta = Number(adjustDelta);
  const reason = adjustReason.trim();
  if (!targetId) {
   adjustError = 'Elige a quién ajustar los puntos.';
   return;
  }
  if (!Number.isFinite(delta) || !Number.isInteger(delta) || delta === 0) {
   adjustError = 'Indica una cantidad distinta de cero.';
   return;
  }
  if (!reason) {
   adjustError = 'El motivo es obligatorio.';
   return;
  }
  const target = membersList.find((m) => m.member_id === targetId);
  if (delta < 0 && (target?.total ?? 0) + delta < 0) {
   adjustError = 'El saldo no puede quedar negativo.';
   return;
  }

  adjustBusy = true;
  // Optimista: el resumen, el historial y el aviso cambian antes de la petición.
  summaryBeforeAdjust = summary;
  historyBeforeAdjust = history;
  const tmp = {
   id: tempId('pt'),
   member_id: targetId,
   delta,
   reason,
   kind: 'adjustment',
   created_by: session.member?.id ?? null,
   created_by_name: session.member?.name ?? '',
   created_at: new Date().toISOString(),
  };
  if (summary) {
   summary = {
    ...summary,
    members: summary.members.map((m) =>
     m.member_id === targetId
      ? {
         ...m,
         total: (m.total ?? 0) + delta,
         week: (m.week ?? 0) + delta,
         month: (m.month ?? 0) + delta,
        }
      : m
    ),
    family: {
     total: (summary.family?.total ?? 0) + delta,
     week: (summary.family?.week ?? 0) + delta,
     month: (summary.family?.month ?? 0) + delta,
    },
   };
  }
  const targetSelected = selectedId === targetId;
  if (targetSelected && history) {
   history = {
    ...history,
    balance: (history.balance ?? 0) + delta,
    week: (history.week ?? 0) + delta,
    month: (history.month ?? 0) + delta,
    entries: [tmp, ...(history.entries ?? [])],
   };
  }
  adjustDelta = '';
  adjustReason = '';

  try {
   await api.post('/api/points/adjust', { member_id: targetId, delta, reason });
   if (!targetSelected) selectedId = targetId;
   await Promise.all([loadSummary(), loadHistory(targetId)]);
   showToast(`Ajuste aplicado: ${fmtDelta(delta)} pts a ${target?.name ?? 'miembro'}`);
  } catch (err) {
   summary = summaryBeforeAdjust;
   if (targetSelected) history = historyBeforeAdjust;
   adjustDelta = String(delta);
   adjustReason = reason;
   adjustError = err.message;
  } finally {
   adjustBusy = false;
  }
 }
</script>

<div class="points">
 <div class="tabs" role="tablist" aria-label="Secciones de puntos">
  {#each TABS as t (t.key)}
   <button
    type="button"
    role="tab"
    aria-selected={tab === t.key}
    class:active={tab === t.key}
    onclick={() => (tab = t.key)}
   >{t.label}</button>
  {/each}
 </div>

 {#if error}<p class="error" role="alert">{error}</p>{/if}

 {#if tab === 'summary'}
  {#if summaryLoading && !summary}
   <p class="empty">Cargando puntos…</p>
  {:else if summary}
   <div class="totals">
    <section class="card stat-card">
     <span class="stat-label">Mi saldo</span>
     <strong class="big">{fmtNumber(me?.total ?? 0)} pts</strong>
     <small>Semana {fmtNumber(me?.week ?? 0)} · Mes {fmtNumber(me?.month ?? 0)}</small>
    </section>
    <section class="card stat-card">
     <span class="stat-label"><Award size={15} strokeWidth={1.5} /> Total familiar semanal</span>
     <strong class="big">{fmtNumber(summary.family?.week ?? 0)} pts</strong>
     <small>Mes {fmtNumber(summary.family?.month ?? 0)} · Acumulado {fmtNumber(summary.family?.total ?? 0)}</small>
    </section>
   </div>

   <section class="card">
    <header class="card-head">
     <h2><TrendingUp size={17} strokeWidth={1.5} /> Puntos por miembro</h2>
     <small class="muted">Semana actual</small>
    </header>
    <div class="member-list">
     {#each membersList as m (m.member_id)}
      <button
       type="button"
       class="member-row"
       class:active={selectedId === m.member_id}
       onclick={() => pickMember(m.member_id)}
       aria-pressed={selectedId === m.member_id}
      >
       <span class="avatar" style={m.avatar ? '' : `background:${m.color}`}>
        {#if m.avatar}<img src={m.avatar} alt="" loading="lazy" />{:else}{m.name.slice(0, 1).toUpperCase()}{/if}
       </span>
       <span class="member-main">
        <span class="member-line">
         <strong>{m.name}</strong>
         <span class="member-nums">{fmtNumber(m.week)} pts esta semana · {fmtNumber(m.total)} en total</span>
        </span>
        <span class="bar" aria-hidden="true">
         <span class="bar-fill" style={`width:${barWidth(m.week)}; background:${m.color}`}></span>
        </span>
       </span>
      </button>
     {:else}
      <p class="empty">Aún no hay miembros.</p>
     {/each}
    </div>
   </section>

   <section class="card history-card">
    <header class="card-head">
     <h2><History size={17} strokeWidth={1.5} /> Historial de {selectedMember?.name ?? 'movimientos'}</h2>
     {#if selectedMember}
      <span class="history-totals">
       <span><strong>{fmtNumber(selectedMember.total)}</strong> total</span>
       <span><strong>{fmtNumber(selectedMember.week)}</strong> semana</span>
       <span><strong>{fmtNumber(selectedMember.month)}</strong> mes</span>
      </span>
     {/if}
    </header>
    {#if historyLoading && !history}
     <p class="empty">Cargando historial…</p>
    {:else if history?.entries?.length}
     <div class="entry-list">
      {#each history.entries as entry (entry.id)}
       <div class="entry">
        <span class="delta" class:plus={(entry.delta ?? 0) >= 0} class:minus={(entry.delta ?? 0) < 0}>
         {fmtDelta(entry.delta)}
        </span>
        <div class="entry-main">
         <strong>{entry.reason || kindLabel(entry)}</strong>
         <small>
          {kindLabel(entry)} · {fmtDate(entry.created_at)}{#if entry.created_by_name}{` · ${entry.created_by_name}`}{/if}
         </small>
        </div>
       </div>
      {/each}
     </div>
    {:else}
     <p class="empty">Sin movimientos todavía. Completa una tarea para sumar puntos.</p>
    {/if}
   </section>
  {/if}
 {:else if tab === 'shop'}
  <section class="card placeholder">
   <h2>Tienda de cupones</h2>
   <p>
    Aquí podrás canjear tus puntos por recompensas y favores familiares. Los cupones,
    con su imagen propia, llegan en la siguiente fase.
   </p>
   <p class="hint">Mientras tanto, suma puntos completando tareas de las listas.</p>
  </section>
 {:else if tab === 'coupons'}
  <section class="card placeholder">
   <h2>Mis cupones</h2>
   <p>Todavía no hay cupones. En la siguiente fase verás aquí los que consigas y su estado.</p>
   <p class="hint">Tu saldo actual es de {fmtNumber(me?.total ?? 0)} pts.</p>
  </section>
 {:else if tab === 'admin'}
  {#if session.member?.is_admin}
   <section class="card adjust-card">
    <h2>Ajustar puntos</h2>
    <p class="hint">Los ajustes manuales requieren un motivo, quedan en el historial y en el muro.</p>
    <form class="adjust-form" onsubmit={submitAdjust}>
     <label>
      Miembro
      <select bind:value={adjustMemberId} aria-label="Miembro a ajustar">
       {#each membersList as m (m.member_id)}
        <option value={m.member_id}>{m.name} ({fmtNumber(m.total)} pts)</option>
       {/each}
      </select>
     </label>
     <label>
      Puntos (+ o −)
      <input
       type="number"
       step="1"
       placeholder="Ej. 5 o -3"
       bind:value={adjustDelta}
       aria-label="Cantidad de puntos a ajustar"
      />
     </label>
     <label class="reason-field">
      Motivo
      <input
       type="text"
       maxlength="300"
       placeholder="Ej. Ayuda con la mudanza"
       bind:value={adjustReason}
       aria-label="Motivo del ajuste"
      />
     </label>
     <button class="primary" type="submit" disabled={adjustBusy}>
      {adjustBusy ? 'Aplicando…' : 'Aplicar ajuste'}
     </button>
    </form>
    {#if adjustError}<p class="error" role="alert">{adjustError}</p>{/if}
   </section>
  {:else}
   <section class="card placeholder">
    <h2>Administrar puntos</h2>
    <p>Solo el administrador de la familia puede hacer ajustes manuales de puntos.</p>
   </section>
  {/if}
 {/if}

 {#if toast}<div class="toast" role="status">{toast}</div>{/if}
</div>

<style>
.points {
 display: flex;
 flex-direction: column;
 gap: 0.85rem;
 max-width: 780px;
 }

.tabs {
 display: flex;
 gap: 0.4rem;
 flex-wrap: wrap;
 }

.tabs button {
 font-size: 0.88rem;
 }

.tabs button.active {
 background: var(--primary);
 border-color: var(--primary);
 color: #fff;
 }

.card {
 background: var(--surface);
 border: 1px solid var(--border);
 border-radius: var(--radius);
 padding: 0.95rem 1.05rem;
 }

.totals {
 display: grid;
 grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
 gap: 0.75rem;
 }

.stat-card {
 display: flex;
 flex-direction: column;
 gap: 0.2rem;
 }

.stat-label {
 display: inline-flex;
 align-items: center;
 gap: 0.35rem;
 color: var(--muted);
 font-size: 0.82rem;
 }

.stat-card .big {
 font-size: 1.55rem;
 font-weight: 600;
 font-variant-numeric: tabular-nums;
 }

.stat-card small {
 color: var(--muted);
 font-size: 0.78rem;
 }

.card-head {
 display: flex;
 align-items: baseline;
 justify-content: space-between;
 gap: 0.75rem;
 flex-wrap: wrap;
 margin-bottom: 0.7rem;
 }

.card-head h2 {
 display: inline-flex;
 align-items: center;
 gap: 0.4rem;
 margin: 0;
 font-size: 0.98rem;
 }

.member-list {
 display: flex;
 flex-direction: column;
 gap: 0.25rem;
 }

.member-row {
 display: flex;
 align-items: center;
 gap: 0.65rem;
 width: 100%;
 text-align: left;
 border: 1px solid transparent;
 background: transparent;
 border-radius: 10px;
 padding: 0.45rem 0.5rem;
 }

.member-row:hover {
 background: var(--surface-2);
 }

.member-row.active {
 border-color: var(--primary);
 background: var(--primary-soft);
 }

.avatar {
 width: 32px;
 height: 32px;
 border-radius: 50%;
 display: grid;
 place-items: center;
 color: #fff;
 font-weight: 600;
 font-size: 0.82rem;
 flex-shrink: 0;
 overflow: hidden;
 }

.avatar img {
 width: 100%;
 height: 100%;
 object-fit: cover;
 display: block;
 }

.member-main {
 flex: 1;
 min-width: 0;
 display: flex;
 flex-direction: column;
 gap: 0.28rem;
 }

.member-line {
 display: flex;
 align-items: baseline;
 justify-content: space-between;
 gap: 0.6rem;
 flex-wrap: wrap;
 }

.member-line strong {
 font-size: 0.9rem;
 font-weight: 600;
 }

.member-nums {
 color: var(--muted);
 font-size: 0.77rem;
 font-variant-numeric: tabular-nums;
 }

.bar {
 height: 6px;
 border-radius: 999px;
 background: var(--bg);
 border: 1px solid var(--border);
 overflow: hidden;
 }

.bar-fill {
 display: block;
 height: 100%;
 border-radius: 999px;
 transition: width 0.2s ease;
 }

.history-totals {
 display: inline-flex;
 gap: 0.75rem;
 flex-wrap: wrap;
 color: var(--muted);
 font-size: 0.78rem;
 }

.history-totals strong {
 color: var(--text);
 font-weight: 600;
 }

.entry-list {
 display: flex;
 flex-direction: column;
 }

.entry {
 display: flex;
 align-items: flex-start;
 gap: 0.65rem;
 padding: 0.55rem 0;
 border-top: 1px solid var(--border);
 }

.entry:first-child {
 border-top: none;
 }

.delta {
 min-width: 3.1rem;
 text-align: center;
 padding: 0.18rem 0.4rem;
 border-radius: 999px;
 font-size: 0.78rem;
 font-weight: 600;
 font-variant-numeric: tabular-nums;
 background: var(--surface-2);
 color: var(--muted);
 }

.delta.plus {
 background: var(--primary-soft);
 color: var(--primary);
 }

.delta.minus {
 background: rgb(180 35 24 / 0.12);
 color: var(--danger);
 }

.entry-main {
 flex: 1;
 min-width: 0;
 display: flex;
 flex-direction: column;
 gap: 0.12rem;
 }

.entry-main strong {
 font-size: 0.87rem;
 font-weight: 500;
 overflow-wrap: anywhere;
 }

.entry-main small {
 color: var(--muted);
 font-size: 0.74rem;
 }

.placeholder {
 display: flex;
 flex-direction: column;
 gap: 0.45rem;
 }

.placeholder h2 {
 margin: 0;
 font-size: 1rem;
 }

.placeholder p {
 margin: 0;
 font-size: 0.9rem;
 }

.hint {
 margin: 0;
 color: var(--muted);
 font-size: 0.82rem;
 }

.adjust-card h2 {
 margin: 0 0 0.25rem;
 font-size: 1rem;
 }

.adjust-form {
 display: grid;
 grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
 gap: 0.65rem;
 align-items: end;
 margin-top: 0.75rem;
 }

.adjust-form label {
 display: flex;
 flex-direction: column;
 gap: 0.25rem;
 font-size: 0.82rem;
 color: var(--muted);
 }

.reason-field {
 grid-column: 1 / -1;
 }

.adjust-form button {
 align-self: end;
 justify-self: start;
 }

.empty {
 margin: 0;
 color: var(--muted);
 font-size: 0.88rem;
 }

.toast {
 position: fixed;
 left: 50%;
 transform: translateX(-50%);
 bottom: calc(1.1rem + env(safe-area-inset-bottom));
 background: var(--surface);
 border: 1px solid var(--border-strong);
 border-radius: 999px;
 padding: 0.4rem 0.9rem;
 font-size: 0.82rem;
 z-index: 50;
 box-shadow: var(--shadow);
 }

@media (max-width: 900px) {
 .toast {
  bottom: calc(4.6rem + env(safe-area-inset-bottom));
 }
}
</style>
