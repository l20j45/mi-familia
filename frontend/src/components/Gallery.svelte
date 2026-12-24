<script>
 import { Pencil, Trash2, Upload, Video, X } from 'lucide-svelte';
 import { backguard } from '../lib/backguard.js';
 import { api, session, mediaUrl } from '../lib/api.svelte.js';
 import { on } from '../lib/realtime.js';
 import { tempId, isTemp } from '../lib/optimistic.js';

 const SOURCE_ORDER = ['galeria', 'recetas', 'casa', 'mantenimiento', 'despensa', 'citas'];
 const SOURCE_LABELS = {
  galeria: 'Galería',
  recetas: 'Recetas',
  casa: 'Casa',
  mantenimiento: 'Mantenimiento',
  despensa: 'Despensa',
  citas: 'Citas médicas',
 };

 let photos = $state([]);
 let filter = $state('todas');
 let fileInput = $state(null);
 let uploading = $state(false);
 let error = $state('');
 let viewerUid = $state(null);
 let viewerZoomed = $state(false);
 let reloadTimer = null;

 $effect(() => {
  if (!viewerUid) viewerZoomed = false;
 });

 let chips = $derived.by(() => {
  const present = new Set(photos.map((p) => p.source ?? 'galeria'));
  return SOURCE_ORDER.filter((source) => present.has(source)).map((source) => ({
   key: source,
   label: SOURCE_LABELS[source] ?? source,
  }));
 });

 let sections = $derived.by(() => {
  const list = filter === 'todas'
   ? photos
   : photos.filter((p) => (p.source ?? 'galeria') === filter);
  const groups = new Map();
  for (const photo of list) {
   const source = photo.source ?? 'galeria';
   if (!groups.has(source)) {
    groups.set(source, {
     source,
     label: photo.source_label || SOURCE_LABELS[source] || source,
     photos: [],
    });
   }
   groups.get(source).photos.push(photo);
  }
  return SOURCE_ORDER
   .filter((source) => groups.has(source))
   .map((source) => groups.get(source));
 });

 let viewerPhoto = $derived(
  viewerUid ? photos.find((p) => p.uid === viewerUid) ?? null : null
 );

 async function load() {
  try {
   const data = await api.get('/api/gallery');
   const pending = photos.filter((p) => p.subiendo);
   const seen = new Set();
   const merged = [];
   for (const photo of [...pending, ...data]) {
    const key = photo.uid ?? `${photo.source ?? 'galeria'}-${photo.id}`;
    if (seen.has(key)) continue;
    seen.add(key);
    merged.push(photo);
   }
   photos = merged;
  } catch { /* 401 handled globally */ }
 }

 $effect(() => {
  load();
  const prefixes = ['photo.', 'recipe.', 'home.', 'maintenance.', 'pantry.', 'appointment.'];
  const off = on('*', (m) => {
   const type = m.type ?? '';
   if (!prefixes.some((prefix) => type.startsWith(prefix))) return;

   if (type.startsWith('photo.')) {
    const payload = m.payload ?? {};
    if (type === 'photo.created' && payload.id != null) {
     const item = payload.uid ? payload : { ...payload, uid: `galeria-${payload.id}` };
     if (!photos.some((p) => p.uid === item.uid)) {
      photos = [item, ...photos];
     }
    } else if (type === 'photo.deleted' && payload.id != null) {
     photos = photos.filter(
      (p) => !(p.source === 'galeria' && p.id === payload.id)
     );
    } else if (type === 'photo.updated' && payload.id != null) {
     const uid = payload.uid ?? `galeria-${payload.id}`;
     photos = photos.map((p) => (p.uid === uid ? payload : p));
    }
   }

   if (reloadTimer) clearTimeout(reloadTimer);
   reloadTimer = setTimeout(load, 120);
  });
  return () => {
   if (reloadTimer) clearTimeout(reloadTimer);
   off();
  };
 });

 function canManage(photo) {
  return photo.member_id === session.member?.id || session.member?.is_admin;
 }

 function reconcileByUid(tempUid, saved) {
  const i = photos.findIndex((p) => p.uid === tempUid);
  if (i === -1) return;
  const savedUid = saved.uid ?? `galeria-${saved.id}`;
  const j = photos.findIndex((p) => p.uid === savedUid);
  if (j === -1 || j === i) {
   photos[i] = { ...photos[i], ...saved };
   return;
  }
  // El WebSocket ya insertó la fila real: se conserva la posición de la
  // temporal y se quita la copia que llegó después.
  const kept = photos[j];
  photos.splice(j, 1);
  const idx = photos.findIndex((p) => p.uid === tempUid);
  if (idx !== -1) photos[idx] = kept;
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
   const tmpId = tempId('photo');
   const tmp = {
    id: tmpId,
    uid: `galeria-${tmpId}`,
    source: 'galeria',
    source_label: 'Galería',
    url,
    thumb: isVideo ? '' : url,
    caption: '',
    is_video: isVideo,
    member_id: session.member.id,
    member_name: session.member.name,
    member_color: session.member.color,
    member_avatar: session.member.avatar ?? '',
    created_at: new Date().toISOString(),
    subiendo: true,
   };
   return { file, tmp, url };
  });
  photos = [...pending.map((p) => p.tmp), ...photos];
  try {
   for (const { file, tmp, url } of pending) {
    const form = new FormData();
    form.append('file', file);
    form.append('caption', '');
    let keepPreview = false;
    try {
     const saved = await api.postForm('/api/gallery', form);
     reconcileByUid(tmp.uid, saved);
     keepPreview = !!saved?.queued;
    } catch (err) {
     photos = photos.filter((p) => p.uid !== tmp.uid);
     error = err.message;
    } finally {
     if (!keepPreview) URL.revokeObjectURL(url);
    }
   }
  } finally {
   uploading = false;
  }
 }

 async function remove(photo) {
  if (photo.source !== 'galeria' || isTemp(photo.id) || photo.subiendo) return;
  if (!confirm('¿Eliminar este elemento de la galería?')) return;
  error = '';
  // Optimista: desaparece ya; el servidor lo confirma por detrás.
  if (viewerUid === photo.uid) viewerUid = null;
  const index = photos.findIndex((p) => p.uid === photo.uid);
  const gone = index !== -1 ? photos.splice(index, 1)[0] : null;
  try {
   await api.del(`/api/gallery/${photo.id}`);
  } catch (err) {
   error = err.message;
   if (gone) photos.splice(Math.min(index, photos.length), 0, gone);
  }
 }

 async function saveCaption(photo) {
  if (photo.source !== 'galeria' || photo.subiendo || isTemp(photo.id)) return;
  const caption = prompt('Pie de foto:', photo.caption) ?? photo.caption;
  if (caption === photo.caption) return;
  // Optimista: el pie cambia ya y se revierte si el servidor falla.
  const index = photos.findIndex((p) => p.uid === photo.uid);
  const before = index !== -1 ? { ...photos[index] } : null;
  if (index !== -1) photos[index] = { ...photos[index], caption };
  try {
   await api.patch(`/api/gallery/${photo.id}`, { caption });
  } catch (err) {
   error = err.message;
   const current = photos.findIndex((p) => p.uid === photo.uid);
   if (before && current !== -1) photos[current] = before;
  }
 }

 function fmtDate(iso) {
  if (!iso || iso.length < 10) return '';
  return `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}`;
 }
