<script>
  import { api, session, settings, money } from '../lib/api.svelte.js';
  import { on } from '../lib/realtime.js';
  import { createRecorder } from '../lib/voice.js';
  import { parseIntent, executeIntent } from '../lib/assistant.js';

  let { events, members, lists, goto } = $props();

  // ---------- week summary card ----------
  const in7 = new Date(Date.now() + 7 * 86400000).toISOString().slice(0, 10);
  const todayIso = new Date().toISOString().slice(0, 10);

  const weekEvents = $derived(
    events
      .filter((e) => e.start.slice(0, 10) >= todayIso && e.start.slice(0, 10) <= in7)
      .sort((a, b) => a.start.localeCompare(b.start))
      .slice(0, 5)
  );

  let weekAppointments = $state([]);
  let expiring = $state([]);

  async function loadWeek() {
    try {
      const appts = await api.get('/api/medical/appointments');
      weekAppointments = appts
        .filter((a) => a.status === 'scheduled' && a.at.slice(0, 10) <= in7 && a.at.slice(0, 10) >= todayIso)
        .sort((a, b) => a.at.localeCompare(b.at))
        .slice(0, 3);
      const home = await api.get('/api/home');
      expiring = home
        .filter((i) => i.day_expires && i.day_expires <= in7 && i.day_expires >= todayIso)
        .sort((a, b) => a.day_expires.localeCompare(b.day_expires))
        .slice(0, 3);
    } catch { /* 401 handled globally */ }
  }

  $effect(() => {
    loadWeek();
    const off = on('*', (m) => {
      if (m.type.startsWith('appointment.') || m.type.startsWith('home.')) loadWeek();
    });
    return off;
  });

  // ---------- feed ----------
  let feed = $state([]);
  let draft = $state('');
  let posting = $state(false);
  let viewer = $state(null); // photo url for lightbox
  let recorder = createRecorder();
  let recording = $state(false);
  let transcribing = $state(false);
  let intentBusy = $state(false);
  let intentResult = $state('');

  const intent = $derived(parseIntent(draft));

  async function runIntent() {
    if (!intent || intentBusy) return;
    intentBusy = true;
    try {
      intentResult = await executeIntent(intent, draft, lists, members);
      draft = '';
      setTimeout(() => (intentResult = ''), 5000);
    } catch (err) {
      alert(err.message);
    } finally {
      intentBusy = false;
    }
  }

  async function publishText() {
    const t = draft.trim();
    if (!t) return;
    draft = '';
    posting = true;
    try {
      await api.post('/api/chat', { text: t });
    } catch (err) {
      draft = t;
      alert(err.message);
    } finally {
      posting = false;
    }
  }

  async function toggleMic() {
    if (recording) {
      recording = false;
      transcribing = true;
      try {
        const text = await recorder.stop();
        if (text) draft = draft ? `${draft} ${text}`.trim() : text;
      } catch (err) {
        alert(err.message);
      } finally {
        transcribing = false;
      }
      return;
    }
    try {
      await recorder.start();
      recording = true;
    } catch (err) {
      alert('No se pudo acceder al micrófono: ' + err.message);
    }
  }

  async function loadFeed() {
    try {
      feed = await api.get('/api/activity?limit=40');
    } catch { /* 401 handled globally */ }
  }

  $effect(() => {
    loadFeed();
    const off = on('*', () => loadFeed());
    return off;
  });

  async function post(e) {
    e.preventDefault();
    const text = draft.trim();
    if (!text) return;
    draft = '';
    posting = true;
    try {
      await api.post('/api/chat', { text });
    } catch (err) {
      draft = text;
      alert(err.message);
    } finally {
      posting = false;
    }
  }

  function ago(iso) {
    const diff = (Date.now() - new Date(iso).getTime()) / 1000;
    if (diff < 60) return 'ahora';
    if (diff < 3600) return `hace ${Math.floor(diff / 60)} min`;
    if (diff < 86400) return `hace ${Math.floor(diff / 3600)} h`;
    const d = Math.floor(diff / 86400);
    if (d === 1) return 'ayer';
    if (d < 7) return `hace ${d} días`;
    return new Date(iso).toLocaleDateString('es-ES', { day: 'numeric', month: 'short' });
  }

  function initials(name) {
    return name.trim().slice(0, 1).toUpperCase();
  }

  function fmtEventDate(iso) {
    return new Date(iso).toLocaleDateString('es-ES', {
      weekday: 'short', day: 'numeric', month: 'short',
    });
  }

  // ---------- sidebar ----------
  const upcoming = $derived(
    events
      .filter((e) => e.start.slice(0, 10) >= todayIso)
      .sort((a, b) => a.start.localeCompare(b.start))
      .slice(0, 5)
  );

  function badge(iso) {
    const d = new Date(iso);
    const months = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
    return { day: d.getDate(), month: months[d.getMonth()] };
  }

  function eventWhen(ev) {
    const d = new Date(ev.start);
    const when = d.toLocaleDateString('es-ES', { weekday: 'short', day: 'numeric', month: 'short' });
    return ev.all_day ? `${when} · todo el día` : `${when} · ${ev.start.slice(11, 16)}`;
  }

  function nextBirthday(member) {
    if (!member.birthday) return null;
    const [, m, d] = member.birthday.split('-').map(Number);
    const now = new Date();
    let next = new Date(now.getFullYear(), m - 1, d);
    if (next < new Date(now.getFullYear(), now.getMonth(), now.getDate())) {
      next = new Date(now.getFullYear() + 1, m - 1, d);
    }
    return {
      days: Math.round(
        (next - new Date(now.getFullYear(), now.getMonth(), now.getDate())) / 86400000
      ),
    };
  }

  const birthdays = $derived(
    members
      .map((m) => ({ m, b: nextBirthday(m) }))
      .filter((x) => x.b)
      .sort((a, b) => a.b.days - b.b.days)
      .slice(0, 3)
  );

  const shopping = $derived(
    lists
      .filter((l) => l.kind === 'shopping')
      .flatMap((l) => l.items.filter((i) => !i.done).map((i) => ({ ...i, list_name: l.name })))
  );

  let monthTotal = $state(null);

  $effect(() => {
    const d = new Date();
    api.get(`/api/budget?year=${d.getFullYear()}&month=${d.getMonth() + 1}`)
      .then((r) => (monthTotal = r.total))
      .catch(() => {});
  });
