<script>
  import { backguard } from '../lib/backguard.js';
  import { api, session } from '../lib/api.svelte.js';
  import { tempId, reconcile } from '../lib/optimistic.js';
  import { on } from '../lib/realtime.js';
  import CouponImageDesigner from './CouponImageDesigner.svelte';
  import {
    Award,
    TrendingUp,
    History,
    ShoppingBag,
    Ticket,
    Plus,
    Pencil,
    Check,
    X,
    Upload,
    Wand2,
    Gift,
    HeartHandshake,
    Clock,
    CircleCheck,
    CircleX,
    Ban,
    RotateCcw,
    Settings2,
    Sparkles,
    ListChecks,
    Flame,
    Trophy,
    CalendarCheck,
    CalendarDays,
    Coins,
    PiggyBank,
    Crown,
    Heart,
    Target,
    Send,
    Medal,
    HandCoins,
  } from 'lucide-svelte';

  let { initialTab = null } = $props();

  const TABS = [
    { key: 'summary', label: 'Resumen' },
    { key: 'shop', label: 'Tienda' },
    { key: 'coupons', label: 'Mis cupones' },
    { key: 'achievements', label: 'Logros' },
    { key: 'challenges', label: 'Retos' },
    { key: 'gifts', label: 'Regalos' },
    { key: 'admin', label: 'Administrar' },
  ];

  const ACHIEVEMENT_ICONS = {
    sparkles: Sparkles,
    'list-checks': ListChecks,
    flame: Flame,
    trophy: Trophy,
    'calendar-check': CalendarCheck,
    'calendar-days': CalendarDays,
    coins: Coins,
    'piggy-bank': PiggyBank,
    crown: Crown,
    ticket: Ticket,
    gift: Gift,
    heart: Heart,
    target: Target,
  };

  const METRIC_FALLBACK = [
    { value: 'tasks', label: 'Tareas completadas' },
    { value: 'task_points', label: 'Puntos ganados con tareas' },
    { value: 'coupons', label: 'Cupones completados' },
    { value: 'gift_points', label: 'Puntos regalados' },
  ];

  const CHALLENGE_STATUS = {
    active: 'En curso',
    upcoming: 'Próximo',
    ended: 'Finalizado',
    inactive: 'Inactivo',
  };

  const STATUS_LABEL = {
    pending: 'Pendiente de aprobación',
    active: 'Disponible',
    fulfilled: 'Cumplido, por confirmar',
    completed: 'Completado',
    rejected: 'Rechazado',
    cancelled: 'Cancelado',
    expired: 'Caducado',
  };

  const ACTION_CONFIG = {
    accept: { status: 'active', label: 'Disponible', toast: 'Cupón aceptado' },
    reject: {
      status: 'rejected',
      label: 'Rechazado',
      toast: 'Cupón rechazado y puntos devueltos',
      refund: true,
    },
    fulfill: {
      status: 'fulfilled',
      label: 'Cumplido, por confirmar',
      toast: 'Marcado como cumplido',
    },
    confirm: { status: 'completed', label: 'Completado', toast: 'Cupón confirmado' },
    use: { status: 'completed', label: 'Completado', toast: 'Cupón usado' },
    cancel: {
      status: 'cancelled',
      label: 'Cancelado',
      toast: 'Cupón cancelado y puntos devueltos',
      refund: true,
    },
  };

  let tab = $state('summary');
  $effect(() => {
    if (initialTab) tab = initialTab;
  });

  let summary = $state(null);
  let summaryLoading = $state(true);
  let error = $state('');
  let toast = $state('');
  let toastTimer = null;

  let selectedId = $state(null);
  let history = $state(null);
  let historyLoading = $state(false);

  let templates = $state([]);
  let templatesLoading = $state(false);
  let couponsData = $state(null);
  let couponsLoading = $state(true);
  let actionBusy = $state({});
  let actionErrors = $state({});
  let resolveDrafts = $state({});

  let adjustMemberId = $state(session.member?.id ?? '');
  let adjustDelta = $state('');
  let adjustReason = $state('');
  let adjustBusy = $state(false);
  let adjustError = $state('');

  let summaryBeforeAdjust = null;
  let historyBeforeAdjust = null;

  // --- logros ---
  let achievementsData = $state(null);
  let achievementsLoading = $state(true);

  // --- retos ---
  let challengesData = $state(null);
  let challengesLoading = $state(true);
  let challengeFormOpen = $state(false);
  let editingChallengeId = $state(null);
  let challengeForm = $state({
    title: '',
    description: '',
    metric: 'tasks',
    target: 5,
    reward_points: 10,
    starts_at: '',
    ends_at: '',
    active: true,
    error: '',
    busy: false,
  });

  // --- regalos ---
  let giftsData = $state(null);
  let giftsLoading = $state(true);
  let giftForm = $state({ recipient_id: '', amount: '', message: '', error: '', busy: false });

  // --- tienda y cupón a medida ---
  let customOpen = $state(false);
  let customFileInput = $state(null);
  let custom = $state({
    title: '',
    description: '',
    kind: 'reward',
    cost: 15,
    fulfiller_id: '',
    imageBlob: null,
    imagePreview: '',
    removeImage: false,
    busy: false,
    error: '',
  });

  let buyTemplate = $state(null);
  let buyFulfiller = $state('');
  let buyError = $state('');
  let buyingId = $state(null);

  // --- catálogo del admin ---
  let templateFormOpen = $state(false);
  let editingTemplateId = $state(null);
  let tplFileInput = $state(null);
  let tplForm = $state({
    title: '',
    description: '',
    kind: 'reward',
    cost: 15,
    fulfiller_id: '',
    active: true,
    imageBlob: null,
    imagePreview: '',
    removeImage: false,
    busy: false,
    error: '',
  });

  // --- diseñador de imagen ---
  let designerOpen = $state(false);
  let designerTarget = $state('custom');
  let designerTitle = $state('');
  let designerSubtitle = $state('');

  function showToast(text) {
    clearTimeout(toastTimer);
    toast = text;
    toastTimer = setTimeout(() => (toast = ''), 2800);
  }

  function fmtNumber(n) {
    return Number(n ?? 0).toLocaleString('es-ES');
  }

  function fmtDelta(n) {
    const value = Number(n ?? 0);
    return `${value > 0 ? '+' : ''}${fmtNumber(value)}`;
  }

  function fmtDate(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    return d.toLocaleDateString('es-ES', {
      day: 'numeric',
      month: 'short',
      hour: '2-digit',
      minute: '2-digit',
    });
  }

  function fmtDay(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    return d.toLocaleDateString('es-ES', { day: 'numeric', month: 'short' });
  }

  function kindLabel(entry) {
    if (entry.kind === 'task_done') return 'Tarea completada';
    if (entry.kind === 'task_reopen') return 'Tarea reabierta';
    if (entry.kind === 'adjustment') return 'Ajuste manual';
    if (entry.kind === 'coupon_purchase') return 'Compra de cupón';
    if (entry.kind === 'coupon_refund') return 'Reembolso de cupón';
    if (entry.kind === 'achievement') return 'Logro desbloqueado';
    if (entry.kind === 'challenge') return 'Reto superado';
    if (entry.kind === 'gift_sent') return 'Regalo enviado';
    if (entry.kind === 'gift_received') return 'Regalo recibido';
    return 'Movimiento';
  }

  function todayIso(offsetDays = 0) {
    const d = new Date();
    d.setDate(d.getDate() + offsetDays);
    const pad = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  }

  function memberName(memberId) {
    const m = membersList.find((x) => x.member_id === Number(memberId));
    return m?.name ?? '';
  }

  function statusClass(status) {
    return `st-${status || 'pending'}`;
  }

  async function loadSummary() {
    try {
      const data = await api.get('/api/points/summary');
      summary = data;
      error = '';
      const myTotal = data.members?.find(
        (m) => m.member_id === session.member?.id
      )?.total;
      if (couponsData && myTotal != null) {
        couponsData = { ...couponsData, balance: myTotal };
      }
      if (!selectedId) selectedId = session.member?.id ?? data.members?.[0]?.member_id ?? null;
      if (!adjustMemberId) adjustMemberId = session.member?.id ?? '';
    } catch (err) {
      error = err.message;
    } finally {
      summaryLoading = false;
    }
  }

  async function loadHistory(memberId) {
    if (!memberId) return;
    historyLoading = true;
    try {
      history = await api.get(`/api/points/history?member_id=${memberId}`);
    } catch (err) {
      error = err.message;
    } finally {
      historyLoading = false;
    }
  }

  async function loadTemplates() {
    templatesLoading = true;
    try {
      const query = session.member?.is_admin ? '?include_inactive=1' : '';
      templates = await api.get(`/api/coupons/templates${query}`);
    } catch (err) {
      error = err.message;
    } finally {
      templatesLoading = false;
    }
  }

  function ensureResolveDrafts(rows) {
    const next = { ...resolveDrafts };
    let changed = false;
    for (const c of rows) {
      if (!next[c.id]) {
        next[c.id] = { action: 'complete', refund: false, note: '' };
        changed = true;
      }
    }
    if (changed) resolveDrafts = next;
  }

  async function loadCoupons() {
    couponsLoading = true;
    try {
      const data = await api.get('/api/coupons');
      couponsData = data;
      ensureResolveDrafts(data.all ?? []);
    } catch (err) {
      error = err.message;
    } finally {
      couponsLoading = false;
    }
  }

  $effect(() => {
    const id = selectedId;
    if (id) loadHistory(id);
  });

  async function loadAchievements() {
    achievementsLoading = true;
    try {
      achievementsData = await api.get('/api/achievements');
    } catch (err) {
      error = err.message;
    } finally {
      achievementsLoading = false;
    }
  }

  async function loadChallenges() {
    challengesLoading = true;
    try {
      const includeInactive = session.member?.is_admin ? '?include_inactive=1' : '';
      challengesData = await api.get(`/api/challenges${includeInactive}`);
    } catch (err) {
      error = err.message;
    } finally {
      challengesLoading = false;
    }
  }

  async function loadGifts() {
    giftsLoading = true;
    try {
      giftsData = await api.get('/api/gifts');
    } catch (err) {
      error = err.message;
    } finally {
      giftsLoading = false;
    }
  }

  $effect(() => {
    loadSummary();
    loadTemplates();
    loadCoupons();
    loadAchievements();
    loadChallenges();
    loadGifts();
    const offPoints = on('points.updated', () => {
      loadSummary();
      const id = selectedId;
      if (id) loadHistory(id);
    });
    const offCoupons = on('coupons.updated', () => {
      loadCoupons();
      loadTemplates();
    });
    const offAchievements = on('achievements.updated', () => {
      loadAchievements();
      loadSummary();
    });
    const offChallenges = on('challenges.updated', () => {
      loadChallenges();
      loadSummary();
    });
    const offGifts = on('gifts.updated', () => {
      loadGifts();
      loadSummary();
    });
    return () => {
      offPoints();
      offCoupons();
      offAchievements();
      offChallenges();
      offGifts();
      clearTimeout(toastTimer);
    };
  });

  const membersList = $derived(summary?.members ?? []);
  const otherMembers = $derived(
    membersList.filter((m) => m.member_id !== session.member?.id)
  );
  const maxWeek = $derived(Math.max(1, ...membersList.map((m) => Math.max(0, m.week ?? 0))));
  const selectedMember = $derived(
    membersList.find((m) => m.member_id === selectedId) ?? history?.member ?? null
  );
  const me = $derived(membersList.find((m) => m.member_id === session.member?.id) ?? null);
  const balance = $derived(couponsData?.balance ?? me?.total ?? 0);
  const shopTemplates = $derived(templates.filter((t) => t.active));
  const myCoupons = $derived(couponsData?.mine ?? []);
  const assignedCoupons = $derived(couponsData?.assigned ?? []);
  const allCoupons = $derived(couponsData?.all ?? []);
  const unresolvedCoupons = $derived(allCoupons.filter((c) => !c.is_final));
  const finalCoupons = $derived(allCoupons.filter((c) => c.is_final));
  const achievementsList = $derived(achievementsData?.achievements ?? []);
  const achievementRanking = $derived(
    (achievementsData?.by_member ?? []).slice().sort((a, b) => b.unlocked - a.unlocked)
  );
  const challengeList = $derived(challengesData?.challenges ?? []);
  const challengeMetrics = $derived(challengesData?.metrics ?? METRIC_FALLBACK);
  const sentGifts = $derived(giftsData?.sent ?? []);
  const receivedGifts = $derived(giftsData?.received ?? []);

  function pickMember(memberId) {
    selectedId = memberId;
  }

  function barWidth(value) {
    if (!value || value <= 0) return '0%';
    return `${Math.max(4, Math.round((value / maxWeek) * 100))}%`;
  }

  function snapshotCoupons() {
    if (!couponsData) return null;
    return {
      ...couponsData,
      mine: [...(couponsData.mine ?? [])],
      assigned: [...(couponsData.assigned ?? [])],
      all: [...(couponsData.all ?? [])],
    };
  }

  function patchCouponLists(id, patch) {
    if (!couponsData) return;
    const apply = (list) =>
      (list ?? []).map((c) => (c.id === id ? { ...c, ...patch } : c));
    couponsData = {
      ...couponsData,
      mine: apply(couponsData.mine),
      assigned: apply(couponsData.assigned),
      all: apply(couponsData.all),
    };
  }

  function setPreview(target, blob, name = 'cupon.png') {
    if (target.imagePreview?.startsWith('blob:')) {
      URL.revokeObjectURL(target.imagePreview);
    }
    target.imageBlob = blob ? new File([blob], name, { type: blob.type || 'image/png' }) : null;
    target.imagePreview = blob ? URL.createObjectURL(blob) : '';
    target.removeImage = false;
  }

  function clearImage(target) {
    if (target.imagePreview?.startsWith('blob:')) {
      URL.revokeObjectURL(target.imagePreview);
    }
    target.imageBlob = null;
    target.imagePreview = '';
    target.removeImage = true;
  }

  function onPickFile(e, target) {
    const file = e.target?.files?.[0];
    e.target.value = '';
    if (!file) return;
    if (!file.type.startsWith('image/')) {
      target.error = 'Elige un archivo de imagen.';
      return;
    }
    target.error = '';
    setPreview(target, file, file.name || 'cupon.png');
  }

  function openDesigner(target, title, subtitle) {
    designerTarget = target;
    designerTitle = title || '';
    designerSubtitle = subtitle || '';
    designerOpen = true;
  }

  function applyDesignerImage(blob) {
    const target = designerTarget === 'template' ? tplForm : custom;
    setPreview(target, blob, 'cupon-disenado.png');
    target.error = '';
  }

  function startCustom() {
    customOpen = true;
    custom.error = '';
  }

  function closeCustom() {
    customOpen = false;
    custom.error = '';
  }

  function resetCustom() {
    if (custom.imagePreview?.startsWith('blob:')) URL.revokeObjectURL(custom.imagePreview);
    custom.title = '';
    custom.description = '';
    custom.kind = 'reward';
    custom.cost = 15;
    custom.fulfiller_id = '';
    custom.imageBlob = null;
    custom.imagePreview = '';
    custom.removeImage = false;
    custom.error = '';
  }

  async function submitCustom(e) {
    e.preventDefault();
    custom.error = '';
    const title = custom.title.trim();
    const description = custom.description.trim();
    const cost = Number(custom.cost);
    const fulfillerId = Number(custom.fulfiller_id);
    if (!title) {
      custom.error = 'Escribe un nombre para el cupón.';
      return;
    }
    if (!Number.isInteger(cost) || cost < 1 || cost > 1000) {
      custom.error = 'El coste debe estar entre 1 y 1000 puntos.';
      return;
    }
    if (!fulfillerId) {
      custom.error = 'Elige quién lo aprueba y cumple.';
      return;
    }
    if (cost > balance) {
      custom.error = 'No tienes puntos suficientes para este cupón.';
      return;
    }
    const oldBalance = balance;
    const before = snapshotCoupons();
    const approver = membersList.find((m) => m.member_id === fulfillerId);
    const temp = {
      id: tempId('coupon'),
      template_id: null,
      title,
      description,
      kind: custom.kind,
      kind_label: custom.kind === 'favor' ? 'Cupón de favor' : 'Recompensa personal',
      cost,
      image: '',
      image_url: custom.imagePreview || '',
      member_id: session.member.id,
      member_name: `${session.member.name ?? ''} ${session.member.last_name ?? ''}`.trim(),
      member_color: session.member.color,
      created_by: session.member.id,
      fulfiller_id: fulfillerId,
      fulfiller_name: approver?.name ?? '',
      fulfiller_color: approver?.color ?? '',
      status: 'pending',
      status_label: STATUS_LABEL.pending,
      is_custom: true,
      is_final: false,
      refunded_points: 0,
      created_at: new Date().toISOString(),
    };
    couponsData = {
      ...couponsData,
      balance: oldBalance - cost,
      mine: [temp, ...(couponsData?.mine ?? [])],
    };
    const form = new FormData();
    form.append('title', title);
    form.append('description', description);
    form.append('kind', custom.kind);
    form.append('cost', String(cost));
    form.append('fulfiller_id', String(fulfillerId));
    if (custom.imageBlob) form.append('image', custom.imageBlob, custom.imageBlob.name || 'cupon.png');
    custom.busy = true;
    try {
      const saved = await api.postForm('/api/coupons/custom', form);
      const nextBalance = Number(saved.balance ?? oldBalance - cost);
      const savedCoupon = { ...saved };
      delete savedCoupon.balance;
      couponsData = { ...couponsData, balance: nextBalance };
      reconcile(couponsData.mine, temp.id, savedCoupon);
      showToast('Solicitud de cupón enviada');
      customOpen = false;
      resetCustom();
      if (!saved?.queued) loadSummary();
    } catch (err) {
      couponsData = before;
      custom.error = err.message;
    } finally {
      custom.busy = false;
    }
  }

  function startBuy(tpl) {
    if (buyingId === tpl.id) return;
    if (Number(tpl.cost) > balance) {
      showToast('No tienes puntos suficientes para este cupón.');
      return;
    }
    if (tpl.kind === 'favor' && !tpl.fulfiller_id) {
      buyTemplate = tpl;
      buyError = '';
      buyFulfiller = '';
      return;
    }
    purchaseTemplate(tpl, tpl.fulfiller_id ?? null, false);
  }

  async function submitBuy(e) {
    e.preventDefault();
    if (!buyTemplate) return;
    buyError = '';
    const target = Number(buyFulfiller);
    if (buyTemplate.kind === 'favor' && !target) {
      buyError = 'Elige quién debe cumplir el favor.';
      return;
    }
    await purchaseTemplate(buyTemplate, target, true);
  }

  async function purchaseTemplate(tpl, fulfillerId, fromModal) {
    if (buyingId === tpl.id) return;
    if (Number(tpl.cost) > balance) {
      const msg = 'No tienes puntos suficientes para este cupón.';
      if (fromModal) buyError = msg;
      else showToast(msg);
      return;
    }
    if (tpl.kind === 'favor' && fulfillerId && Number(fulfillerId) === session.member?.id) {
      const msg = 'No puedes pedirte un favor a ti mismo.';
      if (fromModal) buyError = msg;
      else showToast(msg);
      return;
    }
    const oldBalance = balance;
    const before = snapshotCoupons();
    const fulfiller = membersList.find((m) => m.member_id === Number(fulfillerId));
    const status = tpl.kind === 'favor' ? 'pending' : 'active';
    const temp = {
      id: tempId('coupon'),
      template_id: tpl.id,
      title: tpl.title,
      description: tpl.description || '',
      kind: tpl.kind,
      kind_label: tpl.kind_label,
      cost: Number(tpl.cost),
      image: tpl.image || '',
      image_url: tpl.image_url || '',
      member_id: session.member.id,
      member_name: `${session.member.name ?? ''} ${session.member.last_name ?? ''}`.trim(),
      member_color: session.member.color,
      created_by: session.member.id,
      fulfiller_id: tpl.kind === 'favor' ? Number(fulfillerId) : null,
      fulfiller_name: tpl.kind === 'favor' ? fulfiller?.name ?? '' : '',
      fulfiller_color: tpl.kind === 'favor' ? fulfiller?.color ?? '' : '',
      status,
      status_label: STATUS_LABEL[status],
      is_custom: false,
      is_final: false,
      refunded_points: 0,
      created_at: new Date().toISOString(),
    };
    couponsData = {
      ...couponsData,
      balance: oldBalance - temp.cost,
      mine: [temp, ...(couponsData?.mine ?? [])],
    };
    if (fromModal) {
      buyTemplate = null;
      buyFulfiller = '';
      buyError = '';
    }
    buyingId = tpl.id;
    try {
      const saved = await api.post('/api/coupons/buy', {
        template_id: tpl.id,
        fulfiller_id: tpl.kind === 'favor' ? Number(fulfillerId) : null,
      });
      const nextBalance = Number(saved.balance ?? oldBalance - temp.cost);
      const savedCoupon = { ...saved };
      delete savedCoupon.balance;
      couponsData = { ...couponsData, balance: nextBalance };
      reconcile(couponsData.mine, temp.id, savedCoupon);
      showToast(status === 'pending' ? 'Solicitud de cupón enviada' : 'Cupón canjeado');
      loadSummary();
    } catch (err) {
      couponsData = before;
      if (fromModal) {
        buyTemplate = tpl;
        buyFulfiller = fulfillerId ? String(fulfillerId) : '';
        buyError = err.message;
      } else {
        showToast(err.message);
      }
    } finally {
      buyingId = null;
    }
  }

  async function performAction(coupon, action, payload = {}) {
    const id = coupon.id;
    if (String(id).startsWith('tmp-') || actionBusy[id]) return;
    const cfg = ACTION_CONFIG[action];
    if (!cfg) return;
    const before = snapshotCoupons();
    const refund = cfg.refund ? Number(coupon.cost || 0) : 0;
    const patch = {
      status: cfg.status,
      status_label: cfg.label,
      is_final: ['rejected', 'cancelled', 'completed'].includes(cfg.status),
    };
    if (refund) {
      patch.refunded_points = Number(coupon.refunded_points || 0) || refund;
      patch.refunded_at = new Date().toISOString();
    }
    actionErrors = { ...actionErrors, [id]: '' };
    actionBusy = { ...actionBusy, [id]: true };
    if (couponsData) {
      couponsData = {
        ...couponsData,
        balance: Number(couponsData.balance ?? balance) + refund,
      };
      patchCouponLists(id, patch);
    }
    try {
      const saved = await api.post(`/api/coupons/${id}/${action}`, payload);
      patchCouponLists(id, saved);
      showToast(cfg.toast);
      await Promise.all([loadCoupons(), loadSummary()]);
    } catch (err) {
      couponsData = before;
      actionErrors = { ...actionErrors, [id]: err.message };
    } finally {
      actionBusy = { ...actionBusy, [id]: false };
    }
  }

  async function resolveCoupon(coupon) {
    const draft = resolveDrafts[coupon.id];
    const id = coupon.id;
    if (!draft || String(id).startsWith('tmp-') || actionBusy[id]) return;
    const action = draft.action === 'complete' ? 'complete' : 'cancel';
    const refund = action === 'cancel' && !!draft.refund;
    const note = (draft.note ?? '').trim();
    const before = snapshotCoupons();
    const refundAmount = refund && !coupon.refunded_points ? Number(coupon.cost || 0) : 0;
    const patch =
      action === 'complete'
        ? {
            status: 'completed',
            status_label: 'Completado',
            is_final: true,
            completed_at: new Date().toISOString(),
            resolution_note: note || 'Resuelto como completado por administración',
          }
        : {
            status: 'cancelled',
            status_label: 'Cancelado',
            is_final: true,
            cancelled_at: new Date().toISOString(),
            resolution_note: note || 'Resuelto como cancelado por administración',
            refunded_points: refund ? Number(coupon.cost || 0) : coupon.refunded_points,
            refunded_at: refund ? new Date().toISOString() : coupon.refunded_at,
          };
    actionErrors = { ...actionErrors, [id]: '' };
    actionBusy = { ...actionBusy, [id]: true };
    if (couponsData) {
      couponsData = {
        ...couponsData,
        balance: Number(couponsData.balance ?? balance) + refundAmount,
      };
      patchCouponLists(id, patch);
    }
    try {
      const saved = await api.post(`/api/coupons/${id}/resolve`, {
        action,
        refund,
        note,
      });
      patchCouponLists(id, saved);
      showToast(action === 'complete' ? 'Cupón resuelto como completado' : 'Cupón resuelto como cancelado');
      await Promise.all([loadCoupons(), loadSummary()]);
    } catch (err) {
      couponsData = before;
      actionErrors = { ...actionErrors, [id]: err.message };
    } finally {
      actionBusy = { ...actionBusy, [id]: false };
    }
  }

  function openNewTemplate() {
    editingTemplateId = null;
    tplForm.title = '';
    tplForm.description = '';
    tplForm.kind = 'reward';
    tplForm.cost = 15;
    tplForm.fulfiller_id = '';
    tplForm.active = true;
    tplForm.imageBlob = null;
    tplForm.imagePreview = '';
    tplForm.removeImage = false;
    tplForm.error = '';
    templateFormOpen = true;
  }

  function openEditTemplate(tpl) {
    editingTemplateId = tpl.id;
    tplForm.title = tpl.title;
    tplForm.description = tpl.description || '';
    tplForm.kind = tpl.kind;
    tplForm.cost = tpl.cost;
    tplForm.fulfiller_id = tpl.fulfiller_id ?? '';
    tplForm.active = !!tpl.active;
    tplForm.imageBlob = null;
    tplForm.imagePreview = tpl.image_url || '';
    tplForm.removeImage = false;
    tplForm.error = '';
    templateFormOpen = true;
  }

  function closeTemplateForm() {
    templateFormOpen = false;
    tplForm.error = '';
    tplForm.busy = false;
  }

  function resetTplForm() {
    if (tplForm.imagePreview?.startsWith('blob:')) URL.revokeObjectURL(tplForm.imagePreview);
    tplForm.title = '';
    tplForm.description = '';
    tplForm.kind = 'reward';
    tplForm.cost = 15;
    tplForm.fulfiller_id = '';
    tplForm.active = true;
    tplForm.imageBlob = null;
    tplForm.imagePreview = '';
    tplForm.removeImage = false;
    tplForm.error = '';
  }

  async function submitTemplate(e) {
    e.preventDefault();
    tplForm.error = '';
    const title = tplForm.title.trim();
    const description = tplForm.description.trim();
    const cost = Number(tplForm.cost);
    if (!title) {
      tplForm.error = 'Escribe un nombre para el cupón.';
      return;
    }
    if (!Number.isInteger(cost) || cost < 1 || cost > 1000) {
      tplForm.error = 'El coste debe estar entre 1 y 1000 puntos.';
      return;
    }
    const editingId = editingTemplateId;
    const before = [...templates];
    const form = new FormData();
    form.append('title', title);
    form.append('description', description);
    form.append('kind', tplForm.kind);
    form.append('cost', String(cost));
    form.append('active', tplForm.active ? 'true' : 'false');
    form.append(
      'fulfiller_id',
      tplForm.kind === 'favor' && tplForm.fulfiller_id !== ''
        ? String(tplForm.fulfiller_id)
        : ''
    );
    if (tplForm.imageBlob) {
      form.append('image', tplForm.imageBlob, tplForm.imageBlob.name || 'cupon.png');
    } else if (editingId && tplForm.removeImage) {
      form.append('remove_image', 'true');
    }
    const fulfiller = membersList.find(
      (m) => m.member_id === Number(tplForm.fulfiller_id)
    );
    const optimistic = {
      id: editingId ?? tempId('tpl'),
      title,
      description,
      kind: tplForm.kind,
      kind_label: tplForm.kind === 'favor' ? 'Cupón de favor' : 'Recompensa personal',
      cost,
      image: '',
      image_url: tplForm.imagePreview || '',
      fulfiller_id:
        tplForm.kind === 'favor' && tplForm.fulfiller_id !== ''
          ? Number(tplForm.fulfiller_id)
          : null,
      fulfiller_name: tplForm.kind === 'favor' ? fulfiller?.name ?? '' : '',
      fulfiller_color: tplForm.kind === 'favor' ? fulfiller?.color ?? '' : '',
      active: !!tplForm.active,
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    };
    if (editingId) {
      templates = templates.map((t) => (t.id === editingId ? { ...t, ...optimistic } : t));
    } else {
      templates = [optimistic, ...templates];
    }
    templateFormOpen = false;
    tplForm.busy = true;
    try {
      const saved = editingId
        ? await api.patchForm(`/api/coupons/templates/${editingId}`, form)
        : await api.postForm('/api/coupons/templates', form);
      if (editingId) {
        if (!saved?.queued) templates = templates.map((t) => (t.id === saved.id ? saved : t));
      } else {
        reconcile(templates, optimistic.id, saved);
      }
      showToast(editingId ? 'Cupón del catálogo actualizado' : 'Cupón añadido al catálogo');
      resetTplForm();
      editingTemplateId = null;
    } catch (err) {
      templates = before;
      templateFormOpen = true;
      tplForm.error = err.message;
    } finally {
      tplForm.busy = false;
    }
  }

  async function toggleTemplate(tpl) {
    if (String(tpl.id).startsWith('tmp-')) return;
    const before = [...templates];
    const nextActive = !tpl.active;
    templates = templates.map((t) =>
      t.id === tpl.id ? { ...t, active: nextActive } : t
    );
    const form = new FormData();
    form.append('active', nextActive ? 'true' : 'false');
    try {
      const saved = await api.patchForm(`/api/coupons/templates/${tpl.id}`, form);
      if (!saved?.queued) templates = templates.map((t) => (t.id === saved.id ? saved : t));
      showToast(nextActive ? 'Cupón activado en la tienda' : 'Cupón desactivado de la tienda');
    } catch (err) {
      templates = before;
      error = err.message;
    }
  }

  async function submitAdjust(e) {
    e.preventDefault();
    adjustError = '';
    if (!session.member?.is_admin) {
      adjustError = 'Solo el administrador puede ajustar puntos.';
      return;
    }
    const targetId = Number(adjustMemberId);
    const delta = Number(adjustDelta);
    const reason = adjustReason.trim();
    if (!targetId) {
      adjustError = 'Elige a quién ajustar los puntos.';
      return;
    }
    if (!Number.isFinite(delta) || !Number.isInteger(delta) || delta === 0) {
      adjustError = 'Indica una cantidad distinta de cero.';
      return;
    }
    if (!reason) {
      adjustError = 'El motivo es obligatorio.';
      return;
    }
    const target = membersList.find((m) => m.member_id === targetId);
    if (delta < 0 && (target?.total ?? 0) + delta < 0) {
      adjustError = 'El saldo no puede quedar negativo.';
      return;
    }

    adjustBusy = true;
    summaryBeforeAdjust = summary;
    historyBeforeAdjust = history;
    const tmp = {
      id: tempId('pt'),
      member_id: targetId,
      delta,
      reason,
      kind: 'adjustment',
      created_by: session.member?.id ?? null,
      created_by_name: session.member?.name ?? '',
      created_at: new Date().toISOString(),
    };
    if (summary) {
      summary = {
        ...summary,
        members: summary.members.map((m) =>
          m.member_id === targetId
            ? {
                ...m,
                total: (m.total ?? 0) + delta,
                week: (m.week ?? 0) + delta,
                month: (m.month ?? 0) + delta,
              }
            : m
        ),
        family: {
          total: (summary.family?.total ?? 0) + delta,
          week: (summary.family?.week ?? 0) + delta,
          month: (summary.family?.month ?? 0) + delta,
        },
      };
    }
    const targetSelected = selectedId === targetId;
    if (targetSelected && history) {
      history = {
        ...history,
        balance: (history.balance ?? 0) + delta,
        week: (history.week ?? 0) + delta,
        month: (history.month ?? 0) + delta,
        entries: [tmp, ...(history.entries ?? [])],
      };
    }
    adjustDelta = '';
    adjustReason = '';

    try {
      await api.post('/api/points/adjust', { member_id: targetId, delta, reason });
      if (!targetSelected) selectedId = targetId;
      await Promise.all([loadSummary(), loadHistory(targetId)]);
      showToast(`Ajuste aplicado: ${fmtDelta(delta)} pts a ${target?.name ?? 'miembro'}`);
    } catch (err) {
      summary = summaryBeforeAdjust;
      if (targetSelected) history = historyBeforeAdjust;
      adjustDelta = String(delta);
      adjustReason = reason;
      adjustError = err.message;
    } finally {
      adjustBusy = false;
    }
  }

  // --- logros: icono por clave ---
  function achievementIcon(iconKey) {
    return ACHIEVEMENT_ICONS[iconKey] ?? Award;
  }

  // --- retos ---
  function resetChallengeForm() {
    challengeForm.title = '';
    challengeForm.description = '';
    challengeForm.metric = 'tasks';
    challengeForm.target = 5;
    challengeForm.reward_points = 10;
    challengeForm.starts_at = todayIso();
    challengeForm.ends_at = todayIso(13);
    challengeForm.active = true;
    challengeForm.error = '';
  }

  function openNewChallenge() {
    editingChallengeId = null;
    resetChallengeForm();
    challengeFormOpen = true;
  }

  function openEditChallenge(challenge) {
    editingChallengeId = challenge.id;
    challengeForm.title = challenge.title;
    challengeForm.description = challenge.description || '';
    challengeForm.metric = challenge.metric || 'tasks';
    challengeForm.target = challenge.target ?? 5;
    challengeForm.reward_points = challenge.reward_points ?? 10;
    challengeForm.starts_at = challenge.starts_at || todayIso();
    challengeForm.ends_at = challenge.ends_at || todayIso(13);
    challengeForm.active = !!challenge.active;
    challengeForm.error = '';
    challengeFormOpen = true;
  }

  function closeChallengeForm() {
    challengeFormOpen = false;
    challengeForm.error = '';
    challengeForm.busy = false;
  }

  async function submitChallenge(e) {
    e.preventDefault();
    challengeForm.error = '';
    const title = challengeForm.title.trim();
    const description = challengeForm.description.trim();
    const target = Number(challengeForm.target);
    const reward = Number(challengeForm.reward_points);
    if (!title) {
      challengeForm.error = 'Escribe un título para el reto.';
      return;
    }
    if (!Number.isInteger(target) || target < 1 || target > 100000) {
      challengeForm.error = 'La meta debe ser un número entero mayor que 0.';
      return;
    }
    if (!Number.isInteger(reward) || reward < 1 || reward > 500) {
      challengeForm.error = 'La recompensa debe estar entre 1 y 500 puntos.';
      return;
    }
    if (!challengeForm.starts_at || !challengeForm.ends_at) {
      challengeForm.error = 'Indica las fechas de inicio y fin del reto.';
      return;
    }
    if (challengeForm.ends_at < challengeForm.starts_at) {
      challengeForm.error = 'La fecha de fin no puede ser anterior al inicio.';
      return;
    }
    const editingId = editingChallengeId;
    const current = challengeList.find((c) => c.id === editingId);
    const before = [...challengeList];
    const metricLabel =
      challengeMetrics.find((m) => m.value === challengeForm.metric)?.label ??
      challengeForm.metric;
    const optimistic = {
      id: editingId ?? tempId('challenge'),
      title,
      description,
      metric: challengeForm.metric,
      metric_label: metricLabel,
      target,
      reward_points: reward,
      starts_at: challengeForm.starts_at,
      ends_at: challengeForm.ends_at,
      active: !!challengeForm.active,
      status: challengeForm.active ? current?.status ?? 'active' : 'inactive',
      days_left: current?.days_left ?? 0,
      progress: current?.progress ?? 0,
      progress_capped: current?.progress_capped ?? 0,
      percent: current?.percent ?? 0,
      completed: current?.completed ?? false,
      awarded_at: current?.awarded_at ?? '',
      awarded_points: current?.awarded_points ?? 0,
      completed_count: current?.completed_count ?? 0,
      completed_members: current?.completed_members ?? [],
      created_by: current?.created_by ?? session.member?.id,
      created_by_name: current?.created_by_name ?? session.member?.name ?? '',
      created_at: current?.created_at ?? new Date().toISOString(),
      updated_at: new Date().toISOString(),
    };
    if (challengesData) {
      challengesData = {
        ...challengesData,
        challenges: editingId
          ? challengesData.challenges.map((c) =>
              c.id === editingId ? { ...c, ...optimistic } : c
            )
          : [optimistic, ...challengesData.challenges],
      };
    }
    challengeForm.busy = true;
    const payload = {
      title,
      description,
      metric: challengeForm.metric,
      target,
      reward_points: reward,
      starts_at: challengeForm.starts_at,
      ends_at: challengeForm.ends_at,
      active: !!challengeForm.active,
    };
    try {
      const saved = editingId
        ? await api.patch(`/api/challenges/${editingId}`, payload)
        : await api.post('/api/challenges', payload);
      if (challengesData) {
        const list = [...challengesData.challenges];
        if (editingId) {
          const idx = list.findIndex((c) => c.id === saved.id);
          if (idx !== -1) list[idx] = saved;
        } else {
          reconcile(list, optimistic.id, saved);
        }
        challengesData = { ...challengesData, challenges: list };
      }
      challengeFormOpen = false;
      editingChallengeId = null;
      showToast(editingId ? 'Reto actualizado' : 'Reto creado');
      resetChallengeForm();
    } catch (err) {
      if (challengesData) {
        challengesData = { ...challengesData, challenges: before };
      }
      challengeFormOpen = true;
      challengeForm.error = err.message;
    } finally {
      challengeForm.busy = false;
    }
  }

  async function deactivateChallenge(challenge) {
    if (String(challenge.id).startsWith('tmp-')) return;
    const before = [...challengeList];
    if (challengesData) {
      challengesData = {
        ...challengesData,
        challenges: challengesData.challenges.map((c) =>
          c.id === challenge.id ? { ...c, active: false, status: 'inactive' } : c
        ),
      };
    }
    try {
      const saved = await api.del(`/api/challenges/${challenge.id}`);
      if (challengesData && saved) {
        challengesData = {
          ...challengesData,
          challenges: challengesData.challenges.map((c) =>
            c.id === challenge.id ? { ...c, ...saved } : c
          ),
        };
      }
      showToast('Reto desactivado');
    } catch (err) {
      if (challengesData) {
        challengesData = { ...challengesData, challenges: before };
      }
      error = err.message;
    }
  }

  // --- regalos ---
  async function submitGift(e) {
    e.preventDefault();
    giftForm.error = '';
    const recipientId = Number(giftForm.recipient_id);
    const amount = Number(giftForm.amount);
    const message = giftForm.message.trim();
    const recipient = otherMembers.find((m) => m.member_id === recipientId);
    if (!recipientId || !recipient) {
      giftForm.error = 'Elige a quién regalar los puntos.';
      return;
    }
    if (!Number.isInteger(amount) || amount < 1 || amount > 500) {
      giftForm.error = 'El regalo debe estar entre 1 y 500 puntos.';
      return;
    }
    if (amount > balance) {
      giftForm.error = 'No tienes puntos suficientes.';
      return;
    }
    if (message.length > 200) {
      giftForm.error = 'El mensaje no puede pasar de 200 caracteres.';
      return;
    }
    const beforeSent = [...sentGifts];
    const beforeBalance = couponsData?.balance ?? balance;
    const oldBalance = balance;
    const temp = {
      id: tempId('gift'),
      sender_id: session.member?.id ?? null,
      sender_name:
        memberName(session.member?.id) ||
        `${session.member?.name ?? ''} ${session.member?.last_name ?? ''}`.trim(),
      sender_color: session.member?.color ?? '#64748b',
      sender_avatar: session.member?.avatar ?? '',
      recipient_id: recipient.member_id,
      recipient_name: recipient.name,
      recipient_color: recipient.color ?? '#64748b',
      recipient_avatar: recipient.avatar ?? '',
      amount,
      message,
      created_at: new Date().toISOString(),
    };
    giftsData = {
      ...(giftsData ?? { sent: [], received: [] }),
      sent: [temp, ...(giftsData?.sent ?? [])],
    };
    if (couponsData) {
      couponsData = { ...couponsData, balance: oldBalance - amount };
    }
    giftForm.amount = '';
    giftForm.message = '';
    giftForm.busy = true;
    try {
      const saved = await api.post('/api/gifts', {
        recipient_id: recipientId,
        amount,
        message,
      });
      const savedGift = { ...saved };
      const nextBalance = Number(saved.balance ?? oldBalance - amount);
      delete savedGift.balance;
      const sent = [...(giftsData?.sent ?? [])];
      reconcile(sent, temp.id, savedGift);
      giftsData = { ...(giftsData ?? { sent: [], received: [] }), sent };
      if (couponsData) {
        couponsData = { ...couponsData, balance: nextBalance };
      }
      showToast(`Regalaste ${fmtNumber(amount)} pts a ${recipient.name}`);
      await Promise.all([loadSummary(), loadGifts(), loadAchievements(), loadChallenges()]);
    } catch (err) {
      giftsData = {
        ...(giftsData ?? { sent: [], received: [] }),
        sent: beforeSent,
      };
      if (couponsData) {
        couponsData = { ...couponsData, balance: beforeBalance };
      }
      giftForm.recipient_id = String(recipientId);
      giftForm.amount = String(amount);
      giftForm.message = message;
      giftForm.error = err.message;
    } finally {
      giftForm.busy = false;
    }
  }
