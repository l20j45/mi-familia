<script>
  import { api, money } from '../lib/api.svelte.js';

  let { item, members = [], onclose } = $props();

  const CATS = {
    vehiculo: { label: '🚗 Vehículo', title: 'Marca, modelo y placas' },
    electrodomestico: { label: '🔌 Electrodoméstico', title: 'Nombre y modelo' },
    mueble: { label: '🛋️ Mueble / activo', title: 'Nombre del mueble' },
    suscripcion: { label: '💳 Suscripción', title: 'Servicio (Netflix, gym…)' },
    poliza: { label: '🛡️ Póliza / garantía', title: 'Producto asegurado' },
    mascota: { label: '🐾 Mascota', title: 'Nombre de la mascota' },
  };

  const RECORD_KINDS = {
    vehiculo: [
      { key: 'servicio', label: '🔧 Servicio' },
      { key: 'multa', label: '🚨 Multa' },
      { key: 'pago', label: '💵 Pago' },
      { key: 'seguro', label: '🛡️ Seguro' },
      { key: 'otro', label: '📄 Otro' },
    ],
    mascota: [
      { key: 'vacuna', label: '💉 Vacuna' },
      { key: 'seguimiento', label: '📋 Seguimiento' },
      { key: 'desparasitación', label: '🐛 Desparasitación' },
      { key: 'visita', label: '🩺 Visita al vet' },
      { key: 'otro', label: '📄 Otro' },
    ],
  };

  let category = $state(item?.category ?? 'vehiculo');
  let title = $state(item?.title ?? '');
  let provider = $state(item?.provider ?? '');
  let detail = $state(item?.detail ?? '');
  let cost = $state(item?.cost ?? '');
  let dayStart = $state(item?.day_start ?? '');
  let dayExpires = $state(item?.day_expires ?? '');
  let memberId = $state(item?.member_id ?? '');
  let image = $state(item?.image ?? '');
  let location = $state(item?.location ?? '');
  let loanedTo = $state(item?.loaned_to ?? '');
  let loanedAt = $state(item?.loaned_at ?? '');
  let lastServiceAt = $state(item?.last_service_at ?? '');
  let lastServiceNote = $state(item?.last_service_note ?? '');
  let warrantyMonths = $state(item?.warranty_months ?? '');
  let cycle = $state(item?.cycle ?? '');
  let error = $state('');
  let busy = $state(false);
  let pendingPhoto = null;
  let fileInput = $state(null);

  let records = $state(item?.records ?? []);
  let recKind = $state('');
  let recTitle = $state('');
  let recDay = $state('');
  let recAmount = $state('');
  let recNotes = $state('');

  const canHaveRecords = $derived(category in RECORD_KINDS);
  const hasPhoto = $derived(['electrodomestico', 'mueble', 'poliza', 'mascota'].includes(category));

  function addMonths(iso, months) {
    if (!iso) return null;
    const d = new Date(`${iso}T00:00:00`);
    const day = d.getDate();
    d.setDate(1);
    d.setMonth(d.getMonth() + months);
    const last = new Date(d.getFullYear(), d.getMonth() + 1, 0).getDate();
    d.setDate(Math.min(day, last));
    const p = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
  }

  const autoEnd = $derived.by(() => {
    if (category === 'suscripcion' && dayStart && cycle) {
      const months = { mensual: 1, trimestral: 3, anual: 12 }[cycle];
      return { label: `Renueva automáticamente el ${addMonths(dayStart, months)}`, date: addMonths(dayStart, months) };
    }
    if (category === 'poliza' && dayStart && warrantyMonths) {
      const months = parseInt(warrantyMonths, 10);
      if (months > 0) return { label: `Garantía/póliza termina el ${addMonths(dayStart, months)}`, date: addMonths(dayStart, months) };
    }
    return null;
  });

  async function pickPhoto(e) {
    const file = e.currentTarget.files?.[0];
    e.currentTarget.value = '';
    if (!file) return;
    if (item?.id) {
      try {
        const form = new FormData();
        form.append('file', file);
        const res = await api.postForm(`/api/home/${item.id}/photo`, form);
        image = res.image;
      } catch (err) {
        error = err.message;
      }
    } else {
      pendingPhoto = file;
      image = URL.createObjectURL(file); // vista previa local
    }
  }

  function body() {
    return {
      category,
      title: title.trim(),
      provider: provider.trim(),
      detail: detail.trim(),
      cost: cost === '' ? null : parseFloat(String(cost).replace(',', '.')),
      day_start: dayStart || null,
      day_expires: category === 'suscripcion' && autoEnd ? autoEnd.date : dayExpires || null,
      location: location.trim(),
      loaned_to: loanedTo.trim(),
      loaned_at: loanedAt || null,
      last_service_at: lastServiceAt || null,
      last_service_note: lastServiceNote.trim(),
      warranty_months: parseInt(warrantyMonths, 10) || 0,
      cycle,
      member_id: memberId ? Number(memberId) : null,
    };
  }

  async function save(e) {
    e.preventDefault();
    error = '';
    busy = true;
    try {
      let saved = item;
      if (item?.id) {
        saved = await api.patch(`/api/home/${item.id}`, body());
      } else {
        saved = await api.post('/api/home', body());
      }
      if (pendingPhoto) {
        const form = new FormData();
        form.append('file', pendingPhoto);
        saved = await api.postForm(`/api/home/${saved.id}/photo`, form);
        pendingPhoto = null;
      }
      onclose(saved);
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

  async function addRecord() {
    if (!recTitle.trim()) return;
    error = '';
    try {
      const res = await api.post(`/api/home/${item.id}/records`, {
        kind: recKind || RECORD_KINDS[category][0].key,
        title: recTitle.trim(),
        day: recDay || null,
        amount: recAmount === '' ? null : parseFloat(String(recAmount).replace(',', '.')),
        notes: recNotes.trim(),
      });
      records = [res.records[0], ...records];
      recTitle = recDay = recAmount = recNotes = '';
      if (res.last_service_at) lastServiceAt = res.last_service_at;
    } catch (err) {
      error = err.message;
    }
  }

  async function delRecord(id) {
    try {
      await api.del(`/api/home/records/${id}`);
      records = records.filter((r) => r.id !== id);
    } catch (err) {
      error = err.message;
    }
  }

  const KIND_LABELS = Object.fromEntries(
    Object.values(RECORD_KINDS).flat().map((k) => [k.key, k.label])
  );
</script>

<!-- unslop-anything-ignore clickable-div -->
<div class="overlay" role="dialog" aria-modal="true" tabindex="-1" onclick={(e) => e.target === e.currentTarget && onclose()} onkeydown={(e) => e.key === 'Escape' && onclose()}>
  <form class="modal" onsubmit={save}>
    <h3>{item?.id ? `Editar ${CATS[category].label}` : CATS[category].label}</h3>

    {#if !item?.id}
      <label>
        Tipo
        <select bind:value={category}>
          {#each Object.entries(CATS) as [key, c] (key)}<option value={key}>{c.label}</option>{/each}
        </select>
      </label>
    {/if}

    <input aria-label="Título" type="text" placeholder={CATS[category].title} bind:value={title} required />

    {#if category !== 'mascota'}
      <input type="text" placeholder="Proveedor (aseguradora, empresa, tienda…)" aria-label="Proveedor (aseguradora, empresa, tienda…)" bind:value={provider} />
    {:else}
      <input type="text" placeholder="Veterinario de cabecera" aria-label="Veterinario de cabecera" bind:value={provider} />
    {/if}

    <!-- 📷 Foto: inventario, pólizas y mascotas -->
    {#if hasPhoto}
      <div class="photo-row">
        {#if image}
          <img src={image} alt="Foto" class="thumb" />
        {:else}
          <div class="thumb empty-thumb">📷</div>
        {/if}
        <div class="photo-info">
          <button type="button" class="ghost" onclick={() => fileInput.click()}>
            {image ? '📷 Cambiar foto' : '📷 Añadir foto'} {category === 'poliza' ? '(póliza / ticket / producto)' : ''}
          </button>
          <input type="file" accept="image/*" hidden bind:this={fileInput} onchange={pickPhoto} />
        </div>
      </div>
    {/if}

    <div class="row">
      <label>
        {#if category === 'mascota'}Cumpleaños{:else if category === 'suscripcion' || category === 'poliza'}Fecha de compra / contratación{:else}Fecha de compra{/if}
        <input type="date" bind:value={dayStart} />
      </label>
      <label>
        {category === 'vehiculo' ? 'Vence el seguro' : category === 'suscripcion' ? 'Próxima renovación (opcional)' : category === 'poliza' ? 'Vence la póliza (opcional)' : 'Vencimiento (opcional)'}
        <input type="date" bind:value={dayExpires} />
      </label>
    </div>

    {#if category === 'suscripcion'}
      <label>
        Ciclo de renovación
        <select bind:value={cycle}>
          <option value="">— sin ciclo —</option>
          <option value="mensual">Mensual</option>
          <option value="trimestral">Trimestral</option>
          <option value="anual">Anual</option>
        </select>
      </label>
      {#if autoEnd}<p class="auto">🔁 {autoEnd.label}</p>{/if}
    {/if}

    {#if category === 'poliza'}
      <div class="row">
        <label>
          Garantía / duración (meses)
          <input type="number" min="0" bind:value={warrantyMonths} placeholder="Ej. 24" aria-label="Ej. 24" />
        </label>
      </div>
      {#if autoEnd}<p class="auto">🛡️ {autoEnd.label}</p>{/if}
    {/if}

    {#if category === 'vehiculo'}
      <div class="row">
        <label>
          Último servicio (fecha)
          <input type="date" bind:value={lastServiceAt} />
        </label>
        <label>
          Costo / cuota
          <input type="text" inputmode="decimal" placeholder="0,00" aria-label="0,00" bind:value={cost} />
        </label>
      </div>
      <input type="text" placeholder="Notas del último servicio (km, taller, qué se hizo…)" aria-label="Notas del último servicio (km, taller, qué se hizo…)" bind:value={lastServiceNote} />
    {:else}
      <div class="row">
        <label>
          Costo / cuota
          <input type="text" inputmode="decimal" placeholder="0,00" aria-label="0,00" bind:value={cost} />
        </label>
        <label>
          ¿De quién es?
          <select bind:value={memberId}>
            <option value="">—</option>
            {#each members as m (m.id)}<option value={m.id}>{m.name}</option>{/each}
          </select>
        </label>
      </div>
    {/if}

    {#if category === 'electrodomestico' || category === 'mueble'}
      <div class="row">
        <label>
          ¿Dónde se guarda?
          <input type="text" placeholder="Ej. bodega, cocina, garage" aria-label="Ej. bodega, cocina, garage" bind:value={location} />
        </label>
        <label>
          Prestado a
          <input type="text" placeholder="Ej. vecino, Juan" aria-label="Ej. vecino, Juan" bind:value={loanedTo} />
        </label>
      </div>
      {#if loanedTo}
        <label>
          ¿Desde cuándo está prestado?
          <input type="date" bind:value={loanedAt} />
        </label>
      {/if}
    {/if}

    <textarea rows="2" placeholder="Notas: matrícula, número de póliza, chip, modelo…" aria-label="Notas: matrícula, número de póliza, chip, modelo…" bind:value={detail}></textarea>

    {#if canHaveRecords && item?.id}
      <div class="records">
        <h4>{category === 'vehiculo' ? 'Servicios, pagos y multas' : 'Vacunas y seguimientos'}</h4>
        {#each records as r (r.id)}
          <div class="rec">
            <small class="rec-kind">{KIND_LABELS[r.kind] ?? r.kind}</small>
            <span class="rec-title">{r.title}{r.amount !== null && r.amount !== undefined ? ` · ${money(r.amount)}` : ''}{r.day ? ` · ${r.day}` : ''}</span>
            <button type="button" class="ghost del" onclick={() => delRecord(r.id)} title="Quitar">✕</button>
          </div>
        {:else}
          <p class="empty">Sin registros todavía.</p>
        {/each}
        <div class="rec-add">
          <select bind:value={recKind}>
            {#each RECORD_KINDS[category] as k (k.key)}<option value={k.key}>{k.label}</option>{/each}
          </select>
          <input aria-label="Concepto" type="text" placeholder={category === 'vehiculo' ? 'Cambio de aceite, multa 5/12…' : 'Rabia, revisión 6 meses…'} bind:value={recTitle} />
          <input type="date" bind:value={recDay} />
          <input type="text" inputmode="decimal" placeholder="Costo" aria-label="Costo" bind:value={recAmount} />
          <button type="button" class="primary sm" onclick={addRecord} disabled={busy}>+</button>
        </div>
      </div>
    {:else if canHaveRecords}
      <p class="auto">💡 Guarda el registro y podrás añadir {category === 'vehiculo' ? 'servicios, pagos y multas' : 'vacunas y seguimientos'}.</p>
    {/if}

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
    width: min(500px, 100%);
    max-height: 90dvh;
    overflow-y: auto;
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

  .photo-row {
    display: flex;
    align-items: center;
    gap: 0.75rem;
  }

  .thumb {
    width: 4.5rem;
    height: 4.5rem;
    border-radius: 12px;
    object-fit: cover;
    border: 1px solid var(--border);
  }

  .empty-thumb {
    display: grid;
    place-items: center;
    font-size: 1.5rem;
    color: var(--muted);
    background: var(--surface-2);
  }

  .auto {
    margin: 0;
    color: var(--primary);
    font-size: 0.82rem;
  }

  .records {
    border-top: 1px solid var(--border);
    padding-top: 0.5rem;
    display: flex;
    flex-direction: column;
    gap: 0.4rem;
  }

  .records h4 {
    margin: 0;
    font-size: 0.9rem;
  }

  .rec {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    font-size: 0.85rem;
    padding: 0.25rem 0;
  }

  .rec-kind {
    color: var(--muted);
    white-space: nowrap;
    min-width: 8rem;
  }

  .rec-title {
    flex: 1;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .rec-add {
    display: grid;
    grid-template-columns: minmax(0, 1.1fr) minmax(0, 1.6fr) auto auto auto;
    gap: 0.3rem;
    align-items: center;
  }

  .rec-add select,
  .rec-add input {
    font-size: 0.8rem;
  }

  .sm {
    padding: 0.3rem 0.6rem;
  }

  .empty {
    color: var(--muted);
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
