<script>
  import { api } from '../lib/api.svelte.js';
  import EventModal from './EventModal.svelte';

  let { events, members } = $props();

  const MONTHS = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio',
    'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];
  const WEEKDAYS = ['L', 'M', 'X', 'J', 'V', 'S', 'D'];

  let today = new Date();
  let year = $state(today.getFullYear());
  let month = $state(today.getMonth());
  let selected = $state(null); // date string "YYYY-MM-DD" for the day panel
  let editing = $state(null); // event being edited or {date} for new

  const monthKey = $derived(`${year}-${String(month + 1).padStart(2, '0')}`);

  const grid = $derived.by(() => {
    const first = new Date(year, month, 1);
    const startOffset = (first.getDay() + 6) % 7; // Monday-first
    const cells = [];
    for (let i = 0; i < 42; i++) {
      const d = new Date(year, month, 1 - startOffset + i);
      cells.push({
        iso: d.toISOString().slice(0, 10),
        day: d.getDate(),
        outside: d.getMonth() !== month,
      });
    }
    return cells;
  });

  const byDate = $derived.by(() => {
    const map = new Map();
    for (const ev of events) {
      const key = ev.start.slice(0, 10);
      if (!map.has(key)) map.set(key, []);
      map.get(key).push(ev);
    }
    for (const list of map.values()) {
      list.sort((a, b) => a.start.localeCompare(b.start));
    }
    return map;
  });

  // Members' birthdays, keyed by "MM-DD" so they show every year.
  const birthdaysByMD = $derived.by(() => {
    const map = new Map();
    for (const m of members) {
      if (!m.birthday) continue;
      const md = m.birthday.slice(5, 10);
      if (!map.has(md)) map.set(md, []);
      map.get(md).push(m);
    }
    return map;
  });

  function birthdaysOn(iso) {
    return birthdaysByMD.get(iso.slice(5, 10)) ?? [];
  }

  function monthName() {
    return `${MONTHS[month]} ${year}`;
  }

  function move(delta) {
    const d = new Date(year, month + delta, 1);
    year = d.getFullYear();
    month = d.getMonth();
  }

  function goToday() {
    today = new Date();
    year = today.getFullYear();
    month = today.getMonth();
  }

  function isoToday() {
    return new Date().toISOString().slice(0, 10);
  }

  function openNew(dateIso) {
    selected = dateIso;
    editing = { date: dateIso, event: null };
  }

  function openEdit(ev) {
    selected = ev.start.slice(0, 10);
    editing = { date: ev.start.slice(0, 10), event: ev };
  }

  function fmtTime(iso) {
    return iso.slice(11, 16);
  }

  const DAYS_LABEL = ['dom', 'lun', 'mar', 'mié', 'jue', 'vie', 'sáb'];

  function prettyDate(iso) {
    const [y, m, d] = iso.split('-').map(Number);
    return `${DAYS_LABEL[new Date(y, m - 1, d).getDay()]} ${d}`;
  }
</script>

