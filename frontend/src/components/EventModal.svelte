<script>
  import { backguard } from '../lib/backguard.js';
  import Icon from './Icon.svelte';
 import { api } from '../lib/api.svelte.js';
 import { tempId } from '../lib/optimistic.js';

 let { date, event = null, members = [], onclose, onsaved = null, ondelete = null,
   presetTitle = '', presetDate = null, presetMemberId = null } = $props();

 // svelte-ignore state_referenced_locally
 let title = $state(event?.title ?? presetTitle);
 // svelte-ignore state_referenced_locally
 let notes = $state(event?.notes ?? '');
 // svelte-ignore state_referenced_locally
 let allDay = $state(event?.all_day ?? true);
 // svelte-ignore state_referenced_locally
 let memberId = $state(event?.member_id ?? presetMemberId ?? null);
 // svelte-ignore state_referenced_locally
 let recurrence = $state(event?.recurrence ?? '');
 // svelte-ignore state_referenced_locally
 let startDate = $state(event ? event.start.slice(0, 10): (presetDate ?? date));
 // svelte-ignore state_referenced_locally
 let endDate = $state(event ? event.end.slice(0, 10): (presetDate ?? date));
 // svelte-ignore state_referenced_locally
 let startTime = $state(event && !event.all_day ? event.start.slice(11, 16): '12:00');
 // svelte-ignore state_referenced_locally
 let endTime = $state(event && !event.all_day ? event.end.slice(11, 16): '13:00');
 let error = $state('');
 let busy = $state(false);

 const HOURS = Array.from({ length: 24 }, (_, i) => String(i).padStart(2, '0'));

 // Selector propio de minutos: el diálogo nativo de <input type="time"> no
 // cabe en pantallas de 320 px y dejaba el botón "Establecer" cortado.
 function minutesFor(value) {
 const out = Array.from({ length: 12 }, (_, i) => String(i * 5).padStart(2, '0'));
 const current = value.slice(3, 5);
 if (current && !out.includes(current)) out.push(current);
 return out.sort();
 }
 const startMinutes = $derived(minutesFor(startTime));
 const endMinutes = $derived(minutesFor(endTime));

 function setHour(field, hour) {
 if (field === 'start') startTime = `${hour}:${startTime.slice(3, 5)}`;
 else endTime = `${hour}:${endTime.slice(3, 5)}`;
 }
 function setMinute(field, minute) {
 if (field === 'start') startTime = `${startTime.slice(0, 2)}:${minute}`;
 else endTime = `${endTime.slice(0, 2)}:${minute}`;
 }

 async function save(e) {
 e.preventDefault();
 error = '';
 if (!title.trim()) {
 error = 'Ponle un título al evento.';
 return;
 }
 const start = allDay ? startDate: `${startDate}T${startTime}`;
 const end = allDay ? endDate: `${endDate}T${endTime}`;
 const body = {
 title: title.trim(),
 notes,
 all_day: allDay,
 start,
 end,
 member_id: memberId,
 recurrence,
 };
 const original = event;
 const wasEditing = !!original;
 const targetId = wasEditing ? (original.base_id ?? original.id) : null;
 // Las series se dejan al servidor: expandirlas en local no es fiable
 const canOptimistic = !!onsaved && !recurrence && !event?.recurrence;
 const temp = tempId('ev');
 if (canOptimistic) {
 const optimistic = {
 id: original?.id ?? temp,
 base_id: original?.base_id ?? original?.id ?? null,
 title: body.title,
 notes: body.notes,
 start,
 end,
 all_day: allDay,
 member_id: memberId,
 member_name: members.find((m) => m.id === memberId)?.name ?? null,
 recurrence: '',
 recurring: false,
 };
 onsaved(optimistic, {});
 onclose();
 }
 busy = true;
 try {
 const saved = wasEditing
 ? await api.patch(`/api/events/${targetId}`, body)
 : await api.post('/api/events', body);
 if (canOptimistic) onsaved(saved, wasEditing ? {} : { replaceId: temp });
 else onclose();
 } catch (err) {
 if (canOptimistic) {
 if (wasEditing) onsaved(original, {});
 else onsaved(null, { removeId: temp });
 alert(err.message);
 } else {
 error = err.message;
 }
 } finally {
 busy = false;
 }
 }

 async function remove() {
 busy = true;
 const original = event;
 const id = original.base_id ?? original.id;
 if (ondelete) {
 ondelete(id);
 onclose();
 }
 try {
 await api.del(`/api/events/${id}`);
 if (!ondelete) onclose();
 } catch (err) {
 if (ondelete) {
 onsaved(original, {}); // restaura el evento que se había quitado
 alert(err.message);
 } else {
 error = err.message;
 busy = false;
 }
 }
 }
