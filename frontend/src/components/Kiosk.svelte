<script>
  import { api, session, settings, money } from '../lib/api.svelte.js';
  import { on } from '../lib/realtime.js';
  import Icon from './Icon.svelte';

  let { onexit } = $props();

  const MODE_KEY = 'fw_kiosk_mode';
  const MODES = [
    { id: 'cocina', label: 'Cocina', icon: 'utensils', hint: 'El día, las comidas y la lista de la compra' },
    { id: 'recibidor', label: 'Recibidor', icon: 'house', hint: 'Agenda, vencimientos y cumpleaños' },
    { id: 'dormitorio', label: 'Dormitorio', icon: 'moon', hint: 'Reloj grande y el día de mañana' },
    { id: 'salud', label: 'Salud', icon: 'heart-pulse', hint: 'Citas, seguimientos, pendientes y botiquín' },
    { id: 'finanzas', label: 'Finanzas', icon: 'wallet', hint: 'Resumen del mes, presupuesto y deudas' },
    { id: 'puntos', label: 'Puntos', icon: 'trending-up', hint: 'Clasificación familiar y retos activos' },
  ];
  const MEAL_LABELS = { breakfast: 'Desayuno', lunch: 'Comida', dinner: 'Cena' };

  function initialMode() {
    try {
      const saved = localStorage.getItem(MODE_KEY);
      if (MODES.some((m) => m.id === saved)) return saved;
    } catch {
      /* sin almacenamiento local */
    }
    return 'cocina';
  }

  function localIso(d) {
    const pad = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  }

  function shiftIso(iso, days) {
    const [y, m, d] = iso.split('-').map(Number);
    const date = new Date(y, m - 1, d);
    date.setDate(date.getDate() + days);
    return localIso(date);
  }

  function fmtShort(iso) {
    if (!iso) return '';
    return `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;
  }

  let mode = $state(initialMode());
  let now = $state(new Date());
  let todayIso = $state(localIso(new Date()));
  let loading = $state(false);
  let loadSeq = 0;

  // --- datos por modo ---
  let members = $state([]);
  let eventsToday = $state([]);
  let eventsTomorrow = $state([]);
  let mealsToday = $state([]);
  let mealsTomorrow = $state([]);
  let shopping = $state([]);
  let homeItems = $state([]);
  let maintenanceItems = $state([]);
  let debtsData = $state({ debts: [] });
  let appointments = $state([]);
  let followups = $state([]);
  let pendingMedical = $state([]);
  let firstAid = $state([]);
  let financeData = $state(null);
  let pointsData = $state(null);
  let challengesData = $state({ challenges: [] });

  const currentMode = $derived(MODES.find((m) => m.id === mode) ?? MODES[0]);

  const clock = $derived(
    now.toLocaleTimeString('es-ES', { hour: '2-digit', minute: '2-digit' })
  );
  const dateLabel = $derived(
    now.toLocaleDateString('es-ES', {
      weekday: 'long',
      day: 'numeric',
      month: 'long',
    })
  );
  const monthLabel = $derived(
    now.toLocaleDateString('es-ES', { month: 'long', year: 'numeric' })
  );

  function sortEvents(rows) {
    return [...rows].sort((a, b) => a.start.localeCompare(b.start));
  }

  const tomorrowIso = $derived(shiftIso(todayIso, 1));

  function dayLabel(iso) {
    if (iso === todayIso) return 'Hoy';
    if (iso === tomorrowIso) return 'Mañana';
    return fmtShort(iso);
  }

  function birthdayInfo(member) {
    if (!member.birthday) return null;
    const parts = member.birthday.split('-').map(Number);
    const bm = parts[1];
    const bd = parts[2];
    if (!bm || !bd) return null;
    const [ty, tm, td] = todayIso.split('-').map(Number);
    let year = ty;
    if (bm < tm || (bm === tm && bd < td)) year += 1;
    const next = `${year}-${String(bm).padStart(2, '0')}-${String(bd).padStart(2, '0')}`;
    const base = new Date(ty, tm - 1, td);
    const target = new Date(year, bm - 1, bd);
    const days = Math.round((target.getTime() - base.getTime()) / 86400000);
    return { day: next, days };
  }

  const upcomingBirthdays = $derived(
    members
      .map((m) => ({ ...m, ...(birthdayInfo(m) ?? {}) }))
      .filter((m) => m.day && m.days <= 30)
      .sort((a, b) => a.days - b.days || String(a.name).localeCompare(String(b.name)))
  );
  const birthdaysToday = $derived(upcomingBirthdays.filter((m) => m.days === 0));

  const vencimientos = $derived.by(() => {
    const limit = shiftIso(todayIso, 14);
    const out = [];
    for (const item of homeItems) {
      if (item.day_expires && item.day_expires <= limit) {
        out.push({
          day: item.day_expires,
          title: item.title,
          meta: item.category_label || 'Hogar',
          overdue: item.day_expires < todayIso,
        });
      }
    }
    for (const item of maintenanceItems) {
      if (item.next_due && item.next_due <= limit) {
        out.push({
          day: item.next_due,
          title: item.title,
          meta: 'Mantenimiento',
          overdue: item.next_due < todayIso,
        });
      }
    }
    for (const debt of debtsData.debts ?? []) {
      if (!debt.settled && debt.due_date && debt.due_date <= limit) {
        out.push({
          day: debt.due_date,
          title: debt.description || debt.kind_label || 'Deuda',
          meta: `Deuda · ${money(debt.remaining ?? debt.amount)}`,
          overdue: debt.due_date < todayIso,
        });
      }
    }
    return out
      .sort((a, b) => a.day.localeCompare(b.day) || a.title.localeCompare(b.title))
      .slice(0, 12);
  });

  const upcomingAppointments = $derived(
    appointments
      .filter((a) => (a.status === 'scheduled' || a.status === 'rescheduled') && a.at && a.at.slice(0, 10) >= todayIso)
      .sort((a, b) => a.at.localeCompare(b.at))
      .slice(0, 8)
  );
  const upcomingFollowups = $derived(
    followups
      .filter((f) => (f.status === 'pending' || f.status === 'rescheduled') && f.next_date && f.next_date >= todayIso)
      .sort((a, b) => a.next_date.localeCompare(b.next_date))
      .slice(0, 8)
  );
  const openPending = $derived(
    pendingMedical.filter((p) => !p.done).slice(0, 8)
  );
  const expiringFirstAid = $derived.by(() => {
    const limit = shiftIso(todayIso, 60);
    return firstAid
      .filter((f) => f.expires_at && f.expires_at <= limit)
      .sort((a, b) => a.expires_at.localeCompare(b.expires_at))
      .slice(0, 8);
  });

  const budgetRows = $derived.by(() => {
    const fin = financeData ?? {};
    const limits = new Map((fin.limits ?? []).map((l) => [l.category, Number(l.limit) || 0]));
    const names = new Set([
      ...Object.keys(fin.by_category ?? {}),
      ...(fin.limits ?? []).map((l) => l.category),
    ]);
    return [...names]
      .map((name) => {
        const spent = Number(fin.by_category?.[name] ?? 0);
        const hasLimit = limits.has(name) && limits.get(name) > 0;
        const limit = hasLimit ? limits.get(name) : null;
        return {
          name,
          spent,
          limit,
          pct: limit ? Math.min(100, Math.round((spent / limit) * 100)) : 0,
          over: limit ? spent > limit : false,
        };
      })
      .filter((row) => row.spent > 0 || row.limit)
      .sort((a, b) => b.spent - a.spent)
      .slice(0, 8);
  });

  const pendingDebts = $derived(
    (debtsData.debts ?? [])
      .filter((d) => !d.settled)
      .sort((a, b) => {
        if (a.due_date && b.due_date) return a.due_date.localeCompare(b.due_date);
        if (a.due_date) return -1;
        if (b.due_date) return 1;
        return (b.remaining ?? 0) - (a.remaining ?? 0);
      })
      .slice(0, 8)
  );

  const ranking = $derived(
    [...(pointsData?.members ?? [])].sort((a, b) => (b.total ?? 0) - (a.total ?? 0))
  );
  const activeChallenges = $derived(
    (challengesData.challenges ?? []).filter((c) => c.active && c.status !== 'ended')
  );

  async function load() {
    const seq = ++loadSeq;
    const today = todayIso;
    const tomorrow = shiftIso(today, 1);
    loading = true;
    try {
      if (mode === 'cocina') {
        const [ev, meals, lists, mems] = await Promise.all([
          api.get(`/api/events?start=${today}&end=${today}`),
          api.get(`/api/plan?start=${today}&end=${today}`),
          api.get('/api/lists'),
          api.get('/api/auth/members'),
        ]);
        if (seq !== loadSeq) return;
        eventsToday = sortEvents(ev);
        mealsToday = meals;
        members = mems;
        shopping = lists
          .filter((l) => l && l.kind === 'shopping')
          .flatMap((l) =>
            (l.items ?? [])
              .filter((i) => !i.done && !i.deleted_at)
              .map((i) => ({ ...i, list_name: l.name }))
          );
      } else if (mode === 'recibidor') {
        const [ev, home, maint, debts, mems] = await Promise.all([
          api.get(`/api/events?start=${today}&end=${tomorrow}`),
          api.get('/api/home'),
          api.get('/api/maintenance'),
          api.get('/api/debts'),
          api.get('/api/auth/members'),
        ]);
        if (seq !== loadSeq) return;
        const all = sortEvents(ev);
        eventsToday = all.filter((e) => e.start.slice(0, 10) === today);
        eventsTomorrow = all.filter((e) => e.start.slice(0, 10) === tomorrow);
        homeItems = home;
        maintenanceItems = maint;
        debtsData = debts;
        members = mems;
      } else if (mode === 'dormitorio') {
        const [ev, meals, mems] = await Promise.all([
          api.get(`/api/events?start=${tomorrow}&end=${tomorrow}`),
          api.get(`/api/plan?start=${tomorrow}&end=${tomorrow}`),
          api.get('/api/auth/members'),
        ]);
        if (seq !== loadSeq) return;
        eventsTomorrow = sortEvents(ev);
        mealsTomorrow = meals;
        members = mems;
      } else if (mode === 'salud') {
        const [appts, fups, pend, aid] = await Promise.all([
          api.get('/api/medical/appointments'),
          api.get('/api/medical/followups'),
          api.get('/api/medical/pending'),
          api.get('/api/medical/firstaid'),
        ]);
        if (seq !== loadSeq) return;
        appointments = appts;
        followups = fups;
        pendingMedical = pend;
        firstAid = aid;
      } else if (mode === 'finanzas') {
        const year = Number(today.slice(0, 4));
        const month = Number(today.slice(5, 7));
        const [fin, debts] = await Promise.all([
          api.get(`/api/finance/summary?year=${year}&month=${month}`),
          api.get('/api/debts'),
        ]);
        if (seq !== loadSeq) return;
        financeData = fin;
        debtsData = debts;
      } else if (mode === 'puntos') {
        const [pts, chs] = await Promise.all([
          api.get('/api/points/summary'),
          api.get('/api/challenges'),
        ]);
        if (seq !== loadSeq) return;
        pointsData = pts;
        challengesData = chs;
      }
    } catch {
      /* 401 y errores de red ya se avisan globalmente */
    } finally {
      if (seq === loadSeq) loading = false;
    }
  }

  let reloadTimer = null;
  function scheduleLoad() {
    clearTimeout(reloadTimer);
    reloadTimer = setTimeout(() => load(), 280);
  }

  function setMode(id) {
    if (id === mode) return;
    mode = id;
    try {
      localStorage.setItem(MODE_KEY, id);
    } catch {
      /* sin almacenamiento local */
    }
  }

  async function toggle(item) {
    const at = shopping.findIndex((x) => x.id === item.id);
    if (at === -1) return;
    const [gone] = shopping.splice(at, 1);
    try {
      await api.patch(`/api/lists/items/${item.id}`, { done: true });
    } catch {
      shopping.splice(at, 0, gone);
    }
  }

  // Mantener la pantalla encendida mientras está el modo kiosco.
  let wakeLock = null;
  let wakePending = false;
  async function requestWakeLock() {
    if (wakePending || (wakeLock && !wakeLock.released)) return;
    if (typeof document === 'undefined' || document.visibilityState !== 'visible') return;
    if (typeof navigator === 'undefined' || !('wakeLock' in navigator)) return;
    wakePending = true;
    try {
      const lock = await navigator.wakeLock.request('screen');
      wakeLock = lock;
      lock?.addEventListener?.('release', () => {
        if (wakeLock === lock) wakeLock = null;
      });
    } catch {
      wakeLock = null;
    } finally {
      wakePending = false;
    }
  }
  function releaseWakeLock() {
    const lock = wakeLock;
    wakeLock = null;
    try {
      lock?.release?.();
    } catch {
      /* ya liberado */
    }
  }
  function onVisibility() {
    if (document.visibilityState === 'visible') requestWakeLock();
  }

  // Recarga al cambiar de modo.
  $effect(() => {
    mode;
    load();
  });

  // Reloj, día natural, avisos en tiempo real y pantalla encendida.
  $effect(() => {
    const off = on('*', scheduleLoad);
    const tick = setInterval(() => {
      now = new Date();
      const iso = localIso(now);
      if (iso !== todayIso) {
        todayIso = iso;
        load();
      }
    }, 1000);
    requestWakeLock();
    document.addEventListener('visibilitychange', onVisibility);
    return () => {
      off();
      clearInterval(tick);
      clearTimeout(reloadTimer);
      document.removeEventListener('visibilitychange', onVisibility);
      releaseWakeLock();
    };
  });

  function eventTime(ev) {
    return ev.all_day ? 'Todo el día' : (ev.start ?? '').slice(11, 16);
  }
</script>

<div class="kiosk" class:bedroom={mode === 'dormitorio'}>
  <header>
    <div class="brand">
      <h1>{settings.family_name}</h1>
      <p class="date">{dateLabel}</p>
    </div>
    <div class="right">
      <span class="clock">{clock}</span>
      <button
        class="exit"
        onclick={onexit}
        title="Salir del modo kiosco"
        aria-label="Salir del modo kiosco"
      >
        <Icon name="x" size={18} />
      </button>
    </div>
  </header>

  <nav class="modes" aria-label="Modo del kiosco">
    {#each MODES as m (m.id)}
      <button
        class="mode-chip"
        class:active={mode === m.id}
        onclick={() => setMode(m.id)}
        aria-pressed={mode === m.id}
        title={m.hint}
      >
        <Icon name={m.icon} size={15} />
        <span>{m.label}</span>
      </button>
    {/each}
  </nav>

  {#if mode === 'cocina'}
    <div class="cols cols-3">
      <section class="panel">
        <h2><Icon name="calendar" size={18} /> Hoy</h2>
        {#each eventsToday as ev (ev.id)}
          <div class="ev">
            <span class="dot" style={`background:${ev.member_color || 'var(--muted)'}`}></span>
            <span class="time">{eventTime(ev)}</span>
            <span class="title">{ev.title}</span>
          </div>
        {:else}
          <p class="empty">Día tranquilo</p>
        {/each}
        {#if birthdaysToday.length}
          <div class="callout">
            <Icon name="cake" size={16} /> Hoy cumple años
            {birthdaysToday.map((b) => b.name).join(', ')}
          </div>
        {/if}
      </section>

      <section class="panel">
        <h2><Icon name="utensils" size={18} /> Comidas</h2>
        {#each mealsToday as entry (entry.id)}
          <div class="meal">
            <span class="slot">{MEAL_LABELS[entry.slot] ?? entry.slot}</span>
            <span class="title">{entry.label || entry.recipe_title || entry.note}</span>
          </div>
        {:else}
          <p class="empty">Sin planificar</p>
        {/each}
      </section>

      <section class="panel">
        <h2><Icon name="shopping-cart" size={18} /> Compras</h2>
        {#each shopping.slice(0, 12) as item (item.id)}
          <button class="item" onclick={() => toggle(item)} title="Marcar como comprado">
            <span class="circle"></span>
            <span class="title">{item.text}</span>
            {#if item.list_name}<span class="tag">{item.list_name}</span>{/if}
          </button>
        {:else}
          <p class="empty">Nada pendiente</p>
        {/each}
        {#if shopping.length > 12}
          <p class="empty">y {shopping.length - 12} más</p>
        {/if}
      </section>
    </div>
  {:else if mode === 'recibidor'}
    <div class="cols cols-3">
      <section class="panel span-2">
        <h2><Icon name="calendar" size={18} /> Agenda</h2>
        <div class="agenda-split">
          <div>
            <h3>Hoy</h3>
            {#each eventsToday as ev (ev.id)}
              <div class="ev">
                <span class="dot" style={`background:${ev.member_color || 'var(--muted)'}`}></span>
                <span class="time">{eventTime(ev)}</span>
                <span class="title">{ev.title}</span>
              </div>
            {:else}
              <p class="empty">Día tranquilo</p>
            {/each}
          </div>
          <div>
            <h3>Mañana</h3>
            {#each eventsTomorrow as ev (ev.id)}
              <div class="ev">
                <span class="dot" style={`background:${ev.member_color || 'var(--muted)'}`}></span>
                <span class="time">{eventTime(ev)}</span>
                <span class="title">{ev.title}</span>
              </div>
            {:else}
              <p class="empty">Sin eventos</p>
            {/each}
          </div>
        </div>
      </section>

      <section class="panel">
        <h2><Icon name="bell" size={18} /> Vencimientos</h2>
        {#each vencimientos as row (row.meta + row.day + row.title)}
          <div class="row" class:overdue={row.overdue}>
            <span class="day-chip" class:overdue={row.overdue}>{dayLabel(row.day)}</span>
            <span class="grow">
              <span class="title">{row.title}</span>
              <small class="meta">{row.meta}</small>
            </span>
          </div>
        {:else}
          <p class="empty">Sin vencimientos próximos</p>
        {/each}
      </section>

      <section class="panel">
        <h2><Icon name="cake" size={18} /> Cumpleaños</h2>
        {#each upcomingBirthdays.slice(0, 8) as b (b.id)}
          <div class="row">
            <span class="dot" style={`background:${b.color || 'var(--muted)'}`}></span>
            <span class="grow"><span class="title">{b.name}</span></span>
            <span class="day-chip" class:today={b.days === 0}>
              {b.days === 0 ? 'Hoy' : b.days === 1 ? 'Mañana' : fmtShort(b.day)}
            </span>
          </div>
        {:else}
          <p class="empty">Sin cumpleaños próximos</p>
        {/each}
      </section>
    </div>
  {:else if mode === 'dormitorio'}
    <div class="bedroom-hero">
      <div class="hero-time">{clock}</div>
      <div class="hero-date">{dateLabel}</div>
    </div>
    <div class="cols cols-2">
      <section class="panel">
        <h2><Icon name="calendar" size={18} /> Mañana</h2>
        {#each eventsTomorrow as ev (ev.id)}
          <div class="ev">
            <span class="dot" style={`background:${ev.member_color || 'var(--muted)'}`}></span>
            <span class="time">{eventTime(ev)}</span>
            <span class="title">{ev.title}</span>
          </div>
        {:else}
          <p class="empty">Sin eventos</p>
        {/each}
      </section>

      <section class="panel">
        <h2><Icon name="utensils" size={18} /> Comidas de mañana</h2>
        {#each mealsTomorrow as entry (entry.id)}
          <div class="meal">
            <span class="slot">{MEAL_LABELS[entry.slot] ?? entry.slot}</span>
            <span class="title">{entry.label || entry.recipe_title || entry.note}</span>
          </div>
        {:else}
          <p class="empty">Sin planificar</p>
        {/each}
      </section>

      <section class="panel wide">
        <h2><Icon name="cake" size={18} /> Cumpleaños</h2>
        {#each upcomingBirthdays.slice(0, 6) as b (b.id)}
          <div class="row">
            <span class="dot" style={`background:${b.color || 'var(--muted)'}`}></span>
            <span class="grow"><span class="title">{b.name}</span></span>
            <span class="day-chip" class:today={b.days === 0}>
              {b.days === 0 ? 'Hoy' : b.days === 1 ? 'Mañana' : fmtShort(b.day)}
            </span>
          </div>
        {:else}
          <p class="empty">Sin cumpleaños próximos</p>
        {/each}
      </section>
    </div>
  {:else if mode === 'salud'}
    <div class="cols cols-2">
      <section class="panel">
        <h2><Icon name="stethoscope" size={18} /> Próximas citas</h2>
        {#each upcomingAppointments as a (a.id)}
          <div class="row">
            <span class="day-chip">{fmtShort(a.at.slice(0, 10))}</span>
            <span class="grow">
              <span class="title">{a.title}</span>
              <small class="meta">
                {a.member_name}{a.at ? ` · ${a.at.slice(11, 16)}` : ''}{a.place ? ` · ${a.place}` : ''}
              </small>
            </span>
          </div>
        {:else}
          <p class="empty">Sin citas programadas</p>
        {/each}
      </section>

      <section class="panel">
        <h2><Icon name="notebook-pen" size={18} /> Seguimientos</h2>
        {#each upcomingFollowups as f (f.id)}
          <div class="row">
            <span class="day-chip">{fmtShort(f.next_date)}</span>
            <span class="grow">
              <span class="title">{f.title}</span>
              <small class="meta">{f.member_name} · {f.kind_label}</small>
            </span>
          </div>
        {:else}
          <p class="empty">Sin seguimientos próximos</p>
        {/each}
      </section>

      <section class="panel">
        <h2><Icon name="clipboard" size={18} /> Pendientes médicos</h2>
        {#each openPending as p (p.id)}
          <div class="row">
            <span class="tag">{p.kind_label}</span>
            <span class="grow">
              <span class="title">{p.title}</span>
              <small class="meta">{p.member_name}</small>
            </span>
          </div>
        {:else}
          <p class="empty">Nada pendiente</p>
        {/each}
      </section>

      <section class="panel">
        <h2><Icon name="pill" size={18} /> Botiquín por caducar</h2>
        {#each expiringFirstAid as f (f.id)}
          <div class="row" class:overdue={f.expires_at < todayIso}>
            <span class="day-chip" class:overdue={f.expires_at < todayIso}>{fmtShort(f.expires_at)}</span>
            <span class="grow">
              <span class="title">{f.name}</span>
              <small class="meta">{f.category_label}{f.location ? ` · ${f.location}` : ''}</small>
            </span>
          </div>
        {:else}
          <p class="empty">Sin caducidades próximas</p>
        {/each}
      </section>
    </div>
  {:else if mode === 'finanzas'}
    <div class="cols cols-3">
      <section class="panel">
        <h2><Icon name="wallet" size={18} /> Resumen de {monthLabel}</h2>
        <div class="stat-grid">
          <div class="stat">
            <span class="stat-label">Ingresos</span>
            <strong>{money(financeData?.income ?? 0)}</strong>
          </div>
          <div class="stat">
            <span class="stat-label">Gastos</span>
            <strong>{money(financeData?.expense ?? 0)}</strong>
          </div>
          <div class="stat">
            <span class="stat-label">Balance</span>
            <strong class:neg={(financeData?.balance ?? 0) < 0}>
              {money(financeData?.balance ?? 0)}
            </strong>
          </div>
        </div>
      </section>

      <section class="panel">
        <h2><Icon name="receipt" size={18} /> Por categoría</h2>
        {#each budgetRows as row (row.name)}
          <div class="bar-row">
            <div class="bar-head">
              <span class="title">{row.name}</span>
              <span class="amount">
                {money(row.spent)}{#if row.limit}<small class="meta"> / {money(row.limit)}</small>{/if}
              </span>
            </div>
            {#if row.limit}
              <div class="bar" class:over={row.over}>
                <span style={`width:${row.pct}%`}></span>
              </div>
            {/if}
          </div>
        {:else}
          <p class="empty">Sin gastos este mes</p>
        {/each}
      </section>

      <section class="panel">
        <h2><Icon name="hand-coins" size={18} /> Deudas pendientes</h2>
        {#each pendingDebts as d (d.id)}
          <div class="row" class:overdue={d.due_date && d.due_date < todayIso}>
            <span class="grow">
              <span class="title">{d.description || d.kind_label}</span>
              <small class="meta">
                {d.debtor_name}{d.lender_name ? ` → ${d.lender_name}` : ''}{d.due_date ? ` · vence ${fmtShort(d.due_date)}` : ''}
              </small>
            </span>
            <strong class="amount">{money(d.remaining ?? d.amount)}</strong>
          </div>
        {:else}
          <p class="empty">Sin deudas pendientes</p>
        {/each}
      </section>
    </div>
  {:else if mode === 'puntos'}
    <div class="cols cols-2">
      <section class="panel">
        <h2><Icon name="users" size={18} /> Clasificación familiar</h2>
        {#each ranking as m (m.member_id)}
          <div class="row">
            <span class="dot" style={`background:${m.color || 'var(--muted)'}`}></span>
            <span class="grow">
              <span class="title">{m.name}</span>
              <small class="meta">
                {m.month >= 0 ? '+' : ''}{m.month} este mes · semana {m.week >= 0 ? '+' : ''}{m.week}
              </small>
            </span>
            <strong class="pts">{m.total} pts</strong>
          </div>
        {:else}
          <p class="empty">Sin miembros</p>
        {/each}
      </section>

      <section class="panel">
        <h2><Icon name="target" size={18} /> Retos activos</h2>
        {#each activeChallenges as c (c.id)}
          <div class="challenge">
            <div class="bar-head">
              <span class="title">{c.title}</span>
              <span class="amount">+{c.reward_points} pts</span>
            </div>
            <div class="bar">
              <span style={`width:${c.percent ?? 0}%`}></span>
            </div>
            <div class="bar-foot">
              <small class="meta">{c.progress_capped ?? c.progress ?? 0} / {c.target} · {c.metric_label}</small>
              <small class="meta">{c.completed ? 'Superado' : c.days_left === 0 ? 'Último día' : `Quedan ${c.days_left} días`}</small>
            </div>
          </div>
        {:else}
          <p class="empty">Sin retos activos</p>
        {/each}
      </section>
    </div>
  {/if}

  <footer>
    Sesión de {session.member?.name ?? ''} · modo {currentMode.label}{#if loading} · actualizando…{/if}
  </footer>
</div>

<style>
  .kiosk {
    position: fixed;
    inset: 0;
    background: var(--bg);
    z-index: 100;
    display: flex;
    flex-direction: column;
    gap: 1rem;
    padding:
      max(1.4rem, env(safe-area-inset-top))
      max(1.6rem, env(safe-area-inset-right))
      max(1.2rem, env(safe-area-inset-bottom))
      max(1.6rem, env(safe-area-inset-left));
    overflow-y: auto;
  }

  header {
    display: flex;
    align-items: flex-end;
    justify-content: space-between;
    gap: 1rem;
  }

  h1 {
    margin: 0;
    font-size: 2rem;
    font-weight: 500;
  }

  .date {
    margin: 0.15rem 0 0;
    color: var(--muted);
    text-transform: capitalize;
    font-size: 1.05rem;
  }

  .right {
    display: flex;
    align-items: center;
    gap: 1rem;
  }

  .clock {
    font-size: 2.7rem;
    font-weight: 500;
    font-variant-numeric: tabular-nums;
    line-height: 1;
  }

  .exit {
    display: grid;
    place-items: center;
    width: 42px;
    height: 42px;
    padding: 0;
    border-radius: 50%;
    background: var(--surface);
  }

  .modes {
    display: flex;
    flex-wrap: wrap;
    gap: 0.45rem;
  }

  .mode-chip {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    padding: 0.42rem 0.8rem;
    border-radius: 999px;
    background: var(--surface);
    color: var(--muted);
    font-size: 0.9rem;
  }

  .mode-chip.active {
    background: var(--primary-soft);
    border-color: var(--primary);
    color: var(--primary);
  }

  .cols {
    flex: 1;
    display: grid;
    gap: 1rem;
    align-items: start;
  }

  .cols-2 {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .cols-3 {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .span-2 {
    grid-column: span 2;
  }

  @media (max-width: 1050px) {
    .cols-3 {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }
    .span-2 {
      grid-column: auto;
    }
  }

  @media (max-width: 760px) {
    .cols-2,
    .cols-3 {
      grid-template-columns: 1fr;
    }
    h1 {
      font-size: 1.5rem;
    }
    .clock {
      font-size: 2rem;
    }
  }

  .panel {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 1.15rem 1.3rem;
    display: flex;
    flex-direction: column;
    gap: 0.55rem;
    min-width: 0;
  }

  .panel h2 {
    margin: 0;
    display: flex;
    align-items: center;
    gap: 0.5rem;
    font-size: 1.02rem;
    font-weight: 500;
    color: var(--text);
    padding-bottom: 0.55rem;
    border-bottom: 1px solid var(--border);
  }

  .panel h2 :global(.ico) {
    color: var(--muted);
  }

  .panel h3 {
    margin: 0 0 0.3rem;
    font-size: 0.85rem;
    font-weight: 500;
    color: var(--muted);
  }

  .agenda-split {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 1rem;
  }

  @media (max-width: 600px) {
    .agenda-split {
      grid-template-columns: 1fr;
    }
  }

  .ev,
  .meal {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    font-size: 1.05rem;
    padding: 0.25rem 0;
    min-width: 0;
  }

  .dot {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    flex-shrink: 0;
  }

  .time,
  .slot {
    color: var(--muted);
    min-width: 5rem;
    font-variant-numeric: tabular-nums;
    flex-shrink: 0;
  }

  .slot {
    min-width: 4.2rem;
  }

  .title {
    overflow-wrap: anywhere;
  }

  .item {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    font-size: 1.05rem;
    padding: 0.5rem 0.35rem;
    border: none;
    background: transparent;
    text-align: left;
    border-radius: var(--radius);
    width: 100%;
  }

  .item:hover {
    background: var(--surface-2);
  }

  .circle {
    width: 20px;
    height: 20px;
    border-radius: 50%;
    border: 2px solid var(--border-strong);
    flex-shrink: 0;
  }

  .tag {
    margin-left: auto;
    flex-shrink: 0;
    padding: 0.12rem 0.5rem;
    border-radius: 999px;
    background: var(--surface-2);
    color: var(--muted);
    font-size: 0.76rem;
    white-space: nowrap;
  }

  .callout {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    margin-top: 0.35rem;
    padding: 0.65rem 0.85rem;
    border-radius: var(--radius);
    background: var(--primary-soft);
    border: 1px solid var(--border);
    font-size: 0.98rem;
  }

  .empty {
    margin: 0.2rem 0;
    color: var(--muted);
    font-size: 0.98rem;
  }

  .row {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    padding: 0.4rem 0;
    min-width: 0;
  }

  .row + .row {
    border-top: 1px solid var(--border);
  }

  .grow {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 0.1rem;
  }

  .row .title {
    font-size: 1.02rem;
  }

  .meta {
    color: var(--muted);
    font-size: 0.84rem;
  }

  .day-chip {
    flex-shrink: 0;
    min-width: 3.6rem;
    text-align: center;
    padding: 0.22rem 0.5rem;
    border-radius: 8px;
    background: var(--surface-2);
    color: var(--muted);
    font-size: 0.8rem;
    font-variant-numeric: tabular-nums;
  }

  .day-chip.today {
    background: var(--primary-soft);
    color: var(--primary);
  }

  .overdue .title,
  .overdue .amount {
    color: var(--danger);
  }

  .day-chip.overdue {
    background: rgb(249 112 102 / 0.14);
    color: var(--danger);
  }

  .bedroom .clock {
    font-size: 3.2rem;
  }

  .bedroom-hero {
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 0.6rem 0 0.2rem;
  }

  .hero-time {
    font-size: clamp(3.5rem, 11vw, 7rem);
    line-height: 1;
    font-weight: 300;
    font-variant-numeric: tabular-nums;
    letter-spacing: -0.02em;
  }

  .hero-date {
    margin-top: 0.35rem;
    color: var(--muted);
    font-size: 1.15rem;
    text-transform: capitalize;
  }

  .panel.wide {
    grid-column: 1 / -1;
  }

  .stat-grid {
    display: grid;
    grid-template-columns: 1fr;
    gap: 0.55rem;
  }

  .stat {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 0.8rem;
    padding: 0.65rem 0.8rem;
    border-radius: var(--radius);
    background: var(--surface-2);
  }

  .stat-label {
    color: var(--muted);
    font-size: 0.86rem;
  }

  .stat strong {
    font-size: 1.25rem;
    font-weight: 600;
    font-variant-numeric: tabular-nums;
  }

  .stat strong.neg {
    color: var(--danger);
  }

  .bar-row,
  .challenge {
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
    padding: 0.4rem 0;
  }

  .bar-row + .bar-row,
  .challenge + .challenge {
    border-top: 1px solid var(--border);
  }

  .bar-head,
  .bar-foot {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 0.6rem;
  }

  .bar-head .title {
    font-size: 0.98rem;
  }

  .bar-foot {
    margin-top: -0.1rem;
  }

  .amount {
    flex-shrink: 0;
    font-variant-numeric: tabular-nums;
    font-size: 0.92rem;
  }

  .bar {
    height: 7px;
    border-radius: 999px;
    background: var(--surface-2);
    overflow: hidden;
  }

  .bar > span {
    display: block;
    height: 100%;
    border-radius: inherit;
    background: var(--primary);
    transition: width 0.2s ease;
  }

  .bar.over > span {
    background: var(--danger);
  }

  .pts {
    font-variant-numeric: tabular-nums;
    font-size: 1rem;
  }

  footer {
    color: var(--muted);
    font-size: 0.82rem;
    text-align: center;
    padding-top: 0.2rem;
  }
</style>
