<script>
  // Vista de Juegos de mesa (colección, partidas, jugadores y resumen).
  // Prop: members — lista de miembros de la familia (se pasa también a los modales).
  import {
    Trash2,
    Plus,
    Search,
    MapPin,
    Clock,
    Dices,
    Trophy,
    Loader2,
    Upload,
    Pencil,
  } from 'lucide-svelte';
  import { api, money } from '../lib/api.svelte.js';
  import { on } from '../lib/realtime.js';
  import { isTemp, tempId, reconcile, takeById, insertAt, patchById } from '../lib/optimistic.js';
  import { backguard } from '../lib/backguard.js';
  import { detectScoreSheet, getScoreSheet, categoryPoints } from '../lib/scoreSheets.js';
  import GameModal from './GameModal.svelte';
  import GameSessionModal from './GameSessionModal.svelte';

  let { members = [] } = $props();

  const COLLECTIONS = [
    { key: 'owned', label: 'En propiedad' },
    { key: 'other', label: 'No propio' },
    { key: 'wishlist', label: 'Lista de deseos' },
  ];
  const COLLECTION_LABELS = Object.fromEntries(COLLECTIONS.map((c) => [c.key, c.label]));
  const COLLECTION_FILTERS = [
    { key: 'all', label: 'Todos' },
    { key: 'owned', label: 'En propiedad' },
    { key: 'other', label: 'No propios' },
    { key: 'wishlist', label: 'Lista de deseos' },
  ];
  const TABS = [
    { key: 'resumen', label: 'Resumen' },
    { key: 'partidas', label: 'Partidas' },
    { key: 'juegos', label: 'Juegos' },
    { key: 'jugadores', label: 'Jugadores' },
  ];

  const MONTHS = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
  const DAYS = ['dom', 'lun', 'mar', 'mié', 'jue', 'vie', 'sáb'];

  let games = $state([]);
  let players = $state([]);
  let sessions = $state([]);

  let tab = $state('resumen');
  let error = $state('');
  let loading = $state(true);

  let gameModal = $state(null); // null | {} (nuevo) | juego (edición)
  let sessionModal = $state(null); // null | {} (nueva) | partida (editar)

  let search = $state('');
  let collectionFilter = $state('all');
  let csvInput = $state(null);
  let csvBusy = $state(false);
  let csvNotice = $state('');

  let guestModal = $state(false);
  let guestName = $state('');
  let guestError = $state('');
  let guestBusy = $state(false);

  // ---------- Fechas y formatos ----------

  function parseDate(value) {
    if (!value) return null;
    if (typeof value === 'string') {
      const m = value.match(/^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?/);
      if (m) return new Date(+m[1], +m[2] - 1, +m[3], +(m[4] ?? 0), +(m[5] ?? 0));
    }
    const d = new Date(value);
    return Number.isNaN(d.getTime()) ? null : d;
  }

  function formatShortDate(value) {
    const d = parseDate(value);
    if (!d) return '—';
    return `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`;
  }

  function formatDateTime(value) {
    const d = parseDate(value);
    if (!d) return 'Sin fecha';
    const hh = String(d.getHours()).padStart(2, '0');
    const mm = String(d.getMinutes()).padStart(2, '0');
    return `${DAYS[d.getDay()]}, ${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()} · ${hh}:${mm}`;
  }

  function formatDurationTotal(total) {
    const mins = Math.round(Number(total) || 0);
    if (mins <= 0) return '—';
    const h = Math.floor(mins / 60);
    const m = mins % 60;
    if (h > 0) return m > 0 ? `${h}h ${m}m` : `${h}h`;
    return `${m} min`;
  }

  function formatScore(score) {
    if (score == null || score === '') return '—';
    const n = Number(score);
    if (Number.isNaN(n)) return String(score);
    const rounded = Math.round(n * 100) / 100;
    return String(rounded).replace('.', ',');
  }

  function initial(name) {
    const s = String(name ?? '').trim();
    return s ? s.slice(0, 1).toUpperCase() : '?';
  }

  function playersLabel(g) {
    const min = Number(g.min_players) || 0;
    const max = Number(g.max_players) || 0;
    if (!min && !max) return '';
    if (min && max) {
      if (min === max) return `${min} ${min === 1 ? 'jugador' : 'jugadores'}`;
      return `${min}–${max} jugadores`;
    }
    if (max) return `Hasta ${max} jugadores`;
    return `Desde ${min} jugadores`;
  }

  function countLabel(n) {
    const num = Number(n) || 0;
    return `${num} ${num === 1 ? 'partida' : 'partidas'}`;
  }

  function scoreSummary(s) {
    return (s.players ?? [])
      .map((p) => `${p.name} ${formatScore(p.score)}`)
      .join(' · ');
  }

  function sessionHasSheet(s) {
    if (!s) return false;
    if (s.sheet) return true;
    return (s.players ?? []).some((p) => {
      const d = p.details;
      if (!d) return false;
      if (d.instant_win) return true;
      const cats = d.categories;
      if (!cats || typeof cats !== 'object') return false;
      return Object.values(cats).some((v) => {
        const raw = String(v ?? '').trim();
        if (raw === '') return false;
        const n = Number(raw.replace(',', '.'));
        return Number.isFinite(n) && n !== 0;
      });
    });
  }

  function sessionSheet(s) {
    if (s?.sheet) return getScoreSheet(s.sheet);
    const game = games.find((g) => g.id === s?.game_id);
    return detectScoreSheet(game);
  }

  function sessionSheetName(s) {
    const game = games.find((g) => g.id === s?.game_id);
    return (
      getScoreSheet(s?.sheet)?.name ??
      getScoreSheet(detectScoreSheet(game)?.id)?.name ??
      s?.sheet ??
      sessionSheet(s)?.name ??
      ''
    );
  }

  function playerSheetRows(p, sheet) {
    const cats = p?.details?.categories ?? {};
    const rows = [];
    if (sheet?.categories?.length) {
      for (const cat of sheet.categories) {
        const raw = cats[cat.key];
        if (raw === undefined || raw === null || String(raw).trim() === '') continue;
        const n = Number(String(raw).replace(',', '.'));
        if (!Number.isFinite(n) || n === 0) continue;
        rows.push({
          key: cat.key,
          label: cat.label,
          color: cat.color || '',
          points: categoryPoints(cat, raw),
        });
      }
    } else {
      for (const [key, raw] of Object.entries(cats)) {
        if (raw === undefined || raw === null || String(raw).trim() === '') continue;
        const n = Number(String(raw).replace(',', '.'));
        if (!Number.isFinite(n) || n === 0) continue;
        rows.push({ key, label: key, color: '', points: n });
      }
    }
    return rows;
  }

  function instantWinLabel(sheet, key) {
    if (!key) return '';
    return sheet?.instantWins?.find((w) => w.key === key)?.label ?? key;
  }

  // ---------- Carga y tiempo real ----------

  function sessionTime(s) {
    const d = parseDate(s?.played_at);
    return d ? d.getTime() : 0;
  }

  function sortSessions(list) {
    return [...list].sort((a, b) => {
      const diff = sessionTime(b) - sessionTime(a);
      if (diff !== 0) return diff;
      return (Number(b.id) || 0) - (Number(a.id) || 0);
    });
  }

  function sortPlayers(list) {
    return [...list].sort((a, b) => {
      const ma = a.is_member || a.member_id ? 1 : 0;
      const mb = b.is_member || b.member_id ? 1 : 0;
      if (ma !== mb) return mb - ma;
      return String(a.name ?? '').localeCompare(String(b.name ?? ''), 'es');
    });
  }

  // Conserva las filas optimistas pendientes mientras llega la recarga del WS.
  function mergeById(current, fresh) {
    if (!Array.isArray(fresh)) return current;
    const temps = current.filter((x) => isTemp(x.id));
    return [...fresh, ...temps];
  }

  async function load() {
    try {
      const [g, p, s] = await Promise.all([
        api.get('/api/games'),
        api.get('/api/games/players'),
        api.get('/api/games/sessions'),
      ]);
      games = mergeById(games, Array.isArray(g) ? g : []);
      players = sortPlayers(mergeById(players, Array.isArray(p) ? p : []));
      sessions = sortSessions(mergeById(sessions, Array.isArray(s) ? s : []));
    } catch (err) {
      error = err.message;
    } finally {
      loading = false;
    }
  }

  $effect(() => {
    load();
    const off = on('*', (m) => {
      if (m.type.startsWith('game.')) load();
    });
    return off;
  });

  // ---------- Importar colección CSV de BoardGameGeek ----------

  async function importCsv(e) {
    const file = e.currentTarget.files?.[0];
    e.currentTarget.value = '';
    if (!file || csvBusy) return;
    error = '';
    csvNotice = '';
    csvBusy = true;
    try {
      const form = new FormData();
      form.append('file', file);
      const res = await api.postForm('/api/games/import-csv', form);
      if (res?.queued) {
        csvNotice = 'Importación guardada en cola; se completará al recuperar la conexión.';
      } else {
        const added = Number(res?.added) || 0;
        const skipped = Number(res?.skipped) || 0;
        csvNotice =
          `${added} ${added === 1 ? 'juego importado' : 'juegos importados'}` +
          (skipped ? ` · ${skipped} omitidos porque ya estaban` : '');
        await load();
      }
      setTimeout(() => (csvNotice = ''), 6000);
    } catch (err) {
      error = err.message;
    } finally {
      csvBusy = false;
    }
  }

  // ---------- Derivados ----------

  const ownedCount = $derived(games.filter((g) => (g.collection ?? 'owned') === 'owned').length);
  const ownedGames = $derived(games.filter((g) => (g.collection ?? 'owned') === 'owned'));
  const collectionNewValue = $derived(
    ownedGames.reduce((sum, g) => sum + (Number(g.new_value) || 0), 0)
  );
  const collectionCost = $derived(
    ownedGames.reduce((sum, g) => sum + (Number(g.cost) || 0), 0)
  );
  const totalMinutes = $derived(
    sessions.reduce((sum, s) => sum + (Number(s.duration_minutes) || 0), 0)
  );
  const totalTimeLabel = $derived(formatDurationTotal(totalMinutes));

  const gameStats = $derived.by(() => {
    const map = new Map();
    for (const s of sessions) {
      const prev = map.get(s.game_id) ?? { count: 0, last: null };
      const next = { count: prev.count + 1, last: prev.last };
      if (s.played_at) {
        if (!next.last || sessionTime({ played_at: s.played_at }) > sessionTime({ played_at: next.last })) {
          next.last = s.played_at;
        }
      }
      map.set(s.game_id, next);
    }
    return map;
  });

  function statsFor(g) {
    const st = gameStats.get(g.id);
    if (st) return st;
    return { count: g.sessions_count ?? 0, last: g.last_played ?? null };
  }

  const topGames = $derived.by(() =>
    games
      .map((g) => ({ game: g, stats: statsFor(g) }))
      .filter((x) => x.stats.count > 0)
      .sort(
        (a, b) =>
          b.stats.count - a.stats.count ||
          String(a.game.title ?? '').localeCompare(String(b.game.title ?? ''), 'es')
      )
      .slice(0, 5)
  );

  const topPlayers = $derived.by(() =>
    players
      .filter((p) => (Number(p.wins) || 0) > 0)
      .sort(
        (a, b) =>
          (Number(b.wins) || 0) - (Number(a.wins) || 0) ||
          (Number(b.plays) || 0) - (Number(a.plays) || 0)
      )
      .slice(0, 5)
  );

  function computeGameRecord(game) {
    const gameSessions = sessions.filter((s) => s.game_id === game.id);
    let best = null;
    let worst = null;
    let sum = 0;
    let count = 0;
    const bestNames = new Set();
    const winCounts = new Map();
    for (const s of gameSessions) {
      for (const p of s.players ?? []) {
        const sc = Number(p.score);
        if (Number.isFinite(sc)) {
          sum += sc;
          count += 1;
          if (best === null || sc > best) {
            best = sc;
            bestNames.clear();
            bestNames.add(p.name);
          } else if (sc === best) {
            bestNames.add(p.name);
          }
          if (worst === null || sc < worst) worst = sc;
        }
        if (p.won) {
          const name = p.name || 'Jugador';
          winCounts.set(name, (winCounts.get(name) ?? 0) + 1);
        }
      }
    }
    let topWinner = null;
    for (const [name, wins] of winCounts) {
      if (!topWinner || wins > topWinner.wins) topWinner = { name, wins };
    }
    return {
      sessions: gameSessions.length,
      best: count ? best : null,
      bestNames: [...bestNames],
      worst: count ? worst : null,
      average: count ? sum / count : null,
      topWinner,
    };
  }

  const gameRecords = $derived.by(() => {
    const map = new Map();
    for (const g of games) map.set(g.id, computeGameRecord(g));
    return map;
  });

  const filteredGames = $derived.by(() => {
    const q = search.trim().toLowerCase();
    return games
      .filter((g) => collectionFilter === 'all' || (g.collection ?? 'owned') === collectionFilter)
      .filter((g) => !q || String(g.title ?? '').toLowerCase().includes(q))
      .sort((a, b) => String(a.title ?? '').localeCompare(String(b.title ?? ''), 'es'));
  });

  // ---------- Juegos: crear / editar / borrar (optimista) ----------

  async function createGame(payload, photo) {
    error = '';
    const temp = tempId('game');
    const optimistic = {
      id: temp,
      collection: 'owned',
      collection_label: COLLECTION_LABELS[payload.collection] ?? 'En propiedad',
      notes: '',
      min_players: 0,
      max_players: 0,
      playing_time: 0,
      year: null,
      image: null,
      thumbnail: null,
      sessions_count: 0,
      last_played: null,
      ...payload,
    };
    games = [optimistic, ...games];
    try {
      let saved = await api.post('/api/games', payload);
      if (photo) {
        try {
          const form = new FormData();
          form.append('file', photo);
          const up = await api.postForm(`/api/games/${saved.id}/image`, form);
          if (!up?.queued) saved = up;
        } catch (e) {
          error = e.message;
        }
      }
      reconcile(games, temp, saved);
      gameModal = null;
      return saved;
    } catch (err) {
      takeById(games, temp);
      error = err.message;
      throw err;
    }
  }

  async function updateGame(id, patch, photo) {
    if (isTemp(id)) {
      const err = new Error('Espera un momento: guardando el juego…');
      error = err.message;
      throw err;
    }
    error = '';
    const optimisticPatch = { ...patch };
    if (patch.collection !== undefined) {
      optimisticPatch.collection_label = COLLECTION_LABELS[patch.collection] ?? patch.collection;
    }
    const before = patchById(games, id, optimisticPatch);
    try {
      let saved = await api.patch(`/api/games/${id}`, patch);
      if (photo) {
        try {
          const form = new FormData();
          form.append('file', photo);
          const up = await api.postForm(`/api/games/${id}/image`, form);
          if (!up?.queued) saved = up;
        } catch (e) {
          error = e.message;
        }
      }
      const i = games.findIndex((g) => g.id === id);
      if (i !== -1) games[i] = { ...games[i], ...saved };
      gameModal = null;
      return saved;
    } catch (err) {
      if (before) patchById(games, id, before);
      error = err.message;
      throw err;
    }
  }

  async function deleteGame(game) {
    if (!confirm(`¿Eliminar "${game.title}"? Se borrarán también sus partidas.`)) return false;
    if (isTemp(game.id)) {
      error = 'Espera un momento: guardando el juego…';
      return false;
    }
    error = '';
    const gone = takeById(games, game.id);
    const removedSessions = sessions.filter((s) => s.game_id === game.id);
    sessions = sessions.filter((s) => s.game_id !== game.id);
    gameModal = null;
    try {
      await api.del(`/api/games/${game.id}`);
      return true;
    } catch (err) {
      error = err.message;
      if (gone) insertAt(games, gone.index, gone.value);
      sessions = sortSessions([...sessions, ...removedSessions]);
      return false;
    }
  }

  // ---------- Partidas: crear / borrar (optimista) ----------

  function buildOptimisticSession(payload, game) {
    const temp = tempId('session');
    const rule = payload.winner_rule === 'lowest' ? 'lowest' : 'highest';
    const sheet = payload.sheet ?? '';
    const optPlayers = payload.players.map((p) => {
      const gp = players.find((x) => x.id === p.player_id);
      return {
        player_id: p.player_id,
        name: gp?.name ?? 'Jugador',
        member_id: gp?.member_id ?? null,
        member_color: gp?.member_color ?? null,
        member_avatar: gp?.member_avatar ?? null,
        score: Number(p.score) || 0,
        details: p.details ?? {},
        won: false,
      };
    });
    const instantWinners = optPlayers.filter((p) => p.details?.instant_win);
    if (instantWinners.length) {
      for (const p of optPlayers) p.won = Boolean(p.details?.instant_win);
    } else {
      const scores = optPlayers.map((p) => p.score);
      const target = scores.length
        ? rule === 'lowest'
          ? Math.min(...scores)
          : Math.max(...scores)
        : null;
      for (const p of optPlayers) p.won = target != null && p.score === target;
    }
    return {
      id: temp,
      game_id: payload.game_id,
      game_title: game?.title ?? '',
      game_image: game?.thumbnail || game?.image || null,
      played_at: payload.played_at,
      location: payload.location ?? '',
      duration_minutes: payload.duration_minutes ?? 0,
      notes: payload.notes ?? '',
      image: null,
      winner_rule: rule,
      sheet,
      players: optPlayers,
      winners: optPlayers.filter((p) => p.won).map((p) => p.name),
    };
  }

  async function createSession(payload, photo) {
    error = '';
    const game = games.find((g) => g.id === payload.game_id);
    const optimistic = buildOptimisticSession(payload, game);
    const temp = optimistic.id;
    sessions = [optimistic, ...sessions];
    try {
      let saved = await api.post('/api/games/sessions', payload);
      if (photo) {
        try {
          const form = new FormData();
          form.append('file', photo);
          const up = await api.postForm(`/api/games/sessions/${saved.id}/image`, form);
          if (!up?.queued) saved = up;
        } catch (e) {
          error = e.message;
        }
      }
      reconcile(sessions, temp, saved);
      sessions = sortSessions(sessions);
      sessionModal = null;
      return saved;
    } catch (err) {
      takeById(sessions, temp);
      error = err.message;
      throw err;
    }
  }

  async function updateSession(id, payload, photo) {
    if (isTemp(id)) {
      const err = new Error('Espera un momento: guardando la partida…');
      error = err.message;
      throw err;
    }
    error = '';
    const before = sessions.find((s) => s.id === id) ?? null;
    const game = games.find((g) => g.id === payload.game_id);
    const optimisticBase = buildOptimisticSession(payload, game);
    const optimistic = {
      ...optimisticBase,
      id,
      image: before?.image ?? null,
    };
    const i = sessions.findIndex((s) => s.id === id);
    if (i !== -1) sessions[i] = { ...sessions[i], ...optimistic };
    else sessions = sortSessions([optimistic, ...sessions]);
    sessionModal = null;
    try {
      let saved = await api.patch(`/api/games/sessions/${id}`, payload);
      if (photo) {
        try {
          const form = new FormData();
          form.append('file', photo);
          const up = await api.postForm(`/api/games/sessions/${id}/image`, form);
          if (!up?.queued) saved = up;
        } catch (e) {
          error = e.message;
        }
      }
      const j = sessions.findIndex((s) => s.id === id);
      if (j !== -1) sessions[j] = saved;
      else sessions = sortSessions([saved, ...sessions]);
      sessions = sortSessions(sessions);
      return saved;
    } catch (err) {
      error = err.message;
      if (before) {
        const j = sessions.findIndex((s) => s.id === id);
        if (j !== -1) sessions[j] = before;
        else sessions = sortSessions([before, ...sessions]);
      } else {
        sessions = sessions.filter((s) => s.id !== id);
      }
      throw err;
    }
  }

  async function deleteSession(s) {
    if (!confirm('¿Eliminar esta partida?')) return;
    if (isTemp(s.id)) {
      error = 'Espera un momento: guardando la partida…';
      return;
    }
    error = '';
    const gone = takeById(sessions, s.id);
    try {
      await api.del(`/api/games/sessions/${s.id}`);
    } catch (err) {
      error = err.message;
      if (gone) insertAt(sessions, gone.index, gone.value);
    }
  }

  // ---------- Invitados ----------

  function openGuestModal() {
    guestName = '';
    guestError = '';
    guestModal = true;
  }

  async function saveGuest(e) {
    e?.preventDefault();
    if (guestBusy) return;
    const name = guestName.trim();
    if (!name) {
      guestError = 'Escribe el nombre del invitado.';
      return;
    }
    guestError = '';
    guestBusy = true;
    const temp = tempId('player');
    const optimistic = {
      id: temp,
      member_id: null,
      name,
      member_color: null,
      member_avatar: null,
      is_member: false,
      plays: 0,
      wins: 0,
      last_played: null,
    };
    players = [...players, optimistic];
    try {
      const saved = await api.post('/api/games/players', { name });
      reconcile(players, temp, saved);
      players = sortPlayers(players);
      guestModal = false;
    } catch (err) {
      takeById(players, temp);
      guestError = err.message;
    } finally {
      guestBusy = false;
    }
  }

  function handleSessionPlayerCreated(p) {
    if (!p || p.id == null) return;
    if (players.some((x) => x.id === p.id)) return;
    players = sortPlayers([...players, p]);
  }
