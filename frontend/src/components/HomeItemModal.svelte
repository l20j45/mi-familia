<script>
  import { api } from '../lib/api.svelte.js';

  let { item, members = [], onclose } = $props();

  const CATEGORIES = [
    { key: 'vehiculo', label: '🚗 Vehículo', expiry: 'Vencimiento del seguro' },
    { key: 'electrodomestico', label: '🔌 Electrodoméstico', expiry: 'Fin de garantía' },
    { key: 'mueble', label: '🛋️ Mueble / activo', expiry: null },
    { key: 'suscripcion', label: '💳 Suscripción', expiry: 'Próxima renovación' },
    { key: 'poliza', label: '🛡️ Póliza', expiry: 'Vencimiento de la póliza' },
    { key: 'mascota', label: '🐾 Mascota', expiry: null },
  ];

  let category = $state(item?.category ?? 'vehiculo');
  let title = $state(item?.title ?? '');
  let provider = $state(item?.provider ?? '');
  let detail = $state(item?.detail ?? '');
  let cost = $state(item?.cost ?? '');
  let dayStart = $state(item?.day_start ?? '');
  let dayExpires = $state(item?.day_expires ?? '');
  let memberId = $state(item?.member_id ?? '');
  let error = $state('');
  let busy = $state(false);

  let cat = $derived(CATEGORIES.find((x) => x.key === category));

  $effect(() => {
    const c = CATEGORIES.find((x) => x.key === category);
    if (c && !c.expiry && dayExpires && !item?.day_expires) dayExpires = '';
  });

  async function save(e) {
    e.preventDefault();
    error = '';
    busy = true;
    try {
      const body = {
        category,
        title: title.trim(),
        provider: provider.trim(),
        detail: detail.trim(),
        cost: cost === '' ? null : parseFloat(String(cost).replace(',', '.')),
        day_start: dayStart || null,
        day_expires: dayExpires || null,
        member_id: memberId ? Number(memberId) : null,
      };
      if (item?.id) {
        await api.patch(`/api/home/${item.id}`, body);
      } else {
        await api.post('/api/home', body);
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
      await api.del(`/api/home/${item.id}`);
      onclose();
    } catch (err) {
      error = err.message;
      busy = false;
    }
  }
</script>

<div class="overlay" role="presentation" onclick={(e) => e.target === e.currentTarget && onclose()}>
  <form class="modal" onsubmit={save}>
    <h3>{item?.id ? 'Editar registro' : 'Nuevo registro del hogar'}</h3>

    <label>
      Tipo
      <select bind:value={category}>
        {#each CATEGORIES as c (c.key)}<option value={c.key}>{c.label}</option>{/each}
      </select>
    </label>

    <input type="text" placeholder="Título (Ej. Coche rojo 1234-ABC, Netflix, Lavadora LG)" bind:value={title} required />

    <input type="text" placeholder="Proveedor (aseguradora, empresa, veterinario…)" bind:value={provider} />

    <div class="row">
      <label>
        Desde (compra / alta)
        <input type="date" bind:value={dayStart} />
      </label>
      <label>
        {cat?.expiry ?? 'Fecha de vencimiento'}
        <input type="date" bind:value={dayExpires} />
      </label>
    </div>

    <div class="row">
      <label>
        Coste / cuota
        <input type="text" inputmode="decimal" placeholder="0,00" bind:value={cost} />
      </label>
      <label>
        ¿De quién es?
        <select bind:value={memberId}>
          <option value="">—</option>
          {#each members as m (m.id)}<option value={m.id}>{m.name}</option>{/each}
        </select>
      </label>
    </div>

    <textarea rows="2" placeholder="Notas: matrícula, número de póliza, chip, modelo…" bind:value={detail}></textarea>

    {#if error}<p class="error">{error}</p>{/if}

    <div class="actions">
      {#if item?.id}
        <button type="button" class="danger" onclick={remove} disabled={busy}>🗑️</button>
      {/if}
      <span class="spacer"></span>
      <button type="button" onclick={onclose}>Cancelar</button>
      <button type="submit" class="primary" disabled={busy}>{item?.id ? 'Guardar' : 'Añadir'}</button>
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
    width: min(460px, 100%);
    display: flex;
    flex-direction: column;
    gap: 0.65rem;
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
    align-items: center;
    gap: 0.5rem;
  }

  .spacer {
    flex: 1;
  }
</style>