</script>

<div class="dash">
  <div class="feed-col">
    <div class="hero">
      <h1>
        {new Date().getHours() < 14 ? 'Buenos días' : new Date().getHours() < 21 ? 'Buenas tardes' : 'Buenas noches'},
        {session.member.name.split(' ')[0]} 👋
      </h1>
    </div>

    <!-- Composer -->
    <form class="composer" onsubmit={post}>
      <span class="avatar" style={`background:${session.member.color}`}>
        {initials(session.member.name)}
      </span>
      <input type="text" placeholder="¿En qué estás pensando?" bind:value={draft} maxlength="2000" />
      <button
        type="button"
        class="mic"
        class:recording
        onclick={toggleMic}
        disabled={transcribing}
        title={recording ? 'Parar y transcribir' : 'Dictar por voz'}
      >
        {#if transcribing}⏳{:else if recording}⏹{:else}🎤{/if}
      </button>
      <button class="primary" type="submit" disabled={posting || !draft.trim()}>Publicar</button>
    </form>

    {#if !recording && !transcribing && intent}
      <div class="intent-card">
        <span class="bot">🤖</span>
        <span class="intent-text">{intent.description}</span>
        <div class="intent-actions">
          <button class="primary sm" onclick={runIntent} disabled={intentBusy}>
            {intentBusy ? 'Creando…' : 'Crear'}
          </button>
          <button class="ghost sm" onclick={publishText} disabled={posting}>Solo publicar</button>
        </div>
      </div>
    {/if}

    {#if intentResult}
      <p class="voice-status ok-status">{intentResult}</p>
    {/if}

    {#if recording || transcribing}
      <p class="voice-status">
        {#if recording}
          🎙️ Escuchando… pulsa ⏹ cuando termines de hablar y lo transcribiré aquí para que lo revises
        {:else}
          ⏳ Transcribiendo tu voz… (la primera vez se descarga el modelo de Whisper, puede tardar unos minutos)
        {/if}
      </p>
    {/if}

    <!-- Feed -->
    {#if feed.length === 0}
      <div class="card center">
        <p>Tu familia aún no ha publicado nada. ¡Estrena el muro! 🎉</p>
      </div>
    {/if}

    {#each feed as item (item.id)}
      <article class="card post">
        <div class="head">
          <span class="avatar" style={item.member_avatar ? '' : `background:${item.member_color}`}>
            {#if item.member_avatar}
              <img src={item.member_avatar} alt={item.member_name} />
            {:else}
              {initials(item.member_name)}
            {/if}
          </span>
          <div class="who">
            <strong>{item.member_name}</strong>
            <small>{ago(item.created_at)}</small>
          </div>
          <span class="kind">
            {#if item.type === 'message'}💬{:else if item.type === 'photo'}📸{:else if item.type === 'event'}📅{:else if item.type === 'expense'}💰{/if}
          </span>
        </div>

        <div class="body">
          {#if item.type === 'message'}
            <p class="msg">{item.text}</p>

          {:else if item.type === 'photo'}
            {#if item.caption}<p class="msg">{item.caption}</p>{/if}
            {#if item.is_video}
              <video src={item.url} controls preload="metadata" class="media"></video>
            {:else}
              <img
                src={item.thumb}
                alt={item.caption || 'Foto'}
                class="media"
                loading="lazy"
                onclick={() => (viewer = item.url)}
                role="button"
                tabindex="0"
                onkeydown={(e) => e.key === 'Enter' && (viewer = item.url)}
              />
            {/if}

          {:else if item.type === 'event'}
            <div class="mini-card event">
              📅 <strong>{item.title}</strong>
              <span class="sub">{fmtEventDate(item.start)} · {item.member_name}</span>
            </div>

          {:else if item.type === 'expense'}
            <div class="mini-card expense">
              💰 <strong>{item.title}</strong>
              <span class="sub">
                {money(item.amount)} · {item.category}
                {item.member_name ? ` · pagó ${item.member_name}` : ''}
              </span>
            </div>
          {/if}
        </div>
      </article>
    {/each}
  </div>

  <!-- Sidebar -->
  <aside class="side">
    {#if weekEvents.length || weekAppointments.length || expiring.length}
      <section class="card">
        <header><h2>Esta semana</h2></header>
        {#each weekEvents as ev (ev.id)}
          <div class="row">
            <span class="dot" style={`background:${ev.member_color}`}></span>
            <span class="text">📅 {ev.title}</span>
            <small class="muted">{ev.start.slice(5, 10).replace('-', '/')}</small>
          </div>
        {/each}
        {#each weekAppointments as a (a.id)}
          <div class="row">
            <span class="dot" style={`background:${a.member_color}`}></span>
            <span class="text">🩺 {a.title}</span>
            <small class="muted">{a.at.slice(5, 10).replace('-', '/')}</small>
          </div>
        {/each}
        {#each expiring as h (h.id)}
          <div class="row">
            <span class="text">{h.icon} {h.title} — vence</span>
            <small class="muted">{h.day_expires.slice(5, 10).replace('-', '/')}</small>
          </div>
        {/each}
      </section>
    {/if}

    <section class="card">
      <header>
        <h2>Próximos eventos</h2>
        <button class="link" onclick={() => goto('calendar')}>Calendario →</button>
      </header>
      {#each upcoming as ev (ev.id)}
        <div class="ev-row">
          <span class="date-badge" style={`background:${ev.member_color}`}>
            <b>{badge(ev.start).day}</b>
            <small>{badge(ev.start).month}</small>
          </span>
          <div class="ev-info">
            <strong>{ev.title}</strong>
            <small>{eventWhen(ev)} · {ev.member_name}</small>
          </div>
        </div>
      {:else}
        <p class="empty">Nada programado 🌤️</p>
      {/each}
    </section>

    {#if birthdays.length}
      <section class="card">
        <header><h2>Cumpleaños 🎂</h2></header>
        {#each birthdays as x (x.m.id)}
          <div class="row">
            <span class="dot" style={`background:${x.m.color}`}></span>
            <span class="text">{x.m.name}</span>
            <span class="badge">{x.b.days === 0 ? '¡Hoy!' : x.b.days === 1 ? 'Mañana' : `${x.b.days}d`}</span>
          </div>
        {/each}
      </section>
    {/if}

    <section class="card">
      <header>
        <h2>Últimos artículos de las listas</h2>
        <button class="link" onclick={() => goto('lists')}>Ir a las listas →</button>
      </header>
      {#each shopping.slice(0, 5) as item (item.id)}
        <div class="row">
          <span class="circle"></span>
          <span class="text">{item.text}</span>
        </div>
      {:else}
        <p class="empty">Nada pendiente ✨</p>
      {/each}
      {#if shopping.length > 5}
        <p class="more">…y {shopping.length - 5} más</p>
      {/if}
    </section>

    {#if monthTotal !== null}
      <section class="card">
        <header>
          <h2>Gasto del mes 💰</h2>
          <button class="link" onclick={() => goto('budget')}>Detalles →</button>
        </header>
        <p class="big">{money(monthTotal)}</p>
      </section>
    {/if}
  </aside>
</div>

{#if viewer}
  <div class="lightbox" role="presentation" onclick={(e) => e.target === e.currentTarget && (viewer = null)}>
    <img src={viewer} alt="Foto ampliada" />
    <button class="ghost close" onclick={() => (viewer = null)}>✕</button>
  </div>
{/if}

<style>
  .dash {
    display: grid;
    grid-template-columns: 1fr;
    gap: 1rem;
    max-width: 1000px;
    margin: 0 auto;
  }

  @media (min-width: 900px) {
    .dash {
      grid-template-columns: 1fr 300px;
      align-items: start;
    }
    .side {
      position: sticky;
      top: 70px;
    }
  }

  .feed-col {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    min-width: 0;
  }

  .hero h1 {
    margin: 0 0 0.25rem;
    font-size: 1.4rem;
  }

  .composer {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px;
    box-shadow: var(--shadow);
    padding: 0.75rem;
    display: flex;
    align-items: center;
    gap: 0.6rem;
  }

  .composer input {
    background: var(--bg);
  }

  .voice-status {
    margin: -0.4rem 0 0;
    padding: 0.5rem 0.8rem;
    border-radius: 10px;
    background: rgb(79 106 245 / 0.12);
    border: 1px solid rgb(79 106 245 / 0.35);
    color: var(--text);
    font-size: 0.85rem;
  }

  .ok-status {
    background: rgb(34 197 94 / 0.12);
    border-color: rgb(34 197 94 / 0.4);
  }

  .intent-card {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    padding: 0.6rem 0.8rem;
    border-radius: 12px;
    background: rgb(168 85 247 / 0.10);
    border: 1px solid rgb(168 85 247 / 0.4);
  }

  .bot {
    font-size: 1.2rem;
  }

  .intent-text {
    flex: 1;
    font-size: 0.88rem;
    min-width: 0;
  }

  .intent-actions {
    display: flex;
    gap: 0.35rem;
    flex-shrink: 0;
  }

  .sm {
    padding: 0.35rem 0.65rem;
    font-size: 0.8rem;
  }

  .mic {
    font-size: 1.05rem;
    border-radius: 50%;
    width: 40px;
    height: 40px;
    display: grid;
    place-items: center;
    flex-shrink: 0;
  }

  .mic.recording {
    background: rgb(239 68 68 / 0.9);
    border-color: rgb(239 68 68 / 0.9);
    color: #fff;
    animation: pulse 1.2s infinite;
  }

  @keyframes pulse {
    0%, 100% { box-shadow: 0 0 0 0 rgb(239 68 68 / 0.5); }
    50% { box-shadow: 0 0 0 8px rgb(239 68 68 / 0.15); }
  }

  .avatar {
    width: 38px;
    height: 38px;
    border-radius: 50%;
    display: grid;
    place-items: center;
    color: #fff;
    font-weight: 700;
    flex-shrink: 0;
    overflow: hidden;
  }

  .avatar img {
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
  }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px;
    box-shadow: var(--shadow);
    padding: 1rem 1.1rem;
  }

  .center {
    text-align: center;
    color: var(--muted);
  }

  .post .head {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    margin-bottom: 0.5rem;
  }

  .who {
    display: flex;
    flex-direction: column;
    flex: 1;
    min-width: 0;
  }

  .who small {
    color: var(--muted);
  }

  .kind {
    opacity: 0.6;
  }

  .body {
    min-width: 0;
  }

  .msg {
    margin: 0;
    white-space: pre-wrap;
    word-break: break-word;
  }

  .media {
    width: 100%;
    max-height: 420px;
    object-fit: cover;
    border-radius: 12px;
    margin-top: 0.5rem;
    display: block;
    cursor: zoom-in;
  }

  video.media {
    cursor: default;
  }

  .mini-card {
    background: var(--bg);
    border-radius: 10px;
    padding: 0.55rem 0.75rem;
    display: flex;
    flex-direction: column;
    gap: 0.1rem;
  }

  .mini-card .sub {
    color: var(--muted);
    font-size: 0.82rem;
    text-transform: capitalize;
  }

  .side {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
  }

  .side header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
  }

  .side h2 {
    margin: 0;
    font-size: 0.8rem;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--muted);
  }

  .link {
    border: none;
    background: none;
    color: var(--primary);
    font-size: 0.78rem;
    padding: 0;
    white-space: nowrap;
  }

  .ev-row {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    padding: 0.35rem 0;
    min-width: 0;
  }

  .date-badge {
    width: 42px;
    min-width: 42px;
    height: 42px;
    border-radius: 10px;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    color: #fff;
    line-height: 1;
  }

  .date-badge b {
    font-size: 1.05rem;
  }

  .date-badge small {
    font-size: 0.62rem;
    text-transform: uppercase;
    opacity: 0.9;
  }

  .ev-info {
    display: flex;
    flex-direction: column;
    min-width: 0;
  }

  .ev-info strong {
    font-size: 0.92rem;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .ev-info small {
    color: var(--muted);
    font-size: 0.78rem;
  }

  .circle {
    width: 14px;
    height: 14px;
    border-radius: 50%;
    border: 2px solid var(--muted);
    flex-shrink: 0;
  }

  .row {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    font-size: 0.9rem;
    padding: 0.18rem 0;
    min-width: 0;
  }

  .dot {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    flex-shrink: 0;
  }

  .time {
    color: var(--muted);
    font-size: 0.78rem;
    min-width: 2.4rem;
  }

  .text {
    flex: 1;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .badge {
    background: #fef3c7;
    color: #92400e;
    font-size: 0.72rem;
    font-weight: 600;
    padding: 0.12rem 0.5rem;
    border-radius: 999px;
  }

  .big {
    margin: 0;
    font-size: 1.5rem;
    font-weight: 700;
  }

  .more,
  .empty {
    color: var(--muted);
    font-size: 0.85rem;
    margin: 0.2rem 0 0;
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

  .lightbox img {
    max-width: 100%;
    max-height: 85dvh;
    border-radius: 12px;
  }

  .close {
    position: absolute;
    top: 1rem;
    right: 1rem;
    color: #fff;
    font-size: 1.1rem;
  }
</style>
