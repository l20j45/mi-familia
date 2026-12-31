<script>
  import { backguard } from '../lib/backguard.js';
  import Icon from './Icon.svelte';
 import { api } from '../lib/api.svelte.js';

 let { item = null, members = [], onclose, onsave = null, onremove = null } = $props();

 const CATEGORIES = [
 { key: 'casa', label: 'Casa' },
 { key: 'coche', label: 'Coche' },
 { key: 'jardin', label: 'Jardín' },
 { key: 'clima', label: 'Clima' },
 { key: 'otro', label: 'Otro' },
 ];
 const PRESETS = [
 { days: 7, label: 'Semanal' },
 { days: 15, label: 'Quincenal' },
 { days: 30, label: 'Mensual' },
 { days: 90, label: 'Trimestral' },
 { days: 180, label: 'Semestral' },
 { days: 365, label: 'Anual' },
 ];

 // svelte-ignore state_referenced_locally
 let title = $state(item?.title ?? '');
 // svelte-ignore state_referenced_locally
 let category = $state(item?.category ?? 'casa');
 // svelte-ignore state_referenced_locally
 let intervalDays = $state(item?.interval_days ?? 30);
 // svelte-ignore state_referenced_locally
 let lastDone = $state(item?.last_done ?? '');
 // svelte-ignore state_referenced_locally
 let provider = $state(item?.provider ?? '');
 // svelte-ignore state_referenced_locally
 let cost = $state(item?.cost ?? '');
 // svelte-ignore state_referenced_locally
 let memberId = $state(item?.member_id ?? '');
 // svelte-ignore state_referenced_locally
 let notes = $state(item?.notes ?? '');
 let error = $state('');
 let busy = $state(false);

 function setPreset(days) {
 intervalDays = days;
 }

 async function save(e) {
 e.preventDefault();
 error = '';
 const body = {
 title: title.trim(),
 category,
 interval_days: Number(intervalDays) || 30,
 last_done: lastDone || null,
 provider: provider.trim(),
 cost: cost === '' ? null: parseFloat(String(cost).replace(',', '.')),
 member_id: memberId ? Number(memberId): null,
 notes: notes.trim(),
 };
 // Con el padre al mando el modal se cierra ya; la petición viaja por detrás.
 if (onsave) {
 onsave(body, item?.id ? item: null);
 onclose();
 return;
 }
 busy = true;
 try {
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

 async function remove() {
 if (!confirm(`¿Eliminar "${item.title}" y su historial?`)) return;
 if (onremove) {
 onremove(item);
 onclose();
 return;
 }
 busy = true;
 try {
 await api.del(`/api/maintenance/${item.id}`);
 onclose();
 } catch (err) {
 error = err.message;
 busy = false;
 }
 }
</script>

<!-- unslop-anything-ignore clickable-div -->
<div class="overlay" use:backguard={onclose} role="dialog" aria-modal="true" tabindex="-1" onclick={(e) => e.target === e.currentTarget && onclose()} onkeydown={(e) => e.key === 'Escape' && onclose()}>
 <form class="modal" onsubmit={save}>
 <h3>{item?.id ? 'Editar mantenimiento': 'Nuevo mantenimiento'}</h3>

 <input type="text" placeholder="Título (Ej. Cambio de aceite, Limpiar filtros)" aria-label="Título (Ej. Cambio de aceite, Limpiar filtros)" bind:value={title} required />

 <label>
 Tipo
 <select bind:value={category}>
 {#each CATEGORIES as c (c.key)}<option value={c.key}>{c.label}</option>{/each}
 </select>
 </label>

 <label>
 Cada cuánto
 <div class="presets">
 {#each PRESETS as p (p.days)}
 <button
 type="button"
 class="preset"
 class:active={Number(intervalDays) === p.days}
 onclick={() => setPreset(p.days)}
 >{p.label}</button>
 {/each}
 </div>
 <input type="number" min="1" bind:value={intervalDays} placeholder="días" aria-label="días" />
 </label>

 <div class="row">
 <label>
 Última vez
 <input type="date" bind:value={lastDone} />
 </label>
 <label>
 Coste (último)
 <input type="text" inputmode="decimal" placeholder="0,00" aria-label="0,00" bind:value={cost} />
 </label>
 </div>

 <div class="row">
 <label>
 Proveedor / técnico
 <input type="text" placeholder="Ej. Taller, fontanero" aria-label="Ej. Taller, fontanero" bind:value={provider} />
 </label>
 <label>
 Responsable
 <select bind:value={memberId}>
 <option value="">—</option>
 {#each members as m (m.id)}<option value={m.id}>{m.name}</option>{/each}
 </select>
 </label>
 </div>

 <textarea rows="2" placeholder="Notas: qué se revisa, piezas, garantía…" aria-label="Notas: qué se revisa, piezas, garantía…" bind:value={notes}></textarea>

 {#if error}<p class="error">{error}</p>{/if}

 <div class="actions">
 {#if item?.id}
 <button type="button" class="danger" onclick={remove} disabled={busy}><Icon name="trash" size={15} /></button>
 {/if}
 <span class="spacer"></span>
 <button type="button" onclick={onclose}>Cancelar</button>
 <button type="submit" class="primary" disabled={busy}>{item?.id ? 'Guardar': 'Añadir'}</button>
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

.presets {
 display: flex;
 gap: 0.25rem;
 flex-wrap: wrap;
 margin-bottom: 0.25rem;
 }

.preset {
 font-size: 0.72rem;
 padding: 0.2rem 0.5rem;
 border-radius: 999px;
 }

.preset.active {
 background: var(--primary);
 border-color: var(--primary);
 color: var(--on-primary);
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
