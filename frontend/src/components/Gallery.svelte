<script>
  import { backguard } from '../lib/backguard.js';
 import { api, session } from '../lib/api.svelte.js';
 import { on } from '../lib/realtime.js';
 import { tempId, reconcile, takeById, insertAt, patchById, isTemp } from '../lib/optimistic.js';

 let photos = $state([]);
 let fileInput = $state(null);
 let uploading = $state(false);
 let error = $state('');
 let viewerIndex = $state(null); // index into photos when open

 async function load() {
 try {
 photos = await api.get('/api/gallery');
 } catch { /* 401 handled globally */ }
 }

 $effect(() => {
 load();
 const off = on('*', (m) => {
 if (m.type === 'photo.created') {
 if (!photos.some((p) => p.id === m.payload.id)) {
 photos = [m.payload,...photos];
 }
 } else if (m.type === 'photo.deleted') {
 photos = photos.filter((p) => p.id !== m.payload.id);
 } else if (m.type === 'photo.updated') {
 photos = photos.map((p) => (p.id === m.payload.id ? m.payload: p));
 }
 });
 return off;
 });

 function canManage(photo) {
 return photo.member_id === session.member.id || session.member.is_admin;
 }

 async function upload(e) {
 const files = Array.from(e.currentTarget.files ?? []);
 e.currentTarget.value = '';
 if (!files.length) return;
 uploading = true;
 error = '';
 // Optimista: las tarjetas aparecen ya con la vista previa local del archivo.
 const pending = files.map((file) => {
 const isVideo = file.type.startsWith('video/');
 const url = URL.createObjectURL(file);
 const tmp = {
 id: tempId('photo'),
 url,
 thumb: isVideo ? '' : url,
 caption: '',
 is_video: isVideo,
 member_id: session.member.id,
 member_name: session.member.name,
 member_color: session.member.color,
 created_at: new Date().toISOString(),
 subiendo: true,
 };
 return { file, tmp, url };
 });
 photos = [...pending.map((p) => p.tmp),...photos];
 try {
 for (const { file, tmp, url } of pending) {
 const form = new FormData();
 form.append('file', file);
 form.append('caption', '');
 try {
 const saved = await api.postForm('/api/gallery', form);
 reconcile(photos, tmp.id, saved);
 } catch (err) {
 takeById(photos, tmp.id);
 error = err.message;
 } finally {
 URL.revokeObjectURL(url);
 }
 }
 } finally {
 uploading = false;
 }
 }

 async function remove(photo) {
 if (isTemp(photo.id) || !confirm('¿Eliminar este elemento de la galería?')) return;
 error = '';
 // Optimista: desaparece ya; el servidor lo confirma por detrás.
 if (viewerIndex !== null) viewerIndex = null;
 const gone = takeById(photos, photo.id);
 try {
 await api.del(`/api/gallery/${photo.id}`);
 } catch (err) {
 error = err.message;
 if (gone) insertAt(photos, gone.index, gone.value);
 }
 }

 async function saveCaption(photo) {
 if (isTemp(photo.id)) return;
 const caption = prompt('Pie de foto:', photo.caption) ?? photo.caption;
 if (caption === photo.caption) return;
 // Optimista: el pie cambia ya y se revierte si el servidor falla.
 const before = patchById(photos, photo.id, { caption });
 try {
 const form = new FormData();
 form.append('caption', caption);
 const res = await fetch(`/api/gallery/${photo.id}`, {
 method: 'PATCH',
 headers: { Authorization: `Bearer ${session.token}` },
 body: form,
 });
 if (!res.ok) {
 const body = await res.json().catch(() => ({}));
 throw new Error(body.detail ?? 'No se pudo guardar el pie');
 }
 } catch (err) {
 error = err.message;
 if (before) patchById(photos, photo.id, before);
 }
 }

 function fmtDate(iso) {
 return `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}`;
 }
</script>

