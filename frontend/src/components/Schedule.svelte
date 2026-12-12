<script>
  import { api } from '../lib/api.svelte.js';
  import { on } from '../lib/realtime.js';
  import ScheduleModal from './ScheduleModal.svelte';
  import Icon from './Icon.svelte';

  let { members = [] } = $props();

  const DAYS = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo'];

  let week = $state('all');
  let entries = $state([]);
  let editing = $state(null);
  let error = $state('');

  async function load() {
    try {
      entries = await api.get(`/api/schedule?week=${week}`);
    } catch { /* 401 handled globally */ }
  }

  $effect(() => {
    load();
    const off = on('*', (m) => {
      if (m.type === 'schedule.updated') load();
    });
    return off;
  });

  function byDay(day) {
    return entries.filter((e) => e.weekday === day);
  }

  function weekLabel(e) {
    return e.week === 'all' ? '' : `Semana ${e.week}`;
  }
</script>

<div class="schedule">
  <div class="toolbar">
    <h2>Horario</h2>
    <span class="spacer"></span>
    <div class="weeks">
      <button class:active={week === 'all'} onclick={() => (week = 'all')}>Ambas</button>
      <button class:active={week === 'A'} onclick={() => (week = 'A')}>Semana A</button>
      <button class:active={week === 'B'} onclick={() => (week = 'B')}>Semana B</button>
    </div>
    <button class="primary" onclick={() => (editing = { weekday: 0 })}>+ Bloque</button>
  </div>

  {#if error}<p class="error">{error}</p>{/if}

  <div class="board">
    {#each DAYS as day, i (day)}
      <section class="day">
        <header>
          <span>{day}</span>
          <button class="ghost add" onclick={() => (editing = { weekday: i })} title={`Añadir el ${day}`}>
            <Icon name="plus" size={14} />
          </button>
        </header>
        {#each byDay(i) as e (e.id)}
          <button
            class="block"
            style={`border-left-color:${e.member_color ?? 'var(--border-strong)'}`}
            onclick={() => (editing = e)}
            title={e.notes || e.title}
          >
            <span class="time">{e.start_time}{e.end_time ? `–${e.end_time}` : ''}</span>
            <strong>{e.title}</strong>
            {#if e.place}<small>{e.place}</small>{/if}
            <span class="meta">
              {#if e.member_name}<small>{e.member_name}</small>{/if}
              {#if e.week !== 'all'}<small class="badge">{weekLabel(e)}</small>{/if}
            </span>
          </button>
        {:else}
          <p class="empty">—</p>
        {/each}
      </section>
    {/each}
  </div>
</div>

{#if editing}
  <ScheduleModal
    entry={editing.id ? editing : null}
    defaultDay={editing.weekday ?? 0}
    {members}
    onclose={() => {
      editing = null;
      load();
    }}
  />
{/if}

<style>
  .schedule {
    display: flex;
    flex-direction: column;
    gap: 0.8rem;
  }

  .toolbar {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    flex-wrap: wrap;
  }

  .toolbar h2 {
    margin: 0;
    font-size: 1.1rem;
  }

  .spacer {
    flex: 1;
  }

  .weeks {
    display: flex;
    gap: 0.25rem;
  }

  .weeks button {
    font-size: 0.82rem;
    padding: 5px 10px;
    border-radius: 999px;
  }

  .weeks button.active {
    background: var(--primary);
    border-color: var(--primary);
    color: #0e1116;
  }

  .board {
    display: grid;
    grid-template-columns: repeat(7, minmax(9rem, 1fr));
    gap: 0.5rem;
    overflow-x: auto;
    padding-bottom: 0.5rem;
  }

  .day {
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
    min-width: 9rem;
  }

  .day header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-size: 0.78rem;
    color: var(--muted);
    padding: 0 0.15rem 0.25rem;
    border-bottom: 1px solid var(--border);
  }

  .add {
    padding: 2px 4px;
  }

  .block {
    display: flex;
    flex-direction: column;
    gap: 0.1rem;
    text-align: left;
    background: var(--surface);
    border: 1px solid var(--border);
    border-left: 3px solid var(--border-strong);
    border-radius: var(--radius-sm);
    padding: 0.45rem 0.55rem;
    cursor: pointer;
  }

  .block:hover {
    border-color: var(--border-strong);
    background: var(--surface-2);
  }

  .block .time {
    font-size: 0.7rem;
    color: var(--muted);
    font-variant-numeric: tabular-nums;
  }

  .block strong {
    font-size: 0.86rem;
    font-weight: 500;
  }

  .block small {
    font-size: 0.72rem;
    color: var(--muted);
  }

  .block .meta {
    display: flex;
    gap: 0.3rem;
    flex-wrap: wrap;
    align-items: center;
  }

  .badge {
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 0 0.35rem;
  }

  .empty {
    color: var(--border-strong);
    text-align: center;
    margin: 0.4rem 0;
    font-size: 0.8rem;
  }

  .error {
    color: #ef4444;
    font-size: 0.88rem;
  }
</style>
