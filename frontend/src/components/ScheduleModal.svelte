<script>
  import { backguard } from '../lib/backguard.js';
  import { tempId, isTemp } from '../lib/optimistic.js';

  let { entry = null, members = [], defaultDay = 0, onclose } = $props();

  const DAYS = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo'];
  const WEEKS = [
    { key: 'all', label: 'Todas las semanas' },
    { key: 'A', label: 'Semana A' },
    { key: 'B', label: 'Semana B' },
  ];

  // Un bloque recién creado puede seguir pendiente con id temporal.
  const existing = $derived(!!entry?.id && !isTemp(entry.id));

  const textOf = (v, fallback = '') =>
    v == null ? fallback : typeof v === 'object' ? fallback : String(v);

  // svelte-ignore state_referenced_locally
  let title = $state(textOf(entry?.title));
  // svelte-ignore state_referenced_locally
  let weekday = $state(Number(entry?.weekday ?? defaultDay) || 0);
  // svelte-ignore state_referenced_locally
  let startTime = $state(textOf(entry?.start_time, '08:00'));
  // svelte-ignore state_referenced_locally
  let endTime = $state(textOf(entry?.end_time));
  // svelte-ignore state_referenced_locally
  let week = $state(textOf(entry?.week, 'all'));
  // svelte-ignore state_referenced_locally
  let memberId = $state(entry?.member_id ?? '');
  // svelte-ignore state_referenced_locally
  let place = $state(textOf(entry?.place));
  // svelte-ignore state_referenced_locally
  let notes = $state(textOf(entry?.notes));
  let error = $state('');

  // Cierra al instante y entrega la fila al padre, que pinta y pide.
  function save(e) {
    e.preventDefault();
    error = '';
    if (!title.trim()) {
      error = 'Pon un título.';
      return;
    }
    const member = memberId ? members.find((m) => m.id === Number(memberId)) : null;
    onclose({
      id: existing ? entry.id : tempId(),
      member_id: member?.id ?? null,
      member_name: member?.name ?? null,
      member_color: member?.color ?? null,
      week,
      weekday: Number(weekday),
      day_name: DAYS[Number(weekday)],
      start_time: startTime || '08:00',
      end_time: endTime || '',
      title: title.trim(),
      place: place.trim(),
      notes: notes.trim(),
    });
  }

  function remove() {
    if (!existing) return onclose();
    if (!confirm(`¿Eliminar "${entry.title}" del horario?`)) return;
    onclose(entry, { deleted: true });
  }
</script>

<div class="overlay" use:backguard={onclose} role="dialog" aria-modal="true" tabindex="-1" onclick={(e) => e.target === e.currentTarget && onclose()} onkeydown={(e) => e.key === 'Escape' && onclose()}>
  <form class="modal" onsubmit={save}>
    <h3>{existing ? 'Editar bloque' : 'Nuevo bloque'}</h3>

    <input type="text" placeholder="Asignatura o actividad" bind:value={title} required />

    <div class="row">
      <label>
        Día
        <select bind:value={weekday}>
          {#each DAYS as d, i (d)}<option value={i}>{d}</option>{/each}
        </select>
      </label>
      <label>
        Semana
        <select bind:value={week}>
          {#each WEEKS as w (w.key)}<option value={w.key}>{w.label}</option>{/each}
        </select>
      </label>
    </div>

    <div class="row">
      <label>
        Empieza
        <input type="time" bind:value={startTime} />
      </label>
      <label>
        Termina
        <input type="time" bind:value={endTime} />
      </label>
    </div>

    <div class="row">
      <label>
        ¿De quién?
        <select bind:value={memberId}>
          <option value="">Todos</option>
          {#each members as m (m.id)}<option value={m.id}>{m.name}</option>{/each}
        </select>
      </label>
      <label>
        Lugar
        <input type="text" placeholder="Aula, pista, casa…" bind:value={place} />
      </label>
    </div>

    <textarea rows="2" placeholder="Notas (material, profesor…)" bind:value={notes}></textarea>

    {#if error}<p class="error">{error}</p>{/if}

    <div class="actions">
      {#if existing}
        <button type="button" class="danger" onclick={remove}>Eliminar</button>
      {/if}
      <span class="spacer"></span>
      <button type="button" onclick={onclose}>Cancelar</button>
      <button type="submit" class="primary">{existing ? 'Guardar' : 'Añadir'}</button>
    </div>
  </form>
</div>

<style>
  .overlay {
    position: fixed;
    inset: 0;
    background: rgb(0 0 0 / 0.5);
    display: grid;
    place-items: center;
    padding: 1rem;
    z-index: 60;
  }

  .modal {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 1.25rem;
    width: min(480px, 100%);
    max-height: 90dvh;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 0.65rem;
  }

.modal > * {
  flex-shrink: 0;
}

  h3 {
    margin: 0;
    font-size: 1rem;
  }

  .row {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 0.6rem;
  }

  label {
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
    font-size: 0.85rem;
  }

  .error {
    color: #ef4444;
    font-size: 0.88rem;
  }

  .actions {
    display: flex;
    align-items: center;
    gap: 0.5rem;
  }

  .spacer {
    flex: 1;
  }
</style>