<div class="gallery">
 <div class="toolbar">
 <h2> Galería familiar</h2>
 <span class="spacer"></span>
 {#if uploading}<span class="muted">Subiendo…</span>{/if}
 <button class="primary" onclick={() => fileInput.click()} disabled={uploading}>
 + Subir fotos / vídeos
 </button>
 <input
 type="file"
 accept="image/*,video/mp4,video/webm,video/quicktime"
 multiple
 hidden
 bind:this={fileInput}
 onchange={upload}
 />
 </div>

 {#if error}<p class="error">{error}</p>{/if}

 {#if photos.length === 0}
 <p class="empty">La galería está vacía. Sube los primeros momentos </p>
 {:else}
 <div class="grid">
 {#each photos as photo, i (photo.id)}
 <figure class="tile" role="button" tabindex="0" onclick={() => (viewerIndex = i)} onkeydown={(e) => e.key === 'Enter' && (viewerIndex = i)}>
 {#if photo.is_video}
 <video src={photo.url} preload="metadata" muted></video>
 {#if !photo.subiendo}<span class="badge"> vídeo</span>{/if}
 {:else}
 <img src={photo.thumb} alt={photo.caption || 'Foto familiar'} loading="lazy" />
 {/if}
 {#if photo.subiendo}<span class="badge">Subiendo…</span>{/if}
 <figcaption>
 {#if photo.caption}
 {photo.caption}
 {:else}
 <em>{photo.member_name} · {fmtDate(photo.created_at)}</em>
 {/if}
 </figcaption>
 </figure>
 {/each}
 </div>
 {/if}
</div>

{#if viewerIndex !== null && photos[viewerIndex]}
 {@const photo = photos[viewerIndex]}
 <!-- unslop-anything-ignore clickable-div -->
 <div class="lightbox" use:backguard={() => (viewerIndex = null)} role="presentation" onclick={(e) => e.target === e.currentTarget && (viewerIndex = null)}>
 <div class="viewer">
 {#if photo.is_video}
 <video src={photo.url} controls autoplay></video>
 {:else}
 <img src={photo.url} alt={photo.caption || 'Foto familiar'} />
 {/if}
 <div class="viewer-bar">
 <span class="who">
 <span class="dot" style={`background:${photo.member_color}`}></span>
 {photo.member_name} · {fmtDate(photo.created_at)}
 </span>
 {#if photo.caption}<span class="caption">{photo.caption}</span>{/if}
 <span class="spacer"></span>
 {#if canManage(photo) && !isTemp(photo.id)}
 <button class="ghost" onclick={() => saveCaption(photo)}> Pie</button>
 <button class="ghost danger" onclick={() => remove(photo)}></button>
 {/if}
 <button class="ghost" onclick={() => (viewerIndex = null)}>✕</button>
 </div>
 </div>
 </div>
{/if}

<style>
.toolbar {
 display: flex;
 align-items: center;
 gap: 0.6rem;
 }

.toolbar h2 {
 margin: 0;
 font-size: 1.1rem;
 }

.spacer {
 flex: 1;
 }

.muted {
 color: var(--muted);
 font-size: 0.85rem;
 }

.empty {
 color: var(--muted);
 text-align: center;
 margin-top: 2rem;
 }

.grid {
 display: grid;
 grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
 gap: 10px;
 }

.tile {
 margin: 0;
 background: var(--surface);
 border: 1px solid var(--border);
 border-radius: 10px;
 overflow: hidden;
 cursor: pointer;
 position: relative;
 }

.tile img,
.tile video {
 width: 100%;
 aspect-ratio: 1;
 object-fit: cover;
 display: block;
 }

.badge {
 position: absolute;
 top: 6px;
 right: 6px;
 background: rgb(15 23 42 / 0.7);
 color: #fff;
 font-size: 0.7rem;
 padding: 0.15rem 0.45rem;
 border-radius: 999px;
 }

 figcaption {
 font-size: 0.75rem;
 padding: 0.35rem 0.5rem;
 white-space: nowrap;
 overflow: hidden;
 text-overflow: ellipsis;
 color: var(--muted);
 }

 figcaption em {
 font-style: normal;
 opacity: 0.8;
 }

.lightbox {
 position: fixed;
 inset: 0;
 background: rgb(15 23 42 / 0.85);
 display: grid;
 place-items: center;
 padding: 1rem;
 z-index: 60;
 }

.viewer {
 max-width: min(900px, 100%);
 max-height: 100%;
 display: flex;
 flex-direction: column;
 gap: 0.5rem;
 }

.viewer img,
.viewer video {
 max-width: 100%;
 max-height: 78dvh;
 border-radius: 10px;
 object-fit: contain;
 display: block;
 }

.viewer-bar {
 display: flex;
 align-items: center;
 gap: 0.6rem;
 color: #e2e8f0;
 background: rgb(15 23 42 / 0.6);
 border-radius: 10px;
 padding: 0.35rem 0.6rem;
 }

.who {
 display: flex;
 align-items: center;
 gap: 0.4rem;
 font-size: 0.85rem;
 }

.dot {
 width: 10px;
 height: 10px;
 border-radius: 50%;
 }

.caption {
 font-size: 0.85rem;
 }

.viewer-bar.ghost {
 color: #e2e8f0;
 }
</style>
