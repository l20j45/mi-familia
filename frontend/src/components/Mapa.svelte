<script>
  import { onMount } from 'svelte';
  import L from 'leaflet';
  import 'leaflet/dist/leaflet.css';
  import { api, session } from '../lib/api.svelte.js';
  import { on } from '../lib/realtime.js';
  import Icon from './Icon.svelte';
  import {
    locationSharing as sharing,
    MIN_INTERVAL,
    MAX_INTERVAL,
  } from '../lib/locationSharing.svelte.js';

  let el = $state(null);
  let map;
  let layer;
  let points = $state([]);
  let msg = $state('');
  let error = $state('');
  let intervalInput = $state(sharing.interval);

  onMount(() => {
    map = L.map(el, { zoomControl: true }).setView([40.4168, -3.7038], 5);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '© OpenStreetMap',
      maxZoom: 19,
    }).addTo(map);
    layer = L.layerGroup().addTo(map);
    return () => map.remove();
  });

  async function load() {
    try {
      points = await api.get('/api/map');
      draw();
    } catch { /* 401 handled globally */ }
  }

  function draw() {
    if (!layer) return;
    layer.clearLayers();
    points.forEach((p) => {
      L.circleMarker([p.lat, p.lng], {
        radius: 9,
        color: '#ffffff',
        weight: 2,
        fillColor: p.member_color,
        fillOpacity: 1,
      })
        .bindPopup(popupHtml(p), { maxWidth: 280 })
        .addTo(layer);
    });
    if (points.length) {
      const bounds = L.latLngBounds(points.map((p) => [p.lat, p.lng]));
      map.fitBounds(bounds, { padding: [40, 40], maxZoom: 15 });
    }
  }

  $effect(() => {
    load();
    const off = on('*', (m) => {
      if (m.type === 'map.updated') load();
    });
    return off;
  });

  const myPoint = $derived(points.find((p) => p.member_id === session.member?.id));
  const shownError = $derived(error || sharing.error);

  function upsertMine(data) {
    const mine = { ...data, minutes_ago: 0 };
    points = points.some((p) => p.member_id === session.member.id)
      ? points.map((p) => (p.member_id === session.member.id ? mine : p))
      : [...points, mine];
    draw();
  }

  async function shareOnce() {
    msg = '';
    error = '';
    sharing.error = '';
    try {
      const saved = await sharing.share({ notify: true });
      if (!saved) return;
      upsertMine(saved);
      msg = sharing.enabled
        ? `Ubicación actualizada. Se volverá a compartir cada ${sharing.interval} min.`
        : 'Ubicación compartida con la familia.';
    } catch {
      /* sharing.error ya muestra el motivo */
    }
  }

  async function togglePeriodic() {
    msg = '';
    error = '';
    if (sharing.enabled) {
      sharing.stopPeriodic();
      msg = 'Actualización automática pausada.';
      return;
    }
    sharing.error = '';
    try {
      const saved = await sharing.start();
      if (saved) upsertMine(saved);
      msg = `Compartirás tu ubicación cada ${sharing.interval} min mientras la app esté abierta.`;
    } catch {
      /* sharing.error ya muestra el motivo */
    }
  }

  function changeInterval(e) {
    const value = sharing.setInterval(e.currentTarget.value);
    intervalInput = value;
    e.currentTarget.value = String(value);
    if (sharing.enabled) {
      msg = `Se actualizará cada ${value} min.`;
    }
  }

  async function stop() {
    msg = '';
    error = '';
    const before = points;
    points = points.filter((p) => p.member_id !== session.member.id);
    draw();
    try {
      await sharing.stopSharing();
      msg = 'Has dejado de compartir tu ubicación.';
    } catch (err) {
      points = before;
      draw();
      error = err.message;
    }
  }

  function esc(text) {
    return String(text ?? '')
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;')
      .replaceAll("'", '&#39;');
  }

  function placeOf(p) {
    return p.label || p.place || '';
  }

  // Hora local en que se mandó la ubicación. SQLite la guarda en UTC sin zona.
  function whenDate(p) {
    if (!p.updated_at) return null;
    let iso = String(p.updated_at);
    if (!/[zZ]|[+-]\d{2}:?\d{2}$/.test(iso)) iso += 'Z';
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? null : d;
  }

  function when(p) {
    const d = whenDate(p);
    if (!d) return '';
    const now = new Date();
    const hhmm = d.toLocaleTimeString('es-ES', { hour: '2-digit', minute: '2-digit' });
    const sameDay = (a, b) =>
      a.getFullYear() === b.getFullYear() &&
      a.getMonth() === b.getMonth() &&
      a.getDate() === b.getDate();
    if (sameDay(d, now)) return `hoy ${hhmm}`;
    const yesterday = new Date(now);
    yesterday.setDate(now.getDate() - 1);
    if (sameDay(d, yesterday)) return `ayer ${hhmm}`;
    return `${d.toLocaleDateString('es-ES', { day: 'numeric', month: 'short' })} ${hhmm}`;
  }

  function popupHtml(p) {
    const avatar = p.member_avatar
      ? `<img src="${esc(p.member_avatar)}" alt="" style="width:32px;height:32px;border-radius:50%;object-fit:cover;flex-shrink:0">`
      : `<span style="width:32px;height:32px;border-radius:50%;background:${esc(p.member_color || '#64748b')};color:#fff;font:600 13px system-ui,sans-serif;display:inline-flex;align-items:center;justify-content:center;flex-shrink:0">${esc((p.member_name || '?').slice(0, 1).toUpperCase())}</span>`;
    const where = placeOf(p);
    const sent = when(p);
    const agoTxt = ago(p);
    return `<div style="display:flex;gap:8px;align-items:center;min-width:170px;font-family:system-ui,sans-serif">
      ${avatar}
      <div style="min-width:0">
        <strong style="display:block;font-size:0.9rem;color:#1f2937">${esc(p.member_name || '?')}</strong>
        ${where ? `<span style="display:block;font-size:0.8rem;color:#374151">${esc(where)}</span>` : ''}
        <span style="display:block;font-size:0.75rem;color:#6b7280">${esc(sent)}${sent ? ' · ' : ''}${esc(agoTxt)}</span>
      </div>
    </div>`;
  }

  function ago(p) {
    return p.minutes_ago === 0 ? 'ahora' : `hace ${p.minutes_ago} min`;
  }
