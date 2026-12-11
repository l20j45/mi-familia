<script>
  import { api } from '../lib/api.svelte.js';

  let { date, event, members = [], onclose } = $props();

  let title = $state(event?.title ?? '');
  let notes = $state(event?.notes ?? '');
  let allDay = $state(event?.all_day ?? true);
  let memberId = $state(event?.member_id ?? null);
  let recurrence = $state(event?.recurrence ?? '');
  let startDate = $state(event ? event.start.slice(0, 10) : date);
  let endDate = $state(event ? event.end.slice(0, 10) : date);
  let startTime = $state(event && !event.all_day ? event.start.slice(11, 16) : '12:00');
  let endTime = $state(event && !event.all_day ? event.end.slice(11, 16) : '13:00');
  let error = $state('');
  let busy = $state(false);

  async function save(e) {
    e.preventDefault();
    error = '';
    if (!title.trim()) {
      error = 'Ponle un título al evento.';
      return;
    }
    busy = true;
    try {
      const start = allDay ? startDate : `${startDate}T${startTime}`;
      const end = allDay ? endDate : `${endDate}T${endTime}`;
      const body = {
        title: title.trim(),
        notes,
        all_day: allDay,
        start,
        end,
        member_id: memberId,
        recurrence,
      };
      if (event) {
        await api.patch(`/api/events/${event.base_id ?? event.id}`, body);
      } else {
        await api.post('/api/events', body);
      }
      onclose();
    } catch (err) {
      error = err.message;
    } finally {
      busy = false;
    }
  }

  async function remove() {
    busy = true;
    try {
      await api.del(`/api/events/${event.base_id ?? event.id}`);
      onclose();
    } catch (err) {
      error = err.message;
      busy = false;
    }
  }
</script>

<!-- unslop-anything-ignore clickable-div -->
<div class="overlay" role="dialog" aria-modal="true" tabindex="-1" onclick={(e) => e.target === e.currentTarget && onclose()} onkeydown={(e) => e.key === 'Escape' && onclose()}>
  <form class="modal" onsubmit={save}>
    <h3>{event ? 'Editar evento' : 'Nuevo evento'}</h3>

    <input type="text" placeholder="Título" aria-label="Título" bind:value={title} required />

    <label class="check">
      <input type="checkbox" bind:checked={allDay} />
      Todo el día
    </label>

    <div class="row">
      <label>Desde <input type="date" bind:value={startDate} required /></label>
      <label>Hasta <input type="date" bind:value={endDate} required /></label>
    </div>

    {#if !allDay}
      <div class="row">
        <label>Hora <input type="time" bind:value={startTime} /></label>
        <label>A las <input type="time" bind:value={endTime} /></label>
      </div>
    {/if}

    <label>
      ¿De quién es?
      <select bind:value={memberId}>
        <option value={null}>👨‍👩‍👧 Toda la familia</option>
        {#each members as m (m.id)}
          <option value={m.id}>{m.name}</option>
        {/each}
      </select>
    </label>

    <label>
      Repetir
      <select bind:value={recurrence}>
        <option value="">No repetir</option>
        <option value="daily">Todos los días</option>
        <option value="weekly">Todas las semanas</option>
        <option value="biweekly">Cada 2 semanas</option>
        <option value="monthly">Cada mes</option>
        <option value="yearly">Cada año</option>
      </select>
    </label>

    <textarea rows="2" placeholder="Notas (opcional)" aria-label="Notas (opcional)" bind:value={notes}></textarea>

    {#if event?.recurrence}
      <p class="hint">🔁 Evento repetitivo: los cambios y borrados afectan a todas las repeticiones.</p>
    {/if}

    {#if error}<p class="error">{error}</p>{/if}

    <div class="actions">
      {#if event}
        <button type="button" class="danger" onclick={remove} disabled={busy}>🗑️</button>
      {/if}
      <span class="spacer"></span>
      <button type="button" onclick={onclose}>Cancelar</button>
      <button type="submit" class="primary" disabled={busy}>
        {event ? 'Guardar' : 'Crear'}
      </button>
    </div>
  </form>
</div>

<style>
  .overlay {
    position: fixed;
    inset: 0;
    background: rgb(15 23 42 / 0.45);
    display: grid;
    place-items: center;
    padding: 1rem;
    z-index: 50;
  }

  .modal {
    background: var(--surface);
    border-radius: var(--radius);
    box-shadow: var(--shadow);
    padding: 1.25rem;
    width: min(420px, 100%);
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
  }

  h3 {
    margin: 0;
  }

  .row {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 0.75rem;
  }

  label {
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
    font-size: 0.85rem;
  }

  label.check {
    flex-direction: row;
    align-items: center;
    gap: 0.5rem;
    font-size: 0.95rem;
  }

  .hint {
    margin: 0;
    color: var(--muted);
    font-size: 0.8rem;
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
