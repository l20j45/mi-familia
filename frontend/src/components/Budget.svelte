<script>
  import { api, settings, money } from '../lib/api.svelte.js';
  import { on } from '../lib/realtime.js';

  let { members = [] } = $props();

  const CATEGORIES = ['General', 'Supermercado', 'Casa', 'Coche', 'Ocio', 'Salud', 'Colegio', 'Regalos'];
  const MONTHS = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio',
    'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];

  let now = new Date();
  let year = $state(now.getFullYear());
  let month = $state(now.getMonth()); // 0-based
  let data = $state({ expenses: [], total: 0, by_category: {}, by_member: {} });
  let error = $state('');
  let busy = $state(false);

  // form
  let title = $state('');
  let amount = $state('');
  let category = $state('General');
  let day = $state(new Date().toISOString().slice(0, 10));
  let paidBy = $state('');

  async function load() {
    try {
      data = await api.get(`/api/budget?year=${year}&month=${month + 1}`);
    } catch { /* 401 handled globally */ }
  }

  $effect(() => {
    load();
    const off = on('*', (m) => {
      if (m.type.startsWith('expense.')) load();
    });
    return off;
  });

  function move(delta) {
    const d = new Date(year, month + delta, 1);
    year = d.getFullYear();
    month = d.getMonth();
  }

  function monthLabel() {
    return `${MONTHS[month]} ${year}`;
  }

  async function add(e) {
    e.preventDefault();
    error = '';
    const value = parseFloat(amount.replace(',', '.'));
    if (!title.trim() || !value || value <= 0) {
      error = 'Pon concepto e importe válidos.';
      return;
    }
    busy = true;
    try {
      await api.post('/api/budget', {
        title: title.trim(),
        amount: value,
        category,
        day,
        member_id: paidBy ? Number(paidBy) : null,
      });
      title = amount = '';
      paidBy = '';
      day = new Date().toISOString().slice(0, 10);
    } catch (err) {
      error = err.message;
    } finally {
      busy = false;
    }
  }

  async function remove(exp) {
    try {
      await api.del(`/api/budget/${exp.id}`);
    } catch (err) {
      error = err.message;
    }
  }

  function fmtDay(iso) {
    return `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;
  }

  const maxCategory = $derived(Math.max(1, ...Object.values(data.by_category)));
</script>

<div class="budget">
  <div class="toolbar">
    <button onclick={() => move(-1)} aria-label="Mes anterior">‹</button>
    <h2>{monthLabel()}</h2>
    <button onclick={() => move(1)} aria-label="Mes siguiente">›</button>
  </div>

  <div class="summary">
    <div class="total card">
      <span class="label">Total del mes</span>
      <strong>{money(data.total)}</strong>
    </div>
    <div class="card cats">
      <span class="label">Por categoría</span>
      {#each Object.entries(data.by_category) as [cat, val] (cat)}
        <div class="cat-row">
          <span class="cat-name">{cat}</span>
          <div class="bar"><div class="fill" style={`width:${(val / maxCategory) * 100}%`}></div></div>
          <span class="val">{money(val)}</span>
        </div>
      {:else}
        <span class="empty">Sin gastos todavía</span>
      {/each}
    </div>
  </div>

  <form class="add card" onsubmit={add}>
    <input type="text" placeholder="Concepto (Ej. Compra del sábado)" bind:value={title} required />
    <input type="text" inputmode="decimal" placeholder="Importe €" bind:value={amount} required />
    <select bind:value={category}>
      {#each CATEGORIES as c}<option value={c}>{c}</option>{/each}
    </select>
    <input type="date" bind:value={day} required />
    <select bind:value={paidBy} title="¿Quién pagó?">
      <option value="">Pagó —</option>
      {#each members as m (m.id)}
        <option value={m.id}>{m.name}</option>
      {/each}
    </select>
    <button class="primary" type="submit" disabled={busy}>+ Gasto</button>
  </form>

  {#if error}<p class="error">{error}</p>{/if}

  <div class="list card">
    {#each data.expenses as exp (exp.id)}
      <div class="exp">
        <span class="date">{fmtDay(exp.day)}</span>
        <span class="dot" style={`background:${exp.member_color ?? '#94a3b8'}`} title={exp.member_name ?? ''}></span>
        <span class="title">
          {exp.title}
          <small>{exp.category}{exp.member_name ? ` · ${exp.member_name}` : ''}</small>
        </span>
        <strong class="amount">{money(exp.amount)}</strong>
        <button class="ghost" onclick={() => remove(exp)}>✕</button>
      </div>
    {:else}
      <p class="empty">Aún no hay gastos este mes.</p>
    {/each}
  </div>
</div>

<style>
  .budget {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    max-width: 760px;
  }

  .toolbar {
    display: flex;
    align-items: center;
    gap: 0.5rem;
  }

  .toolbar h2 {
    margin: 0;
    min-width: 11rem;
    text-align: center;
    text-transform: capitalize;
    font-size: 1.1rem;
  }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    box-shadow: var(--shadow);
    padding: 0.9rem 1rem;
  }

  .summary {
    display: grid;
    grid-template-columns: 1fr;
    gap: 0.75rem;
  }

  @media (min-width: 640px) {
    .summary {
      grid-template-columns: 200px 1fr;
    }
  }

  .label {
    display: block;
    font-size: 0.75rem;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
    margin-bottom: 0.4rem;
  }

  .total strong {
    font-size: 1.6rem;
  }

  .cat-row {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    margin-bottom: 0.25rem;
    font-size: 0.85rem;
  }

  .cat-name {
    min-width: 7.5rem;
  }

  .bar {
    flex: 1;
    height: 8px;
    background: var(--bg);
    border-radius: 999px;
    overflow: hidden;
  }

  .fill {
    height: 100%;
    background: var(--primary);
    border-radius: 999px;
  }

  .val {
    min-width: 5rem;
    text-align: right;
    color: var(--muted);
  }

  .add {
    display: grid;
    grid-template-columns: 2fr 1fr;
    gap: 0.5rem;
  }

  @media (min-width: 640px) {
    .add {
      grid-template-columns: 2fr 0.8fr 1fr 1fr 1fr auto;
    }
  }

  .list {
    display: flex;
    flex-direction: column;
  }

  .exp {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    padding: 0.4rem 0.25rem;
    border-bottom: 1px solid var(--border);
  }

  .exp:last-child {
    border-bottom: none;
  }

  .date {
    color: var(--muted);
    font-size: 0.8rem;
    min-width: 2.8rem;
  }

  .dot {
    width: 10px;
    height: 10px;
    border-radius: 50%;
  }

  .title {
    flex: 1;
    display: flex;
    flex-direction: column;
  }

  .title small {
    color: var(--muted);
  }

  .amount {
    min-width: 5rem;
    text-align: right;
  }

  .empty {
    color: var(--muted);
    font-size: 0.9rem;
  }
</style>