</script>

<div class="gallery">
 <div class="toolbar">
  <h2>Galería familiar</h2>
  <span class="spacer"></span>
  {#if uploading}<span class="muted">Subiendo…</span>{/if}
  <button class="primary upload-btn" onclick={() => fileInput.click()} disabled={uploading}>
   <Upload size={16} strokeWidth={1.5} />
   <span>Subir fotos / vídeos</span>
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
  <p class="empty">La galería está vacía. Sube los primeros momentos</p>
 {:else}
  <div class="chips" role="tablist" aria-label="Origen de las fotos">
   <button
    class="chip"
    class:active={filter === 'todas'}
    role="tab"
    aria-selected={filter === 'todas'}
    onclick={() => (filter = 'todas')}
   >
    Todas
   </button>
   {#each chips as chip (chip.key)}
    <button
     class="chip"
     class:active={filter === chip.key}
     role="tab"
     aria-selected={filter === chip.key}
     onclick={() => (filter = chip.key)}
    >
     {chip.label}
    </button>
   {/each}
  </div>

  {#if sections.length === 0}
   <p class="empty">No hay fotos en este apartado.</p>
  {:else}
   {#each sections as section (section.source)}
    <section class="gallery-section" aria-label={section.label}>
     <div class="section-head">
      <h3>{section.label}</h3>
      <span class="section-count">{section.photos.length}</span>
     </div>
     <div class="grid">
      {#each section.photos as photo (photo.uid)}
       <div
        class="tile"
        role="button"
        tabindex="0"
        onclick={() => (viewerUid = photo.uid)}
        onkeydown={(e) => e.key === 'Enter' && (viewerUid = photo.uid)}
       >
        {#if photo.is_video}
         <video src={mediaUrl(photo.url)} preload="metadata" muted>
          <track kind="captions" src="data:text/vtt;charset=utf-8,WEBVTT%0A" label="Sin subtítulos" />
         </video>
         {#if !photo.subiendo}
          <span class="badge media-badge">
           <Video size={13} strokeWidth={1.5} /> Vídeo
          </span>
         {/if}
        {:else}
         <img src={mediaUrl(photo.thumb || photo.url)} alt={photo.caption || 'Foto familiar'} loading="lazy" />
        {/if}
        {#if photo.source_label}
         <span class="origin-badge">{photo.source_label}</span>
        {/if}
        {#if photo.subiendo}<span class="badge">Subiendo…</span>{/if}
        <span class="tile-caption">
         {#if photo.caption}
          {photo.caption}
         {:else}
          <em>{photo.member_name} · {fmtDate(photo.created_at)}</em>
         {/if}
        </span>
       </div>
      {/each}
     </div>
    </section>
   {/each}
  {/if}
 {/if}
</div>

{#if viewerPhoto}
 {@const photo = viewerPhoto}
 <!-- unslop-anything-ignore clickable-div -->
 <div
  class="lightbox"
  use:backguard={() => (viewerUid = null)}
  role="presentation"
  onclick={(e) => e.target === e.currentTarget && (viewerUid = null)}
 >
  <div class="viewer">
   {#if photo.is_video}
    <video src={mediaUrl(photo.url)} controls autoplay>
 <track kind="captions" src="data:text/vtt;charset=utf-8,WEBVTT%0A" label="Sin subtítulos" />
 </video>
   {:else}
    <button
     type="button"
     class="viewer-zoom"
     onclick={() => (viewerZoomed = !viewerZoomed)}
     title={viewerZoomed ? 'Reducir foto' : 'Ampliar foto'}
     aria-label={viewerZoomed ? 'Reducir foto' : 'Ampliar foto'}
    >
     <img class:zoomed={viewerZoomed} src={mediaUrl(photo.url)} alt={photo.caption || 'Foto familiar'} />
    </button>
   {/if}
   <div class="viewer-bar">
    <span class="who">
     {#if photo.member_avatar}
      <img class="avatar" src={photo.member_avatar} alt={photo.member_name} />
     {:else}
      <span class="dot" style={`background:${photo.member_color}`}></span>
     {/if}
     {photo.member_name}
    </span>
    <span class="meta">· {fmtDate(photo.created_at)}</span>
    <span class="origin">{photo.source_label}</span>
    {#if photo.caption}<span class="caption">{photo.caption}</span>{/if}
    <span class="spacer"></span>
    {#if photo.source === 'galeria' && canManage(photo) && !isTemp(photo.id) && !photo.subiendo}
     <button class="ghost action" onclick={() => saveCaption(photo)} title="Editar pie de foto" aria-label="Editar pie de foto">
      <Pencil size={15} strokeWidth={1.5} />
      <span>Pie</span>
     </button>
     <button class="ghost danger action" onclick={() => remove(photo)} title="Borrar foto" aria-label="Borrar foto">
      <Trash2 size={15} strokeWidth={1.5} />
      <span>Borrar</span>
     </button>
    {/if}
    <button class="ghost action close" onclick={() => (viewerUid = null)} title="Cerrar" aria-label="Cerrar">
     <X size={16} strokeWidth={1.5} />
    </button>
   </div>
  </div>
 </div>
{/if}

<style>
.gallery {
 display: flex;
 flex-direction: column;
 gap: 0.75rem;
 min-width: 0;
 max-width: 100%;
}

.toolbar {
 display: flex;
 align-items: center;
 flex-wrap: wrap;
 gap: 0.6rem;
}

.toolbar h2 {
 margin: 0;
 font-size: 1.1rem;
}

.upload-btn {
 display: inline-flex;
 align-items: center;
 gap: 0.35rem;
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

.chips {
 display: flex;
 gap: 0.4rem;
 overflow-x: auto;
 max-width: 100%;
 padding-bottom: 0.25rem;
 -webkit-overflow-scrolling: touch;
 scrollbar-width: thin;
}

.chip {
 flex: 0 0 auto;
 border-radius: 999px;
 border: 1px solid var(--border);
 background: var(--surface);
 color: var(--muted);
 padding: 0.3rem 0.75rem;
 font-size: 0.82rem;
 white-space: nowrap;
}

.chip:hover {
 background: var(--surface-2);
 color: var(--text);
}

.chip.active {
 background: var(--primary-soft);
 border-color: var(--primary);
 color: var(--primary);
 font-weight: 500;
}

.gallery-section {
 display: flex;
 flex-direction: column;
 gap: 0.45rem;
 min-width: 0;
}

.section-head {
 display: flex;
 align-items: baseline;
 gap: 0.45rem;
 padding-top: 0.15rem;
}

.section-head h3 {
 margin: 0;
 font-size: 0.95rem;
 font-weight: 500;
}

.section-count {
 color: var(--muted);
 font-size: 0.78rem;
}

.grid {
 display: grid;
 grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
 gap: 10px;
 min-width: 0;
}

.tile {
 margin: 0;
 background: var(--surface);
 border: 1px solid var(--border);
 border-radius: var(--radius);
 overflow: hidden;
 cursor: pointer;
 position: relative;
 min-width: 0;
}

.tile img,
.tile video {
 width: 100%;
 aspect-ratio: 1;
 object-fit: cover;
 display: block;
}

.badge,
.origin-badge {
 position: absolute;
 background: rgb(15 23 42 / 0.7);
 color: #fff;
 font-size: 0.68rem;
 padding: 0.15rem 0.45rem;
 border-radius: 999px;
 line-height: 1.25;
}

.badge {
 top: 6px;
 right: 6px;
}

.media-badge {
 display: inline-flex;
 align-items: center;
 gap: 0.2rem;
}

.origin-badge {
 top: 6px;
 left: 6px;
}

.tile-caption {
 display: block;
 font-size: 0.75rem;
 padding: 0.35rem 0.5rem;
 white-space: nowrap;
 overflow: hidden;
 text-overflow: ellipsis;
 color: var(--muted);
}

.tile-caption em {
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
 min-width: 0;
}

.viewer-zoom {
 display: block;
 padding: 0;
 border: 0;
 background: none;
 border-radius: var(--radius);
 overflow: hidden;
 max-width: 100%;
 max-height: 78dvh;
 cursor: zoom-in;
}

.viewer img,
.viewer video {
 max-width: 100%;
 max-height: 78dvh;
 border-radius: var(--radius);
 object-fit: contain;
 display: block;
 margin: 0 auto;
}

.viewer img {
 transition: transform 0.28s cubic-bezier(0.22, 0.61, 0.36, 1);
 transform-origin: center center;
 animation: viewerZoomIn 0.26s cubic-bezier(0.22, 0.61, 0.36, 1);
}

.viewer img.zoomed {
 transform: scale(1.8);
 cursor: zoom-out;
}

@keyframes viewerZoomIn {
 from {
  opacity: 0;
  transform: scale(0.86);
 }
 to {
  opacity: 1;
  transform: scale(1);
 }
}

.viewer-bar {
 display: flex;
 align-items: center;
 flex-wrap: wrap;
 gap: 0.5rem 0.6rem;
 color: #e2e8f0;
 background: rgb(15 23 42 / 0.6);
 border-radius: var(--radius);
 padding: 0.35rem 0.6rem;
 font-size: 0.85rem;
}

.who {
 display: flex;
 align-items: center;
 gap: 0.4rem;
 font-size: 0.85rem;
}

.avatar {
 width: 20px;
 height: 20px;
 border-radius: 50%;
 object-fit: cover;
}

.dot {
 width: 10px;
 height: 10px;
 border-radius: 50%;
 flex: 0 0 auto;
}

.meta {
 color: #cbd5e1;
 font-size: 0.82rem;
}

.origin {
 font-size: 0.75rem;
 padding: 0.1rem 0.45rem;
 border-radius: 999px;
 background: rgb(255 255 255 / 0.12);
 color: #e2e8f0;
 white-space: nowrap;
}

.caption {
 font-size: 0.85rem;
 color: #f1f5f9;
 overflow-wrap: anywhere;
}

.action {
 display: inline-flex;
 align-items: center;
 gap: 0.3rem;
 color: #e2e8f0;
 padding: 0.3rem 0.5rem;
}

.action:hover {
 background: rgb(255 255 255 / 0.12);
 color: #fff;
}

.action.danger {
 color: #fca5a5;
}

.close {
 margin-left: auto;
}

@media (max-width: 480px) {
 .grid {
  grid-template-columns: repeat(auto-fill, minmax(130px, 1fr));
  gap: 8px;
 }

 .upload-btn span {
  font-size: 0.85rem;
 }
}
</style>
