<script>
  import { api, session, settings, money } from '../lib/api.svelte.js';
  import { on } from '../lib/realtime.js';

  let { members = [] } = $props();

  let data = $state({ debts: [], balances: [] });
  let showSettled = $state(false);
  let error = $state('');

  // form
  let lenderId = $state('');
  let debtorId = $state('');
  let amount = $state('');
  let description = $state('');

  async function load() {
    try {
      data = await api.get('/api/debts');
    } catch { /* 401 handled globally */ }
  }

  $effect(() => {
    load();
    const off = on('*', (m) => {
      if (m.type.startsWith('debt.')) load();
    });
    return off;
  });

  async function add(e) {
    e.preventDefault();
    error = '';
    const value = parseFloat(amount.replace(',', '.'));
    if (!lenderId || !debtorId || !value || value <= 0) {
      error = 'Elige quién pagó, quién debe y un importe válido.';
      return;
    }
    if (lenderId === debtorId) {
      error = 'No pueden ser la misma persona.';
      return;
    }
    try {
      await api.post('/api/debts', {
        lender_id: Number(lenderId),
        debtor_id: Number(debtorId),
        amount: value,
        description: description.trim(),
      });
      lenderId = debtorId = amount = description = '';
    } catch (err) {
      error = err.message;
    }
  }

  async function settle(debt) {
    try {
      await api.post(`/api/debts/${debt.id}/settle`);
    } catch (err) {
      error = err.message;
    }
  }

  async function remove(debt) {
    try {
      await api.del(`/api/debts/${debt.id}`);
    } catch (err) {
      error = err.message;
    }
  }

  const visible = $derived(
    showSettled ? data.debts : data.debts.filter((d) => !d.settled)
  );
</script>

<div class="wrap">
  <div class="toolbar">
    <h2>💸 Deudas rápidas</h2>
    <span class="spacer"></span>
    <button class:active={showSettled} onclick={() => (showSettled = !showSettled)}>
      {showSettled ? 'Ver pendientes' : 'Ver liquidadas'}
    </button>
  </div>

  {#if data.balances.length}
    <div class="balances">
      {#each data.balances as b (b.member_id)}
        <div class="balance" style={`border-color:${b.color}`}>
          <strong>{b.name}</strong>
          <span class:pos={b.amount > 0} class:neg={b.amount < 0}>
            {b.amount > 0 ? 'le deben ' : 'debe '}{money(Math.abs(b.amount))}
          </span>
        </div>
      {/each}
    </div>
  {/if}

  <form class="card add" onsubmit={add}>
    <label>
      Pagó
      <select bind:value={lenderId}>
        <option value="">—</option>
        {#each members as m (m.id)}<option value={m.id}>{m.name}</option>{/each}
      </select>
    </label>
    <span class="arrow">→ debe a →</span>
    <label>
      Debe
      <select bind:value={debtorId}>
        <option value="">—</option>
        {#each members as m (m.id)}<option value={m.id}>{m.name}</option>{/each}
      </select>
    </label>
    <label>
      Importe
      <input type="text" inputmode="decimal" placeholder="0,00" bind:value={amount} />
    </label>
    <label class="wide">
      Concepto
      <input type="text" placeholder="Cena del sábado" bind:value={description} />
    </label>
    <button class="primary" type="submit">+ Añadir</button>
  </form>

  {#if error}<p class="error">{error}</p>{/if}

  <div class="list card">
    {#each visible as debt (debt.id)}
      <div class="row" class:settled={debt.settled}>
        <span class="dot" style={`background:${debt.lender_color}`} title={debt.lender_name}></span>
        <span class="arrow-mini">→</span>
        <span class="dot" style={`background:${debt.debtor_color}`} title={debt.debtor_name}></span>
        <span class="text">
          <strong>{debt.debtor_name}</strong> debe {money(debt.amount)} a <strong>{debt.lender_name}</strong>
          {#if debt.description}<small> · {debt.description}</small>{/if}
        </span>
        {#if !debt.settled}
          <button class="ghost ok-btn" onclick={() => settle(debt)} title="Marcar como pagada">✔️</button>
        {:else}
          <span class="badge">liquidad</span>
        {/if}
        <button class="ghost danger" onclick={() => remove(debt)}>🗑️</button>
      </div>
    {:else}
      <p class="empty">
        {showSettled ? 'No hay deudas liquidadas.' : 'Sin deudas pendientes — todos a mano 🎉'}
      </p>
    {/each}
  </div>
</div>

<style>
  .wrap {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    max-width: 760px;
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

  .toolbar button.active {
    background: var(--primary);
    border-color: var(--primary);
    color: #fff;
  }

  .balances {
    display: flex;
    gap: 0.6rem;
    flex-wrap: wrap;
  }

  .balance {
    background: var(--surface);
    border: 1px solid var(--border);
    border-left-width: 5px;
    border-radius: 12px;
    padding: 0.5rem 0.9rem;
    display: flex;
    flex-direction: column;
    gap: 0.1rem;
    font-size: 0.9rem;
  }

  .pos { color: #4ade80; }
  .neg { color: #f87171; }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 0.9rem 1rem;
  }

  .add {
    display: flex;
    align-items: end;
    gap: 0.6rem;
    flex-wrap: wrap;
  }

  .add label {
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
    font-size: 0.8rem;
  }

  .add .wide { flex: 1; min-width: 140px; }

  .arrow {
    color: var(--muted);
    font-size: 0.8rem;
    padding-bottom: 0.55rem;
    white-space: nowrap;
  }

  .list {
    display: flex;
    flex-direction: column;
  }

  .row {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    padding: 0.45rem 0.25rem;
    border-bottom: 1px solid var(--border);
  }

  .row:last-child { border-bottom: none; }

  .row.settled { opacity: 0.55; }

  .dot {
    width: 12px;
    height: 12px;
    border-radius: 50%;
    flex-shrink: 0;
  }

  .arrow-mini { color: var(--muted); }

  .text { flex: 1; min-width: 0; }

  .text small { color: var(--muted); }

  .ok-btn { color: #4ade80; }

  .badge {
    font-size: 0.72rem;
    background: var(--surface-2);
    color: var(--muted);
    padding: 0.15rem 0.5rem;
    border-radius: 999px;
  }

  .empty {
    color: var(--muted);
    text-align: center;
    margin: 0.5rem 0;
  }
</style>
