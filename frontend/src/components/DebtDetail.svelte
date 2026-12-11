<script>
  import { api, money } from '../lib/api.svelte.js';

  let { debt, onclose, onedit } = $props();

  let error = $state('');
  let busy = $state(false);
  let payAmount = $state('');
  let payDay = $state(new Date().toISOString().slice(0, 10));
  let payNotes = $state('');

  function fmtDate(iso) {
    return iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}` : '';
  }

  async function addPayment(e) {
    e.preventDefault();
    error = '';
    const value = parseFloat(String(payAmount).replace(',', '.'));
    if (!value || value <= 0) {
      error = 'Pon un importe de abono válido.';
      return;
    }
    busy = true;
    try {
      await api.post(`/api/debts/${debt.id}/payments`, {
        amount: value,
        day: payDay || null,
        notes: payNotes.trim(),
      });
      payAmount = '';
      payNotes = '';
    } catch (err) {
      error = err.message;
    } finally {
      busy = false;
    }
  }

  async function delPayment(id) {
    try {
      await api.del(`/api/debts/payments/${id}`);
    } catch (err) {
      error = err.message;
    }
  }

  async function settle() {
    try {
      await api.post(`/api/debts/${debt.id}/settle`);
    } catch (err) {
      error = err.message;
    }
  }

  async function reopen() {
    try {
      await api.post(`/api/debts/${debt.id}/reopen`);
    } catch (err) {
      error = err.message;
    }
  }
</script>

<div class="detail">
  <header>
    <button class="ghost back" onclick={onclose}>← Deudas</button>
    <span class="spacer"></span>
    <button class="ghost" onclick={() => onedit(debt)}>✏️ Editar</button>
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
      {#if debt.description}<span class="muted">{debt.description}</span>{/if}
      {#if debt.due_date}
        <span class="chip" class:red={debt.overdue} class:amber={debt.due_soon}>
          {debt.overdue ? '⚠️ Venció' : debt.due_soon ? '⏳ Vence' : '📅 Vence'} {fmtDate(debt.due_date)}
        </span>
      {/if}
      {#if debt.settled}<span class="chip green">✅ Liquidada</span>{/if}
    </div>
    {#if debt.notes}<p class="muted notes">📝 {debt.notes}</p>{/if}
    <div class="actions">
      {#if debt.settled}
        <button class="ghost" onclick={reopen}>↩️ Reabrir</button>
      {:else}
        <button class="ghost" onclick={settle}>✅ Marcar liquidada</button>
      {/if}
    </div>
  </section>

  {#if !debt.settled}
    <form class="card add" onsubmit={addPayment}>
      <h3>💸 Registrar abono</h3>
      <div class="row">
        <input type="text" inputmode="decimal" placeholder="Importe" aria-label="Importe" bind:value={payAmount} required />
        <input type="date" bind:value={payDay} />
      </div>
      <input type="text" placeholder="Nota (opcional)" aria-label="Nota (opcional)" bind:value={payNotes} />
      <button class="primary" type="submit" disabled={busy}>Añadir abono</button>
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
        <button class="ghost danger" onclick={() => delPayment(p.id)} title="Quitar abono">✕</button>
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
    font-weight: 700;
  }

  .spacer {
    flex: 1;
  }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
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
