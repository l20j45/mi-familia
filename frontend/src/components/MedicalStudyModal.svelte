<script>
  import { backguard } from '../lib/backguard.js';
 import { api } from '../lib/api.svelte.js';
 import PrivacyToggle from './PrivacyToggle.svelte';
 import DoctorField from './DoctorField.svelte';

 let { memberId, onclose, onsave = null } = $props();

 const KINDS = [
 { key: 'analisis', label: ' Análisis de laboratorio' },
 { key: 'radiografia', label: ' Radiografía' },
 { key: 'ecografia', label: ' Ecografía' },
 { key: 'resonancia', label: ' Resonancia' },
 { key: 'tomografia', label: ' Tomografía' },
 { key: 'otro', label: ' Otro' },
 ];

 let kind = $state('analisis');
 let title = $state('');
 let day = $state(new Date().toISOString().slice(0, 10));
 let provider = $state('');
 let notes = $state('');
 let priv = $state(false);
 let showOnWall = $state(false);
 let file = $state(null);
 let fileInput = $state(null);
 let error = $state('');
 let busy = $state(false);

 function pick(e) {
 file = e.currentTarget.files?.[0] ?? null;
 if (file && !title) title = file.name.replace(/\.[^.]+$/, '');
 }

 async function save(e) {
 e.preventDefault();
 error = '';
 if (!file) {
 error = 'Elige el archivo del estudio (PDF o foto).';
 return;
 }
 const form = new FormData();
 form.append('file', file);
 form.append('member_id', String(memberId));
 form.append('kind', kind);
 form.append('title', title.trim());
 form.append('day', day || '');
 form.append('provider', provider.trim());
 form.append('notes', notes.trim());
 form.append('private', priv ? 'true' : 'false');
 form.append('show_on_wall', showOnWall && !priv ? 'true' : 'false');
 // Con el padre al mando el modal se cierra ya; la subida viaja por detrás.
 if (onsave) {
 onsave({ form, file, kind, title: title.trim(), day: day || null, provider: provider.trim(), notes: notes.trim(), private: priv, show_on_wall: showOnWall && !priv });
 onclose();
 return;
 }
 busy = true;
 try {
 await api.postForm('/api/medical/studies', form);
 onclose();
 } catch (err) {
 error = err.message;
 } finally {
 busy = false;
 }
 }
</script>

<!-- unslop-anything-ignore clickable-div -->
<div class="overlay" use:backguard={onclose} role="dialog" aria-modal="true" tabindex="-1" onclick={(e) => e.target === e.currentTarget && onclose()} onkeydown={(e) => e.key === 'Escape' && onclose()}>
 <form class="modal" onsubmit={save}>
 <h3> Nuevo estudio</h3>
 <p class="hint">Se guarda en Papra con OCR, así que luego puedes buscarlo por su contenido.</p>

 <label>
 Tipo de estudio
 <select bind:value={kind}>
 {#each KINDS as k (k.key)}<option value={k.key}>{k.label}</option>{/each}
 </select>
 </label>

 <button type="button" class="pick" onclick={() => fileInput.click()}>
 {file ? ` ${file.name}`: ' Elegir archivo o escanear'}
 </button>
 <input
 type="file"
 accept="application/pdf,image/*"
 hidden
 bind:this={fileInput}
 onchange={pick}
 />

 <input type="text" placeholder="Título (Ej. Biometría hemática)" aria-label="Título (Ej. Biometría hemática)" bind:value={title} />

 <label>
 Fecha del estudio
 <input type="date" bind:value={day} />
 </label>
 <DoctorField
 bind:value={provider}
 label="Laboratorio / clínica"
 placeholder="Opcional"
 ariaLabel="Laboratorio o clínica"
 relation="Laboratorio"
 />

 <textarea rows="2" placeholder="Notas o resultados destacados…" aria-label="Notas o resultados destacados…" bind:value={notes}></textarea>

 <section class="visibility-box" aria-label="Privacidad y muro">
   <h4>Privacidad y muro</h4>
   <div class="visibility-row">
     <div>
       <strong>Privacidad</strong>
       <small>{priv ? 'Solo tú ves este estudio en el expediente y en Documentos.' : 'Visible para toda la familia en el expediente y en Documentos.'}</small>
     </div>
     <PrivacyToggle value={priv} onchange={(v) => (priv = v)} ariaLabel="Privacidad del estudio" />
   </div>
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
 <span class="spacer"></span>
 <button type="button" onclick={onclose}>Cancelar</button>
 <button type="submit" class="primary" disabled={busy}>{busy ? 'Subiendo…': 'Guardar estudio'}</button>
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

 .modal textarea {
 min-height: 4.5rem;
 resize: vertical;
 }

 h3 {
 margin: 0;
 }

.hint {
 margin: -0.4rem 0 0;
 color: var(--muted);
 font-size: 0.8rem;
 }

.pick {
 border: 1px dashed var(--border);
 border-radius: var(--radius);
 padding: 0.9rem;
 background: var(--surface-2);
 cursor: pointer;
 font-size: 0.9rem;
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
