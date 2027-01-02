<script>
  import {
    Pin, Plus, X, Trash2, Pencil, Users, StickyNote, ListChecks, BookOpen,
    Stethoscope, FileText, ExternalLink, Loader2, Check, ClipboardList,
    CalendarDays, FlaskConical, FolderOpen, Download, Pill, Contact,
    BriefcaseMedical, CalendarClock, Cake, Link, Images, ListTodo, MapPin,
  } from 'lucide-svelte';
  import { api, session, mediaUrl } from '../lib/api.svelte.js';
  import { on } from '../lib/realtime.js';
  import { tempId, reconcile, takeById, isTemp } from '../lib/optimistic.js';
  import { backguard } from '../lib/backguard.js';
  import { openPhoto, openPhotos } from '../lib/photoZoom.svelte.js';
  import { renderMarkdown } from '../lib/markdown.js';
  import { mapsHref, mapsLabel } from '../lib/maps.js';
  import { cacheGet } from '../lib/localdb.js';
  import RecipeModal from './RecipeModal.svelte';
  import MarkdownEditor from './MarkdownEditor.svelte';

  let { members = [], goto = null } = $props();

  const PIN_KINDS = [
    { key: 'note', label: 'Nota', icon: StickyNote },
    { key: 'list', label: 'Lista', icon: ListChecks },
    { key: 'recipe', label: 'Receta de cocina', icon: BookOpen },
    { key: 'event', label: 'Evento', icon: CalendarClock },
    { key: 'birthday', label: 'Cumpleaños', icon: Cake },
    { key: 'link', label: 'Enlace', icon: Link },
    { key: 'photo', label: 'Foto', icon: Images },
    { key: 'task', label: 'Tarea con fecha', icon: ListTodo },
    { key: 'document', label: 'Documento', icon: FolderOpen },
    { key: 'followup', label: 'Seguimiento médico', icon: ClipboardList },
    { key: 'appointment', label: 'Cita médica', icon: CalendarDays },
    { key: 'medical_study', label: 'Estudio médico', icon: FlaskConical },
    { key: 'medication', label: 'Medicación', icon: Pill },
    { key: 'contact', label: 'Contacto', icon: Contact },
    { key: 'first_aid', label: 'Botiquín', icon: BriefcaseMedical },
    { key: 'medical_pending', label: 'Pendiente médico', icon: Stethoscope },
    { key: 'diet', label: 'Dieta', icon: FileText },
  ];

  function savedActiveKey() {
    return `fw_board_active_${session.member?.id ?? 0}`;
  }

  let boards = $state([]);
  let activeId = $state(null);
  let board = $state(null);
  let loadingBoards = $state(true);
  let loadingBoard = $state(false);
  let error = $state('');
  let notice = $state('');

  let modalError = $state('');
  let boardBusy = $state(false);
  let boardModal = $state(null); // null | { mode: 'new' | 'rename', board? }
  let boardName = $state('');

  let shareOpen = $state(false);
  let shareIds = $state([]);
  let shareBusy = $state(false);

  let pinModal = $state(null); // null | { mode: 'add' } | { mode: 'edit', pin }
  let pinKind = $state('note');
  let noteTitle = $state('');
  let noteBody = $state('');
  let selectedRef = $state('');
  let pinBusy = $state(false);
  let pickLoading = $state(false);
  let pickError = $state('');
  let pickItems = $state({
    list: [],
    recipe: [],
    medical_pending: [],
    diet: [],
    followup: [],
    appointment: [],
    medical_study: [],
    document: [],
    medication: [],
    contact: [],
    first_aid: [],
    event: [],
    birthday: [],
    photo: [],
    task: [],
  });
  let recipeOpen = $state(null);
  let downloading = $state('');
  const linkForm = $derived(
    pinKind === 'link' || (pinModal?.mode === 'edit' && pinModal.pin.kind === 'link')
  );

  let detailSeq = 0;
  let syncTimer = null;
  let sourceTimer = null;

  const boardQueued = $derived(!!board && isTemp(board.id));
  const shareableMembers = $derived(
    members.filter((m) => m.id !== session.member?.id)
  );

  const pickOptions = $derived.by(() => {
    if (pinKind === 'list') {
      return (pickItems.list ?? []).map((l) => {
        const pending = (l.items ?? []).filter((i) => !i.done).length;
        return { value: String(l.id), label: `${l.name} (${pending} pendientes)` };
      });
    }
    if (pinKind === 'recipe') {
      return (pickItems.recipe ?? []).map((r) => ({ value: String(r.id), label: r.title }));
    }
    if (pinKind === 'medical_pending') {
      return (pickItems.medical_pending ?? []).map((p) => ({
        value: String(p.id),
        label: `${p.kind_label ?? (p.kind === 'cita' ? 'Cita pendiente' : 'Tema médico')} · ${p.title} (${p.member_name ?? ''})${p.done ? ' · hecho' : ''}`,
      }));
    }
    if (pinKind === 'diet') {
      return (pickItems.diet ?? []).map((f) => ({
        value: String(f.id),
        label: `${f.title || f.original_name}${f.original_name && f.title ? ` · ${f.original_name}` : ''}`,
      }));
    }
    if (pinKind === 'followup') {
      return (pickItems.followup ?? []).map((p) => ({
        value: String(p.id),
        label: `${p.kind_label} · ${p.title} (${p.member_name})${p.next_date ? ` · ${fmtShortDate(p.next_date)}` : ''} · ${p.status_label}`,
      }));
    }
    if (pinKind === 'appointment') {
      return [...(pickItems.appointment ?? [])]
        .sort((a, b) => String(b.at).localeCompare(String(a.at)))
        .map((a) => ({
          value: String(a.id),
          label: `${a.title} · ${a.member_name} · ${fmtDateTime(a.at)} · ${a.status_label ?? ''}`,
        }));
    }
    if (pinKind === 'medical_study') {
      return (pickItems.medical_study ?? []).map((st) => ({
        value: String(st.id),
        label: `${st.title} · ${st.kind_label} · ${st.member_name}${st.day ? ` · ${fmtShortDate(st.day)}` : ''}`,
      }));
    }
    if (pinKind === 'document') {
      return (pickItems.document ?? []).map((d) => ({
        value: String(d.id),
        label: `${d.name}${d.created_at ? ` · ${fmtShortDate(d.created_at)}` : ''}`,
      }));
    }
    if (pinKind === 'medication') {
      return (pickItems.medication ?? []).map((e) => ({
        value: String(e.id),
        label: `${e.title} · ${e.dose || 'sin dosis'}${e.frequency ? ` · ${e.frequency}` : ''} · ${e.member_name}`,
      }));
    }
    if (pinKind === 'contact') {
      return (pickItems.contact ?? []).map((c) => ({
        value: String(c.id),
        label: `${c.name}${c.relation ? ` · ${c.relation}` : ''}${c.phone ? ` · ${c.phone}` : ''}`,
      }));
    }
    if (pinKind === 'first_aid') {
      return (pickItems.first_aid ?? []).map((i) => ({
        value: String(i.id),
        label: `${i.name}${i.expires_at ? ` · caduca ${fmtShortDate(i.expires_at)}` : ' · sin caducidad'}`,
      }));
    }
    if (pinKind === 'event') {
      return (pickItems.event ?? []).map((e) => ({
        value: String(e.id),
        label: `${e.title} · ${fmtDateTime(e.start)}${e.member_name ? ` · ${e.member_name}` : ''}${e.recurrence ? ' · se repite' : ''}`,
      }));
    }
    if (pinKind === 'birthday') {
      return (pickItems.birthday ?? []).map((m) => ({
        value: String(m.id),
        label: `${m.name} · ${fmtBirthday(m.birthday)}`,
      }));
    }
    if (pinKind === 'photo') {
      return (pickItems.photo ?? []).map((p) => ({
        value: String(p.uid),
        label: `${p.caption || p.source_label || 'Foto'} · ${p.source_label || 'Galería'}${p.member_name ? ` · ${p.member_name}` : ''}`,
      }));
    }
    if (pinKind === 'task') {
      return (pickItems.task ?? []).map((t) => ({
        value: String(t.id),
        label: `${t.text} · ${t.list_name} · ${fmtShortDate(t.due_date)}`,
      }));
    }
    return [];
  });

  const pickLabel = $derived.by(() => {
    if (pinKind === 'list') return 'Lista';
    if (pinKind === 'recipe') return 'Receta';
    if (pinKind === 'medical_pending') return 'Pendiente médico';
    if (pinKind === 'diet') return 'Dieta';
    if (pinKind === 'followup') return 'Seguimiento médico';
    if (pinKind === 'appointment') return 'Cita médica';
    if (pinKind === 'medical_study') return 'Estudio médico';
    if (pinKind === 'document') return 'Documento';
    if (pinKind === 'medication') return 'Medicación activa';
    if (pinKind === 'contact') return 'Contacto';
    if (pinKind === 'first_aid') return 'Elemento del botiquín';
    if (pinKind === 'event') return 'Evento';
    if (pinKind === 'birthday') return 'Cumpleaños';
    if (pinKind === 'photo') return 'Foto de la galería';
    if (pinKind === 'task') return 'Tarea con fecha límite';
    return 'Elemento';
  });

  const pickEmpty = $derived.by(() => {
    if (pinKind === 'note' || pickLoading || pickOptions.length) return '';
    if (pinKind === 'list') return 'No hay listas visibles para fijar.';
    if (pinKind === 'recipe') return 'Todavía no hay recetas en el recetario.';
    if (pinKind === 'medical_pending') return 'No hay pendientes médicos.';
    if (pinKind === 'diet') return 'Todavía no hay dietas subidas.';
    if (pinKind === 'followup') return 'No hay recetas, controles ni seguimientos todavía.';
    if (pinKind === 'appointment') return 'No hay citas médicas todavía.';
    if (pinKind === 'medical_study') return 'No hay estudios médicos todavía.';
    if (pinKind === 'document') return 'No hay documentos en Papra todavía.';
    if (pinKind === 'medication') return 'No hay medicación activa en el expediente.';
    if (pinKind === 'contact') return 'No hay contactos todavía.';
    if (pinKind === 'first_aid') return 'El botiquín está vacío.';
    if (pinKind === 'event') return 'No hay eventos en el calendario.';
    if (pinKind === 'birthday') return 'Ningún miembro tiene fecha de cumpleaños.';
    if (pinKind === 'photo') return 'No hay fotos en la galería todavía.';
    if (pinKind === 'task') return 'No hay tareas pendientes con fecha límite.';
    return '';
  });

  function fmtShortDate(iso) {
    if (!iso) return '';
    const day = String(iso).slice(0, 10);
    const [y, m, d] = day.split('-');
    return y && m && d ? `${d}/${m}/${y.slice(2, 4)}` : day;
  }

  function fmtDateTime(iso) {
    if (!iso) return '';
    const day = fmtShortDate(iso);
    const time = String(iso).slice(11, 16);
    return time ? `${day} · ${time}` : day;
  }

  function fmtBirthday(iso) {
    if (!iso) return '';
    const [y, m, d] = String(iso).slice(0, 10).split('-');
    return y && m && d ? `${d}/${m}/${y}` : String(iso);
  }

  function daysUntil(iso) {
    if (!iso) return null;
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const target = new Date(`${String(iso).slice(0, 10)}T00:00:00`);
    if (Number.isNaN(target.getTime())) return null;
    return Math.round((target.getTime() - today.getTime()) / 86400000);
  }

  function expiryInfo(iso) {
    const days = daysUntil(iso);
    if (days === null) return { text: 'Sin caducidad', cls: '' };
    if (days < 0) {
      const d = Math.abs(days);
      return { text: `Caducado hace ${d} ${d === 1 ? 'día' : 'días'}`, cls: 'cancelled' };
    }
    if (days === 0) return { text: 'Caduca hoy', cls: 'rescheduled' };
    if (days <= 30) return { text: `Caduca en ${days} ${days === 1 ? 'día' : 'días'}`, cls: 'rescheduled' };
    return { text: `Caduca el ${fmtShortDate(iso)}`, cls: 'done' };
  }

  function dueInfo(iso) {
    const days = daysUntil(iso);
    if (days === null) return { text: 'Sin fecha', cls: '' };
    if (days < 0) {
      const d = Math.abs(days);
      return { text: `Vencida hace ${d} ${d === 1 ? 'día' : 'días'}`, cls: 'cancelled' };
    }
    if (days === 0) return { text: 'Vence hoy', cls: 'rescheduled' };
    if (days <= 7) return { text: `Vence en ${days} ${days === 1 ? 'día' : 'días'}`, cls: 'rescheduled' };
    return { text: `Vence el ${fmtShortDate(iso)}`, cls: 'done' };
  }

  function recurrenceText(value) {
    const map = {
      daily: 'Diario',
      weekly: 'Semanal',
      biweekly: 'Cada 2 semanas',
      monthly: 'Mensual',
      yearly: 'Anual',
    };
    return map[value] || '';
  }

  function normalizeUrl(raw) {
    let url = (raw ?? '').trim();
    if (!url) return '';
    if (!/^https?:\/\//i.test(url)) url = `https://${url}`;
    return url;
  }

  function kindMeta(kind) {
    return PIN_KINDS.find((k) => k.key === kind) ?? PIN_KINDS[0];
  }

  function pinLabel(pin) {
    if (pin.kind === 'note') return pin.title || 'Nota';
    if (pin.kind === 'list') return pin.source?.list?.name ?? 'Lista';
    if (pin.kind === 'recipe') return pin.source?.recipe?.title ?? 'Receta';
    if (pin.kind === 'medical_pending') return pin.source?.pending?.title ?? 'Pendiente médico';
    if (pin.kind === 'diet') {
      return pin.source?.diet?.title || pin.source?.diet?.original_name || 'Dieta';
    }
    if (pin.kind === 'followup') return pin.source?.followup?.title || 'Seguimiento médico';
    if (pin.kind === 'appointment') return pin.source?.appointment?.title || 'Cita médica';
    if (pin.kind === 'medical_study') return pin.source?.study?.title || 'Estudio médico';
    if (pin.kind === 'document') return pin.source?.document?.name || pin.title || 'Documento';
    if (pin.kind === 'medication') return pin.source?.medication?.title || 'Medicación';
    if (pin.kind === 'contact') return pin.source?.contact?.name || 'Contacto';
    if (pin.kind === 'first_aid') return pin.source?.first_aid?.name || 'Botiquín';
    if (pin.kind === 'event') return pin.source?.event?.title || 'Evento';
    if (pin.kind === 'birthday') return pin.source?.birthday?.name || 'Cumpleaños';
    if (pin.kind === 'link') return pin.title || pin.body || 'Enlace';
    if (pin.kind === 'photo') return pin.source?.photo?.caption || 'Foto';
    if (pin.kind === 'task') return pin.source?.task?.text || 'Tarea';
    return 'Elemento';
  }

  function storedActiveId() {
    try {
      return Number(localStorage.getItem(savedActiveKey()) ?? 0) || null;
    } catch {
      return null;
    }
  }

  function pickActiveBoard(list, pick = true) {
    if (activeId && list.some((b) => b.id === activeId)) return activeId;
    const saved = pick ? storedActiveId() : null;
    return saved && list.some((b) => b.id === saved) ? saved : (list[0]?.id ?? null);
  }

  function applyBoard(data, id) {
    if (!data || data.id == null) return;
    board = data;
    activeId = id ?? data.id;
    try {
      localStorage.setItem(savedActiveKey(), String(activeId));
    } catch {
      /* sin almacenamiento */
    }
    error = '';
  }

  async function readCachedBoard(id) {
    try {
      const data = await cacheGet(`/api/board/boards/${id}`);
      return data && typeof data === 'object' && data.id === id ? data : null;
    } catch {
      return null;
    }
  }

  // Muestra al instante la última copia local (SQLite/IndexedDB) antes de
  // pedir la versión actualizada al servidor.
  async function hydrateBoards() {
    try {
      const cached = await cacheGet('/api/board/boards');
      if (!Array.isArray(cached) || !cached.length) return false;
      boards = cached;
      loadingBoards = false;
      const nextId = pickActiveBoard(cached);
      if (!nextId || isTemp(nextId)) return false;
      activeId = nextId;
      const detail = await readCachedBoard(nextId);
      if (detail) {
        applyBoard(detail, nextId);
        loadingBoard = false;
      }
      return true;
    } catch {
      return false;
    }
  }

  async function loadBoard(id, { quiet = false, cacheFirst = false } = {}) {
    if (!id || isTemp(id)) return;
    const seq = ++detailSeq;
    let shownFromCache = false;
    if (cacheFirst) {
      const cached = await readCachedBoard(id);
      if (seq !== detailSeq) return;
      if (cached) {
        applyBoard(cached, id);
        loadingBoard = false;
        shownFromCache = true;
      }
    }
    if (!quiet && !shownFromCache) loadingBoard = true;
    try {
      const data = await api.get(`/api/board/boards/${id}`);
      if (seq !== detailSeq) return;
      applyBoard(data, id);
    } catch (err) {
      if (seq !== detailSeq) return;
      if (!quiet && !shownFromCache) {
        error = err.message;
        board = null;
      }
    } finally {
      if (seq === detailSeq) loadingBoard = false;
    }
  }

  async function syncBoards({ pick = true } = {}) {
    try {
      const data = await api.get('/api/board/boards');
      const list = Array.isArray(data) ? data : [];
      boards = list;
      if (!list.length) {
        activeId = null;
        board = null;
        return;
      }
      activeId = pickActiveBoard(list, pick);
      if (!isTemp(activeId)) {
        const already = !!board && board.id === activeId;
        await loadBoard(activeId, { quiet: already });
      }
    } catch (err) {
      if (!board) error = err.message;
    } finally {
      loadingBoards = false;
    }
  }

  function scheduleSync() {
    clearTimeout(syncTimer);
    syncTimer = setTimeout(() => void syncBoards(), 300);
  }

  function scheduleSourceReload() {
    if (!activeId || isTemp(activeId)) return;
    clearTimeout(sourceTimer);
    sourceTimer = setTimeout(() => void loadBoard(activeId, { quiet: true }), 250);
  }

  $effect(() => {
    void (async () => {
      await hydrateBoards();
      await syncBoards();
    })();
    const offBoard = on('board.changed', scheduleSync);
    const offAll = on('*', (m) => {
      const t = m?.type ?? '';
      if (
        t.startsWith('item.') ||
        t.startsWith('list.') ||
        t.startsWith('lists.') ||
        t.startsWith('recipe.') ||
        t.startsWith('medical.') ||
        t.startsWith('followup.') ||
        t.startsWith('appointment.') ||
        t.startsWith('document.') ||
        t.startsWith('firstaid.') ||
        t.startsWith('event.') ||
        t.startsWith('contact.') ||
        t.startsWith('photo.') ||
        t.startsWith('members.')
      ) {
        scheduleSourceReload();
      }
    });
    return () => {
      offBoard();
      offAll();
      clearTimeout(syncTimer);
      clearTimeout(sourceTimer);
    };
  });

  async function selectBoard(b) {
    if (b.id === activeId && board?.id === b.id) return;
    error = '';
    notice = '';
    activeId = b.id;
    try {
      localStorage.setItem(savedActiveKey(), String(b.id));
    } catch {
      /* sin almacenamiento */
    }
    if (isTemp(b.id)) {
      board = { ...b, pins: board?.id === b.id ? board.pins : board?.pins ?? [], shares: b.shares ?? [] };
      return;
    }
    board = null;
    loadingBoard = true;
    await loadBoard(b.id, { cacheFirst: true });
  }

  function openNewBoard() {
    modalError = '';
    boardName = '';
    boardModal = { mode: 'new' };
  }

  function openRename() {
    if (!board?.is_owner) return;
    modalError = '';
    boardName = board.name;
    boardModal = { mode: 'rename', board };
  }

  function closeBoardModal() {
    if (boardBusy) return;
    boardModal = null;
    modalError = '';
  }

  async function submitBoard(e) {
    e.preventDefault();
    if (boardBusy) return;
    const name = boardName.trim();
    if (!name) {
      modalError = 'Escribe un nombre para el tablero.';
      return;
    }
    modalError = '';
    boardBusy = true;
    if (boardModal?.mode === 'rename') {
      const target = boardModal.board;
      const before = target.name;
      boards = boards.map((b) => (b.id === target.id ? { ...b, name } : b));
      if (board?.id === target.id) board = { ...board, name };
      boardModal = null;
      try {
        const saved = await api.patch(`/api/board/boards/${target.id}`, { name });
        if (!saved?.queued) {
          boards = boards.map((b) => (b.id === target.id ? { ...b, ...saved } : b));
          if (board?.id === target.id) board = { ...board, ...saved, pins: board.pins };
        }
      } catch (err) {
        boards = boards.map((b) => (b.id === target.id ? { ...b, name: before } : b));
        if (board?.id === target.id) board = { ...board, name: before };
        error = err.message;
      } finally {
        boardBusy = false;
      }
      return;
    }

    const tmpId = tempId('board');
    const tmp = {
      id: tmpId,
      name,
      owner_id: session.member?.id,
      owner_name: session.member?.name ?? '',
      is_owner: true,
      position: boards.length,
      pin_count: 0,
      shares: [],
      pins: [],
    };
    boards = [...boards, tmp];
    activeId = tmpId;
    board = { ...tmp, pins: [] };
    boardModal = null;
    try {
      const saved = await api.post('/api/board/boards', { name });
      if (saved?.queued) {
        notice = 'Tablero guardado en cola; se creará al recuperar la conexión.';
        return;
      }
      boards = [...boards.filter((b) => b.id !== tmpId), { ...saved, pins: [] }];
      activeId = saved.id;
      try {
        localStorage.setItem(savedActiveKey(), String(saved.id));
      } catch {
        /* sin almacenamiento */
      }
      await loadBoard(saved.id, { quiet: true });
    } catch (err) {
      boards = boards.filter((b) => b.id !== tmpId);
      if (activeId === tmpId) {
        activeId = boards[0]?.id ?? null;
        board = null;
        if (activeId) await loadBoard(activeId, { quiet: true });
      }
      error = err.message;
    } finally {
      boardBusy = false;
    }
  }

  async function deleteBoard() {
    if (!board?.is_owner || isTemp(board.id)) return;
    if (!confirm(`¿Eliminar el tablero «${board.name}»? Se quitarán sus elementos fijados; los originales no se borran.`)) return;
    const target = board;
    const oldBoards = boards;
    boards = boards.filter((b) => b.id !== target.id);
    if (activeId === target.id) {
      activeId = boards[0]?.id ?? null;
      board = null;
      if (activeId) await loadBoard(activeId, { quiet: true });
    }
    try {
      await api.del(`/api/board/boards/${target.id}`);
    } catch (err) {
      boards = oldBoards;
      activeId = target.id;
      board = target;
      error = err.message;
    }
  }

  function openShare() {
    if (!board?.is_owner) return;
    modalError = '';
    shareIds = (board.shares ?? []).map((s) => s.member_id);
    shareOpen = true;
  }

  function closeShare() {
    if (shareBusy) return;
    shareOpen = false;
    modalError = '';
  }

  function toggleShare(id, on) {
    shareIds = on ? [...new Set([...shareIds, id])] : shareIds.filter((x) => x !== id);
  }

  async function saveShares(e) {
    e.preventDefault();
    if (!board?.is_owner || shareBusy) return;
    shareBusy = true;
    modalError = '';
    try {
      const saved = await api.put(`/api/board/boards/${board.id}/shares`, {
        member_ids: shareIds,
      });
      if (!saved?.queued) {
        board = { ...board, shares: saved.shares ?? [] };
        boards = boards.map((b) =>
          b.id === board.id ? { ...b, shares: saved.shares ?? [] } : b
        );
      }
      shareOpen = false;
    } catch (err) {
      modalError = err.message;
    } finally {
      shareBusy = false;
    }
  }

  function closePinModal() {
    if (pinBusy) return;
    pinModal = null;
    modalError = '';
  }

  function openAddPin() {
    if (!board?.is_owner || boardQueued) return;
    modalError = '';
    pinKind = 'note';
    noteTitle = '';
    noteBody = '';
    selectedRef = '';
    pickError = '';
    pinModal = { mode: 'add' };
  }

  function openEditNote(pin) {
    if (!board?.is_owner || isTemp(pin.id)) return;
    modalError = '';
    noteTitle = pin.title ?? '';
    noteBody = pin.body ?? '';
    pinModal = { mode: 'edit', pin };
  }

  async function choosePinKind(kind) {
    pinKind = kind;
    selectedRef = '';
    pickError = '';
    modalError = '';
    if (kind === 'note' || kind === 'link') return;
    pickLoading = true;
    try {
      if (kind === 'list') {
        const data = await api.get('/api/lists');
        pickItems.list = Array.isArray(data) ? data : [];
      } else if (kind === 'recipe') {
        const data = await api.get('/api/recipes');
        pickItems.recipe = Array.isArray(data) ? data : [];
      } else if (kind === 'medical_pending') {
        const data = await api.get('/api/medical/pending');
        pickItems.medical_pending = Array.isArray(data) ? data : [];
      } else if (kind === 'diet') {
        const data = await api.get('/api/medical/diets');
        pickItems.diet = data?.files ?? [];
      } else if (kind === 'followup') {
        const data = await api.get('/api/medical/followups');
        pickItems.followup = Array.isArray(data) ? data : [];
      } else if (kind === 'appointment') {
        const data = await api.get('/api/medical/appointments');
        pickItems.appointment = Array.isArray(data) ? data : [];
      } else if (kind === 'medical_study') {
        const lists = await Promise.all(
          (members ?? []).map((m) =>
            api.get(`/api/medical/studies?member_id=${m.id}`).catch(() => [])
          )
        );
        pickItems.medical_study = lists.flat();
      } else if (kind === 'document') {
        const data = await api.get('/api/papra/documents', { silent: true });
        pickItems.document = Array.isArray(data) ? data : [];
      } else if (kind === 'medication') {
        const lists = await Promise.all(
          (members ?? []).map((m) =>
            api.get(`/api/medical/records?member_id=${m.id}`).catch(() => [])
          )
        );
        pickItems.medication = lists
          .flat()
          .filter((e) => e.kind === 'medicacion' && e.active !== false);
      } else if (kind === 'contact') {
        const data = await api.get('/api/contacts');
        pickItems.contact = Array.isArray(data) ? data : [];
      } else if (kind === 'first_aid') {
        const data = await api.get('/api/medical/firstaid');
        pickItems.first_aid = [...(Array.isArray(data) ? data : [])].sort((a, b) =>
          String(a.expires_at || '9999').localeCompare(String(b.expires_at || '9999'))
        );
      } else if (kind === 'event') {
        const start = new Date();
        start.setDate(start.getDate() - 30);
        const end = new Date();
        end.setDate(end.getDate() + 365);
        const iso = (d) => {
          const pad = (n) => String(n).padStart(2, '0');
          return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
        };
        const data = await api.get(`/api/events?start=${iso(start)}&end=${iso(end)}`);
        const byId = new Map();
        for (const ev of Array.isArray(data) ? data : []) {
          const key = ev.base_id ?? ev.id;
          if (!byId.has(key)) byId.set(key, { ...ev, id: key });
        }
        pickItems.event = [...byId.values()];
      } else if (kind === 'birthday') {
        pickItems.birthday = (members ?? []).filter((m) => m.birthday);
      } else if (kind === 'photo') {
        const data = await api.get('/api/gallery?limit=200');
        pickItems.photo = Array.isArray(data) ? data : [];
      } else if (kind === 'task') {
        const data = await api.get('/api/lists');
        const rows = [];
        for (const l of Array.isArray(data) ? data : []) {
          for (const item of l.items ?? []) {
            if (item.due_date && !item.done) {
              rows.push({ ...item, list_name: l.name, list_kind: l.kind });
            }
          }
        }
        rows.sort(
          (a, b) =>
            String(a.due_date).localeCompare(String(b.due_date)) ||
            String(a.text).localeCompare(String(b.text), 'es')
        );
        pickItems.task = rows;
      }
    } catch (err) {
      pickError = err.message;
    } finally {
      pickLoading = false;
    }
  }

  function optimisticSource(kind, raw) {
    if (kind === 'list') {
      const items = (raw.items ?? []).map((i) => ({
        id: i.id,
        text: i.text,
        done: !!i.done,
        status: i.status ?? 'todo',
      }));
      const pending = items.filter((i) => !i.done).length;
      return {
        list: {
          id: raw.id,
          name: raw.name,
          kind: raw.kind,
          private: !!raw.private,
          total: items.length,
          pending,
          items: items.slice(0, 8),
        },
      };
    }
    if (kind === 'recipe') return { recipe: raw };
    if (kind === 'medical_pending') {
      return {
        pending: {
          id: raw.id,
          member_id: raw.member_id,
          member_name: raw.member_name,
          member_color: raw.member_color,
          kind: raw.kind,
          kind_label: raw.kind_label,
          title: raw.title,
          doctor: raw.doctor ?? '',
          place: raw.place ?? '',
          notes: raw.notes ?? '',
          done: !!raw.done,
        },
      };
    }
    if (kind === 'diet') return { diet: raw };
    if (kind === 'followup') return { followup: raw };
    if (kind === 'appointment') return { appointment: raw };
    if (kind === 'medical_study') return { study: raw };
    if (kind === 'document') {
      return {
        document: {
          id: raw.id,
          name: raw.name,
          url: `/api/papra/documents/${raw.id}/file`,
        },
      };
    }
    if (kind === 'medication') return { medication: raw };
    if (kind === 'contact') {
      return {
        contact: {
          id: raw.id,
          name: raw.name,
          relation: raw.relation ?? '',
          phone: raw.phone ?? '',
          email: raw.email ?? '',
          address: raw.address ?? '',
          notes: raw.notes ?? '',
        },
      };
    }
    if (kind === 'first_aid') return { first_aid: raw };
    if (kind === 'event') return { event: raw };
    if (kind === 'birthday') return { birthday: raw };
    if (kind === 'link') return { link: { title: raw.title ?? '', url: raw.url ?? '' } };
    if (kind === 'photo') return { photo: raw };
    if (kind === 'task') {
      return {
        task: {
          id: raw.id,
          list_id: raw.list_id,
          list_name: raw.list_name ?? '',
          list_kind: raw.list_kind ?? '',
          text: raw.text,
          done: !!raw.done,
          status: raw.status ?? 'todo',
          due_date: raw.due_date ?? null,
          member_id: raw.member_id ?? null,
          member_name: raw.member_name ?? '',
          member_color: raw.member_color ?? '',
        },
      };
    }
    return null;
  }

  function findPicked(kind, ref) {
    const list = pickItems[kind] ?? [];
    if (kind === 'photo') {
      return list.find((x) => x.uid === ref || String(x.id) === String(ref)) ?? null;
    }
    return list.find((x) => String(x.id) === String(ref)) ?? null;
  }

  async function submitPin(e) {
    e.preventDefault();
    if (!board || pinBusy) return;
    modalError = '';
    if (pinModal?.mode === 'edit') {
      const pin = pinModal.pin;
      const title = noteTitle.trim();
      let body = noteBody.trim();
      if (pin.kind === 'link') {
        body = normalizeUrl(body);
        if (!body) {
          modalError = 'Escribe el enlace.';
          return;
        }
      } else if (!title && !body) {
        modalError = 'Escribe algo en la nota.';
        return;
      }
      const before = { title: pin.title, body: pin.body };
      pin.title = title;
      pin.body = body;
      pinModal = null;
      try {
        const saved = await api.patch(`/api/board/pins/${pin.id}`, { title, body });
        if (saved && !saved.queued) {
          pin.title = saved.title ?? title;
          pin.body = saved.body ?? body;
        }
      } catch (err) {
        pin.title = before.title;
        pin.body = before.body;
        error = err.message;
      }
      return;
    }

    if (pinKind === 'note' || pinKind === 'link') {
      const title = noteTitle.trim();
      const isLink = pinKind === 'link';
      const body = isLink ? normalizeUrl(noteBody) : noteBody.trim();
      if (isLink && !body) {
        modalError = 'Escribe el enlace.';
        return;
      }
      if (!isLink && !title && !body) {
        modalError = 'Escribe algo en la nota.';
        return;
      }
      const tmpId = tempId('pin');
      const tmp = {
        id: tmpId,
        board_id: board.id,
        kind: pinKind,
        ref_id: null,
        title,
        body,
        position: (board.pins?.length ?? 0) + 1,
        available: true,
        reason: '',
        source: isLink ? optimisticSource('link', { title, url: body }) : null,
      };
      board.pins = [...(board.pins ?? []), tmp];
      pinModal = null;
      pinBusy = true;
      try {
        const saved = await api.post(`/api/board/boards/${board.id}/pins`, {
          kind: pinKind,
          title,
          body,
        });
        if (!saved?.queued) {
          board.pins = [...board.pins];
          reconcile(board.pins, tmpId, saved);
        }
      } catch (err) {
        board.pins = (board.pins ?? []).filter((p) => p.id !== tmpId);
        error = err.message;
      } finally {
        pinBusy = false;
      }
      return;
    }

    if (!selectedRef) {
      modalError = `Elige un elemento para fijar.`;
      return;
    }
    const isKeyed = pinKind === 'document' || pinKind === 'photo';
    const raw = findPicked(pinKind, selectedRef);
    if (!raw) {
      modalError = 'El elemento seleccionado ya no está disponible.';
      return;
    }
    const kind = pinKind;
    const refId = isKeyed ? null : Number(selectedRef);
    const refKey = isKeyed ? String(kind === 'photo' ? raw.uid ?? raw.id : raw.id) : '';
    const pinTitle = isKeyed
      ? kind === 'photo'
        ? raw.caption || 'Foto'
        : raw.name || 'Documento'
      : '';
    const tmpId = tempId('pin');
    const tmp = {
      id: tmpId,
      board_id: board.id,
      kind,
      ref_id: refId,
      ref_key: refKey,
      title: pinTitle,
      body: '',
      position: (board.pins?.length ?? 0) + 1,
      available: true,
      reason: '',
      source: optimisticSource(kind, raw),
    };
    board.pins = [...(board.pins ?? []), tmp];
    pinModal = null;
    pinBusy = true;
    try {
      const payload = isKeyed
        ? { kind, ref_key: refKey, title: pinTitle }
        : { kind, ref_id: refId };
      const saved = await api.post(`/api/board/boards/${board.id}/pins`, payload);
      if (!saved?.queued) {
        board.pins = [...board.pins];
        reconcile(board.pins, tmpId, saved);
      }
    } catch (err) {
      board.pins = (board.pins ?? []).filter((p) => p.id !== tmpId);
      error = err.message;
    } finally {
      pinBusy = false;
    }
  }

  async function removePin(pin) {
    if (!board?.is_owner || isTemp(pin.id)) return;
    const removed = takeById(board.pins, pin.id);
    if (!removed) return;
    try {
      const saved = await api.del(`/api/board/pins/${pin.id}`);
      if (saved?.queued) notice = 'Elemento quitado; se aplicará al recuperar la conexión.';
    } catch (err) {
      board.pins = [...board.pins];
      const list = board.pins;
      list.splice(removed.index, 0, removed.value);
      board.pins = [...list];
      error = err.message;
    }
  }

  async function toggleListItem(pin, item, checked) {
    if (!board?.is_owner || isTemp(pin.id)) return;
    const beforeDone = item.done;
    const beforePending = pin.source?.list?.pending ?? null;
    item.done = checked;
    if (pin.source?.list && beforePending != null) {
      pin.source.list.pending = Math.max(0, beforePending + (checked ? -1 : 1));
    }
    try {
      await api.patch(`/api/lists/items/${item.id}`, { done: checked });
    } catch (err) {
      item.done = beforeDone;
      if (pin.source?.list && beforePending != null) pin.source.list.pending = beforePending;
      error = err.message;
    }
  }

  async function togglePending(pin, checked) {
    if (!board?.is_owner || isTemp(pin.id)) return;
    const p = pin.source?.pending;
    if (!p) return;
    const before = p.done;
    p.done = checked;
    try {
      await api.patch(`/api/medical/pending/${p.id}`, {
        member_id: p.member_id,
        kind: p.kind,
        title: p.title,
        doctor: p.doctor ?? '',
        place: p.place ?? '',
        notes: p.notes ?? '',
        done: checked,
      });
    } catch (err) {
      p.done = before;
      error = err.message;
    }
  }

  async function toggleTask(pin, checked) {
    if (!board?.is_owner || isTemp(pin.id)) return;
    const t = pin.source?.task;
    if (!t) return;
    const before = t.done;
    t.done = checked;
    try {
      await api.patch(`/api/lists/items/${t.id}`, { done: checked });
    } catch (err) {
      t.done = before;
      error = err.message;
    }
  }

  function openView(view) {
    if (goto) goto(view);
    else location.hash = `#${view}`;
  }

  function openList(list) {
    if (!list) return;
    if (goto) goto('lists', { listId: list.id, kind: list.kind });
    else location.hash = '#lists';
  }

  function openHealth(tab) {
    if (goto) goto('salud', { tab });
    else location.hash = '#salud';
  }

  function openCalendar(eventId) {
    if (!eventId) return;
    if (goto) goto('calendar', { eventId });
    else location.hash = '#calendar';
  }

  function openDocuments() {
    if (goto) goto('documents');
    else location.hash = '#documents';
  }

  function openPinPhotos(list, index = 0) {
    const items = (list ?? [])
      .map((p) => ({
        src: typeof p?.url === 'string' ? mediaUrl(p.url) : p?.preview || '',
        alt: p?.caption || 'Foto',
      }))
      .filter((x) => x.src);
    if (items.length) openPhotos(items, index);
  }

  async function downloadDoc(url, name) {
    if (!url || downloading) return;
    downloading = url;
    error = '';
    try {
      await api.download(url, name || 'documento');
    } catch (err) {
      error = err.message;
    } finally {
      downloading = '';
    }
  }
</script>

<div class="board-view">
  <header class="page-head">
    <div>
      <h2>Tablero</h2>
      <p class="muted">Tu sala de pendientes: notas, listas, recetas, eventos, cumpleaños, enlaces, fotos, tareas, salud, documentos y dietas.</p>
    </div>
  </header>

  {#if error}<p class="error" role="alert">{error}</p>{/if}
  {#if notice}<p class="notice-inline" role="status">{notice}</p>{/if}

  {#if loadingBoards && !boards.length}
    <p class="loading"><Loader2 size={15} strokeWidth={1.5} class="spin" /> Cargando tableros…</p>
  {:else if !boards.length}
    <section class="card empty-state">
      <span class="empty-icon"><Pin size={22} strokeWidth={1.5} /></span>
      <h3>Crea tu primer tablero</h3>
      <p class="muted">
        Ten a mano lo que más uses: una nota rápida, una lista pendiente, una receta,
        un evento, un cumpleaños, un enlace, una foto, una tarea con fecha, un
        documento, salud o una dieta. Puedes crear varios tableros y compartirlos
        con quien quieras de la familia.
      </p>
      <button type="button" class="primary" onclick={openNewBoard}><Plus size={15} strokeWidth={1.5} /> Crear tablero</button>
    </section>
  {:else}
    <div class="boards-bar" aria-label="Tus tableros">
      {#each boards as b (b.id)}
        <button
          type="button"
          class="board-tab"
          class:active={b.id === activeId}
          onclick={() => selectBoard(b)}
          aria-pressed={b.id === activeId}
          title={b.is_owner ? b.name : `${b.name} · compartido por ${b.owner_name}`}
        >
          {#if !b.is_owner}<Users size={13} strokeWidth={1.5} />{/if}
          <span class="tab-name">{b.name}</span>
          {#if isTemp(b.id)}<span class="queued-tag">En cola</span>{/if}
        </button>
      {/each}
      <button type="button" class="board-tab new" onclick={openNewBoard} aria-label="Nuevo tablero">
        <Plus size={15} strokeWidth={1.5} /><span>Nuevo</span>
      </button>
    </div>

    {#if loadingBoard && !board}
      <p class="loading"><Loader2 size={15} strokeWidth={1.5} class="spin" /> Cargando tablero…</p>
    {:else if board}
      <div class="board-head">
        <div class="board-title">
          <h3>{board.name}</h3>
          <p class="muted small">
            {#if !board.is_owner}
              Compartido contigo por {board.owner_name} · solo lectura
            {:else if boardQueued}
              En cola · se creará al recuperar la conexión
            {:else if board.shares?.length}
              Compartido con {board.shares.map((s) => s.name).join(', ')}
            {:else}
              Solo tú ves este tablero
            {/if}
          </p>
        </div>
        {#if board.is_owner && !boardQueued}
          <div class="head-actions">
            <button type="button" class="primary" onclick={openAddPin}><Plus size={15} strokeWidth={1.5} /> Añadir</button>
            <button type="button" class="ghost" onclick={openShare} aria-label="Compartir tablero" title="Compartir tablero">
              <Users size={15} strokeWidth={1.5} /> Compartir
            </button>
            <button type="button" class="ghost" onclick={openRename} aria-label="Renombrar tablero" title="Renombrar tablero">
              <Pencil size={15} strokeWidth={1.5} />
            </button>
            <button type="button" class="ghost danger" onclick={deleteBoard} aria-label="Eliminar tablero" title="Eliminar tablero">
              <Trash2 size={15} strokeWidth={1.5} />
            </button>
          </div>
        {/if}
      </div>

      {#if board.pins?.length}
        <div class="pins-grid">
          {#each board.pins as pin (pin.id)}
            {@const meta = kindMeta(pin.kind)}
            <article class="pin-card" class:unavailable={!pin.available} class:queued={isTemp(pin.id)}>
              <div class="pin-head">
                <span class="pin-kind">
                  <meta.icon size={14} strokeWidth={1.5} />
                  {meta.label}
                </span>
                <span class="spacer"></span>
                {#if isTemp(pin.id)}
                  <span class="queued-tag">En cola</span>
                {:else if board.is_owner}
                  {#if pin.kind === 'note' || pin.kind === 'link'}
                    <button
                      type="button"
                      class="icon-btn"
                      onclick={() => openEditNote(pin)}
                      aria-label={pin.kind === 'link' ? 'Editar enlace' : 'Editar nota'}
                      title={pin.kind === 'link' ? 'Editar enlace' : 'Editar nota'}
                    >
                      <Pencil size={14} strokeWidth={1.5} />
                    </button>
                  {/if}
                  <button type="button" class="icon-btn danger" onclick={() => removePin(pin)} aria-label={`Quitar ${pinLabel(pin)}`} title="Quitar del tablero">
                    <X size={14} strokeWidth={1.5} />
                  </button>
                {/if}
              </div>

              {#if !pin.available}
                <p class="muted unavailable-text">{pin.reason || 'Este elemento ya no está disponible.'}</p>
              {:else if pin.kind === 'note'}
                {#if pin.title}<h4 class="pin-title">{pin.title}</h4>{/if}
                {#if pin.body}<div class="pin-body markdown-body">{@html renderMarkdown(pin.body)}</div>{/if}
              {:else if pin.kind === 'list' && pin.source?.list}
                {@const list = pin.source.list}
                <div class="pin-list-head">
                  <h4 class="pin-title">{list.name}</h4>
                  <span class="count-badge">{list.pending} {list.pending === 1 ? 'pendiente' : 'pendientes'}</span>
                </div>
                {#if list.items?.length}
                  <ul class="pin-items">
                    {#each list.items as item (item.id)}
                      <li>
                        <label class="check-row">
                          <input
                            type="checkbox"
                            checked={item.done}
                            disabled={!board.is_owner}
                            onchange={(e) => toggleListItem(pin, item, e.currentTarget.checked)}
                          />
                          <span class:done={item.done}>{item.text}</span>
                        </label>
                      </li>
                    {/each}
                  </ul>
                {:else}
                  <p class="muted small">Lista vacía.</p>
                {/if}
                <div class="pin-actions">
                  <button type="button" class="link-btn" onclick={() => openList(list)}>
                    Abrir lista <ExternalLink size={13} strokeWidth={1.5} />
                  </button>
                </div>
              {:else if pin.kind === 'recipe' && pin.source?.recipe}
                {@const recipe = pin.source.recipe}
                {#if recipe.photos?.[0]}
                  <button
                    type="button"
                    class="pin-photo-btn"
                    onclick={() => openPinPhotos(recipe.photos, 0)}
                    aria-label={`Ampliar foto de ${recipe.title}`}
                    title="Ampliar foto"
                  >
                    <img class="pin-photo" src={mediaUrl(recipe.photos[0].url)} alt={recipe.photos[0].caption || recipe.title} loading="lazy" />
                  </button>
                {/if}
                <h4 class="pin-title">{recipe.title}</h4>
                <p class="muted small">{(recipe.ingredients ?? []).length} ingredientes</p>
                <div class="pin-actions">
                  <button type="button" class="link-btn" onclick={() => (recipeOpen = recipe)}>
                    Ver receta <ExternalLink size={13} strokeWidth={1.5} />
                  </button>
                </div>
              {:else if pin.kind === 'medical_pending' && pin.source?.pending}
                {@const p = pin.source.pending}
                <label class="check-row">
                  <input
                    type="checkbox"
                    checked={p.done}
                    disabled={!board.is_owner}
                    onchange={(e) => togglePending(pin, e.currentTarget.checked)}
                  />
                  <span class:done={p.done}><strong>{p.title}</strong></span>
                </label>
                <p class="muted small">{p.kind_label} · {p.member_name}</p>
                {#if p.doctor || p.place}
                  <p class="muted small">
                    {#if p.doctor}{p.doctor}{/if}{#if p.doctor && p.place} · {/if}{#if p.place}<a class="map-link" href={mapsHref(p.place)} target="_blank" rel="noopener noreferrer" title="Abrir en Google Maps"><MapPin size={12} strokeWidth={1.5} /> {mapsLabel(p.place)}</a>{/if}
                  </p>
                {/if}
                {#if p.notes}<p class="pin-body">{p.notes}</p>{/if}
              {:else if pin.kind === 'followup' && pin.source?.followup}
                {@const f = pin.source.followup}
                {#if f.photos?.[0]}
                  <button
                    type="button"
                    class="pin-photo-btn"
                    onclick={() => openPinPhotos(f.photos, 0)}
                    aria-label={`Ampliar foto de ${f.title}`}
                    title="Ampliar foto"
                  >
                    <img class="pin-photo" src={mediaUrl(f.photos[0].url)} alt={f.photos[0].caption || f.title} loading="lazy" />
                  </button>
                {/if}
                <div class="source-badges">
                  <span class="kind-pill">{f.kind_label}</span>
                  <span class="status-badge {f.status}">{f.status_label}</span>
                </div>
                <h4 class="pin-title">{f.title}</h4>
                <p class="muted small">
                  {f.member_name}{f.doctor ? ` · ${f.doctor}` : ''}
                </p>
                {#if f.place}
                  <p class="muted small">
                    <a class="map-link" href={mapsHref(f.place)} target="_blank" rel="noopener noreferrer" title="Abrir en Google Maps">
                      <MapPin size={12} strokeWidth={1.5} /> {mapsLabel(f.place)}
                    </a>
                  </p>
                {/if}
                {#if f.next_date}<p class="muted small">Siguiente cita: {fmtShortDate(f.next_date)}</p>{/if}
                {#if f.notes}<p class="pin-body">{f.notes}</p>{/if}
                <div class="pin-actions">
                  <button type="button" class="link-btn" onclick={() => openHealth('followups')}>
                    Abrir en Salud <ExternalLink size={13} strokeWidth={1.5} />
                  </button>
                </div>
              {:else if pin.kind === 'appointment' && pin.source?.appointment}
                {@const a = pin.source.appointment}
                <div class="source-badges">
                  <span class="status-badge {a.status}">{a.status_label}</span>
                </div>
                <h4 class="pin-title">{a.title}</h4>
                <p class="muted small">{a.member_name} · {fmtDateTime(a.at)}</p>
                {#if a.doctor}
                  <p class="muted small">{a.doctor}</p>
                {/if}
                {#if a.place}
                  <p class="muted small">
                    <a class="map-link" href={mapsHref(a.place)} target="_blank" rel="noopener noreferrer" title="Abrir en Google Maps">
                      <MapPin size={12} strokeWidth={1.5} /> {mapsLabel(a.place)}
                    </a>
                  </p>
                {/if}
                {#if a.notes}<p class="pin-body">{a.notes}</p>{/if}
                <div class="pin-actions">
                  <button type="button" class="link-btn" onclick={() => openHealth('appointments')}>
                    Abrir en Salud <ExternalLink size={13} strokeWidth={1.5} />
                  </button>
                  {#if a.calendar_event_id}
                    <button type="button" class="link-btn" onclick={() => openCalendar(a.calendar_event_id)}>
                      En calendario <CalendarDays size={13} strokeWidth={1.5} />
                    </button>
                  {/if}
                </div>
              {:else if pin.kind === 'medical_study' && pin.source?.study}
                {@const st = pin.source.study}
                <div class="source-badges">
                  <span class="kind-pill">{st.kind_label}</span>
                </div>
                <h4 class="pin-title">{st.title}</h4>
                <p class="muted small">
                  {st.member_name}{st.day ? ` · ${fmtShortDate(st.day)}` : ''}
                </p>
                {#if st.provider}
                  <p class="muted small">
                    <a class="map-link" href={mapsHref(st.provider)} target="_blank" rel="noopener noreferrer" title="Abrir en Google Maps">
                      <MapPin size={12} strokeWidth={1.5} /> {mapsLabel(st.provider)}
                    </a>
                  </p>
                {/if}
                {#if st.notes}<p class="pin-body">{st.notes}</p>{/if}
                <div class="pin-actions">
                  {#if st.url}
                    <button
                      type="button"
                      class="link-btn"
                      onclick={() => downloadDoc(st.url, st.filename || st.title)}
                      disabled={downloading === st.url}
                    >
                      {downloading === st.url ? 'Abriendo…' : 'Abrir estudio'} <Download size={13} strokeWidth={1.5} />
                    </button>
                  {/if}
                  <button type="button" class="link-btn" onclick={() => openHealth('records')}>
                    Ver en Salud <ExternalLink size={13} strokeWidth={1.5} />
                  </button>
                </div>
              {:else if pin.kind === 'document' && pin.source?.document}
                {@const doc = pin.source.document}
                <div class="diet-row">
                  <FileText size={18} strokeWidth={1.5} />
                  <div>
                    <h4 class="pin-title">{doc.name}</h4>
                    <p class="muted small">Documento</p>
                  </div>
                </div>
                <div class="pin-actions">
                  <button
                    type="button"
                    class="link-btn"
                    onclick={() => downloadDoc(doc.url, doc.name)}
                    disabled={downloading === doc.url}
                  >
                    {downloading === doc.url ? 'Abriendo…' : 'Abrir documento'} <Download size={13} strokeWidth={1.5} />
                  </button>
                  <button type="button" class="link-btn" onclick={openDocuments}>
                    Ver en Documentos <ExternalLink size={13} strokeWidth={1.5} />
                  </button>
                </div>
              {:else if pin.kind === 'event' && pin.source?.event}
                {@const ev = pin.source.event}
                <div class="source-badges">
                  <span class="kind-pill">Evento</span>
                  {#if ev.recurrence}<span class="status-badge rescheduled">{recurrenceText(ev.recurrence)}</span>{/if}
                  {#if ev.all_day}<span class="status-badge">Todo el día</span>{/if}
                </div>
                <h4 class="pin-title">{ev.title}</h4>
                <p class="muted small">
                  {fmtDateTime(ev.start)}{ev.member_name ? ` · ${ev.member_name}` : ''}
                </p>
                {#if ev.notes}<p class="pin-body">{ev.notes}</p>{/if}
                <div class="pin-actions">
                  <button type="button" class="link-btn" onclick={() => openCalendar(ev.base_id ?? ev.id)}>
                    Abrir en calendario <CalendarDays size={13} strokeWidth={1.5} />
                  </button>
                </div>
              {:else if pin.kind === 'birthday' && pin.source?.birthday}
                {@const b = pin.source.birthday}
                <div class="source-badges">
                  <span class="kind-pill">Cumpleaños</span>
                  {#if b.days_left != null}
                    <span class="status-badge {b.days_left <= 7 ? 'rescheduled' : ''}">
                      {b.days_left === 0 ? 'Hoy' : b.days_left === 1 ? 'Mañana' : `En ${b.days_left} días`}
                    </span>
                  {/if}
                </div>
                <h4 class="pin-title">{b.name}</h4>
                <p class="muted small">
                  Cumple el {fmtShortDate(b.birthday)}{b.turning != null ? ` · cumple ${b.turning}` : ''}
                </p>
                <div class="pin-actions">
                  <button type="button" class="link-btn" onclick={() => openView('family')}>
                    Ver en Familia <ExternalLink size={13} strokeWidth={1.5} />
                  </button>
                </div>
              {:else if pin.kind === 'link'}
                {@const url = pin.source?.link?.url || pin.body}
                {@const title = pin.title || pin.source?.link?.title || url}
                <div class="source-badges"><span class="kind-pill">Enlace</span></div>
                <h4 class="pin-title">{title}</h4>
                <p class="muted small link-url">{url}</p>
                <div class="pin-actions">
                  <a class="link-btn" href={url} target="_blank" rel="noopener noreferrer">
                    Abrir enlace <ExternalLink size={13} strokeWidth={1.5} />
                  </a>
                </div>
              {:else if pin.kind === 'photo' && pin.source?.photo}
                {@const ph = pin.source.photo}
                {#if ph.is_video}
                  <div class="diet-row">
                    <FileText size={18} strokeWidth={1.5} />
                    <div>
                      <h4 class="pin-title">{ph.caption || 'Vídeo'}</h4>
                      <p class="muted small">{ph.source_label} · {ph.member_name}</p>
                    </div>
                  </div>
                {:else}
                  <button
                    type="button"
                    class="pin-photo-btn"
                    onclick={() => openPhoto(mediaUrl(ph.url || ph.thumb), ph.caption || 'Foto de la galería')}
                    aria-label={`Ampliar foto ${ph.caption || 'de la galería'}`}
                    title="Ampliar foto"
                  >
                    <img class="pin-photo" src={mediaUrl(ph.thumb || ph.url)} alt={ph.caption || 'Foto de la galería'} loading="lazy" />
                  </button>
                  {#if ph.caption}<h4 class="pin-title">{ph.caption}</h4>{/if}
                  <p class="muted small">{ph.source_label} · {ph.member_name}</p>
                {/if}
                <div class="pin-actions">
                  <button type="button" class="link-btn" onclick={() => openView('gallery')}>
                    Abrir en Galería <ExternalLink size={13} strokeWidth={1.5} />
                  </button>
                </div>
              {:else if pin.kind === 'task' && pin.source?.task}
                {@const t = pin.source.task}
                {@const due = dueInfo(t.due_date)}
                <div class="source-badges">
                  <span class="kind-pill">{t.list_name}</span>
                  <span class="status-badge {t.done ? 'done' : due.cls}">{t.done ? 'Hecha' : due.text}</span>
                </div>
                <label class="check-row">
                  <input
                    type="checkbox"
                    checked={t.done}
                    disabled={!board.is_owner}
                    onchange={(e) => toggleTask(pin, e.currentTarget.checked)}
                  />
                  <span class:done={t.done}><strong>{t.text}</strong></span>
                </label>
                {#if t.member_name}<p class="muted small">{t.member_name}</p>{/if}
                <div class="pin-actions">
                  <button
                    type="button"
                    class="link-btn"
                    onclick={() => openList({ id: t.list_id, kind: t.list_kind, name: t.list_name })}
                  >
                    Abrir en Listas <ExternalLink size={13} strokeWidth={1.5} />
                  </button>
                </div>
              {:else if pin.kind === 'medication' && pin.source?.medication}
                {@const med = pin.source.medication}
                <div class="source-badges">
                  <span class="kind-pill">Medicación</span>
                  <span class="status-badge {med.active === false ? 'cancelled' : 'done'}">
                    {med.active === false ? 'Finalizada' : 'Activa'}
                  </span>
                </div>
                <h4 class="pin-title">{med.title}</h4>
                {#if med.dose || med.frequency}
                  <p class="pin-body">{med.dose || 'Sin dosis'}{med.frequency ? ` · ${med.frequency}` : ''}</p>
                {/if}
                <p class="muted small">
                  {med.member_name}{med.end_date ? ` · hasta ${fmtShortDate(med.end_date)}` : ''}
                </p>
                {#if med.detail}<p class="muted small">{med.detail}</p>{/if}
                <div class="pin-actions">
                  <button type="button" class="link-btn" onclick={() => openHealth('records')}>
                    Abrir en Salud <ExternalLink size={13} strokeWidth={1.5} />
                  </button>
                </div>
              {:else if pin.kind === 'contact' && pin.source?.contact}
                {@const c = pin.source.contact}
                <div class="source-badges">
                  <span class="kind-pill">{c.relation || 'Contacto'}</span>
                </div>
                <h4 class="pin-title">{c.name}</h4>
                {#if c.phone}<p class="pin-body contact-line">{c.phone}</p>{/if}
                {#if c.email}<p class="muted small">{c.email}</p>{/if}
                {#if c.address}
                  <p class="muted small">
                    <a class="map-link" href={mapsHref(c.address)} target="_blank" rel="noopener noreferrer" title="Abrir en Google Maps">
                      <MapPin size={12} strokeWidth={1.5} /> {mapsLabel(c.address)}
                    </a>
                  </p>
                {/if}
                {#if c.notes}<p class="muted small">{c.notes}</p>{/if}
                <div class="pin-actions">
                  {#if c.phone}
                    <a class="link-btn" href={`tel:${c.phone.replace(/\s+/g, '')}`}>
                      Llamar <Contact size={13} strokeWidth={1.5} />
                    </a>
                  {/if}
                  <button type="button" class="link-btn" onclick={() => openView('contacts')}>
                    Ver en Contactos <ExternalLink size={13} strokeWidth={1.5} />
                  </button>
                </div>
              {:else if pin.kind === 'first_aid' && pin.source?.first_aid}
                {@const item = pin.source.first_aid}
                {@const exp = expiryInfo(item.expires_at)}
                {#if item.image_url}
                  <button
                    type="button"
                    class="pin-photo-btn"
                    onclick={() => openPhoto(mediaUrl(item.image_url), item.name)}
                    aria-label={`Ampliar foto de ${item.name}`}
                    title="Ampliar foto"
                  >
                    <img class="pin-photo" src={mediaUrl(item.image_url)} alt={item.name} loading="lazy" />
                  </button>
                {/if}
                <div class="source-badges">
                  <span class="kind-pill">{item.category_label}</span>
                  <span class="status-badge {exp.cls}">{exp.text}</span>
                </div>
                <h4 class="pin-title">{item.name}</h4>
                <p class="muted small">
                  {item.quantity ? `${item.quantity} · ` : ''}{item.expires_at ? `Caduca ${fmtShortDate(item.expires_at)}` : 'Sin caducidad'}{item.location ? ` · ${item.location}` : ''}
                </p>
                {#if item.uses}<p class="pin-body">{item.uses}</p>{/if}
                {#if item.notes}<p class="muted small">{item.notes}</p>{/if}
                <div class="pin-actions">
                  <button type="button" class="link-btn" onclick={() => openView('botiquin')}>
                    Abrir en Botiquín <ExternalLink size={13} strokeWidth={1.5} />
                  </button>
                </div>
              {:else if pin.kind === 'diet' && pin.source?.diet}
                {@const diet = pin.source.diet}
                <div class="diet-row">
                  <FileText size={18} strokeWidth={1.5} />
                  <div>
                    <h4 class="pin-title">{diet.title || diet.original_name}</h4>
                    <p class="muted small">{diet.member_name} · {diet.original_name}</p>
                  </div>
                </div>
                <div class="pin-actions">
                  <a class="link-btn" href={mediaUrl(diet.url)} target="_blank" rel="noopener">
                    Abrir dieta <ExternalLink size={13} strokeWidth={1.5} />
                  </a>
                </div>
              {/if}
            </article>
          {/each}
        </div>
      {:else}
        <section class="card empty-board">
          <p class="muted">
            {board.is_owner
              ? 'Este tablero está vacío. Añade una nota, una lista, una receta, un evento, un cumpleaños, un enlace, una foto, una tarea con fecha, un documento, salud o una dieta.'
              : 'Este tablero todavía no tiene nada fijado.'}
          </p>
          {#if board.is_owner && !boardQueued}
            <button type="button" class="primary" onclick={openAddPin}><Plus size={15} strokeWidth={1.5} /> Añadir al tablero</button>
          {/if}
        </section>
      {/if}
    {/if}
  {/if}

  {#if recipeOpen}
    <RecipeModal recipe={recipeOpen} onclose={() => (recipeOpen = null)} />
  {/if}

  {#if boardModal}
    <!-- unslop-anything-ignore clickable-div -->
    <div
      class="overlay"
      use:backguard={closeBoardModal}
      role="dialog"
      aria-modal="true"
      tabindex="-1"
      onclick={(e) => e.target === e.currentTarget && closeBoardModal()}
      onkeydown={(e) => e.key === 'Escape' && closeBoardModal()}
    >
      <form class="modal" onsubmit={submitBoard}>
        <h3>{boardModal.mode === 'rename' ? 'Renombrar tablero' : 'Nuevo tablero'}</h3>
        <label>
          Nombre del tablero
          <input
            type="text"
            bind:value={boardName}
            maxlength="60"
            placeholder="Ej. Pendientes de casa"
            aria-label="Nombre del tablero"
            required
          />
        </label>
        {#if modalError}<p class="error">{modalError}</p>{/if}
        <div class="actions">
          <span class="spacer"></span>
          <button type="button" onclick={closeBoardModal}>Cancelar</button>
          <button type="submit" class="primary" disabled={boardBusy}>
            {boardBusy ? 'Guardando…' : boardModal.mode === 'rename' ? 'Guardar' : 'Crear tablero'}
          </button>
        </div>
      </form>
    </div>
  {/if}

  {#if shareOpen && board}
    <!-- unslop-anything-ignore clickable-div -->
    <div
      class="overlay"
      use:backguard={closeShare}
      role="dialog"
      aria-modal="true"
      tabindex="-1"
      onclick={(e) => e.target === e.currentTarget && closeShare()}
      onkeydown={(e) => e.key === 'Escape' && closeShare()}
    >
      <form class="modal" onsubmit={saveShares}>
        <h3>Compartir «{board.name}»</h3>
        <p class="hint">
          Quien lo reciba verá el tablero en su pestaña Tablero, en solo lectura.
          Las listas privadas nunca se muestran a otras personas.
        </p>
        {#if shareableMembers.length}
          {#each shareableMembers as m (m.id)}
            <label class="check-row">
              <input
                type="checkbox"
                checked={shareIds.includes(m.id)}
                onchange={(e) => toggleShare(m.id, e.currentTarget.checked)}
              />
              <span>{m.name}{#if m.last_name} {m.last_name}{/if}</span>
            </label>
          {/each}
        {:else}
          <p class="muted">No hay otros miembros en la familia.</p>
        {/if}
        {#if modalError}<p class="error">{modalError}</p>{/if}
        <div class="actions">
          <span class="spacer"></span>
          <button type="button" onclick={closeShare}>Cancelar</button>
          <button type="submit" class="primary" disabled={shareBusy}>
            {shareBusy ? 'Guardando…' : 'Guardar'}
          </button>
        </div>
      </form>
    </div>
  {/if}

  {#if pinModal}
    <!-- unslop-anything-ignore clickable-div -->
    <div
      class="overlay"
      use:backguard={closePinModal}
      role="dialog"
      aria-modal="true"
      tabindex="-1"
      onclick={(e) => e.target === e.currentTarget && closePinModal()}
      onkeydown={(e) => e.key === 'Escape' && closePinModal()}
    >
      <form class="modal" onsubmit={submitPin}>
        <h3>
          {pinModal.mode === 'edit'
            ? pinModal.pin.kind === 'link'
              ? 'Editar enlace'
              : 'Editar nota'
            : 'Añadir al tablero'}
        </h3>
        {#if pinModal.mode === 'add'}
          <div class="kind-tabs" role="group" aria-label="Tipo de elemento">
            {#each PIN_KINDS as k (k.key)}
              {@const KI = k.icon}
              <button
                type="button"
                class:active={pinKind === k.key}
                aria-pressed={pinKind === k.key}
                onclick={() => choosePinKind(k.key)}
              >
                <KI size={14} strokeWidth={1.5} /> {k.label}
              </button>
            {/each}
          </div>
        {/if}

        {#if pinModal.mode === 'edit' || pinKind === 'note' || pinKind === 'link'}
          <label>
            Título (opcional)
            <input
              type="text"
              bind:value={noteTitle}
              maxlength="120"
              placeholder={linkForm ? 'Ej. Receta de pasta' : 'Ej. Llamar al fontanero'}
              aria-label={linkForm ? 'Título del enlace' : 'Título de la nota'}
            />
          </label>
          {#if linkForm}
            <label>
              Enlace
              <input
                type="text"
                inputmode="url"
                bind:value={noteBody}
                maxlength="2000"
                placeholder="https://…"
                aria-label="Enlace"
              />
            </label>
          {:else}
            <MarkdownEditor
              bind:value={noteBody}
              label="Nota"
              ariaLabel="Texto de la nota"
              placeholder="Escribe la nota…"
              maxlength={2000}
              rows={4}
            />
          {/if}
        {:else if pickLoading}
          <p class="loading"><Loader2 size={15} strokeWidth={1.5} class="spin" /> Cargando…</p>
        {:else if pickError}
          <p class="error">{pickError}</p>
        {:else}
          <label>
            {pickLabel}
            <select bind:value={selectedRef} aria-label={pickLabel}>
              <option value="">Elige una opción…</option>
              {#each pickOptions as opt (opt.value)}
                <option value={opt.value}>{opt.label}</option>
              {/each}
            </select>
          </label>
          {#if pickEmpty}<p class="muted small">{pickEmpty}</p>{/if}
        {/if}

        {#if modalError}<p class="error">{modalError}</p>{/if}
        <div class="actions">
          <span class="spacer"></span>
          <button type="button" onclick={closePinModal}>Cancelar</button>
          <button type="submit" class="primary" disabled={pinBusy || pickLoading}>
            {pinBusy
              ? 'Guardando…'
              : pinModal.mode === 'edit'
                ? linkForm
                  ? 'Guardar enlace'
                  : 'Guardar nota'
                : pinKind === 'note'
                  ? 'Fijar nota'
                  : pinKind === 'link'
                    ? 'Fijar enlace'
                    : 'Fijar en el tablero'}
          </button>
        </div>
      </form>
    </div>
  {/if}
</div>

<style>
  .board-view {
    display: flex;
    flex-direction: column;
    gap: 1rem;
  }

  .page-head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 1rem;
  }

  .page-head h2 {
    margin: 0 0 0.2rem;
  }

  .page-head p {
    margin: 0;
  }

  .loading {
    display: inline-flex;
    align-items: center;
    gap: 0.5rem;
    color: var(--muted);
    font-size: 0.9rem;
    margin: 0.4rem 0;
  }

  .notice-inline {
    margin: 0;
    padding: 0.5rem 0.75rem;
    border: 1px solid var(--border);
    border-radius: var(--radius);
    background: var(--surface-2);
    color: var(--primary);
    font-size: 0.85rem;
  }

  .empty-state,
  .empty-board {
    padding: 2rem 1.25rem;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 0.7rem;
    text-align: center;
  }

  .empty-state h3 {
    margin: 0;
    font-size: 1.05rem;
  }

  .empty-state p {
    margin: 0;
    max-width: 46ch;
  }

  .empty-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 2.6rem;
    height: 2.6rem;
    border-radius: 999px;
    border: 1px solid var(--border);
    background: var(--surface-2);
    color: var(--primary);
  }

  .boards-bar {
    display: flex;
    gap: 0.45rem;
    overflow-x: auto;
    padding-bottom: 0.2rem;
    scrollbar-width: thin;
  }

  .board-tab {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    flex: 0 0 auto;
    padding: 0.45rem 0.8rem;
    border: 1px solid var(--border);
    border-radius: 999px;
    background: var(--surface);
    color: var(--body);
    cursor: pointer;
    white-space: nowrap;
  }

  .board-tab:hover {
    border-color: var(--border-strong);
    color: var(--text);
  }

  .board-tab.active {
    border-color: var(--primary);
    background: var(--primary-soft);
    color: var(--text-strong);
  }

  .board-tab.new {
    border-style: dashed;
    color: var(--muted);
  }

  .tab-name {
    max-width: 42vw;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .queued-tag {
    font-size: 0.7rem;
    padding: 0.05rem 0.4rem;
    border-radius: 999px;
    border: 1px solid var(--border);
    color: var(--warn);
    white-space: nowrap;
  }

  .board-head {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-start;
    justify-content: space-between;
    gap: 0.75rem;
  }

  .board-title h3 {
    margin: 0 0 0.15rem;
    font-size: 1.15rem;
  }

  .board-title p {
    margin: 0;
  }

  .head-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.4rem;
  }

  .head-actions button {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
  }

  .pins-grid {
    columns: 260px;
    column-gap: 0.85rem;
  }

  .pin-card {
    break-inside: avoid;
    margin: 0 0 0.85rem;
    padding: 0.85rem 0.9rem;
    border: 1px solid var(--border);
    border-radius: var(--radius);
    background: var(--surface-2);
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
  }

  .pin-card.queued {
    opacity: 0.8;
  }

  .pin-card.unavailable {
    border-style: dashed;
  }

  .pin-head {
    display: flex;
    align-items: center;
    gap: 0.35rem;
  }

  .pin-kind {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    font-size: 0.72rem;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: var(--muted);
  }

  .spacer {
    flex: 1;
  }

  .icon-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    width: 1.7rem;
    height: 1.7rem;
    padding: 0;
    border: 1px solid transparent;
    border-radius: var(--radius-sm);
    background: transparent;
    color: var(--muted);
    cursor: pointer;
  }

  .icon-btn:hover {
    border-color: var(--border);
    color: var(--text);
  }

  .icon-btn.danger:hover {
    color: var(--danger);
  }

  .pin-title {
    margin: 0;
    font-size: 0.98rem;
    font-weight: 600;
    letter-spacing: -0.01em;
    overflow-wrap: anywhere;
  }

  .pin-body {
    margin: 0;
    color: var(--body);
    font-size: 0.9rem;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }

  .pin-list-head {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 0.5rem;
  }

  .count-badge {
    flex-shrink: 0;
    font-size: 0.72rem;
    padding: 0.08rem 0.45rem;
    border-radius: 999px;
    border: 1px solid var(--border);
    color: var(--muted);
    white-space: nowrap;
  }

  .pin-items {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
  }

  .check-row {
    display: flex;
    flex-direction: row;
    align-items: center;
    gap: 0.5rem;
    font-size: 0.88rem;
    cursor: pointer;
  }

  .check-row input[type='checkbox'] {
    width: 17px;
    height: 17px;
    min-width: 17px;
    margin: 0;
    accent-color: var(--primary);
    flex-shrink: 0;
  }

  .done {
    text-decoration: line-through;
    color: var(--muted);
  }

  .pin-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem;
    margin-top: 0.1rem;
  }

  .source-badges {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.3rem;
  }

  .kind-pill {
    font-size: 0.7rem;
    font-weight: 600;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    color: var(--text-strong, var(--text));
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 0.06rem 0.45rem;
  }

  .status-badge {
    font-size: 0.68rem;
    border-radius: 999px;
    padding: 0.05rem 0.45rem;
    border: 1px solid var(--border);
    color: var(--muted);
    white-space: nowrap;
  }

  .status-badge.done {
    color: var(--ok);
    border-color: rgb(0 217 146 / 0.35);
  }

  .status-badge.missed,
  .status-badge.cancelled {
    color: var(--danger);
    border-color: rgb(229 83 75 / 0.4);
  }

  .status-badge.rescheduled {
    color: var(--warn);
    border-color: rgb(232 163 61 / 0.4);
  }

  .link-btn:disabled {
    opacity: 0.6;
    cursor: default;
  }

  .link-url {
    overflow-wrap: anywhere;
  }

  .map-link {
    display: inline-flex;
    align-items: center;
    gap: 0.25rem;
    color: var(--primary);
    text-decoration: none;
    overflow-wrap: anywhere;
  }

  .map-link:hover {
    text-decoration: underline;
  }

  .contact-line {
    font-weight: 600;
  }

  .dot {
    width: 0.55rem;
    height: 0.55rem;
    border-radius: 50%;
    flex-shrink: 0;
  }

  .link-btn {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    padding: 0;
    border: none;
    background: transparent;
    color: var(--primary);
    font-size: 0.85rem;
    cursor: pointer;
    text-decoration: none;
  }

  .link-btn:hover {
    color: var(--primary-hover);
    text-decoration: underline;
  }

  .pin-photo-btn {
    display: block;
    width: 100%;
    padding: 0;
    border: none;
    border-radius: var(--radius-sm);
    background: none;
    cursor: zoom-in;
    overflow: hidden;
  }

  .pin-photo-btn:hover .pin-photo {
    transform: scale(1.02);
  }

  .pin-photo-btn:focus-visible {
    outline: 2px solid var(--primary);
    outline-offset: 2px;
  }

  .pin-photo {
    display: block;
    width: 100%;
    max-height: 180px;
    object-fit: cover;
    border-radius: var(--radius-sm);
    border: 1px solid var(--border);
    background: var(--surface);
    transition: transform 0.18s ease;
  }

  .diet-row {
    display: flex;
    align-items: flex-start;
    gap: 0.6rem;
    color: var(--muted);
  }

  .diet-row > div {
    min-width: 0;
  }

  .unavailable-text {
    margin: 0;
    font-size: 0.88rem;
  }

  .overlay {
    position: fixed;
    inset: 0;
    z-index: 60;
    display: grid;
    place-items: center;
    padding: 1rem;
    background: rgb(0 0 0 / 0.58);
    animation: fw-fade-in 0.14s ease;
  }

  .modal {
    width: min(460px, 100%);
    max-height: 88dvh;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    padding: 1.1rem;
    border: 1px solid var(--border);
    border-radius: var(--radius);
    background: var(--surface);
    animation: fw-modal-in 0.16s ease;
  }

  .modal > * {
    flex-shrink: 0;
  }

  .modal h3 {
    margin: 0;
    font-size: 1rem;
  }

  .modal label {
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
    font-size: 0.88rem;
    color: var(--body);
  }

  .modal .check-row {
    color: var(--text);
  }

  .modal .hint {
    margin: 0;
    font-size: 0.85rem;
    color: var(--muted);
  }

  .kind-tabs {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
  }

  .kind-tabs button {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    padding: 0.35rem 0.6rem;
    border: 1px solid var(--border);
    border-radius: 999px;
    background: var(--surface-2);
    color: var(--body);
    font-size: 0.8rem;
    cursor: pointer;
  }

  .kind-tabs button.active {
    border-color: var(--primary);
    background: var(--primary-soft);
    color: var(--text-strong);
  }

  .actions {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    margin-top: 0.2rem;
  }

  .actions button {
    padding: 0.45rem 0.8rem;
    border-radius: var(--radius-sm);
  }

  @media (max-width: 600px) {
    .pins-grid {
      columns: 1;
    }
  }

  @media (prefers-reduced-motion: reduce) {
    .overlay,
    .modal {
      animation: none;
    }
  }
</style>
