<script>
  import { api, session, settings } from '../lib/api.svelte.js';
  import { on } from '../lib/realtime.js';

  let { onexit } = $props();

  const todayIso = new Date().toISOString().slice(0, 10);

  let events = $state([]);
  let meals = $state([]);
  let shopping = $state([]);
  let birthdays = $state([]);
  let members = $state([]);
  let now = $state(new Date());

  async function load() {
    try {
      events = (await api.get(`/api/events?start=${todayIso}&end=${todayIso}`))
        .sort((a, b) => a.start.localeCompare(b.start));
      meals = await api.get(`/api/plan?start=${todayIso}&end=${todayIso}`);
      const lists = await api.get('/api/lists');
      shopping = lists
        .filter((l) => l.kind === 'shopping')
        .flatMap((l) => l.items.filter((i) => !i.done).map((i) => ({ ...i, list_name: l.name })));
      members = await api.get('/api/auth/members');
      birthdays = members
        .filter((m) => m.birthday && m.birthday.slice(5, 10) === todayIso.slice(5, 10));
    } catch { /* 401 handled globally */ }
  }

  $effect(() => {
    load();
    const off = on('*', () => load());
    const tick = setInterval(() => (now = new Date()), 1000);
    return () => { off(); clearInterval(tick); };
  });

  async function toggle(item) {
    try {
      await api.patch(`/api/lists/items/${item.id}`, { done: true });
    } catch { /* ignore */ }
  }

  const clock = $derived(
    now.toLocaleTimeString('es-ES', { hour: '2-digit', minute: '2-digit' })
  );
  const dateLabel = $derived(
    now.toLocaleDateString('es-ES', { weekday: 'long', day: 'numeric', month: 'long' })
  );

  const mealLabels = { breakfast: '🌅 Desayuno', lunch: '🍽️ Comida', dinner: '🌙 Cena' };
</script>

<div class="kiosk">
  <header>
    <div>
      <h1>{settings.family_name}</h1>
      <p class="date">{dateLabel}</p>
    </div>
    <div class="right">
      <span class="clock">{clock}</span>
      <button class="exit" onclick={onexit} title="Salir del modo cocina">✕</button>
    </div>
  </header>

  <div class="cols">
    <section class="panel">
      <h2>📅 Hoy</h2>
      {#each events as ev (ev.id)}
        <div class="ev">
          <span class="dot" style={`background:${ev.member_color}`}></span>
          <span class="time">{ev.all_day ? 'Todo el día' : ev.start.slice(11, 16)}</span>
          <span class="title">{ev.title}</span>
        </div>
      {:else}
        <p class="empty">Día tranquilo 🌤️</p>
      {/each}
      {#if birthdays.length}
        <div class="bd">🎉 ¡Hoy cumple años {birthdays.map((b) => b.name).join(', ')}!</div>
      {/if}
    </section>

    <section class="panel">
      <h2>🍽️ Comidas</h2>
      {#each meals as entry (entry.id)}
        <div class="meal">
          <span class="slot">{mealLabels[entry.slot]}</span>
          <span class="title">{entry.label}</span>
        </div>
      {:else}
        <p class="empty">Sin planificar</p>
      {/each}
    </section>

    <section class="panel">
      <h2>🛒 Compras</h2>
      {#each shopping.slice(0, 10) as item (item.id)}
        <button class="item" onclick={() => toggle(item)} title="Marcar como comprado">
          <span class="circle"></span>
          <span class="title">{item.text}</span>
        </button>
      {:else}
        <p class="empty">Nada pendiente ✨</p>
      {/each}
    </section>
  </div>

  <footer>Inicia sesión como {session.member.name} · toca un artículo para marcarlo</footer>
</div>

<style>
  .kiosk {
    position: fixed;
    inset: 0;
    background: var(--bg);
    z-index: 100;
    display: flex;
    flex-direction: column;
    padding: 2rem;
    gap: 1.5rem;
    overflow-y: auto;
  }

  header {
    display: flex;
    align-items: flex-end;
    justify-content: space-between;
  }

  h1 {
    margin: 0;
    font-size: 2rem;
  }

  .date {
    margin: 0;
    color: var(--muted);
    text-transform: capitalize;
    font-size: 1.1rem;
  }

  .right {
    display: flex;
    align-items: center;
    gap: 1rem;
  }

  .clock {
    font-size: 2.6rem;
    font-weight: 700;
    font-variant-numeric: tabular-nums;
  }

  .exit {
    font-size: 1.1rem;
    border-radius: 50%;
    width: 44px;
    height: 44px;
  }

  .cols {
    flex: 1;
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 1.25rem;
    align-items: start;
  }

  @media (max-width: 900px) {
    .cols {
      grid-template-columns: 1fr;
    }
  }

  .panel {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 20px;
    padding: 1.5rem;
    display: flex;
    flex-direction: column;
    gap: 0.6rem;
  }

  .panel h2 {
    margin: 0 0 0.5rem;
    font-size: 1.2rem;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
  }

  .ev,
  .meal {
    display: flex;
    align-items: center;
    gap: 0.7rem;
    font-size: 1.15rem;
    padding: 0.4rem 0;
  }

  .dot {
    width: 12px;
    height: 12px;
    border-radius: 50%;
    flex-shrink: 0;
  }

  .time {
    color: var(--muted);
    min-width: 6.5rem;
    font-variant-numeric: tabular-nums;
  }

  .meal .slot {
    min-width: 9rem;
    color: var(--muted);
  }

  .item {
    display: flex;
    align-items: center;
    gap: 0.7rem;
    font-size: 1.15rem;
    padding: 0.5rem 0.4rem;
    border: none;
    background: transparent;
    text-align: left;
    border-radius: 10px;
  }

  .item:hover {
    background: var(--surface-2);
  }

  .circle {
    width: 20px;
    height: 20px;
    border-radius: 50%;
    border: 2.5px solid var(--muted);
    flex-shrink: 0;
  }

  .bd {
    background: rgb(250 204 21 / 0.15);
    border: 1px solid rgb(250 204 21 / 0.4);
    color: #fde68a;
    border-radius: 12px;
    padding: 0.7rem 1rem;
    font-size: 1.1rem;
    margin-top: 0.5rem;
  }

  .empty {
    color: var(--muted);
  }

  footer {
    color: var(--muted);
    font-size: 0.85rem;
    text-align: center;
  }
</style>
