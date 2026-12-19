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
        .bindPopup(
          `<strong>${p.member_name}</strong><br>${p.label ? `${p.label}<br>` : ''}` +
            `${p.minutes_ago === 0 ? 'ahora' : `hace ${p.minutes_ago} min`}`
        )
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
          <span class="dot" style={`background:${p.member_color}`}></span>
          <span class="who">{p.member_name}</span>
          <small class="muted">{ago(p)}</small>
        </div>
      {:else}
        <p class="empty">Nadie comparte su ubicación todavía.</p>
      {/each}
      <p class="hint">
        La ubicación se actualiza al pulsar “Compartir mi ubicación” o cada
        {sharing.interval} min si activas la actualización automática (mientras la app está
        abierta). “Dejar de compartir” la borra del mapa.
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
    gap: 0.45rem;
    font-size: 0.88rem;
  }

  .dot {
    width: 0.6rem;
    height: 0.6rem;
    border-radius: 50%;
    flex-shrink: 0;
  }

  .who {
    flex: 1;
  }

  .muted {
    color: var(--muted);
    font-size: 0.78rem;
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