</script>

<div class="mapa">
  <div class="toolbar">
    <h2>Mapa</h2>
    <span class="spacer"></span>
    <button class="primary" onclick={shareOnce} disabled={sharing.busy}>
      <Icon name="pin" size={15} /> {sharing.busy ? 'Buscando…' : 'Compartir mi ubicación'}
    </button>
    {#if myPoint}
      <button class="ghost" onclick={stop} disabled={sharing.busy}>Dejar de compartir</button>
    {/if}
  </div>

  <div class="card periodic">
    <div class="periodic-row">
      <label class="every">
        Cada
        <input
          type="number"
          min={MIN_INTERVAL}
          max={MAX_INTERVAL}
          value={intervalInput}
          onchange={changeInterval}
          aria-label="Minutos entre actualizaciones"
        />
        min
      </label>
      {#if sharing.enabled}
        <span class="status"><span class="live-dot"></span> Compartiendo automáticamente</span>
        <span class="spacer"></span>
        <button class="ghost" onclick={togglePeriodic}>Pausar</button>
      {:else}
        <span class="spacer"></span>
        <button class="ghost" onclick={togglePeriodic} disabled={sharing.busy}>
          Compartir cada {intervalInput} min
        </button>
      {/if}
    </div>
  </div>

  {#if shownError}<p class="error">{shownError}</p>{/if}
  {#if msg}<p class="ok">{msg}</p>{/if}

  <div class="layout">
    <div class="card map" bind:this={el}></div>

    <aside class="card side">
      <h3>Quién está dónde</h3>
      {#each points as p (p.member_id)}
        <div class="row">
          <span class="ava" style={p.member_avatar ? '': `background:${p.member_color}`}>
            {#if p.member_avatar}
              <img src={p.member_avatar} alt={p.member_name} />
            {:else}
              {(p.member_name || '?').slice(0, 1).toUpperCase()}
            {/if}
          </span>
          <span class="info">
            <span class="who">{p.member_name}</span>
            {#if placeOf(p)}<span class="where">{placeOf(p)}</span>{/if}
            <span class="muted">{when(p)}{when(p) ? ' · ' : ''}{ago(p)}</span>
          </span>
        </div>
      {:else}
        <p class="empty">Nadie comparte su ubicación todavía.</p>
      {/each}
      <p class="hint">
        La ubicación se actualiza al pulsar “Compartir mi ubicación” o cada
        {sharing.interval} min si activas la actualización automática (mientras la app está
        abierta). “Dejar de compartir” la borra del mapa. El nombre del lugar se
        obtiene de OpenStreetMap.
      </p>
    </aside>
  </div>
</div>

<style>
  .mapa {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
  }

  .toolbar {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    flex-wrap: wrap;
  }

  .toolbar h2 {
    margin: 0;
    font-size: 1.1rem;
  }

  .spacer {
    flex: 1;
  }

  .periodic {
    padding: 0.55rem 0.8rem;
  }

  .periodic-row {
    display: flex;
    align-items: center;
    gap: 0.55rem;
    flex-wrap: wrap;
  }

  .every {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    font-size: 0.86rem;
  }

  .every input {
    width: 4.2rem;
    text-align: center;
    padding: 6px 4px;
  }

  .status {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    font-size: 0.84rem;
    color: var(--ok);
  }

  .live-dot {
    width: 0.5rem;
    height: 0.5rem;
    border-radius: 50%;
    background: var(--ok);
  }

  .layout {
    display: grid;
    grid-template-columns: 1fr 280px;
    gap: 0.6rem;
    align-items: start;
  }

  .map {
    height: 62dvh;
    min-height: 360px;
    overflow: hidden;
    border-radius: var(--radius);
    z-index: 0;
  }

  .side {
    padding: 0.8rem 0.9rem;
    display: flex;
    flex-direction: column;
    gap: 0.4rem;
  }

  .side h3 {
    margin: 0 0 0.2rem;
    font-size: 0.92rem;
  }

  .row {
    display: flex;
    align-items: center;
    gap: 0.55rem;
    font-size: 0.88rem;
    padding: 0.25rem 0;
  }

  .ava {
    width: 34px;
    height: 34px;
    border-radius: 50%;
    flex-shrink: 0;
    overflow: hidden;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    color: #fff;
    font-size: 0.8rem;
    font-weight: 600;
  }

  .ava img {
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
  }

  .info {
    display: flex;
    flex-direction: column;
    min-width: 0;
    line-height: 1.25;
  }

  .who {
    font-weight: 500;
  }

  .where {
    color: var(--text);
    font-size: 0.8rem;
    overflow-wrap: anywhere;
  }

  .muted {
    color: var(--muted);
    font-size: 0.76rem;
  }

  .hint {
    margin: 0.6rem 0 0;
    color: var(--muted);
    font-size: 0.76rem;
  }

  .empty {
    color: var(--muted);
    font-size: 0.86rem;
  }

  .error {
    color: #ef4444;
    font-size: 0.88rem;
  }

  .ok {
    color: var(--ok);
    font-size: 0.88rem;
  }

  @media (max-width: 800px) {
    .layout {
      grid-template-columns: 1fr;
    }
    .map {
      height: 50dvh;
    }
  }
</style>
