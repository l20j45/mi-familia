<script>
  import { api } from '../lib/api.svelte.js';

  let { item, onclose } = $props();

  let title = $state(item?.title ?? '');
  let intervalDays = $state(item?.interval_days ?? 30);
  let lastDone = $state(item?.last_done ?? '');
  let notes = $state(item?.notes ?? '');
  let error = $state('');
  let busy = $state(false);

  async function save(e) {
    e.preventDefault();
    error = '';
    busy = true;
    try {
      const body = {
        title: title.trim(),
        interval_days: Number(intervalDays) || 30,
        last_done: lastDone || null,
        notes: notes.trim(),
      };
      if (item?.id) {
        await api.patch(`/api/maintenance/${item.id}`, body);
      } else {
        await api.post('/api/maintenance', body);
      }
      onclose();
    } catch (err) {
      error = err.message;
    } finally {
      busy = false;
    }
  }
</script>

<div class="overlay" role="presentation" onclick={(e) => e.target === e.currentTarget && onclose()}>
  <form class="modal" onsubmit={save}>
    <h3>{item?.id ? 'Editar tarea' : 'Nueva tarea de mantenimiento'}</h3>

    <input type="text" placeholder="Título (Ej. Cambio de filtro de agua)" bind:value={title} required />

    <div class="row">
      <label>
        Cada cuántos días
        <input type="number" min="1" bind:value={intervalDays} required />
      </label>
      <label>
        Última vez
        <input type="date" bind:value={lastDone} />
      </label>
    </div>

    <input type="text" placeholder="Notas (opcional)" bind:value={notes} />

    {#if error}<p class="error">{error}</p>{/if}

    <div class="actions">
      <span class="spacer"></span>
      <button type="button" onclick={onclose}>Cancelar</button>
      <button type="submit" class="primary" disabled={busy}>{item?.id ? 'Guardar' : 'Crear'}</button>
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
    border-radius: 16px;
    padding: 1.25rem;
    width: min(420px, 100%);
    display: flex;
    flex-direction: column;
    gap: 0.7rem;
  }

  h3 {
    margin: 0;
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

  .actions {
    display: flex;
    gap: 0.5rem;
  }

  .spacer {
    flex: 1;
  }
</style>
