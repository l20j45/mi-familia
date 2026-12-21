<script>
  import Icon from './Icon.svelte';
 import { api, session } from '../lib/api.svelte.js';
 import { apiUrl, rewriteUrls } from '../lib/server.js';
 import { tempId, reconcile, takeById, insertAt, patchById, isTemp } from '../lib/optimistic.js';

 let docs = $state([]);
 let fileInput = $state(null);
 let uploading = $state(false);
 let error = $state('');
 let query = $state('');
 let uploadTag = $state('');
 let status = $state(null); // { connected, url, organization, error? }
 let downloading = $state('');

 async function load() {
 try {
 [docs, status] = await Promise.all([
 api.get('/api/papra/documents'),
 api.get('/api/papra/status'),
 ]);
 } catch { /* 401 handled globally */ }
 }

 $effect(() => {
 load();
 });

 async function upload(e) {
 const files = Array.from(e.currentTarget.files ?? []);
 e.currentTarget.value = '';
 if (!files.length) return;
 uploading = true;
 error = '';
 const tag = uploadTag.trim();
 // Optimista: cada archivo aparece como fila "Subiendo…" antes de viajar.
 const pending = files.map((file) => {
 const tmp = {
 id: tempId('doc'),
 name: file.name,
 size: file.size,
 mime_type: file.type,
 created_at: new Date().toISOString(),
 tags: tag && tag.toLowerCase() !== 'family' ? ['family', tag]: ['family'],
 subiendo: true,
 estado: 'En cola',
 };
 docs = [tmp,...docs];
 return { file, tmp };
 });
 try {
 for (const { file, tmp } of pending) {
 patchById(docs, tmp.id, { estado: 'Subiendo…' });
 const form = new FormData();
 form.append('file', file);
 if (tag) form.append('tag', tag);
 try {
 const res = await fetch(apiUrl('/api/papra/documents'), {
 method: 'POST',
 headers: { Authorization: `Bearer ${session.token}` },
 body: form,
 });
 const body = rewriteUrls(await res.json().catch(() => ({})));
 if (!res.ok) {
 // 409: Papra ya tiene ese nombre; si el backend devuelve el
 // documento existente, la fila temporal se convierte en él.
 const dup = body.document ?? (body.id && body.name ? body: null);
 if (res.status === 409 && dup) {
 reconcile(docs, tmp.id, dup);
 continue;
 }
 throw new Error(body.detail ?? `Error subiendo ${file.name}`);
 }
 reconcile(docs, tmp.id, body);
 } catch (err) {
 takeById(docs, tmp.id);
 error = err.message;
 }
 }
 } finally {
 uploading = false;
 }
 }

 async function remove(doc) {
 if (isTemp(doc.id)) return;
 if (!confirm(`¿Eliminar "${doc.name}"? Irá a la papelera de Papra.`)) return;
 error = '';
 // Optimista: la fila desaparece ya y vuelve si el servidor falla.
 const gone = takeById(docs, doc.id);
 try {
 await api.del(`/api/papra/documents/${doc.id}`);
 } catch (err) {
 error = err.message;
 if (gone) insertAt(docs, gone.index, gone.value);
 }
 }

 async function download(doc) {
 error = '';
 downloading = doc.id;
 try {
 const res = await fetch(apiUrl(`/api/papra/documents/${doc.id}/file`), {
 headers: { Authorization: `Bearer ${session.token}` },
 });
 if (!res.ok) {
 const body = await res.json().catch(() => ({}));
 throw new Error(body.detail ?? 'No se pudo descargar');
 }
 const blob = await res.blob();
 const url = URL.createObjectURL(blob);
 const a = document.createElement('a');
 a.href = url;
 a.download = doc.name;
 a.click();
 URL.revokeObjectURL(url);
 } catch (err) {
 error = err.message;
 } finally {
 downloading = '';
 }
 }

 function fmtSize(bytes) {
 if (!bytes) return '—';
 if (bytes < 1024) return `${bytes} B`;
 if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
 return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
 }

 function fmtDate(iso) {
 if (!iso) return 'file';
 return `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}`;
 }

 function icon(name) {
 const ext = (name || '').split('.').pop().toLowerCase();
 if (ext === 'pdf') return 'file';
 if (['doc', 'docx', 'odt', 'rtf', 'txt'].includes(ext)) return 'file';
 if (['xls', 'xlsx', 'ods', 'csv'].includes(ext)) return 'file';
 if (['jpg', 'jpeg', 'png', 'gif', 'webp', 'heic'].includes(ext)) return 'images';
 if (['zip', 'rar', '7z'].includes(ext)) return 'package';
 return 'file';
 }

 const visible = $derived(
 query.trim()
 ? docs.filter((d) => d.name.toLowerCase().includes(query.trim().toLowerCase()))
: docs
);
 const sorted = $derived(
 [...visible].sort((a, b) => (b.created_at ?? '').localeCompare(a.created_at ?? ''))
);
 const allTags = $derived([...new Set(docs.flatMap((d) => d.tags ?? []))].sort());
