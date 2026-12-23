<script>
  import { backguard } from '../lib/backguard.js';
  import Icon from './Icon.svelte';
 import { api, session } from '../lib/api.svelte.js';
 import PrivacyToggle from './PrivacyToggle.svelte';

 let { entry, memberId, members = [], onclose, onsave = null, onremove = null } = $props();

 const KINDS = [
 { key: 'alergia', label: ' Alergia' },
 { key: 'condicion', label: ' Condición' },
 { key: 'medicacion', label: ' Medicación' },
 { key: 'vacuna', label: ' Vacuna' },
 { key: 'nota', label: ' Nota' },
 ];

 // svelte-ignore state_referenced_locally
 let memberIdSel = $state(entry?.member_id ?? memberId ?? (members[0]?.id ?? ''));
 // svelte-ignore state_referenced_locally
 let kind = $state(entry?.kind ?? 'nota');
 // svelte-ignore state_referenced_locally
 let title = $state(entry?.title ?? '');
 // svelte-ignore state_referenced_locally
 let detail = $state(entry?.detail ?? '');
 // svelte-ignore state_referenced_locally
 let day = $state(entry?.day ?? '');
 // svelte-ignore state_referenced_locally
 let dose = $state(entry?.dose ?? '');
 // svelte-ignore state_referenced_locally
 let frequency = $state(entry?.frequency ?? '');
 // svelte-ignore state_referenced_locally
 let endDate = $state(entry?.end_date ?? '');
 // svelte-ignore state_referenced_locally
 let priv = $state(!!entry?.private);
 // svelte-ignore state_referenced_locally
 let showOnWall = $state(!!entry?.show_on_wall);
 let error = $state('');
 let busy = $state(false);

 const showMedFields = $derived(kind === 'medicacion' || kind === 'vacuna');
 const canChangePrivacy = $derived(
 !entry?.id || entry.created_by == null || entry.created_by === session.member?.id
 );

 async function save(e) {
 e.preventDefault();
 error = '';
 const body = {
 member_id: Number(memberIdSel),
 kind,
 title: title.trim(),
 detail: detail.trim(),
 day: day || null,
 dose: showMedFields ? dose.trim(): '',
 frequency: showMedFields ? frequency.trim(): '',
 end_date: showMedFields ? endDate || null: null,
 private: priv,
 show_on_wall: showOnWall && !priv,
 };
 // Con el padre al mando el modal se cierra ya; la petición viaja por detrás.
 if (onsave) {
 onsave(body, entry?.id ? entry: null);
 onclose();
 return;
 }
 busy = true;
 try {
 if (entry?.id) {
 await api.patch(`/api/medical/records/${entry.id}`, body);
 } else {
 await api.post('/api/medical/records', body);
 }
 onclose();
 } catch (err) {
 error = err.message;
 } finally {
 busy = false;
 }
 }

 async function remove() {
 if (onremove) {
 onremove(entry);
 onclose();
 return;
 }
 busy = true;
 try {
 await api.del(`/api/medical/records/${entry.id}`);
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
 <h3>{entry?.id ? 'Editar entrada': 'Nueva entrada del expediente'}</h3>

 <label>
 ¿De quién?
 <select bind:value={memberIdSel}>
 {#each members as m (m.id)}<option value={m.id}>{m.name}</option>{/each}
 </select>
 </label>

 <label>
 Tipo
 <select bind:value={kind}>
 {#each KINDS as k (k.key)}<option value={k.key}>{k.label}</option>{/each}
 </select>
 </label>

 <input type="text" placeholder="Título (Ej. Penicilina, Asma leve)" aria-label="Título (Ej. Penicilina, Asma leve)" bind:value={title} required />
 <textarea rows="2" placeholder="Detalles (reacción, indicaciones, notas…)" aria-label="Detalles (reacción, indicaciones, notas…)" bind:value={detail}></textarea>

 {#if showMedFields}
 <div class="row">
 <label>
 Dosis
 <input type="text" placeholder="Ej. 500 mg" aria-label="Ej. 500 mg" bind:value={dose} />
 </label>
 <label>
 Pauta
 <input type="text" placeholder="Ej. cada 8 h" aria-label="Ej. cada 8 h" bind:value={frequency} />
 </label>
 </div>
 <label>
 {kind === 'vacuna' ? 'Próxima dosis (opcional)': 'Fin del tratamiento (opcional)'}
 <input type="date" bind:value={endDate} />
 </label>
 {/if}

 <label>
 Fecha (opcional)
 <input type="date" bind:value={day} />
 </label>

 <section class="visibility-box" aria-label="Privacidad y muro">
   <h4>Privacidad y muro</h4>
   <div class="visibility-row">
     <div>
       <strong>Privacidad</strong>
       <small>{priv ? 'Solo tú ves esta entrada en el expediente.' : 'Visible para toda la familia en el expediente.'}</small>
     </div>
     <PrivacyToggle value={priv} onchange={(v) => (priv = v)} disabled={!canChangePrivacy} ariaLabel="Privacidad de la entrada" />
   </div>
   {#if !canChangePrivacy}<p class="hint visibility-note">Solo quien lo creó puede cambiar su privacidad.</p>{/if}
   <div class="visibility-row" class:is-disabled={priv}>
     <div>
       <strong>Mostrar en el muro</strong>
       <small>{priv ? 'No disponible en elementos privados.' : showOnWall ? 'Aparecerá en el muro de Inicio para la familia.' : 'No aparece en el muro de Inicio.'}</small>
     </div>
     <input type="checkbox" bind:checked={showOnWall} disabled={priv} aria-label="Mostrar en el muro" />
   </div>
 </section>

 {#if error}<p class="error">{error}</p>{/if}

 <div class="actions">
 {#if entry?.id}
 <button type="button" class="danger" onclick={remove} disabled={busy}><Icon name="trash" size={15} /></button>
 {/if}
 <span class="spacer"></span>
 <button type="button" onclick={onclose}>Cancelar</button>
 <button type="submit" class="primary" disabled={busy}>{entry?.id ? 'Guardar': 'Añadir'}</button>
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
 width: min(440px, 100%);
 display: flex;
 flex-direction: column;
 gap: 0.65rem;
 }

 h3 {
 margin: 0;
 }

 label {
 display: flex;
 flex-direction: column;
 gap: 0.3rem;
 font-size: 0.85rem;
 }

.row {
 display: grid;
 grid-template-columns: 1fr 1fr;
 gap: 0.6rem;
 }

.actions {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 }

.spacer {
 flex: 1;
 }

.hint {
 margin: 0;
 color: var(--muted);
 font-size: 0.78rem;
}
</style>