<div class="cal">
  <div class="toolbar">
    <button onclick={() => move(-1)} aria-label="Mes anterior">‹</button>
    <h2>{monthName()}</h2>
    <button onclick={() => move(1)} aria-label="Mes siguiente">›</button>
    <button class="today" onclick={goToday}>Hoy</button>
  </div>

  <div class="weekdays">
    {#each WEEKDAYS as w}<span>{w}</span>{/each}
  </div>

  <div class="grid">
    {#each grid as cell (cell.iso)}
      <div
        class="day"
        class:outside={cell.outside}
        class:today={cell.iso === isoToday()}
        class:selected={cell.iso === selected}
        role="button"
        tabindex="0"
        onclick={() => openNew(cell.iso)}
        onkeydown={(e) => e.key === 'Enter' && openNew(cell.iso)}
      >
        <span class="num">{cell.day}</span>
        {#each birthdaysOn(cell.iso) as bm (bm.id)}
          <span class="chip bday" style={`background:${bm.color}`} title={`🎂 Cumpleaños de ${bm.name}`}>
            🎂 {bm.name}
          </span>
        {/each}
        {#each byDate.get(cell.iso) ?? [] as ev (ev.id)}
          <span
            class="chip"
            class:allday={ev.all_day}
            style={`background:${ev.member_color}`}
            role="button"
            tabindex="0"
            onclick={(e) => { e.stopPropagation(); openEdit(ev); }}
            onkeydown={(e) => e.key === 'Enter' && openEdit(ev)}
            title={ev.title}
          >
            {#if !ev.all_day}<b>{fmtTime(ev.start)}</b>{/if}
            {ev.title}
          </span>
        {/each}
      </div>
    {/each}
  </div>

  {#if selected}
    <aside class="day-panel">
      <h3>{prettyDate(selected)}</h3>
      {#each byDate.get(selected) ?? [] as ev (ev.id)}
        <button class="event-row" onclick={() => openEdit(ev)}>
          <span class="dot" style={`background:${ev.member_color}`}></span>
          <span class="time">{ev.all_day ? 'Todo el día' : fmtTime(ev.start)}</span>
          <span class="title">{ev.title}</span>
        </button>
      {:else}
        <p class="empty">Sin eventos. Toca para añadir uno.</p>
      {/each}
      <button class="primary add" onclick={() => openNew(selected)}>+ Añadir evento</button>
    </aside>
  {/if}
</div>

{#if editing}
  <EventModal
    date={editing.date}
    event={editing.event}
    {members}
    onclose={() => (editing = null)}
  />
{/if}

<style>
  .cal {
    display: grid;
    grid-template-columns: 1fr;
    gap: 0.75rem;
  }

  @media (min-width: 800px) {
    .cal {
      /* el panel del día acompaña al grid en pantallas anchas */
    }
  }

  .toolbar {
    display: flex;
    align-items: center;
    gap: 0.5rem;
  }

  .toolbar h2 {
    margin: 0;
    min-width: 12rem;
    text-align: center;
    text-transform: capitalize;
    font-size: 1.15rem;
  }

  .today {
    margin-left: auto;
  }

  .weekdays,
  .grid {
    display: grid;
    grid-template-columns: repeat(7, 1fr);
    gap: 4px;
  }

  .weekdays span {
    text-align: center;
    font-size: 0.75rem;
    font-weight: 600;
    color: var(--muted);
    padding: 0.25rem 0;
  }

  .day {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    min-height: 84px;
    padding: 4px;
    display: flex;
    flex-direction: column;
    gap: 3px;
    cursor: pointer;
    overflow: hidden;
  }

  .day:hover {
    border-color: var(--primary);
  }

  .day.outside {
    opacity: 0.45;
    background: transparent;
  }

  .day.today .num {
    background: var(--primary);
    color: #fff;
    border-radius: 50%;
  }

  .day.selected {
    border-color: var(--primary);
    box-shadow: 0 0 0 2px rgb(79 106 245 / 0.35);
  }

  .num {
    font-size: 0.75rem;
    font-weight: 600;
    width: 20px;
    height: 20px;
    display: grid;
    place-items: center;
  }

  .chip {
    color: #fff;
    font-size: 0.68rem;
    line-height: 1.3;
    border-radius: 4px;
    padding: 1px 4px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .chip.allday {
    font-weight: 600;
  }

  .chip.bday {
    opacity: 0.95;
  }

  .day-panel {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 1rem;
  }

  .day-panel h3 {
    margin: 0 0 0.5rem;
    text-transform: capitalize;
  }

  .event-row {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    width: 100%;
    text-align: left;
    border: none;
    border-radius: 8px;
    padding: 0.45rem 0.5rem;
  }

  .event-row:hover {
    background: var(--bg);
  }

  .dot {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    flex-shrink: 0;
  }

  .time {
    color: var(--muted);
    font-size: 0.8rem;
    min-width: 5.5rem;
  }

  .empty {
    color: var(--muted);
    font-size: 0.9rem;
  }

  .add {
    margin-top: 0.5rem;
    width: 100%;
  }
</style>