</script>

{#snippet couponCard(c, scope)}
  {@const isOwner = c.member_id === session.member?.id}
  {@const isFulfiller = c.fulfiller_id === session.member?.id}
  <article class="coupon-card">
    <div class="coupon-img">
      {#if c.image_url}
        <img src={c.image_url} alt={`Imagen de ${c.title}`} loading="lazy" />
      {:else}
        {#if c.kind === 'favor'}
          <HeartHandshake size={28} strokeWidth={1.5} />
        {:else}
          <Gift size={28} strokeWidth={1.5} />
        {/if}
      {/if}
    </div>
    <div class="coupon-body">
      <header class="coupon-head">
        <div>
          <span class="kind-chip" class:favor={c.kind === 'favor'}>
            {c.kind === 'favor' ? 'Favor' : 'Recompensa'}
          </span>
          {#if c.is_custom}<span class="custom-chip">A medida</span>{/if}
        </div>
        <span class={`status-chip ${statusClass(c.status)}`}>{c.status_label}</span>
      </header>
      <h3>{c.title}</h3>
      {#if c.description}<p class="coupon-desc">{c.description}</p>{/if}
      <div class="coupon-meta">
        <span><Award size={13} strokeWidth={1.5} /> {fmtNumber(c.cost)} pts</span>
        {#if c.fulfiller_name}
          <span>Lo cumple: {c.fulfiller_name}</span>
        {/if}
        <span>{fmtDay(c.created_at)}</span>
      </div>
      {#if c.resolution_note}
        <p class="resolution-note">{c.resolution_note}{#if c.refunded_points > 0} · +{fmtNumber(c.refunded_points)} pts devueltos{/if}</p>
      {/if}

      {#if scope === 'mine' && !String(c.id).startsWith('tmp-')}
        <div class="coupon-actions">
          {#if c.status === 'pending'}
            <button
              type="button"
              class="ghost"
              onclick={() => performAction(c, 'cancel')}
              disabled={actionBusy[c.id]}
            ><Ban size={15} strokeWidth={1.5} /> Cancelar solicitud</button>
          {:else if c.status === 'active' && c.kind === 'reward'}
            <button
              type="button"
              class="primary"
              onclick={() => performAction(c, 'use')}
              disabled={actionBusy[c.id]}
            ><Check size={15} strokeWidth={1.5} /> Usar cupón</button>
          {:else if c.status === 'active' && c.kind === 'favor'}
            <button
              type="button"
              class="ghost"
              onclick={() => performAction(c, 'cancel')}
              disabled={actionBusy[c.id]}
            ><Ban size={15} strokeWidth={1.5} /> Cancelar</button>
          {:else if c.status === 'fulfilled'}
            <button
              type="button"
              class="primary"
              onclick={() => performAction(c, 'confirm')}
              disabled={actionBusy[c.id]}
            ><CircleCheck size={15} strokeWidth={1.5} /> Confirmar recibido</button>
          {/if}
        </div>
      {:else if scope === 'assigned' && !String(c.id).startsWith('tmp-')}
        <div class="coupon-actions">
          {#if c.status === 'pending'}
            <button
              type="button"
              class="primary"
              onclick={() => performAction(c, 'accept')}
              disabled={actionBusy[c.id]}
            ><Check size={15} strokeWidth={1.5} /> Aceptar</button>
            <button
              type="button"
              class="ghost danger"
              onclick={() => performAction(c, 'reject')}
              disabled={actionBusy[c.id]}
            ><X size={15} strokeWidth={1.5} /> Rechazar</button>
          {:else if c.status === 'active' && c.kind === 'favor'}
            <button
              type="button"
              class="primary"
              onclick={() => performAction(c, 'fulfill')}
              disabled={actionBusy[c.id]}
            ><CircleCheck size={15} strokeWidth={1.5} /> Marcar como cumplido</button>
          {:else if c.status === 'fulfilled'}
            <p class="waiting"><Clock size={15} strokeWidth={1.5} /> Esperando confirmación de {c.member_name}</p>
          {/if}
        </div>
      {/if}
      {#if actionErrors[c.id]}<p class="error small" role="alert">{actionErrors[c.id]}</p>{/if}
    </div>
  </article>
{/snippet}

<div class="points">
  <div class="tabs" role="tablist" aria-label="Secciones de puntos">
    {#each TABS as t (t.key)}
      <button
        type="button"
        role="tab"
        aria-selected={tab === t.key}
        class:active={tab === t.key}
        onclick={() => (tab = t.key)}
      >{t.label}</button>
    {/each}
  </div>

  {#if error}<p class="error" role="alert">{error}</p>{/if}

  {#if tab === 'summary'}
    {#if summaryLoading && !summary}
      <p class="empty">Cargando puntos…</p>
    {:else if summary}
      <div class="totals">
        <section class="card stat-card">
          <span class="stat-label">Mi saldo</span>
          <strong class="big">{fmtNumber(me?.total ?? 0)} pts</strong>
          <small>Semana {fmtNumber(me?.week ?? 0)} · Mes {fmtNumber(me?.month ?? 0)}</small>
        </section>
        <section class="card stat-card">
          <span class="stat-label"><Award size={15} strokeWidth={1.5} /> Total familiar semanal</span>
          <strong class="big">{fmtNumber(summary.family?.week ?? 0)} pts</strong>
          <small>Mes {fmtNumber(summary.family?.month ?? 0)} · Acumulado {fmtNumber(summary.family?.total ?? 0)}</small>
        </section>
      </div>

      <div class="quick-links">
        <button type="button" class="link" onclick={() => (tab = 'shop')}><ShoppingBag size={15} strokeWidth={1.5} /> Ir a la tienda</button>
        <button type="button" class="link" onclick={() => (tab = 'coupons')}><Ticket size={15} strokeWidth={1.5} /> Mis cupones</button>
        <button type="button" class="link" onclick={() => (tab = 'achievements')}><Medal size={15} strokeWidth={1.5} /> Logros</button>
        <button type="button" class="link" onclick={() => (tab = 'challenges')}><Target size={15} strokeWidth={1.5} /> Retos</button>
        <button type="button" class="link" onclick={() => (tab = 'gifts')}><Gift size={15} strokeWidth={1.5} /> Regalos</button>
      </div>

      <section class="card">
        <header class="card-head">
          <h2><TrendingUp size={17} strokeWidth={1.5} /> Puntos por miembro</h2>
          <small class="muted">Semana actual</small>
        </header>
        <div class="member-list">
          {#each membersList as m (m.member_id)}
            <button
              type="button"
              class="member-row"
              class:active={selectedId === m.member_id}
              onclick={() => pickMember(m.member_id)}
              aria-pressed={selectedId === m.member_id}
            >
              <span class="avatar" style={m.avatar ? '' : `background:${m.color}`}>
                {#if m.avatar}<img src={m.avatar} alt="" loading="lazy" />{:else}{m.name.slice(0, 1).toUpperCase()}{/if}
              </span>
              <span class="member-main">
                <span class="member-line">
                  <strong>{m.name}</strong>
                  <span class="member-nums">{fmtNumber(m.week)} pts esta semana · {fmtNumber(m.total)} en total</span>
                </span>
                <span class="bar" aria-hidden="true">
                  <span class="bar-fill" style={`width:${barWidth(m.week)}; background:${m.color}`}></span>
                </span>
              </span>
            </button>
          {:else}
            <p class="empty">Aún no hay miembros.</p>
          {/each}
        </div>
      </section>

      <section class="card history-card">
        <header class="card-head">
          <h2><History size={17} strokeWidth={1.5} /> Historial de {selectedMember?.name ?? 'movimientos'}</h2>
          {#if selectedMember}
            <span class="history-totals">
              <span><strong>{fmtNumber(selectedMember.total)}</strong> total</span>
              <span><strong>{fmtNumber(selectedMember.week)}</strong> semana</span>
              <span><strong>{fmtNumber(selectedMember.month)}</strong> mes</span>
            </span>
          {/if}
        </header>
        {#if historyLoading && !history}
          <p class="empty">Cargando historial…</p>
        {:else if history?.entries?.length}
          <div class="entry-list">
            {#each history.entries as entry (entry.id)}
              <div class="entry">
                <span class="delta" class:plus={(entry.delta ?? 0) >= 0} class:minus={(entry.delta ?? 0) < 0}>
                  {fmtDelta(entry.delta)}
                </span>
                <div class="entry-main">
                  <strong>{entry.reason || kindLabel(entry)}</strong>
                  <small>
                    {kindLabel(entry)} · {fmtDate(entry.created_at)}{#if entry.created_by_name}{` · ${entry.created_by_name}`}{/if}
                  </small>
                </div>
              </div>
            {/each}
          </div>
        {:else}
          <p class="empty">Sin movimientos todavía. Completa una tarea para sumar puntos.</p>
        {/if}
      </section>
    {/if}
  {:else if tab === 'shop'}
    <section class="card shop-head">
      <div>
        <span class="stat-label">Tu saldo disponible</span>
        <strong class="big">{fmtNumber(balance)} pts</strong>
        <p class="hint">Los cupones comprados o solicitados retienen sus puntos. Si se rechazan o caducan, se devuelven.</p>
      </div>
      <button type="button" class="primary" onclick={startCustom}>
        <Plus size={16} strokeWidth={1.5} /> Cupón a medida
      </button>
    </section>

    {#if customOpen}
      <form class="card custom-form" onsubmit={submitCustom}>
        <header class="card-head">
          <h2><Plus size={17} strokeWidth={1.5} /> Nuevo cupón a medida</h2>
          <button type="button" class="ghost icon-btn" onclick={closeCustom} aria-label="Cerrar cupón a medida">
            <X size={16} strokeWidth={1.5} />
          </button>
        </header>
        <p class="hint">Propón una recompensa o un favor. La persona que elijas lo aprueba; los puntos quedan retenidos hasta entonces (y se devuelven si lo rechaza o pasan 7 días).</p>
        <div class="form-grid">
          <label>
            Nombre del cupón
            <input type="text" maxlength="120" bind:value={custom.title} placeholder="Ej. Noche de cine" required />
          </label>
          <label>
            Tipo
            <select bind:value={custom.kind} aria-label="Tipo de cupón a medida">
              <option value="reward">Recompensa personal</option>
              <option value="favor">Cupón de favor</option>
            </select>
          </label>
          <label>
            Coste en puntos
            <input type="number" min="1" max="1000" step="1" bind:value={custom.cost} aria-label="Coste en puntos del cupón a medida" />
          </label>
          <label>
            Quién lo aprueba y cumple
            <select bind:value={custom.fulfiller_id} aria-label="Quién aprueba el cupón a medida" required>
              <option value="">Elige un miembro</option>
              {#each otherMembers as m (m.member_id)}
                <option value={m.member_id}>{m.name}</option>
              {/each}
            </select>
          </label>
          <label class="span-2">
            Descripción (opcional)
            <textarea rows="2" maxlength="500" bind:value={custom.description} placeholder="Detalles de lo que incluye"></textarea>
          </label>
        </div>
        <div class="image-field">
          <span class="field-label">Imagen del cupón</span>
          {#if custom.imagePreview}
            <div class="image-preview">
              <img src={custom.imagePreview} alt="Vista previa de la imagen del cupón a medida" />
            </div>
          {/if}
          <div class="image-actions">
            <input type="file" accept="image/*" hidden bind:this={customFileInput} onchange={(e) => onPickFile(e, custom)} />
            <button type="button" class="ghost" onclick={() => customFileInput?.click()}>
              <Upload size={15} strokeWidth={1.5} /> Subir imagen
            </button>
            <button type="button" class="ghost" onclick={() => openDesigner('custom', custom.title, custom.description)}>
              <Wand2 size={15} strokeWidth={1.5} /> Diseñar imagen
            </button>
            {#if custom.imagePreview}
              <button type="button" class="ghost danger" onclick={() => clearImage(custom)}>
                <X size={15} strokeWidth={1.5} /> Quitar imagen
              </button>
            {/if}
          </div>
        </div>
        {#if custom.error}<p class="error" role="alert">{custom.error}</p>{/if}
        <div class="form-actions">
          <button type="button" onclick={closeCustom}>Cancelar</button>
          <button type="submit" class="primary" disabled={custom.busy}>
            {custom.busy ? 'Enviando…' : 'Solicitar cupón'}
          </button>
        </div>
      </form>
    {/if}

    {#if templatesLoading && !templates.length}
      <p class="empty">Cargando catálogo…</p>
    {:else if !shopTemplates.length}
      <section class="card placeholder">
        <h2><ShoppingBag size={18} strokeWidth={1.5} /> Tienda de cupones</h2>
        <p>Todavía no hay cupones en el catálogo. El administrador puede crear recompensas y favores, o cualquiera puede proponer un cupón a medida.</p>
      </section>
    {:else}
      <div class="catalog-grid">
        {#each shopTemplates as tpl (tpl.id)}
          <article class="catalog-card">
            <div class="coupon-img tall">
              {#if tpl.image_url}
                <img src={tpl.image_url} alt={`Imagen de ${tpl.title}`} loading="lazy" />
              {:else}
                {#if tpl.kind === 'favor'}
                  <HeartHandshake size={30} strokeWidth={1.5} />
                {:else}
                  <Gift size={30} strokeWidth={1.5} />
                {/if}
              {/if}
            </div>
            <div class="catalog-body">
              <header class="coupon-head">
                <span class="kind-chip" class:favor={tpl.kind === 'favor'}>
                  {tpl.kind === 'favor' ? 'Favor' : 'Recompensa'}
                </span>
                <strong class="cost">{fmtNumber(tpl.cost)} pts</strong>
              </header>
              <h3>{tpl.title}</h3>
              {#if tpl.description}<p class="coupon-desc">{tpl.description}</p>{/if}
              {#if tpl.kind === 'favor'}
                <p class="coupon-note">
                  {tpl.fulfiller_name ? `Lo cumple ${tpl.fulfiller_name}` : 'Eliges quién lo cumple al solicitarlo'}
                </p>
              {/if}
              {#if Number(tpl.cost) > balance}
                <p class="short-note">Te faltan {fmtNumber(Number(tpl.cost) - balance)} pts</p>
              {/if}
              <button
                type="button"
                class="primary buy-btn"
                onclick={() => startBuy(tpl)}
                disabled={Number(tpl.cost) > balance || buyingId === tpl.id}
              >
                {buyingId === tpl.id
                  ? 'Procesando…'
                  : tpl.kind === 'favor'
                    ? tpl.fulfiller_name
                      ? `Solicitar · ${fmtNumber(tpl.cost)} pts`
                      : `Solicitar favor · ${fmtNumber(tpl.cost)} pts`
                    : `Canjear por ${fmtNumber(tpl.cost)} pts`}
              </button>
            </div>
          </article>
        {/each}
      </div>
    {/if}
  {:else if tab === 'coupons'}
    {#if couponsLoading && !couponsData}
      <p class="empty">Cargando cupones…</p>
    {:else}
      <section class="card shop-head compact">
        <div>
          <span class="stat-label">Saldo disponible</span>
          <strong class="big">{fmtNumber(balance)} pts</strong>
        </div>
        <button type="button" class="ghost" onclick={() => (tab = 'shop')}>
          <ShoppingBag size={16} strokeWidth={1.5} /> Ir a la tienda
        </button>
      </section>

      <section class="coupon-section">
        <header class="card-head">
          <h2><Ticket size={17} strokeWidth={1.5} /> Mis cupones</h2>
          <small class="muted">{myCoupons.length} en total</small>
        </header>
        {#if myCoupons.length === 0}
          <section class="card placeholder">
            <p>Aún no tienes cupones. Canjea una recompensa o solicita un favor en la tienda con tus puntos.</p>
          </section>
        {:else}
          <div class="coupon-list">
            {#each myCoupons as c (c.id)}
              {@render couponCard(c, 'mine')}
            {/each}
          </div>
        {/if}
      </section>

      {#if assignedCoupons.length > 0}
        <section class="coupon-section">
          <header class="card-head">
            <h2><HeartHandshake size={17} strokeWidth={1.5} /> Para cumplir</h2>
            <small class="muted">{assignedCoupons.length} pendientes contigo</small>
          </header>
          <div class="coupon-list">
            {#each assignedCoupons as c (c.id)}
              {@render couponCard(c, 'assigned')}
            {/each}
          </div>
        </section>
      {/if}
    {/if}
  {:else if tab === 'achievements'}
    <section class="card game-head">
      <div>
        <span class="stat-label"><Medal size={15} strokeWidth={1.5} /> Logros de {achievementsData?.member?.name ?? 'la familia'}</span>
        <strong class="big">{achievementsData?.unlocked_count ?? 0} / {achievementsData?.total ?? 0}</strong>
        <p class="hint">Los logros se desbloquean solos al completar tareas, ganar puntos, disfrutar cupones, regalar puntos y superar retos. Cada recompensa se suma una sola vez.</p>
      </div>
    </section>

    {#if achievementsLoading && !achievementsData}
      <p class="empty">Cargando logros…</p>
    {:else}
      {#if achievementRanking.length > 1}
        <section class="card">
          <header class="card-head">
            <h2><Trophy size={17} strokeWidth={1.5} /> Logros por miembro</h2>
          </header>
          <div class="ranking-list">
            {#each achievementRanking as row (row.member_id)}
              <div class="ranking-row">
                <span class="dot" style={`background:${row.color}`}></span>
                <strong>{row.name}</strong>
                <span class="ranking-count">{row.unlocked} / {row.total}</span>
              </div>
            {/each}
          </div>
        </section>
      {/if}

      {#if achievementsList.length === 0}
        <section class="card placeholder">
          <h2><Medal size={18} strokeWidth={1.5} /> Sin logros disponibles</h2>
          <p>Todavía no hay logros configurados.</p>
        </section>
      {:else}
        <div class="achievement-grid">
          {#each achievementsList as a (a.key)}
            {@const AchievementIcon = achievementIcon(a.icon)}
            <article class="achievement-card" class:unlocked={a.unlocked}>
              <div class="achievement-icon">
                <AchievementIcon size={22} strokeWidth={1.5} />
              </div>
              <div class="achievement-body">
                <header class="achievement-head">
                  <h3>{a.title}</h3>
                  {#if a.unlocked}
                    <span class="status-chip st-completed"><CircleCheck size={13} strokeWidth={1.5} /> Conseguido</span>
                  {:else}
                    <span class="reward-chip">+{fmtNumber(a.points)} pts</span>
                  {/if}
                </header>
                <p class="achievement-desc">{a.description}</p>
                <div class="progress-line">
                  <span class="bar" aria-hidden="true">
                    <span class="bar-fill" style={`width:${a.unlocked ? 100 : a.percent}%`}></span>
                  </span>
                  <small>
                    {#if a.unlocked}
                      {a.unlocked_at ? fmtDay(a.unlocked_at) : ''} · +{fmtNumber(a.awarded_points)} pts
                    {:else}
                      {fmtNumber(a.progress_capped)} / {fmtNumber(a.target)}
                    {/if}
                  </small>
                </div>
              </div>
            </article>
          {/each}
        </div>
      {/if}
    {/if}
  {:else if tab === 'challenges'}
    <section class="card game-head">
      <div>
        <span class="stat-label"><Target size={15} strokeWidth={1.5} /> Retos familiares</span>
        <strong class="big">{challengeList.filter((c) => c.completed).length} superados</strong>
        <p class="hint">Cada reto premia automáticamente a quien llegue a la meta durante sus fechas. Solo el administrador crea y edita retos.</p>
      </div>
      {#if session.member?.is_admin}
        <button type="button" class="primary" onclick={openNewChallenge}>
          <Plus size={16} strokeWidth={1.5} /> Nuevo reto
        </button>
      {/if}
    </section>

    {#if challengeFormOpen && session.member?.is_admin}
      <form class="card challenge-form" onsubmit={submitChallenge}>
        <header class="card-head">
          <h2><Target size={17} strokeWidth={1.5} /> {editingChallengeId ? 'Editar reto' : 'Nuevo reto'}</h2>
          <button type="button" class="ghost icon-btn" onclick={closeChallengeForm} aria-label="Cerrar formulario de reto">
            <X size={16} strokeWidth={1.5} />
          </button>
        </header>
        <div class="form-grid">
          <label>
            Título del reto
            <input type="text" maxlength="120" bind:value={challengeForm.title} placeholder="Ej. Semana de orden" required />
          </label>
          <label>
            Tipo de meta
            <select bind:value={challengeForm.metric} aria-label="Tipo de meta del reto">
              {#each challengeMetrics as m (m.value)}
                <option value={m.value}>{m.label}</option>
              {/each}
            </select>
          </label>
          <label>
            Meta
            <input type="number" min="1" max="100000" step="1" bind:value={challengeForm.target} aria-label="Meta numérica del reto" required />
          </label>
          <label>
            Recompensa en puntos
            <input type="number" min="1" max="500" step="1" bind:value={challengeForm.reward_points} aria-label="Recompensa en puntos del reto" required />
          </label>
          <label>
            Inicio
            <input type="date" bind:value={challengeForm.starts_at} aria-label="Fecha de inicio del reto" required />
          </label>
          <label>
            Fin
            <input type="date" bind:value={challengeForm.ends_at} aria-label="Fecha de fin del reto" required />
          </label>
          <label class="span-2">
            Descripción (opcional)
            <textarea rows="2" maxlength="500" bind:value={challengeForm.description} placeholder="Qué hay que conseguir"></textarea>
          </label>
        </div>
        <label class="check-row">
          <input type="checkbox" bind:checked={challengeForm.active} />
          Reto activo
        </label>
        {#if challengeForm.error}<p class="error" role="alert">{challengeForm.error}</p>{/if}
        <div class="form-actions">
          <button type="button" onclick={closeChallengeForm}>Cancelar</button>
          <button type="submit" class="primary" disabled={challengeForm.busy}>
            {challengeForm.busy ? 'Guardando…' : editingChallengeId ? 'Guardar cambios' : 'Crear reto'}
          </button>
        </div>
      </form>
    {/if}

    {#if challengesLoading && !challengesData}
      <p class="empty">Cargando retos…</p>
    {:else if !challengeList.length}
      <section class="card placeholder">
        <h2><Target size={18} strokeWidth={1.5} /> Sin retos activos</h2>
        <p>{session.member?.is_admin ? 'Crea un reto con una meta y una recompensa en puntos para animar a la familia.' : 'El administrador todavía no ha publicado ningún reto.'}</p>
      </section>
    {:else}
      <div class="challenge-list">
        {#each challengeList as c (c.id)}
          {@const pct = c.completed ? 100 : (c.percent ?? 0)}
          {@const current = c.completed ? c.target : c.progress_capped}
          <article class="card challenge-card" class:inactive={!c.active} class:done={c.completed}>
            <header class="challenge-head">
              <div class="challenge-tags">
                {#if c.completed}
                  <span class="status-chip st-completed"><CircleCheck size={13} strokeWidth={1.5} /> Superado por ti</span>
                {/if}
                <span class={`status-chip ${c.active ? 'st-active' : 'st-expired'}`}>
                  {c.active ? (c.completed ? 'Completado' : CHALLENGE_STATUS[c.status] ?? c.status) : 'Inactivo'}
                </span>
              </div>
              <span class="reward-chip"><Award size={13} strokeWidth={1.5} /> +{fmtNumber(c.reward_points)} pts</span>
            </header>
            <h3>{c.title}</h3>
            {#if c.description}<p class="challenge-desc">{c.description}</p>{/if}
            <div class="challenge-meta">
              <span><Target size={13} strokeWidth={1.5} /> {c.metric_label}</span>
              <span><CalendarDays size={13} strokeWidth={1.5} /> {fmtDay(c.starts_at)} – {fmtDay(c.ends_at)}</span>
              {#if c.active && c.status === 'active'}
                <span><Clock size={13} strokeWidth={1.5} /> {c.days_left === 0 ? 'Último día' : c.days_left === 1 ? 'Queda 1 día' : `Quedan ${c.days_left} días`}</span>
              {/if}
              {#if c.completed_count > 0}
                <span><Medal size={13} strokeWidth={1.5} /> {c.completed_count} {c.completed_count === 1 ? 'superado' : 'superados'}</span>
              {/if}
            </div>
            <div class="progress-line">
              <span class="bar" aria-hidden="true">
                <span class="bar-fill" style={`width:${pct}%`}></span>
              </span>
              <small>{fmtNumber(current)} / {fmtNumber(c.target)}</small>
            </div>
            {#if c.completed_members?.length}
              <p class="challenge-winners">
                {c.completed_members.map((m) => m.name).join(', ')}
              </p>
            {/if}
            {#if session.member?.is_admin && !String(c.id).startsWith('tmp-')}
              <div class="challenge-actions">
                <button type="button" class="ghost" onclick={() => openEditChallenge(c)}>
                  <Pencil size={14} strokeWidth={1.5} /> Editar
                </button>
                {#if c.active}
                  <button type="button" class="ghost danger" onclick={() => deactivateChallenge(c)}>
                    <Ban size={14} strokeWidth={1.5} /> Desactivar
                  </button>
                {/if}
              </div>
            {/if}
          </article>
        {/each}
      </div>
    {/if}
  {:else if tab === 'gifts'}
    <section class="card game-head">
      <div>
        <span class="stat-label"><Gift size={15} strokeWidth={1.5} /> Regalos de puntos</span>
        <strong class="big">{fmtNumber(balance)} pts</strong>
        <p class="hint">Regala puntos a otra persona de la familia. La transferencia es inmediata y queda en el historial y en el muro.</p>
      </div>
    </section>

    <form class="card gift-form" onsubmit={submitGift}>
      <header class="card-head">
        <h2><HeartHandshake size={17} strokeWidth={1.5} /> Regalar puntos</h2>
      </header>
      {#if otherMembers.length === 0}
        <p class="empty">Necesitas al menos otra persona en la familia para regalar puntos.</p>
      {:else}
        <div class="form-grid">
          <label>
            Para
            <select bind:value={giftForm.recipient_id} aria-label="Miembro que recibe los puntos" required>
              <option value="">Elige un miembro</option>
              {#each otherMembers as m (m.member_id)}
                <option value={m.member_id}>{m.name} · {fmtNumber(m.total)} pts</option>
              {/each}
            </select>
          </label>
          <label>
            Puntos a regalar
            <input type="number" min="1" max="500" step="1" bind:value={giftForm.amount} aria-label="Puntos a regalar" placeholder="Ej. 10" required />
          </label>
          <label class="span-2">
            Mensaje (opcional)
            <input type="text" maxlength="200" bind:value={giftForm.message} placeholder="Ej. Gracias por tu ayuda" />
          </label>
        </div>
        {#if giftForm.error}<p class="error" role="alert">{giftForm.error}</p>{/if}
        <div class="form-actions">
          <button type="submit" class="primary" disabled={giftForm.busy}>
            <Send size={15} strokeWidth={1.5} /> {giftForm.busy ? 'Regalando…' : 'Regalar puntos'}
          </button>
        </div>
      {/if}
    </form>

    {#if giftsLoading && !giftsData}
      <p class="empty">Cargando regalos…</p>
    {:else}
      <div class="gift-columns">
        <section class="card gift-list">
          <header class="card-head">
            <h2><Send size={16} strokeWidth={1.5} /> Enviados</h2>
            <small class="muted">{sentGifts.length}</small>
          </header>
          {#if sentGifts.length === 0}
            <p class="empty">Aún no has regalado puntos.</p>
          {:else}
            {#each sentGifts as g (g.id)}
              <div class="gift-row" class:pending={String(g.id).startsWith('tmp-')}>
                <div class="gift-main">
                  <strong>Para {g.recipient_name}</strong>
                  <small>{fmtDate(g.created_at)}{#if g.message} · “{g.message}”{/if}</small>
                </div>
                <span class="delta minus">−{fmtNumber(g.amount)}</span>
              </div>
            {/each}
          {/if}
        </section>
        <section class="card gift-list">
          <header class="card-head">
            <h2><HandCoins size={16} strokeWidth={1.5} /> Recibidos</h2>
            <small class="muted">{receivedGifts.length}</small>
          </header>
          {#if receivedGifts.length === 0}
            <p class="empty">Aún no has recibido regalos.</p>
          {:else}
            {#each receivedGifts as g (g.id)}
              <div class="gift-row">
                <div class="gift-main">
                  <strong>De {g.sender_name}</strong>
                  <small>{fmtDate(g.created_at)}{#if g.message} · “{g.message}”{/if}</small>
                </div>
                <span class="delta plus">+{fmtNumber(g.amount)}</span>
              </div>
            {/each}
          {/if}
        </section>
      </div>
    {/if}
  {:else if tab === 'admin'}
    {#if session.member?.is_admin}
      <section class="card adjust-card">
        <h2><Award size={17} strokeWidth={1.5} /> Ajustar puntos</h2>
        <p class="hint">Los ajustes manuales requieren un motivo, quedan en el historial y en el muro.</p>
        <form class="adjust-form" onsubmit={submitAdjust}>
          <label>
            Miembro
            <select bind:value={adjustMemberId} aria-label="Miembro a ajustar">
              {#each membersList as m (m.member_id)}
                <option value={m.member_id}>{m.name} ({fmtNumber(m.total)} pts)</option>
              {/each}
            </select>
          </label>
          <label>
            Puntos (+ o −)
            <input
              type="number"
              step="1"
              placeholder="Ej. 5 o -3"
              bind:value={adjustDelta}
              aria-label="Cantidad de puntos a ajustar"
            />
          </label>
          <label class="reason-field">
            Motivo
            <input
              type="text"
              maxlength="300"
              placeholder="Ej. Ayuda con la mudanza"
              bind:value={adjustReason}
              aria-label="Motivo del ajuste"
            />
          </label>
          <button class="primary" type="submit" disabled={adjustBusy}>
            {adjustBusy ? 'Aplicando…' : 'Aplicar ajuste'}
          </button>
        </form>
        {#if adjustError}<p class="error" role="alert">{adjustError}</p>{/if}
      </section>

      <section class="card catalog-admin">
        <header class="card-head">
          <div>
            <h2><Settings2 size={17} strokeWidth={1.5} /> Catálogo de cupones</h2>
            <p class="hint">Los cupones activos aparecen en la tienda para toda la familia.</p>
          </div>
          <button type="button" class="primary" onclick={openNewTemplate}>
            <Plus size={16} strokeWidth={1.5} /> Nuevo cupón
          </button>
        </header>
        {#if templatesLoading && !templates.length}
          <p class="empty">Cargando catálogo…</p>
        {:else if !templates.length}
          <p class="empty">Aún no hay cupones en el catálogo.</p>
        {:else}
          <div class="template-list">
            {#each templates as t (t.id)}
              <div class="template-row" class:inactive={!t.active}>
                <div class="template-thumb">
                  {#if t.image_url}
                    <img src={t.image_url} alt="" loading="lazy" />
                  {:else}
                    {#if t.kind === 'favor'}
                      <HeartHandshake size={18} strokeWidth={1.5} />
                    {:else}
                      <Gift size={18} strokeWidth={1.5} />
                    {/if}
                  {/if}
                </div>
                <div class="template-main">
                  <strong>{t.title}</strong>
                  <small>
                    {t.kind_label} · {fmtNumber(t.cost)} pts{#if t.kind === 'favor' && t.fulfiller_name}{` · ${t.fulfiller_name}`}{/if}
                  </small>
                  {#if t.description}<p>{t.description}</p>{/if}
                </div>
                <span class="status-chip" class:on={t.active}>{t.active ? 'Activo' : 'Inactivo'}</span>
                <div class="template-actions">
                  <button
                    type="button"
                    class="ghost"
                    onclick={() => openEditTemplate(t)}
                    disabled={String(t.id).startsWith('tmp-')}
                    aria-label={`Editar ${t.title}`}
                  ><Pencil size={14} strokeWidth={1.5} /> Editar</button>
                  <button
                    type="button"
                    class="ghost"
                    onclick={() => toggleTemplate(t)}
                    disabled={String(t.id).startsWith('tmp-')}
                    aria-label={`${t.active ? 'Desactivar' : 'Activar'} ${t.title}`}
                  >{t.active ? 'Desactivar' : 'Activar'}</button>
                </div>
              </div>
            {/each}
          </div>
        {/if}
      </section>

      <section class="card admin-coupons">
        <header class="card-head">
          <div>
            <h2><RotateCcw size={17} strokeWidth={1.5} /> Cupones de la familia</h2>
            <p class="hint">Resuelve solicitudes atascadas: completa el cupón o cancélalo, con o sin devolución de puntos.</p>
          </div>
        </header>
        {#if unresolvedCoupons.length === 0}
          <p class="empty">No hay cupones pendientes de resolver.</p>
        {:else}
          <div class="coupon-list">
            {#each unresolvedCoupons as c (c.id)}
              {@const draft = resolveDrafts[c.id]}
              <article class="coupon-card admin-card">
                <div class="coupon-img">
                  {#if c.image_url}
                    <img src={c.image_url} alt="" loading="lazy" />
                  {:else if c.kind === 'favor'}
                    <HeartHandshake size={26} strokeWidth={1.5} />
                  {:else}
                    <Gift size={26} strokeWidth={1.5} />
                  {/if}
                </div>
                <div class="coupon-body">
                  <header class="coupon-head">
                    <span class="kind-chip" class:favor={c.kind === 'favor'}>
                      {c.is_custom ? 'A medida' : c.kind === 'favor' ? 'Favor' : 'Recompensa'}
                    </span>
                    <span class={`status-chip ${statusClass(c.status)}`}>{c.status_label}</span>
                  </header>
                  <h3>{c.title}</h3>
                  <div class="coupon-meta">
                    <span><Award size={13} strokeWidth={1.5} /> {fmtNumber(c.cost)} pts</span>
                    <span>De {c.member_name}</span>
                    {#if c.fulfiller_name}<span>Lo cumple {c.fulfiller_name}</span>{/if}
                  </div>
                  {#if draft}
                    <div class="resolve-box">
                      <label>
                        Acción
                        <select bind:value={draft.action} aria-label={`Acción para ${c.title}`}>
                          <option value="complete">Completar cupón</option>
                          <option value="cancel">Cancelar cupón</option>
                        </select>
                      </label>
                      {#if draft.action === 'cancel'}
                        <label class="check-row">
                          <input type="checkbox" bind:checked={draft.refund} />
                          Devolver {fmtNumber(c.cost)} pts
                        </label>
                      {/if}
                      <label class="resolve-note">
                        Nota (opcional)
                        <input type="text" maxlength="300" bind:value={draft.note} aria-label={`Nota de resolución para ${c.title}`} placeholder="Ej. Acordado con la familia" />
                      </label>
                      <button
                        type="button"
                        class="primary"
                        onclick={() => resolveCoupon(c)}
                        disabled={actionBusy[c.id]}
                      >{actionBusy[c.id] ? 'Resolviendo…' : 'Resolver'}</button>
                    </div>
                  {/if}
                  {#if actionErrors[c.id]}<p class="error small" role="alert">{actionErrors[c.id]}</p>{/if}
                </div>
              </article>
            {/each}
          </div>
        {/if}
        {#if finalCoupons.length > 0}
          <details class="history-details">
            <summary>Historial de cupones ({finalCoupons.length})</summary>
            <div class="template-list">
              {#each finalCoupons as c (c.id)}
                <div class="template-row">
                  <div class="template-thumb">
                    {#if c.image_url}
                      <img src={c.image_url} alt="" loading="lazy" />
                    {:else if c.kind === 'favor'}
                      <HeartHandshake size={18} strokeWidth={1.5} />
                    {:else}
                      <Gift size={18} strokeWidth={1.5} />
                    {/if}
                  </div>
                  <div class="template-main">
                    <strong>{c.title}</strong>
                    <small>{c.member_name}{#if c.fulfiller_name}{` · ${c.fulfiller_name}`}{/if} · {fmtNumber(c.cost)} pts</small>
                  </div>
                  <span class={`status-chip ${statusClass(c.status)}`}>{c.status_label}</span>
                </div>
              {/each}
            </div>
          </details>
        {/if}
      </section>
    {:else}
      <section class="card placeholder">
        <h2><Settings2 size={18} strokeWidth={1.5} /> Administrar puntos y cupones</h2>
        <p>Solo el administrador de la familia puede ajustar puntos, gestionar el catálogo y resolver cupones.</p>
      </section>
    {/if}
  {/if}

  {#if buyTemplate}
    <div
      class="overlay"
      use:backguard={() => {
        buyTemplate = null;
        buyError = '';
      }}
      role="dialog"
      aria-modal="true"
      aria-label="Solicitar cupón de favor"
      tabindex="-1"
      onclick={(e) => {
        if (e.target === e.currentTarget) {
          buyTemplate = null;
          buyError = '';
        }
      }}
      onkeydown={(e) => {
        if (e.key === 'Escape') {
          buyTemplate = null;
          buyError = '';
        }
      }}
    >
      <form class="modal" onsubmit={submitBuy}>
        <h3>Solicitar «{buyTemplate.title}»</h3>
        <p class="hint">Coste: {fmtNumber(buyTemplate.cost)} pts. Los puntos quedan retenidos hasta que la persona acepte el favor.</p>
        <label>
          ¿Quién debe cumplir el favor?
          <select bind:value={buyFulfiller} aria-label="Quién debe cumplir el favor" required>
            <option value="">Elige un miembro</option>
            {#each otherMembers as m (m.member_id)}
              <option value={m.member_id}>{m.name}</option>
            {/each}
          </select>
        </label>
        {#if buyError}<p class="error" role="alert">{buyError}</p>{/if}
        <div class="modal-actions">
          <button
            type="button"
            onclick={() => {
              buyTemplate = null;
              buyError = '';
            }}
          >Cancelar</button>
          <button type="submit" class="primary" disabled={!buyFulfiller || buyingId === buyTemplate.id}>
            {buyingId === buyTemplate.id ? 'Solicitando…' : 'Solicitar cupón'}
          </button>
        </div>
      </form>
    </div>
  {/if}

  {#if templateFormOpen}
    <div
      class="overlay"
      use:backguard={closeTemplateForm}
      role="dialog"
      aria-modal="true"
      aria-label={editingTemplateId ? 'Editar cupón del catálogo' : 'Nuevo cupón del catálogo'}
      tabindex="-1"
      onclick={(e) => e.target === e.currentTarget && closeTemplateForm()}
      onkeydown={(e) => e.key === 'Escape' && closeTemplateForm()}
    >
      <form class="modal wide" onsubmit={submitTemplate}>
        <header class="modal-head">
          <h3>{editingTemplateId ? 'Editar cupón del catálogo' : 'Nuevo cupón del catálogo'}</h3>
          <button type="button" class="ghost icon-btn" onclick={closeTemplateForm} aria-label="Cerrar formulario de catálogo">
            <X size={17} strokeWidth={1.5} />
          </button>
        </header>
        <label>
          Nombre del cupón
          <input type="text" maxlength="120" bind:value={tplForm.title} placeholder="Ej. Tarde de cine" required />
        </label>
        <label>
          Descripción (opcional)
          <textarea rows="2" maxlength="500" bind:value={tplForm.description} placeholder="Qué incluye el cupón"></textarea>
        </label>
        <div class="form-grid two">
          <label>
            Tipo
            <select bind:value={tplForm.kind} aria-label="Tipo de cupón del catálogo">
              <option value="reward">Recompensa personal</option>
              <option value="favor">Cupón de favor</option>
            </select>
          </label>
          <label>
            Coste en puntos
            <input type="number" min="1" max="1000" step="1" bind:value={tplForm.cost} aria-label="Coste en puntos del cupón del catálogo" />
          </label>
        </div>
        {#if tplForm.kind === 'favor'}
          <label>
            Quién lo cumple (opcional)
            <select bind:value={tplForm.fulfiller_id} aria-label="Quién cumple el cupón del catálogo">
              <option value="">Lo elige quien lo solicite</option>
              {#each membersList as m (m.member_id)}
                <option value={m.member_id}>{m.name}</option>
              {/each}
            </select>
          </label>
        {/if}
        <label class="check-row">
          <input type="checkbox" bind:checked={tplForm.active} />
          Activo en la tienda
        </label>
        <div class="image-field">
          <span class="field-label">Imagen del cupón</span>
          {#if tplForm.imagePreview}
            <div class="image-preview">
              <img src={tplForm.imagePreview} alt="Vista previa de la imagen del cupón" />
            </div>
          {/if}
          <div class="image-actions">
            <input type="file" accept="image/*" hidden bind:this={tplFileInput} onchange={(e) => onPickFile(e, tplForm)} />
            <button type="button" class="ghost" onclick={() => tplFileInput?.click()}>
              <Upload size={15} strokeWidth={1.5} /> Subir imagen
            </button>
            <button type="button" class="ghost" onclick={() => openDesigner('template', tplForm.title, tplForm.description)}>
              <Wand2 size={15} strokeWidth={1.5} /> Diseñar imagen
            </button>
            {#if tplForm.imagePreview}
              <button type="button" class="ghost danger" onclick={() => clearImage(tplForm)}>
                <X size={15} strokeWidth={1.5} /> Quitar imagen
              </button>
            {/if}
          </div>
        </div>
        {#if tplForm.error}<p class="error" role="alert">{tplForm.error}</p>{/if}
        <div class="modal-actions">
          <button type="button" onclick={closeTemplateForm}>Cancelar</button>
          <button type="submit" class="primary" disabled={tplForm.busy}>
            {tplForm.busy ? 'Guardando…' : editingTemplateId ? 'Guardar cambios' : 'Crear cupón'}
          </button>
        </div>
      </form>
    </div>
  {/if}

  {#if designerOpen}
    <CouponImageDesigner
      title={designerTitle}
      subtitle={designerSubtitle}
      onapply={applyDesignerImage}
      onclose={() => (designerOpen = false)}
    />
  {/if}

  {#if toast}<div class="toast" role="status">{toast}</div>{/if}
</div>

<style>
  .points {
    display: flex;
    flex-direction: column;
    gap: 0.85rem;
    max-width: 860px;
  }

  .tabs {
    display: flex;
    gap: 0.4rem;
    flex-wrap: wrap;
  }

  .tabs button {
    font-size: 0.88rem;
  }

  .tabs button.active {
    background: var(--primary);
    border-color: var(--primary);
    color: var(--on-primary);
  }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 0.95rem 1.05rem;
  }

  .totals {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
    gap: 0.75rem;
  }

  .stat-card {
    display: flex;
    flex-direction: column;
    gap: 0.2rem;
  }

  .stat-label {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    color: var(--muted);
    font-size: 0.82rem;
  }

  .big {
    font-size: 1.55rem;
    font-weight: 600;
    font-variant-numeric: tabular-nums;
  }

  small,
  .muted {
    color: var(--muted);
  }

  .stat-card small {
    font-size: 0.78rem;
  }

  .quick-links {
    display: flex;
    gap: 0.9rem;
    flex-wrap: wrap;
  }

  .quick-links .link {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
  }

  .card-head {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 0.75rem;
    flex-wrap: wrap;
    margin-bottom: 0.7rem;
  }

  .card-head h2 {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    margin: 0;
    font-size: 0.98rem;
  }

  .card-head .hint {
    margin-top: 0.2rem;
  }

  .member-list {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
  }

  .member-row {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    width: 100%;
    text-align: left;
    border: 1px solid transparent;
    background: transparent;
    border-radius: var(--radius);
    padding: 0.45rem 0.5rem;
  }

  .member-row:hover {
    background: var(--surface-2);
  }

  .member-row.active {
    border-color: var(--primary);
    background: var(--primary-soft);
  }

  .avatar {
    width: 32px;
    height: 32px;
    border-radius: 50%;
    display: grid;
    place-items: center;
    color: #fff;
    font-weight: 600;
    font-size: 0.82rem;
    flex-shrink: 0;
    overflow: hidden;
  }

  .avatar img {
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
  }

  .member-main {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 0.28rem;
  }

  .member-line {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 0.6rem;
    flex-wrap: wrap;
  }

  .member-line strong {
    font-size: 0.9rem;
    font-weight: 600;
  }

  .member-nums {
    color: var(--muted);
    font-size: 0.77rem;
    font-variant-numeric: tabular-nums;
  }

  .bar {
    height: 6px;
    border-radius: 999px;
    background: var(--bg);
    border: 1px solid var(--border);
    overflow: hidden;
  }

  .bar-fill {
    display: block;
    height: 100%;
    border-radius: 999px;
    transition: width 0.2s ease;
  }

  .history-totals {
    display: inline-flex;
    gap: 0.75rem;
    flex-wrap: wrap;
    color: var(--muted);
    font-size: 0.78rem;
  }

  .history-totals strong {
    color: var(--text);
    font-weight: 600;
  }

  .entry-list {
    display: flex;
    flex-direction: column;
  }

  .entry {
    display: flex;
    align-items: flex-start;
    gap: 0.65rem;
    padding: 0.55rem 0;
    border-top: 1px solid var(--border);
  }

  .entry:first-child {
    border-top: none;
  }

  .delta {
    min-width: 3.1rem;
    text-align: center;
    padding: 0.18rem 0.4rem;
    border-radius: 999px;
    font-size: 0.78rem;
    font-weight: 600;
    font-variant-numeric: tabular-nums;
    background: var(--surface-2);
    color: var(--muted);
  }

  .delta.plus {
    background: var(--primary-soft);
    color: var(--primary);
  }

  .delta.minus {
    background: rgb(180 35 24 / 0.12);
    color: var(--danger);
  }

  .entry-main {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 0.12rem;
  }

  .entry-main strong {
    font-size: 0.87rem;
    font-weight: 500;
    overflow-wrap: anywhere;
  }

  .entry-main small {
    font-size: 0.74rem;
  }

  .shop-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.9rem;
    flex-wrap: wrap;
  }

  .shop-head > div {
    display: flex;
    flex-direction: column;
    gap: 0.2rem;
    min-width: 0;
    flex: 1;
  }

  .shop-head.compact {
    padding: 0.8rem 1.05rem;
  }

  .shop-head .hint {
    max-width: 600px;
  }

  .catalog-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(235px, 1fr));
    gap: 0.85rem;
  }

  .catalog-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    overflow: hidden;
    display: flex;
    flex-direction: column;
  }

  .coupon-img {
    width: 82px;
    min-width: 82px;
    height: 82px;
    border-radius: var(--radius);
    background: var(--surface-2);
    border: 1px solid var(--border);
    display: grid;
    place-items: center;
    color: var(--primary);
    overflow: hidden;
  }

  .coupon-img.tall {
    width: 100%;
    height: 126px;
    border-radius: 0;
    border: none;
    border-bottom: 1px solid var(--border);
  }

  .coupon-img img {
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
  }

  .catalog-body {
    padding: 0.8rem 0.9rem 0.9rem;
    display: flex;
    flex-direction: column;
    gap: 0.4rem;
    flex: 1;
  }

  .catalog-body h3,
  .coupon-body h3 {
    margin: 0;
    font-size: 0.98rem;
    line-height: 1.25;
  }

  .coupon-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.4rem;
    flex-wrap: wrap;
  }

  .coupon-head > div {
    display: flex;
    gap: 0.3rem;
    flex-wrap: wrap;
  }

  .kind-chip,
  .custom-chip,
  .status-chip {
    display: inline-flex;
    align-items: center;
    padding: 0.1rem 0.45rem;
    border-radius: 999px;
    font-size: 0.7rem;
    font-weight: 600;
    border: 1px solid var(--border);
    color: var(--muted);
    white-space: nowrap;
  }

  .kind-chip {
    color: var(--primary);
    background: var(--primary-soft);
    border-color: transparent;
  }

  .kind-chip.favor {
    color: #8a5a2b;
    background: rgb(176 122 82 / 0.14);
  }

  .cost {
    font-size: 0.86rem;
    font-variant-numeric: tabular-nums;
  }

  .coupon-desc {
    margin: 0;
    color: var(--muted);
    font-size: 0.83rem;
    line-height: 1.35;
    overflow-wrap: anywhere;
  }

  .coupon-note,
  .short-note {
    margin: 0;
    font-size: 0.76rem;
    color: var(--muted);
  }

  .short-note {
    color: var(--danger);
  }

  .buy-btn {
    margin-top: auto;
    width: 100%;
    justify-content: center;
  }

  .status-chip.st-pending {
    color: #8a5a2b;
    background: rgb(176 122 82 / 0.14);
    border-color: transparent;
  }

  .status-chip.st-active,
  .status-chip.on {
    color: var(--primary);
    background: var(--primary-soft);
    border-color: transparent;
  }

  .status-chip.st-fulfilled {
    color: var(--primary);
    border-color: var(--primary);
  }

  .status-chip.st-completed {
    color: #2f6f4e;
    background: rgb(47 111 78 / 0.13);
    border-color: transparent;
  }

  .status-chip.st-rejected,
  .status-chip.st-cancelled,
  .status-chip.st-expired {
    color: var(--danger);
    background: rgb(180 35 24 / 0.1);
    border-color: transparent;
  }

  .coupon-section {
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
  }

  .coupon-list {
    display: flex;
    flex-direction: column;
    gap: 0.7rem;
  }

  .coupon-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 0.8rem;
    display: flex;
    gap: 0.8rem;
    align-items: flex-start;
  }

  .coupon-body {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 0.4rem;
  }

  .coupon-meta {
    display: flex;
    gap: 0.65rem;
    flex-wrap: wrap;
    color: var(--muted);
    font-size: 0.76rem;
    font-variant-numeric: tabular-nums;
  }

  .coupon-meta span {
    display: inline-flex;
    align-items: center;
    gap: 0.25rem;
  }

  .resolution-note {
    margin: 0;
    font-size: 0.78rem;
    color: var(--muted);
    background: var(--surface-2);
    border-radius: 8px;
    padding: 0.35rem 0.5rem;
  }

  .coupon-actions {
    display: flex;
    align-items: center;
    gap: 0.45rem;
    flex-wrap: wrap;
    margin-top: 0.15rem;
  }

  .coupon-actions button {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
  }

  .waiting {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    margin: 0;
    color: var(--muted);
    font-size: 0.82rem;
  }

  .custom-form {
    display: flex;
    flex-direction: column;
    gap: 0.65rem;
  }

  .custom-form label,
  .modal label {
    display: flex;
    flex-direction: column;
    gap: 0.28rem;
    font-size: 0.82rem;
    color: var(--muted);
  }

  .form-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
    gap: 0.65rem;
  }

  .form-grid.two {
    grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  }

  .span-2 {
    grid-column: 1 / -1;
  }

  .field-label {
    display: block;
    font-size: 0.82rem;
    color: var(--muted);
    margin-bottom: 0.3rem;
  }

  .image-field {
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
  }

  .image-preview {
    max-width: 280px;
    border-radius: var(--radius);
    overflow: hidden;
    border: 1px solid var(--border);
    background: var(--surface-2);
  }

  .image-preview img {
    display: block;
    width: 100%;
    height: auto;
  }

  .image-actions {
    display: flex;
    align-items: center;
    gap: 0.45rem;
    flex-wrap: wrap;
  }

  .image-actions button {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
  }

  .form-actions,
  .modal-actions {
    display: flex;
    justify-content: flex-end;
    align-items: center;
    gap: 0.5rem;
    flex-wrap: wrap;
    margin-top: 0.15rem;
  }

  .icon-btn {
    padding: 0.3rem;
  }

  .adjust-card h2,
  .catalog-admin h2,
  .admin-coupons h2,
  .placeholder h2 {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
  }

  .adjust-card h2 {
    margin: 0 0 0.25rem;
    font-size: 1rem;
  }

  .adjust-form {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
    gap: 0.65rem;
    align-items: end;
    margin-top: 0.75rem;
  }

  .adjust-form label {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    font-size: 0.82rem;
    color: var(--muted);
  }

  .reason-field {
    grid-column: 1 / -1;
  }

  .adjust-form button {
    align-self: end;
    justify-self: start;
  }

  .catalog-admin,
  .admin-coupons {
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
  }

  .catalog-admin .card-head,
  .admin-coupons .card-head {
    margin-bottom: 0.25rem;
  }

  .catalog-admin .card-head > div,
  .admin-coupons .card-head > div {
    flex: 1;
    min-width: 0;
  }

  .template-list {
    display: flex;
    flex-direction: column;
  }

  .template-row {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    padding: 0.55rem 0;
    border-top: 1px solid var(--border);
    flex-wrap: wrap;
  }

  .template-row:first-child {
    border-top: none;
  }

  .template-row.inactive {
    opacity: 0.68;
  }

  .template-thumb {
    width: 44px;
    height: 44px;
    min-width: 44px;
    border-radius: var(--radius);
    border: 1px solid var(--border);
    background: var(--surface-2);
    color: var(--primary);
    display: grid;
    place-items: center;
    overflow: hidden;
  }

  .template-thumb img {
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
  }

  .template-main {
    flex: 1;
    min-width: 150px;
    display: flex;
    flex-direction: column;
    gap: 0.1rem;
  }

  .template-main strong {
    font-size: 0.88rem;
    font-weight: 600;
  }

  .template-main small {
    font-size: 0.76rem;
  }

  .template-main p {
    margin: 0.1rem 0 0;
    font-size: 0.78rem;
    color: var(--muted);
    overflow-wrap: anywhere;
  }

  .template-actions {
    display: flex;
    gap: 0.35rem;
    align-items: center;
    flex-wrap: wrap;
  }

  .template-actions button {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    font-size: 0.8rem;
  }

  .admin-card {
    align-items: flex-start;
  }

  .resolve-box {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
    gap: 0.5rem;
    align-items: end;
    margin-top: 0.35rem;
    padding-top: 0.55rem;
    border-top: 1px solid var(--border);
  }

  .resolve-box label {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    font-size: 0.78rem;
    color: var(--muted);
  }

  .resolve-box .check-row,
  .check-row {
    flex-direction: row;
    align-items: center;
    gap: 0.4rem;
    color: var(--text);
    font-size: 0.82rem;
  }

  .resolve-note {
    grid-column: span 2;
  }

  .history-details {
    margin-top: 0.5rem;
    border-top: 1px solid var(--border);
    padding-top: 0.55rem;
  }

  .history-details summary {
    cursor: pointer;
    color: var(--muted);
    font-size: 0.84rem;
    padding: 0.2rem 0;
  }

  .placeholder {
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
  }

  .placeholder h2 {
    margin: 0;
    font-size: 1rem;
  }

  .placeholder p {
    margin: 0;
    font-size: 0.9rem;
  }

  .hint {
    margin: 0;
    color: var(--muted);
    font-size: 0.82rem;
    line-height: 1.35;
  }

  .error {
    color: var(--danger);
    font-size: 0.88rem;
    margin: 0;
  }

  .error.small {
    font-size: 0.78rem;
  }

  .empty {
    margin: 0;
    color: var(--muted);
    font-size: 0.88rem;
  }

  .overlay {
    position: fixed;
    inset: 0;
    background: rgb(0 0 0 / 0.55);
    display: grid;
    place-items: center;
    padding: 1rem;
    z-index: 65;
    overflow-y: auto;
  }

  .modal {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 1.1rem;
    width: min(430px, 100%);
    max-height: calc(100dvh - 2rem);
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 0.65rem;
  }

  .modal.wide {
    width: min(560px, 100%);
  }

  .modal h3 {
    margin: 0;
    font-size: 1rem;
  }

  .modal-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
  }

  .toast {
    position: fixed;
    left: 50%;
    transform: translateX(-50%);
    bottom: calc(1.1rem + env(safe-area-inset-bottom));
    background: var(--surface);
    border: 1px solid var(--border-strong);
    border-radius: 999px;
    padding: 0.4rem 0.9rem;
    font-size: 0.82rem;
    z-index: 80;
    box-shadow: var(--shadow);
    max-width: calc(100vw - 2rem);
    text-align: center;
  }


  /* --- Fase 3: logros, retos y regalos --- */
  .game-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
    flex-wrap: wrap;
  }

  .game-head > div {
    display: flex;
    flex-direction: column;
    gap: 0.28rem;
    min-width: 220px;
    flex: 1;
  }

  .game-head .big {
    font-size: 1.45rem;
  }

  .reward-chip {
    display: inline-flex;
    align-items: center;
    gap: 0.25rem;
    padding: 0.1rem 0.45rem;
    border-radius: 999px;
    font-size: 0.72rem;
    font-weight: 600;
    color: var(--primary);
    background: var(--primary-soft);
    white-space: nowrap;
    font-variant-numeric: tabular-nums;
  }

  .ranking-list {
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
  }

  .ranking-row {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    font-size: 0.86rem;
  }

  .ranking-row strong {
    font-weight: 500;
    flex: 1;
    min-width: 0;
  }

  .ranking-count {
    color: var(--muted);
    font-size: 0.78rem;
    font-variant-numeric: tabular-nums;
  }

  .dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    flex-shrink: 0;
    display: inline-block;
  }

  .achievement-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
    gap: 0.7rem;
  }

  .achievement-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 0.8rem;
    display: flex;
    gap: 0.7rem;
    align-items: flex-start;
  }

  .achievement-card.unlocked {
    border-color: var(--border-strong);
  }

  .achievement-icon {
    width: 40px;
    height: 40px;
    border-radius: var(--radius);
    display: grid;
    place-items: center;
    flex-shrink: 0;
    background: var(--surface-2);
    color: var(--muted);
  }

  .achievement-card.unlocked .achievement-icon {
    background: var(--primary-soft);
    color: var(--primary);
  }

  .achievement-body {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
  }

  .achievement-head {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 0.4rem;
    flex-wrap: wrap;
  }

  .achievement-head h3 {
    margin: 0;
    font-size: 0.9rem;
    font-weight: 600;
  }

  .achievement-desc {
    margin: 0;
    color: var(--muted);
    font-size: 0.8rem;
    line-height: 1.35;
  }

  .progress-line {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
  }

  .progress-line .bar {
    display: block;
    width: 100%;
  }

  .progress-line .bar-fill {
    background: var(--primary);
  }

  .achievement-card.unlocked .progress-line .bar-fill,
  .challenge-card.done .progress-line .bar-fill {
    background: #2f6f4e;
  }

  .progress-line small {
    font-size: 0.74rem;
    color: var(--muted);
    font-variant-numeric: tabular-nums;
  }

  .challenge-form,
  .gift-form {
    display: flex;
    flex-direction: column;
    gap: 0.65rem;
  }

  .challenge-form label,
  .gift-form label {
    display: flex;
    flex-direction: column;
    gap: 0.28rem;
    font-size: 0.82rem;
    color: var(--muted);
  }

  .challenge-list {
    display: flex;
    flex-direction: column;
    gap: 0.7rem;
  }

  .challenge-card {
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
  }

  .challenge-card.inactive {
    opacity: 0.62;
  }

  .challenge-head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 0.5rem;
    flex-wrap: wrap;
  }

  .challenge-tags {
    display: flex;
    gap: 0.3rem;
    flex-wrap: wrap;
  }

  .challenge-card h3 {
    margin: 0;
    font-size: 0.98rem;
  }

  .challenge-desc {
    margin: 0;
    color: var(--muted);
    font-size: 0.84rem;
    line-height: 1.35;
  }

  .challenge-meta {
    display: flex;
    gap: 0.65rem;
    flex-wrap: wrap;
    color: var(--muted);
    font-size: 0.76rem;
    font-variant-numeric: tabular-nums;
  }

  .challenge-meta span {
    display: inline-flex;
    align-items: center;
    gap: 0.25rem;
  }

  .challenge-winners {
    margin: 0;
    font-size: 0.78rem;
    color: #2f6f4e;
  }

  .challenge-actions {
    display: flex;
    gap: 0.45rem;
    flex-wrap: wrap;
    margin-top: 0.15rem;
  }

  .challenge-actions button {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
  }

  .gift-columns {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
    gap: 0.7rem;
  }

  .gift-list {
    display: flex;
    flex-direction: column;
    gap: 0.1rem;
  }

  .gift-row {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 0.6rem;
    padding: 0.5rem 0;
    border-top: 1px solid var(--border);
  }

  .gift-row:first-of-type {
    border-top: none;
  }

  .gift-row.pending {
    opacity: 0.6;
  }

  .gift-main {
    display: flex;
    flex-direction: column;
    gap: 0.12rem;
    min-width: 0;
  }

  .gift-main strong {
    font-size: 0.86rem;
    font-weight: 500;
    overflow-wrap: anywhere;
  }

  .gift-main small {
    font-size: 0.74rem;
    color: var(--muted);
    overflow-wrap: anywhere;
  }

  .gift-form .form-actions {
    margin-top: 0;
  }

  .gift-form .form-actions button {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
  }

  @media (max-width: 620px) {
    .coupon-card {
      flex-direction: column;
    }

    .coupon-img {
      width: 100%;
      height: 120px;
    }

    .resolve-note {
      grid-column: 1 / -1;
    }

    .toast {
      bottom: calc(4.6rem + env(safe-area-inset-bottom));
    }
  }

  @media (max-width: 900px) {
    .toast {
      bottom: calc(4.6rem + env(safe-area-inset-bottom));
    }
  }
</style>