</script>

<div class="docs">
 <div class="toolbar">
 <h2>Documentos</h2>
 {#if status?.connected}
 <span class="badge"> Papra{status.organization ? ` · ${status.organization}`: ''}</span>
 {/if}
 <span class="spacer"></span>
 {#if uploading}<span class="muted">Subiendo…</span>{/if}
 <input type="text" class="search" placeholder="Buscar…" aria-label="Buscar…" bind:value={query} />
 <input type="text" class="tag-input" placeholder="Etiqueta" aria-label="Etiqueta" bind:value={uploadTag} list="tag-list" />
 <datalist id="tag-list">
 {#each allTags as t}<option value={t}></option>{/each}
 </datalist>
 <button class="primary" onclick={() => fileInput.click()} disabled={uploading || !status?.connected}>+ Subir</button>
 <input type="file" multiple hidden bind:this={fileInput} onchange={upload} />
 </div>

 {#if status && !status.connected}
 <p class="error">
 No hay conexión con Papra{status.error ? ` (${status.error})`: ''}.
 Revisa PAPRA_API_KEY en el backend o abre
 <a href={status.url} target="_blank" rel="noreferrer">la instancia</a>.
 </p>
 {/if}
 {#if error}<p class="error">{error}</p>{/if}

 <div class="list">
 {#each sorted as doc (doc.id)}
 <div class="doc">
 <span class="icon"><Icon name={icon(doc.name)} size={16} /></span>
 <button
 class="name"
 onclick={() => !doc.subiendo && download(doc)}
 title={doc.subiendo ? 'Subiendo…': 'Descargar'}
 disabled={doc.subiendo}
 >
 {doc.subiendo ? `${doc.estado} ${doc.name}`: doc.name}
 </button>
 <small class="meta">
 {fmtDate(doc.created_at)} · {fmtSize(doc.size)}
 {#each doc.tags ?? [] as t}
 <span class="tag-chip" class:family={t.toLowerCase() === 'family'}>{t}</span>
 {/each}
 </small>
 {#if !doc.subiendo}
 {#if downloading === doc.id}<span class="muted"></span>{/if}
 <button class="ghost danger" onclick={() => remove(doc)} title="Eliminar"></button>
 {/if}
 </div>
 {:else}
 <p class="empty">
 {query ? 'Sin resultados para esa búsqueda.': 'Sin documentos todavía. Sube el primero (informes, recibos, papeles del colegio…) — se guardará en Papra con OCR y búsqueda a texto completo.'}
 </p>
 {/each}
 </div>
</div>

<style>
.docs {
 display: flex;
 flex-direction: column;
 gap: 0.75rem;
 max-width: 760px;
 }

.toolbar {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 }

.toolbar h2 {
 margin: 0;
 font-size: 1.1rem;
 }

.badge {
 display: inline-flex;
 align-items: center;
 gap: 0.3rem;
 background: var(--surface-2);
 border: 1px solid var(--border);
 border-radius: 8px;
 padding: 0.3rem 0.6rem;
 font-size: 0.85rem;
 color: var(--muted);
 }

.spacer {
 flex: 1;
 }

.muted {
 color: var(--muted);
 font-size: 0.85rem;
 }

.search {
 width: 12rem;
 }

.tag-input {
 width: 8rem;
 }

.tag-chip {
 display: inline-block;
 background: var(--surface-2);
 border: 1px solid var(--border);
 border-radius: 999px;
 padding: 0 0.4rem;
 margin-left: 0.25rem;
 font-size: 0.72rem;
 }

.tag-chip.family {
 background: rgb(79 106 245 / 0.15);
 border-color: var(--primary);
 color: var(--primary);
 }

.error {
 color: #ef4444;
 font-size: 0.9rem;
 }

.list {
 background: var(--surface);
 border: 1px solid var(--border);
 border-radius: var(--radius);
 display: flex;
 flex-direction: column;
 }

.doc {
 display: flex;
 align-items: center;
 gap: 0.6rem;
 padding: 0.55rem 0.75rem;
 border-bottom: 1px solid var(--border);
 }

.doc:last-child {
 border-bottom: none;
 }

.icon {
 font-size: 1.1rem;
 }

.name {
 color: var(--text);
 text-decoration: none;
 flex: 1;
 overflow: hidden;
 text-overflow: ellipsis;
 white-space: nowrap;
 text-align: left;
 background: none;
 border: none;
 padding: 0;
 font: inherit;
 cursor: pointer;
 }

.name:hover {
 text-decoration: underline;
 color: var(--primary);
 }

.meta {
 color: var(--muted);
 white-space: nowrap;
 }

.empty {
 color: var(--muted);
 font-size: 0.9rem;
 padding: 0.75rem;
 }
</style>