</script>

<!-- unslop-anything-ignore clickable-div -->
<div class="overlay" use:backguard={onclose} role="dialog" aria-modal="true" tabindex="-1" onclick={(e) => e.target === e.currentTarget && onclose()} onkeydown={(e) => e.key === 'Escape' && onclose()}>
 <form class="modal" onsubmit={save}>
 <h3>{event ? 'Editar evento': 'Nuevo evento'}</h3>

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
 <label>Hora
 <span class="time-pair">
 <select
 aria-label="Hora de inicio"
 value={startTime.slice(0, 2)}
 onchange={(e) => setHour('start', e.currentTarget.value)}
 >
 {#each HOURS as h (h)}<option value={h}>{h}</option>{/each}
 </select>
 <span class="colon">:</span>
 <select
 aria-label="Minutos de inicio"
 value={startTime.slice(3, 5)}
 onchange={(e) => setMinute('start', e.currentTarget.value)}
 >
 {#each startMinutes as m (m)}<option value={m}>{m}</option>{/each}
 </select>
 </span>
 </label>
 <label>A las
 <span class="time-pair">
 <select
 aria-label="Hora de fin"
 value={endTime.slice(0, 2)}
 onchange={(e) => setHour('end', e.currentTarget.value)}
 >
 {#each HOURS as h (h)}<option value={h}>{h}</option>{/each}
 </select>
 <span class="colon">:</span>
 <select
 aria-label="Minutos de fin"
 value={endTime.slice(3, 5)}
 onchange={(e) => setMinute('end', e.currentTarget.value)}
 >
 {#each endMinutes as m (m)}<option value={m}>{m}</option>{/each}
 </select>
 </span>
 </label>
 </div>
 {/if}

 <label>
 ¿De quién es?
 <select bind:value={memberId}>
 <option value={null}> Toda la familia</option>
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
 <p class="hint"> Evento repetitivo: los cambios y borrados afectan a todas las repeticiones.</p>
 {/if}
 {#if event?.source_type}
 <p class="hint">
  Este evento viene de Salud ({event.source_type === 'appointment' ? 'cita médica' : 'seguimiento'}). Se actualiza al cambiar la cita o el seguimiento en Salud.
 </p>
 {/if}

 {#if error}<p class="error">{error}</p>{/if}

 <div class="actions">
 {#if event && !event?.source_type}
 <button type="button" class="danger" onclick={remove} disabled={busy}><Icon name="trash" size={15} /></button>
 {/if}
 <span class="spacer"></span>
 <button type="button" onclick={onclose}>Cancelar</button>
 <button type="submit" class="primary" disabled={busy}>
 {event ? 'Guardar': 'Crear'}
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
 max-height: calc(100dvh - 2rem);
 overflow-y: auto;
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

.time-pair {
 display: flex;
 align-items: center;
 gap: 0.25rem;
 }

.time-pair select {
 width: auto;
 flex: 1;
 }

.colon {
 color: var(--muted);
 padding-bottom: 2px;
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

/* En pantallas estrechas las dos columnas no caben */
@media (max-width: 420px) {
 .row {
 grid-template-columns: 1fr;
 }
 .modal {
 padding: 1rem;
 }
}
</style>