</script>

<div class="games">
  <header class="head">
    <h2>Juegos</h2>
    <span class="spacer"></span>
    <div class="head-actions">
      <button type="button" class="primary" onclick={() => (sessionModal = {})}>+ Partida</button>
      <button type="button" onclick={() => (gameModal = {})}>+ Juego</button>
    </div>
  </header>

  <nav class="tabs" aria-label="Secciones de juegos">
    {#each TABS as t (t.key)}
      <button
        type="button"
        class:active={tab === t.key}
        aria-pressed={tab === t.key}
        onclick={() => (tab = t.key)}
      >
        {t.label}
      </button>
    {/each}
  </nav>

  {#if error}
    <p class="error" role="alert">{error}</p>
  {/if}

  {#if tab === 'resumen'}
    <section class="stats-grid" aria-label="Estadísticas">
      <div class="card stat">
        <span class="stat-label">Partidas</span>
        <strong class="stat-value">{sessions.length}</strong>
      </div>
      <div class="card stat">
        <span class="stat-label">Juegos</span>
        <strong class="stat-value">{ownedCount} <span class="stat-sub">/ {games.length}</span></strong>
        <span class="stat-hint">en propiedad / total</span>
      </div>
      <div class="card stat">
        <span class="stat-label">Jugadores</span>
        <strong class="stat-value">{players.length}</strong>
      </div>
      <div class="card stat">
        <span class="stat-label">Tiempo registrado</span>
        <strong class="stat-value">{totalTimeLabel}</strong>
      </div>
      <div class="card stat">
        <span class="stat-label">¿Cuánto cuesta mi colección?</span>
        <strong class="stat-value">{money(collectionNewValue)}</strong>
        <span class="stat-hint">
          {ownedCount} en propiedad · valor nuevo{collectionCost > 0 ? ` · costó ${money(collectionCost)}` : ''}
        </span>
      </div>
    </section>

    {#if loading && !games.length && !players.length && !sessions.length}
      <p class="loading"><Loader2 class="spin" size={15} strokeWidth={1.5} /> Cargando…</p>
    {/if}

    <section class="panel-grid">
      <div class="card panel">
        <h3>Última partida</h3>
        {#if sessions.length}
          {@const last = sessions[0]}
          <div class="last-game">
            <strong>{last.game_title || 'Juego'}</strong>
            <span class="muted last-date">{formatDateTime(last.played_at)}</span>
            {#if last.winners?.length}
              <span class="win-text inline">
                <Trophy size={14} strokeWidth={1.5} /> {last.winners.join(', ')}
              </span>
            {/if}
          </div>
        {:else}
          <p class="empty">Aún no hay partidas registradas.</p>
        {/if}
      </div>

      <div class="card panel">
        <h3>Últimas partidas</h3>
        {#if sessions.length}
          <ul class="mini-list">
            {#each sessions.slice(0, 5) as s (s.id)}
              <li>
                <div class="mini-main">
                  <strong>{s.game_title || 'Juego'}</strong>
                  <span class="muted mini-date">{formatShortDate(s.played_at)}</span>
                </div>
                <div class="mini-sub">
                  {#if s.winners?.length}
                    <span class="win-text">{s.winners.join(', ')}</span>
                  {/if}
                  {#if s.players?.length}
                    <span class="muted">{scoreSummary(s)}</span>
                  {/if}
                </div>
              </li>
            {/each}
          </ul>
        {:else}
          <p class="empty">Sin partidas todavía.</p>
        {/if}
      </div>

      <div class="card panel">
        <h3>Juegos más jugados</h3>
        {#if topGames.length}
          <ol class="rank-list">
            {#each topGames as { game, stats } (game.id)}
              <li>
                <span class="rank-name">{game.title}</span>
                <span class="muted rank-meta">{countLabel(stats.count)}</span>
              </li>
            {/each}
          </ol>
        {:else}
          <p class="empty">Aún no hay juegos jugados.</p>
        {/if}
      </div>

      <div class="card panel">
        <h3>Ranking de jugadores</h3>
        {#if topPlayers.length}
          <ol class="rank-list">
            {#each topPlayers as p (p.id)}
              <li>
                <span class="rank-name">{p.name}</span>
                <span class="muted rank-meta">
                  {p.wins ?? 0} {Number(p.wins) === 1 ? 'victoria' : 'victorias'} · {p.plays ?? 0} {Number(p.plays) === 1 ? 'partida' : 'partidas'}
                </span>
              </li>
            {/each}
          </ol>
        {:else}
          <p class="empty">Aún no hay victorias registradas.</p>
        {/if}
      </div>
    </section>
  {:else if tab === 'partidas'}
    <div class="list-head">
      <span class="muted">{countLabel(sessions.length)}</span>
      <span class="spacer"></span>
      <button type="button" class="primary" onclick={() => (sessionModal = {})}>+ Partida</button>
    </div>

    {#if sessions.length}
      <div class="session-list">
        {#each sessions as s (s.id)}
          {@const winnerCount = s.winners?.length ?? 0}
          <article class="card session-card">
            <header class="session-head">
              {#if s.game_image}
                <img class="session-thumb" src={s.game_image} alt="" />
              {:else}
                <span class="session-thumb placeholder" aria-hidden="true">
                  <Dices size={20} strokeWidth={1.5} />
                </span>
              {/if}
              <div class="session-title">
                <strong>{s.game_title || 'Juego'}</strong>
                <span class="muted session-date">{formatDateTime(s.played_at)}</span>
                {#if s.location || s.duration_minutes > 0}
                  <div class="meta">
                    {#if s.location}
                      <span><MapPin size={13} strokeWidth={1.5} /> {s.location}</span>
                    {/if}
                    {#if s.duration_minutes > 0}
                      <span><Clock size={13} strokeWidth={1.5} /> {s.duration_minutes} min</span>
                    {/if}
                  </div>
                {/if}
              </div>
              {#if winnerCount > 0}
                <span class="badge-win" class:tie={winnerCount > 1}>
                  {winnerCount > 1 ? 'Empate' : 'Ganador'}
                </span>
              {/if}
              <button
                type="button"
                class="ghost icon-btn"
                aria-label="Editar partida"
                title="Editar partida"
                onclick={() => (sessionModal = s)}
              >
                <Pencil size={15} strokeWidth={1.5} />
              </button>
              <button
                type="button"
                class="ghost icon-btn danger"
                aria-label="Borrar partida"
                title="Borrar partida"
                onclick={() => deleteSession(s)}
              >
                <Trash2 size={16} strokeWidth={1.5} />
              </button>
            </header>

            {#if s.players?.length}
              <ul class="scores">
                {#each s.players as p (p.player_id)}
                  <li class:won={p.won}>
                    {#if p.member_avatar}
                      <img class="avatar sm" src={p.member_avatar} alt="" />
                    {:else}
                      <span class="avatar sm" style={`background:${p.member_color || 'var(--muted)'}`}>
                        {initial(p.name)}
                      </span>
                    {/if}
                    <span class="score-name">{p.name}</span>
                    <span class="score-value">{formatScore(p.score)}</span>
                  </li>
                {/each}
              </ul>
            {/if}

            {#if sessionHasSheet(s)}
              <details class="sheet-box">
                <summary>Hoja de puntos · {sessionSheetName(s) || 'Personalizada'}</summary>
                <div class="sheet-body">
                  {#each s.players ?? [] as p (p.player_id)}
                    {#if playerSheetRows(p, sessionSheet(s)).length || p.details?.instant_win}
                      <div class="sheet-player">
                        <div class="sheet-player-head">
                          <strong>{p.name}</strong>
                          <span class="muted sheet-player-total">{formatScore(p.score)} pts</span>
                        </div>
                        {#if p.details?.instant_win}
                          <span class="instant-badge">
                            {instantWinLabel(sessionSheet(s), p.details.instant_win)}
                          </span>
                        {/if}
                        {#if playerSheetRows(p, sessionSheet(s)).length}
                          <ul class="sheet-rows">
                            {#each playerSheetRows(p, sessionSheet(s)) as r (r.key)}
                              <li>
                                <span class="sheet-row-label">
                                  {#if r.color}
                                    <span class="cat-dot" style={`background:${r.color}`}></span>
                                  {/if}
                                  {r.label}
                                </span>
                                <span class="sheet-row-pts">{formatScore(r.points)}</span>
                              </li>
                            {/each}
                          </ul>
                        {/if}
                      </div>
                    {/if}
                  {/each}
                </div>
              </details>
            {/if}

            {#if s.notes}
              <p class="notes">{s.notes}</p>
            {/if}

            {#if s.image}
              <img class="session-photo" src={s.image} alt="Foto de la partida" />
            {/if}
          </article>
        {/each}
      </div>
    {:else}
      <div class="empty-block card">
        <p class="empty">Aún no hay partidas. Empieza con «+ Partida».</p>
        <button type="button" class="primary" onclick={() => (sessionModal = {})}>+ Partida</button>
      </div>
    {/if}
  {:else if tab === 'juegos'}
    <div class="games-bar">
      <label class="search-box">
        <Search size={15} strokeWidth={1.5} aria-hidden="true" />
        <input
          type="search"
          placeholder="Buscar juego…"
          aria-label="Buscar juego por título"
          bind:value={search}
        />
      </label>
      <button type="button" class="primary" onclick={() => (gameModal = {})}>+ Juego</button>
    </div>

    <div class="csv-import">
      <button
        type="button"
        class="ghost csv-btn"
        onclick={() => csvInput?.click()}
        disabled={csvBusy}
      >
        <Upload size={14} strokeWidth={1.5} />
        {csvBusy ? 'Importando CSV…' : 'Importar CSV de BGG'}
      </button>
      <span class="hint">
        Descarga tu colección en CSV desde BoardGameGeek con tu sesión iniciada y súbela aquí (no necesita token).
      </span>
      <input
        type="file"
        accept=".csv,text/csv"
        hidden
        bind:this={csvInput}
        onchange={importCsv}
      />
    </div>
    {#if csvNotice}
      <p class="ok-note" role="status">{csvNotice}</p>
    {/if}

    <div class="chips" role="group" aria-label="Filtrar por colección">
      {#each COLLECTION_FILTERS as f (f.key)}
        <button
          type="button"
          class:active={collectionFilter === f.key}
          aria-pressed={collectionFilter === f.key}
          onclick={() => (collectionFilter = f.key)}
        >
          {f.label}
        </button>
      {/each}
    </div>

    {#if filteredGames.length}
      <div class="game-grid">
        {#each filteredGames as g (g.id)}
          {@const st = statsFor(g)}
          {@const rec = gameRecords.get(g.id)}
          <article class="card game-card">
            <button type="button" class="game-open" onclick={() => (gameModal = g)}>
              <div class="cover">
                {#if g.thumbnail || g.image}
                  <img src={g.thumbnail || g.image} alt={`Portada de ${g.title}`} loading="lazy" />
                {:else}
                  <span class="cover-empty" aria-hidden="true"><Dices size={26} strokeWidth={1.5} /></span>
                {/if}
              </div>
              <div class="game-body">
                <strong class="game-title">{g.title}</strong>
                {#if g.year || playersLabel(g)}
                  <span class="muted game-meta">
                    {[g.year, playersLabel(g)].filter(Boolean).join(' · ')}
                  </span>
                {/if}
                {#if g.playing_time > 0}
                  <span class="muted game-meta">{g.playing_time} min</span>
                {/if}
                {#if g.cost != null || g.new_value != null}
                  <span class="muted game-meta game-price">
                    {#if g.cost != null}Costó {money(g.cost)}{/if}
                    {#if g.cost != null && g.new_value != null} · {/if}
                    {#if g.new_value != null}Nuevo {money(g.new_value)}{/if}
                  </span>
                {/if}
                <span class="chip-collection">
                  {g.collection_label || COLLECTION_LABELS[g.collection] || 'En propiedad'}
                </span>
                <span class="muted game-stats">
                  {#if st.last}
                    Última partida: {formatShortDate(st.last)}<br />
                  {/if}
                  {countLabel(st.count)}
                  {#if rec?.best != null}
                    <br />Récord: {formatScore(rec.best)} pts{rec.bestNames.length ? ` · ${rec.bestNames.join(', ')}` : ''}
                  {/if}
                </span>
              </div>
            </button>
            <button
              type="button"
              class="ghost icon-btn danger game-del"
              aria-label={`Eliminar ${g.title}`}
              title="Eliminar juego"
              onclick={() => deleteGame(g)}
            >
              <Trash2 size={15} strokeWidth={1.5} />
            </button>
          </article>
        {/each}
      </div>
    {:else if games.length === 0}
      <div class="empty-block card">
        <p class="empty">Aún no hay juegos en la colección. Añade uno con «+ Juego».</p>
        <button type="button" class="primary" onclick={() => (gameModal = {})}>+ Juego</button>
      </div>
    {:else}
      <p class="empty">No hay juegos que coincidan con el filtro.</p>
    {/if}
  {:else if tab === 'jugadores'}
    <div class="list-head">
      <span class="muted">
        {players.length} {players.length === 1 ? 'jugador' : 'jugadores'}
      </span>
      <span class="spacer"></span>
      <button type="button" class="primary" onclick={openGuestModal}>+ Invitado</button>
    </div>

    {#if players.length}
      <div class="player-list">
        {#each players as p (p.id)}
          <article class="card player-row">
            {#if p.member_avatar}
              <img class="avatar" src={p.member_avatar} alt="" />
            {:else}
              <span
                class="avatar"
                style={`background:${p.member_color || 'var(--muted)'}`}
                aria-hidden="true"
              >
                {initial(p.name)}
              </span>
            {/if}
            <div class="player-info">
              <div class="player-name">
                <strong>{p.name}</strong>
                {#if !p.is_member && !p.member_id}
                  <span class="chip-guest">Invitado</span>
                {/if}
              </div>
              <span class="muted">
                {p.plays ?? 0} {Number(p.plays) === 1 ? 'partida' : 'partidas'} · {p.wins ?? 0} {Number(p.wins) === 1 ? 'victoria' : 'victorias'}
              </span>
              {#if p.last_played}
                <span class="muted">Última: {formatShortDate(p.last_played)}</span>
              {/if}
            </div>
          </article>
        {/each}
      </div>
    {:else}
      <div class="empty-block card">
        <p class="empty">Aún no hay jugadores. Añade un invitado con «+ Invitado».</p>
        <button type="button" class="primary" onclick={openGuestModal}>+ Invitado</button>
      </div>
    {/if}
  {/if}
</div>

{#if gameModal}
  <GameModal
    game={gameModal?.id ? gameModal : null}
    stats={gameModal?.id ? gameRecords.get(gameModal.id) ?? null : null}
    onclose={() => (gameModal = null)}
    oncreated={createGame}
    onupdated={updateGame}
    ondelete={deleteGame}
  />
{/if}

{#if sessionModal}
  <GameSessionModal
    {games}
    {players}
    {members}
    session={sessionModal?.id ? sessionModal : null}
    onclose={() => (sessionModal = null)}
    oncreated={createSession}
    onupdated={updateSession}
    onplayercreated={handleSessionPlayerCreated}
  />
{/if}

{#if guestModal}
  <!-- unslop-anything-ignore clickable-div -->
  <div
    class="overlay"
    use:backguard={() => (guestModal = false)}
    role="dialog"
    aria-modal="true"
    tabindex="-1"
    onclick={(e) => e.target === e.currentTarget && (guestModal = false)}
    onkeydown={(e) => e.key === 'Escape' && (guestModal = false)}
  >
    <form class="modal" onsubmit={saveGuest}>
      <h3>Nuevo invitado</h3>
      <p class="muted modal-hint">
        Añade a alguien que juega contigo pero no forma parte de la familia.
      </p>
      <input
        type="text"
        placeholder="Nombre del invitado"
        aria-label="Nombre del invitado"
        bind:value={guestName}
        disabled={guestBusy}
      />
      {#if guestError}
        <p class="error" role="alert">{guestError}</p>
      {/if}
      <div class="modal-actions">
        <span class="spacer"></span>
        <button type="button" onclick={() => (guestModal = false)} disabled={guestBusy}>Cancelar</button>
        <button type="submit" class="primary" disabled={guestBusy}>
          {guestBusy ? 'Añadiendo…' : 'Añadir invitado'}
        </button>
      </div>
    </form>
  </div>
{/if}

<style>
  .games {
    display: flex;
    flex-direction: column;
    gap: 0.85rem;
    max-width: 1000px;
    min-width: 0;
  }

  .head {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    flex-wrap: wrap;
  }

  .head h2 {
    margin: 0;
    font-size: 1.15rem;
  }

  .spacer {
    flex: 1;
  }

  .head-actions {
    display: flex;
    gap: 0.4rem;
    flex-wrap: wrap;
  }

  .tabs {
    display: flex;
    gap: 0.35rem;
    flex-wrap: wrap;
    border-bottom: 1px solid var(--border);
    padding-bottom: 0.5rem;
  }

  .tabs button {
    border-radius: 999px;
    padding: 0.35rem 0.8rem;
    background: transparent;
    border-color: transparent;
    color: var(--muted);
    font-size: 0.88rem;
  }

  .tabs button:hover {
    background: var(--surface-2);
    border-color: transparent;
    color: var(--text);
  }

  .tabs button.active {
    background: var(--primary-soft);
    border-color: var(--primary);
    color: var(--primary);
    font-weight: 500;
  }

  .loading {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    margin: 0;
    font-size: 0.85rem;
    color: var(--muted);
  }

  .stats-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
    gap: 0.6rem;
  }

  .stat {
    padding: 0.75rem 0.9rem;
    display: flex;
    flex-direction: column;
    gap: 0.1rem;
    min-width: 0;
  }

  .stat-label {
    font-size: 0.78rem;
    color: var(--muted);
  }

  .stat-value {
    font-size: 1.35rem;
    font-weight: 600;
    line-height: 1.2;
    font-variant-numeric: tabular-nums;
  }

  .stat-sub {
    font-size: 0.9rem;
    font-weight: 400;
    color: var(--muted);
  }

  .stat-hint {
    font-size: 0.7rem;
    color: var(--muted);
  }

  .panel-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(260px, 100%), 1fr));
    gap: 0.7rem;
    align-items: start;
  }

  .panel {
    padding: 0.85rem 1rem;
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
    min-width: 0;
  }

  .panel h3 {
    margin: 0;
    font-size: 0.92rem;
  }

  .last-game {
    display: flex;
    flex-direction: column;
    gap: 0.15rem;
    min-width: 0;
  }

  .last-game strong {
    overflow-wrap: anywhere;
  }

  .last-date {
    font-size: 0.8rem;
  }

  .win-text {
    color: var(--primary);
    font-weight: 500;
  }

  .win-text.inline {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    font-size: 0.85rem;
  }

  .mini-list,
  .rank-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
  }

  .mini-list li {
    display: flex;
    flex-direction: column;
    gap: 0.1rem;
    padding-bottom: 0.4rem;
    border-bottom: 1px solid var(--border);
    min-width: 0;
  }

  .mini-list li:last-child {
    border-bottom: none;
    padding-bottom: 0;
  }

  .mini-main {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 0.5rem;
    min-width: 0;
  }

  .mini-main strong {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    min-width: 0;
    font-size: 0.9rem;
  }

  .mini-date {
    font-size: 0.75rem;
    flex-shrink: 0;
  }

  .mini-sub {
    display: flex;
    flex-wrap: wrap;
    gap: 0.1rem 0.6rem;
    font-size: 0.78rem;
    min-width: 0;
  }

  .rank-list {
    counter-reset: rank;
  }

  .rank-list li {
    display: flex;
    align-items: baseline;
    gap: 0.4rem;
    min-width: 0;
  }

  .rank-list li::before {
    counter-increment: rank;
    content: counter(rank) '.';
    color: var(--muted);
    font-size: 0.78rem;
    width: 1.05rem;
    flex-shrink: 0;
  }

  .rank-name {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-size: 0.88rem;
  }

  .rank-meta {
    font-size: 0.78rem;
    flex-shrink: 0;
    white-space: nowrap;
  }

  .list-head {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    flex-wrap: wrap;
  }

  .session-list {
    display: flex;
    flex-direction: column;
    gap: 0.65rem;
  }

  .session-card {
    padding: 0.8rem 0.9rem;
    display: flex;
    flex-direction: column;
    gap: 0.55rem;
    min-width: 0;
  }

  .session-head {
    display: flex;
    align-items: flex-start;
    gap: 0.55rem;
    min-width: 0;
  }

  .session-thumb {
    width: 44px;
    height: 44px;
    border-radius: 8px;
    object-fit: cover;
    border: 1px solid var(--border);
    flex-shrink: 0;
  }

  .session-thumb.placeholder {
    display: grid;
    place-items: center;
    background: var(--surface-2);
    color: var(--muted);
  }

  .session-title {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 0.1rem;
  }

  .session-title strong {
    font-size: 0.98rem;
    overflow-wrap: anywhere;
  }

  .session-date {
    font-size: 0.78rem;
  }

  .meta {
    display: flex;
    flex-wrap: wrap;
    gap: 0.15rem 0.6rem;
    font-size: 0.78rem;
    color: var(--muted);
  }

  .meta span {
    display: inline-flex;
    align-items: center;
    gap: 0.2rem;
  }

  .badge-win {
    font-size: 0.68rem;
    font-weight: 600;
    padding: 0.15rem 0.5rem;
    border-radius: 999px;
    background: var(--primary-soft);
    color: var(--primary);
    white-space: nowrap;
    flex-shrink: 0;
  }

  .badge-win.tie {
    background: var(--surface-2);
    color: var(--text);
    border: 1px solid var(--border);
  }

  .icon-btn {
    padding: 0.35rem;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    border-radius: 8px;
    flex-shrink: 0;
  }

  .scores {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
  }

  .scores li {
    display: flex;
    align-items: center;
    gap: 0.45rem;
    padding: 0.3rem 0.45rem;
    border-radius: 8px;
    font-size: 0.88rem;
    border: 1px solid transparent;
    min-width: 0;
  }

  .scores li.won {
    background: var(--primary-soft);
    border-color: var(--primary);
  }

  .score-name {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .scores li.won .score-name {
    font-weight: 600;
  }

  .score-value {
    font-variant-numeric: tabular-nums;
    font-weight: 600;
    flex-shrink: 0;
  }

  .avatar {
    width: 34px;
    height: 34px;
    border-radius: 50%;
    object-fit: cover;
    flex-shrink: 0;
    display: grid;
    place-items: center;
    color: #fff;
    font-weight: 600;
    font-size: 0.82rem;
    overflow: hidden;
    background: var(--muted);
  }

  .avatar.sm {
    width: 26px;
    height: 26px;
    font-size: 0.7rem;
  }

  .notes {
    margin: 0;
    font-size: 0.85rem;
    color: var(--muted);
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }

  .sheet-box {
    border: 1px solid var(--border);
    border-radius: var(--radius);
    background: var(--bg);
    padding: 0.4rem 0.6rem;
    min-width: 0;
  }

  .sheet-box summary {
    cursor: pointer;
    font-size: 0.82rem;
    font-weight: 500;
    color: var(--text);
    overflow-wrap: anywhere;
  }

  .sheet-body {
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
    margin-top: 0.5rem;
    min-width: 0;
  }

  .sheet-player {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    padding-top: 0.45rem;
    border-top: 1px solid var(--border);
    min-width: 0;
  }

  .sheet-player-head {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 0.5rem;
    min-width: 0;
  }

  .sheet-player-head strong {
    font-size: 0.85rem;
    overflow-wrap: anywhere;
    min-width: 0;
  }

  .sheet-player-total {
    font-size: 0.78rem;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
    flex-shrink: 0;
  }

  .instant-badge {
    align-self: flex-start;
    font-size: 0.68rem;
    font-weight: 600;
    padding: 0.15rem 0.5rem;
    border-radius: 999px;
    background: var(--primary-soft);
    color: var(--primary);
    overflow-wrap: anywhere;
  }

  .sheet-rows {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 0.18rem;
  }

  .sheet-rows li {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 0.5rem;
    font-size: 0.78rem;
    min-width: 0;
  }

  .sheet-row-label {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    color: var(--muted);
    min-width: 0;
    overflow-wrap: anywhere;
  }

  .sheet-row-pts {
    font-weight: 600;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
    flex-shrink: 0;
  }

  .cat-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    flex-shrink: 0;
    display: inline-block;
  }

  .session-photo {
    width: 100%;
    max-height: 260px;
    object-fit: cover;
    border-radius: var(--radius);
    border: 1px solid var(--border);
    display: block;
  }

  .empty-block {
    padding: 1.2rem;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 0.6rem;
    text-align: center;
  }

  .empty {
    color: var(--muted);
    margin: 0;
    font-size: 0.88rem;
  }

  .games-bar {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    flex-wrap: wrap;
  }

  .csv-import {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    flex-wrap: wrap;
  }

  .csv-btn {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    font-size: 0.8rem;
    padding: 0.35rem 0.6rem;
  }

  .csv-import .hint {
    font-size: 0.74rem;
    color: var(--muted);
    flex: 1 1 180px;
    min-width: 0;
    line-height: 1.35;
  }

  .ok-note {
    margin: 0;
    color: #22c55e;
    font-size: 0.84rem;
  }

  .search-box {
    flex: 1;
    min-width: 150px;
    display: flex;
    align-items: center;
    gap: 0.4rem;
    background: var(--bg);
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
    padding: 0 0.6rem;
    color: var(--muted);
  }

  .search-box:focus-within {
    border-color: var(--primary);
    box-shadow: 0 0 0 3px var(--primary-soft);
  }

  .search-box input {
    border: none;
    background: transparent;
    padding: 8px 0;
    flex: 1;
    min-width: 0;
  }

  .search-box input:focus-visible {
    border-color: transparent;
    box-shadow: none;
  }

  .chips {
    display: flex;
    gap: 0.35rem;
    flex-wrap: wrap;
  }

  .chips button {
    border-radius: 999px;
    padding: 0.3rem 0.75rem;
    font-size: 0.82rem;
    background: var(--surface);
    color: var(--muted);
  }

  .chips button.active {
    background: var(--primary);
    border-color: var(--primary);
    color: var(--on-primary);
    font-weight: 600;
  }

  .game-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
    gap: 0.65rem;
  }

  .game-card {
    position: relative;
    overflow: hidden;
    display: flex;
    min-width: 0;
  }

  .game-open {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    align-items: stretch;
    text-align: left;
    background: transparent;
    border: none;
    padding: 0;
    border-radius: var(--radius);
  }

  .game-open:hover {
    background: transparent;
    border-color: transparent;
  }

  .cover {
    aspect-ratio: 3 / 4;
    background: var(--surface-2);
    display: grid;
    place-items: center;
    overflow: hidden;
    border-bottom: 1px solid var(--border);
  }

  .cover img {
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
  }

  .cover-empty {
    color: var(--muted);
  }

  .game-body {
    padding: 0.55rem 0.65rem 0.7rem;
    display: flex;
    flex-direction: column;
    gap: 0.18rem;
    min-width: 0;
  }

  .game-title {
    font-size: 0.88rem;
    line-height: 1.25;
    display: -webkit-box;
    line-clamp: 2;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
    overflow-wrap: anywhere;
  }

  .game-meta {
    font-size: 0.75rem;
  }

  .chip-collection {
    align-self: flex-start;
    margin-top: 0.2rem;
    font-size: 0.68rem;
    padding: 0.12rem 0.45rem;
    border-radius: 999px;
    background: var(--surface-2);
    color: var(--muted);
    border: 1px solid var(--border);
  }

  .game-stats {
    font-size: 0.72rem;
    line-height: 1.3;
    margin-top: 0.1rem;
  }

  .game-del {
    position: absolute;
    top: 0.35rem;
    right: 0.35rem;
    background: rgb(0 0 0 / 0.55);
    color: #fff;
    border: none;
  }

  .game-del:hover {
    background: rgb(0 0 0 / 0.75);
    color: #fff;
  }

  .player-list {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(min(250px, 100%), 1fr));
    gap: 0.55rem;
  }

  .player-row {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    padding: 0.65rem 0.8rem;
    min-width: 0;
  }

  .player-info {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 0.08rem;
    font-size: 0.8rem;
  }

  .player-name {
    display: flex;
    align-items: center;
    gap: 0.4rem;
    flex-wrap: wrap;
    font-size: 0.9rem;
  }

  .player-name strong {
    overflow-wrap: anywhere;
  }

  .chip-guest {
    font-size: 0.66rem;
    padding: 0.08rem 0.4rem;
    border-radius: 999px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    color: var(--muted);
  }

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
    width: min(380px, 100%);
    max-height: 90dvh;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 0.7rem;
  }

  .modal h3 {
    margin: 0;
  }

  .modal-hint {
    margin: 0;
    font-size: 0.85rem;
  }

  .modal-actions {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    flex-wrap: wrap;
  }
</style>
