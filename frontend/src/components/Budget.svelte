<script>
  import { api, money } from '../lib/api.svelte.js';
  import { on } from '../lib/realtime.js';

  let { members = [] } = $props();

  const CATEGORIES = ['General', 'Supermercado', 'Casa', 'Coche', 'Ocio', 'Salud', 'Colegio', 'Regalos'];
  const MONTHS = ['ene', 'feb', 'mar', 'abr', 'may', 'jun',
    'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
  const MONTHS_FULL = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio',
    'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];

  let now = new Date();
  let year = $state(now.getFullYear());
  let month = $state(now.getMonth()); // 0-based
  let data = $state({ expenses: [], total: 0, by_category: {}, by_member: {} });
  let summary = $state({ income: 0, expense: 0, balance: 0, by_category: {}, limits: [] });
  let incomes = $state([]);
  let yearData = $state({ months: [], income: 0, expense: 0 });
  let error = $state('');
  let busy = $state(false);

  // form gasto
  let title = $state('');
  let amount = $state('');
  let category = $state('General');
  let day = $state(new Date().toISOString().slice(0, 10));
  let paidBy = $state('');

  // form ingreso
  let inTitle = $state('');
  let inAmount = $state('');
  let inDay = $state(new Date().toISOString().slice(0, 10));

  // edición de límites por categoría
  let limitDrafts = $state({});

  async function load() {
    try {
      const [b, s, i, y] = await Promise.all([
        api.get(`/api/budget?year=${year}&month=${month + 1}`),
        api.get(`/api/finance/summary?year=${year}&month=${month + 1}`),
        api.get(`/api/finance/incomes?year=${year}&month=${month + 1}`),
        api.get(`/api/finance/year?year=${year}`),
      ]);
      data = b;
      summary = s;
      incomes = i;
      yearData = y;
      const drafts = {};
      for (const l of s.limits) drafts[l.category] = l.limit;
      limitDrafts = drafts;
    } catch { /* 401 handled globally */ }
  }

  $effect(() => {
    load();
    const off = on('*', (m) => {
      if (m.type.startsWith('expense.') || m.type.startsWith('income.') || m.type === 'finance.limit') load();
    });
    return off;
  });

  function move(delta) {
    const d = new Date(year, month + delta, 1);
    year = d.getFullYear();
    month = d.getMonth();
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

  async function addIncome(e) {
    e.preventDefault();
    error = '';
    const value = parseFloat(inAmount.replace(',', '.'));
    if (!inTitle.trim() || !value || value <= 0) {
      error = 'Pon concepto e importe válidos para el ingreso.';
      return;
    }
    busy = true;
    try {
      await api.post('/api/finance/incomes', {
        title: inTitle.trim(),
        amount: value,
        day: inDay,
        member_id: paidBy ? Number(paidBy) : null,
      });
      inTitle = inAmount = '';
      inDay = new Date().toISOString().slice(0, 10);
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

  async function removeIncome(inc) {
    try {
      await api.del(`/api/finance/incomes/${inc.id}`);
    } catch (err) {
      error = err.message;
    }
  }

  async function saveLimit(cat) {
    const raw = limitDrafts[cat];
    const value = parseFloat(String(raw).replace(',', '.'));
    try {
      if (!value || value <= 0) {
        await api.del(`/api/finance/limits/${encodeURIComponent(cat)}`);
      } else {
        await api.put('/api/finance/limits', { category: cat, monthly_amount: value });
      }
    } catch (err) {
      error = err.message;
    }
  }

  function fmtDay(iso) {
    return `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;
  }

  // todas las categorías conocidas: por defecto + con gasto + con límite
  const allCategories = $derived.by(() => {
    const set = new Set([...CATEGORIES, ...Object.keys(summary.by_category), ...summary.limits.map((l) => l.category)]);
    return [...set].sort();
  });

  const limitByCat = $derived.by(() => {
    const m = {};
    for (const l of summary.limits) m[l.category] = l;
    return m;
  });

  const spentByCat = $derived(data.by_category);
  // mayor gasto del mes: escala las barras de las categorías sin límite definido
  const maxCategory = $derived(
    Math.max(1, ...Object.values(data.by_category ?? {}))
  );
  const maxYear = $derived(
    Math.max(1, ...yearData.months.map((m) => Math.max(m.income, m.expense)))
  );
  const balancePositive = $derived(summary.balance >= 0);
  const overLimits = $derived(summary.limits.filter((l) => l.over));
</script>

<div class="budget">
  <div class="toolbar">
    <button onclick={() => move(-1)} aria-label="Mes anterior">‹</button>
    <h2>{MONTHS_FULL[month]} {year}</h2>
    <button onclick={() => move(1)} aria-label="Mes siguiente">›</button>
  </div>

  {#if overLimits.length}
    <div class="alert-card">
      ⚠️ Excedido en: {overLimits.map((l) => `${l.category} (${money(l.spent)} de ${money(l.limit)})`).join(' · ')}
    </div>
  {/if}

  <div class="summary3">
    <div class="card stat income">
      <span class="label">💵 Ingresos</span>
      <strong>{money(summary.income)}</strong>
    </div>
    <div class="card stat expense">
      <span class="label">💸 Gastos</span>
      <strong>{money(summary.expense)}</strong>
    </div>
    <div class="card stat" class:ok={balancePositive} class:bad={!balancePositive}>
      <span class="label">⚖️ Balance</span>
      <strong>{balancePositive ? '+' : ''}{money(summary.balance)}</strong>
    </div>
  </div>

  <div class="cards-row">
    <div class="card limits">
      <h3>🎯 Presupuesto por categoría</h3>
      <p class="hint">Pon un límite mensual y la barra te dice cuánto llevas (rojo = excedido; vaciar = sin límite).</p>
      {#each allCategories as cat (cat)}
        {@const lim = limitByCat[cat]}
        {@const spent = spentByCat[cat] ?? 0}
        <div class="limit-row" class:over={lim?.over}>
          <span class="cat-name">{cat}</span>
          <div class="bar-track">
            <div
              class="bar-fill"
              class:over-fill={lim?.over}
              style={`width:${lim ? Math.min(100, lim.pct) : (maxCategory ? Math.min(100, (spent / maxCategory) * 100) : 0)}%`}
            ></div>
          </div>
          <span class="spent">{money(spent)}{lim ? ` / ${money(lim.limit)}` : ''}</span>
          <input aria-label="Importe"
            class="limit-input"
            type="text"
            inputmode="decimal"
            placeholder="límite"
            bind:value={limitDrafts[cat]}
            onchange={() => saveLimit(cat)}
            title="Límite mensual"
          />
        </div>
      {/each}
    </div>

    <div class="card year">
      <h3>📅 {year} — ingresos vs gastos</h3>
      <div class="chart">
        {#each yearData.months as m (m.month)}
          <div class="month-col" title={`${MONTHS[m.month - 1]}: ${money(m.expense)} gastados · ${money(m.income)} ingresos`}>
            <div class="bars">
              <div class="b inc" style={`height:${(m.income / maxYear) * 64}px`}></div>
              <div class="b exp" style={`height:${(m.expense / maxYear) * 64}px`}></div>
            </div>
            <small class="m">{MONTHS[m.month - 1]}</small>
          </div>
        {/each}
      </div>
      <div class="year-totals">
        <small class="muted">💵 {money(yearData.income)}</small>
        <small class="muted">💸 {money(yearData.expense)}</small>
      </div>
    </div>
  </div>

  <div class="forms">
    <form class="add card" onsubmit={add}>
      <h3>💸 Nuevo gasto</h3>
      <input type="text" placeholder="Concepto (Ej. Compra del sábado)" aria-label="Concepto (Ej. Compra del sábado)" bind:value={title} required />
      <input type="text" inputmode="decimal" placeholder="Importe" aria-label="Importe" bind:value={amount} required />
      <input aria-label="Importe"
        type="text"
        placeholder="Categoría"
        bind:value={category}
        list="cat-list"
      />
      <datalist id="cat-list">
        {#each allCategories as c (c)}<option value={c} />{/each}
      </datalist>
      <input type="date" bind:value={day} />
      <select bind:value={paidBy}>
        <option value="">¿Quién pagó?</option>
        {#each members as m (m.id)}<option value={m.id}>{m.name}</option>{/each}
      </select>
      <button class="primary" type="submit" disabled={busy}>Registrar gasto</button>
    </form>

    <form class="add card" onsubmit={addIncome}>
      <h3>💵 Nuevo ingreso</h3>
      <input type="text" placeholder="Concepto (Ej. Sueldo, venta, reembolso)" aria-label="Concepto (Ej. Sueldo, venta, reembolso)" bind:value={inTitle} required />
      <input type="text" inputmode="decimal" placeholder="Importe" aria-label="Importe" bind:value={inAmount} required />
      <input type="date" bind:value={inDay} />
      <button class="primary" type="submit" disabled={busy}>Registrar ingreso</button>
    </form>
  </div>

  <div class="cards-row">
    <div class="card lists">
      <h3>Gastos del mes</h3>
      {#each data.expenses as exp (exp.id)}
        <div class="row-item">
          <small class="muted">{fmtDay(exp.day)}</small>
          <span class="txt">{exp.title} <small class="muted">· {exp.category}{exp.member_name ? ` · ${exp.member_name}` : ''}</small></span>
          <span class="amt">{money(exp.amount)}</span>
          <button class="ghost danger" onclick={() => remove(exp)}>✕</button>
        </div>
      {:else}
        <p class="empty">Sin gastos este mes.</p>
      {/each}
    </div>

    <div class="card lists">
      <h3>Ingresos del mes</h3>
      {#each incomes as inc (inc.id)}
        <div class="row-item">
          <small class="muted">{fmtDay(inc.day)}</small>
          <span class="txt">{inc.title}{inc.member_name ? ` <small class="muted">· ${inc.member_name}</small>` : ''}</span>
          <span class="amt inc-amt">+{money(inc.amount)}</span>
          <button class="ghost danger" onclick={() => removeIncome(inc)}>✕</button>
        </div>
      {:else}
        <p class="empty">Sin ingresos este mes.</p>
      {/each}
    </div>
  </div>

  {#if error}<p class="error">{error}</p>{/if}
</div>

<style>
  .budget {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    max-width: 900px;
  }

  .toolbar {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 0.8rem;
  }

  .toolbar h2 {
    margin: 0;
    min-width: 11rem;
    text-align: center;
    font-size: 1.1rem;
    text-transform: capitalize;
  }

  .alert-card {
    background: rgb(239 68 68 / 0.12);
    border: 1px solid rgb(239 68 68 / 0.5);
    color: #fca5a5;
    border-radius: 12px;
    padding: 0.55rem 0.9rem;
    font-size: 0.88rem;
  }

  .summary3 {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 0.6rem;
  }

  .stat {
    padding: 0.7rem 0.9rem;
    display: flex;
    flex-direction: column;
    gap: 0.15rem;
  }

  .stat .label {
    font-size: 0.78rem;
    color: var(--muted);
  }

  .stat strong {
    font-size: 1.25rem;
  }

  .stat.ok strong { color: #22c55e; }
  .stat.bad strong { color: #ef4444; }

  .cards-row {
    display: grid;
    grid-template-columns: 1.2fr 1fr;
    gap: 0.6rem;
    align-items: start;
  }

  .forms {
    display: grid;
    grid-template-columns: 1.4fr 1fr;
    gap: 0.6rem;
    align-items: start;
  }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 0.85rem 1rem;
  }

  .card h3 {
    margin: 0 0 0.4rem;
    font-size: 0.95rem;
  }

  .hint {
    color: var(--muted);
    font-size: 0.78rem;
    margin: 0 0 0.5rem;
  }

  .limit-row {
    display: grid;
    grid-template-columns: minmax(4.5rem, 8rem) 1fr auto 4.6rem;
    align-items: center;
    gap: 0.45rem;
    padding: 0.22rem 0;
    font-size: 0.82rem;
  }

  .limit-row.over .cat-name {
    color: #ef4444;
    font-weight: 700;
  }

  .cat-name {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .bar-track {
    background: var(--surface-2);
    border-radius: 999px;
    height: 0.5rem;
    overflow: hidden;
  }

  .bar-fill {
    height: 100%;
    background: var(--primary);
    border-radius: 999px;
  }

  .bar-fill.over-fill {
    background: #ef4444;
  }

  .spent {
    white-space: nowrap;
    font-size: 0.75rem;
    color: var(--muted);
  }

  .limit-input {
    width: 100%;
    font-size: 0.78rem;
    padding: 0.25rem 0.4rem;
  }

  .chart {
    display: flex;
    align-items: flex-end;
    gap: 0.3rem;
    height: 6.2rem;
    padding-top: 0.3rem;
  }

  .month-col {
    flex: 1;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 0.2rem;
    min-width: 0;
  }

  .bars {
    display: flex;
    align-items: flex-end;
    gap: 2px;
    height: 4rem;
  }

  .b {
    width: 6px;
    border-radius: 3px 3px 0 0;
    min-height: 1px;
  }

  .b.inc { background: #22c55e; }
  .b.exp { background: #ef4444; }

  .m {
    font-size: 0.62rem;
    color: var(--muted);
  }

  .year-totals {
    display: flex;
    justify-content: space-between;
    margin-top: 0.4rem;
  }

  .forms .add {
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
  }

  .row-item {
    display: flex;
    align-items: center;
    gap: 0.55rem;
    padding: 0.32rem 0;
    border-bottom: 1px solid var(--border);
    font-size: 0.88rem;
  }

  .row-item .txt {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .amt {
    font-weight: 700;
    white-space: nowrap;
  }

  .inc-amt {
    color: #22c55e;
  }

  .muted {
    color: var(--muted);
    font-size: 0.78rem;
  }

  .empty {
    color: var(--muted);
    font-size: 0.88rem;
  }

  .error {
    color: #ef4444;
    font-size: 0.9rem;
  }

  @media (max-width: 720px) {
    .cards-row,
    .forms {
      grid-template-columns: 1fr;
    }
    .summary3 {
      grid-template-columns: 1fr;
    }
  }
</style>
