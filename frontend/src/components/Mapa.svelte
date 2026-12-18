<script>
  import { onMount } from 'svelte';
  import L from 'leaflet';
  import 'leaflet/dist/leaflet.css';
  import { api, session } from '../lib/api.svelte.js';
  import { on } from '../lib/realtime.js';
  import Icon from './Icon.svelte';
  import { getCurrentPositionCompat } from '../lib/native.js';
  import { isNativeApp } from '../lib/server.js';

  let el = $state(null);
  let map;
  let layer;
  let points = $state([]);
  let error = $state('');
  let msg = $state('');
  let busy = $state(false);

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

  function share() {
    error = msg = '';
    if (!isNativeApp() && !navigator.geolocation) {
      error = 'Este navegador no permite geolocalización.';
      return;
    }
    busy = true;
    getCurrentPositionCompat(
      async (pos) => {
        // Optimista: mi punto aparece en el mapa al instante
        const before = points;
        const lat = pos.coords.latitude;
        const lng = pos.coords.longitude;
        const mine = {
          member_id: session.member.id,
          member_name: session.member.name,
          member_color: session.member.color,
          lat,
          lng,
          label: '',
          minutes_ago: 0,
        };
        points = points.some((p) => p.member_id === session.member.id)
          ? points.map((p) => (p.member_id === session.member.id ? mine : p))
          : [...points, mine];
        draw();
        try {
          await api.post('/api/map/me', { lat, lng, label: '' });
          msg = 'Ubicación compartida con la familia.';
        } catch (err) {
          points = before;
          draw();
          error = err.message;
        } finally {
          busy = false;
        }
      },
      (err) => {
        error =
          err.code === 1
            ? 'Permiso de ubicación denegado. En Android suele exigir HTTPS.'
            : 'No se pudo obtener la ubicación.';
        busy = false;
      },
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 }
    );
  }

  async function stop() {
    const before = points;
    points = points.filter((p) => p.member_id !== session.member.id);
    draw();
    try {
      await api.del('/api/map/me');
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
    <button class="primary" onclick={share} disabled={busy}>
      <Icon name="pin" size={15} /> {busy ? 'Buscando…' : 'Compartir mi ubicación'}
    </button>
    {#if points.some((p) => p.member_id === session.member.id)}
      <button class="ghost" onclick={stop}>Dejar de compartir</button>
    {/if}
  </div>

  {#if error}<p class="error">{error}</p>{/if}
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
        La ubicación solo se actualiza cuando cada persona pulsa “Compartir”. No
        hay seguimiento continuo.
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
