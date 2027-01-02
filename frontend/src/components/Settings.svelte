<script>
 import { onMount } from 'svelte';
 import { api, session, settings, clearSession } from '../lib/api.svelte.js';
 import { on } from '../lib/realtime.js';
 import { isNativeApp, isDesktopApp, getServerBase } from '../lib/server.js';
 import Icon from './Icon.svelte';
 import { tempId } from '../lib/optimistic.js';
 import { viewPrefs, VIEW_GROUPS, setViewHidden, showAllViews } from '../lib/viewPrefs.svelte.js';
 import {
  enable as enableAutostart,
  disable as disableAutostart,
  isEnabled as isAutostartEnabled,
 } from '@tauri-apps/plugin-autostart';
 import {
  enableFirebasePush,
  enableSelfHostedPush,
  disableNativePush,
  getNativePushMode,
  getNativeAppInfo,
  checkNativeUpdate,
  installNativeUpdate,
 } from '../lib/native.js';
 import {
  desktopUpdaterSupported,
  getDesktopAppVersion,
  checkDesktopUpdate,
  installDesktopUpdate,
 } from '../lib/desktopUpdate.js';

 let { onadded = null, onremoved = null } = $props();

 const CURRENCIES = [
 { symbol: '$', label: '$ Peso (MXN, ARS, COP, CLP…)' },
 { symbol: '€', label: '€ Euro' },
 { symbol: 'S/', label: 'S/ Sol peruano' },
 { symbol: '$U', label: '$U Peso uruguayo' },
 { symbol: '₡', label: '₡ Colón' },
 { symbol: '₲', label: '₲ Guaraní' },
 { symbol: '£', label: '£ Libra' },
 { symbol: 'R$', label: 'R$ Real' },
 ];

 let familyName = $state(settings.family_name);
 let currency = $state(settings.currency);
 let theme = $state(settings.theme);
 let allowRegistration = $state(settings.allow_registration ?? false);
 let reminderDays = $state(settings.reminder_days ?? 7);
 let archiveDays = $state(settings.list_archive_days ?? 7);
 let reminderMsg = $state('');
 let error = $state('');
 let saved = $state('');
 let busy = $state(false);
 let pushState = $state(typeof Notification !== 'undefined' ? Notification.permission : 'unsupported');
 let pushBusy = $state(false);
 const native = isNativeApp();
const desktop = isDesktopApp();
 let autostartOn = $state(false);
 let autostartBusy = $state(false);
 let autostartErr = $state('');
 let serverLabel = $state(getServerBase() || (typeof location !== 'undefined' ? location.origin : ''));
 let pushMode = $state(getNativePushMode());
 let nativePushBusy = $state(false);
 let nativePushMsg = $state('');
 let nativePushErr = $state('');
 let appVersion = $state('');
 let appBuild = $state(0);
 let updateBusy = $state(false);
 let installing = $state(false);
 let updateInfo = $state(null);
 let updateMsg = $state('');
 let updateErr = $state('');
 let desktopVersion = $state('');
 let desktopUpdateBusy = $state(false);
 let desktopUpdateInstalling = $state(false);
 let desktopUpdateInfo = $state(null);
 let desktopUpdateMsg = $state('');
 let desktopUpdateErr = $state('');
 let desktopUpdateProgress = $state('');
 let desktopUpdateHandle = null;
 const desktopCanUpdate = desktopUpdaterSupported();
 let notifyPrefs = $state([]);
 let viewErr = $state('');
 let viewBusy = $state(false);
 let notifyErr = $state('');
 let adminStatus = $state(null);
 let papraStatus = $state(null);
 let adminBusy = $state(false);
 let adminErr = $state('');
 let calendarToken = $state('');

 onMount(async () => {
  const info = await getNativeAppInfo();
  if (info) {
   appVersion = info.version;
   appBuild = info.build;
  }
  try {
   const res = await api.get('/api/calendar/token');
   calendarToken = res?.token ?? '';
  } catch {
   /* sin token el enlace no se muestra hasta recargar */
  }
  if (desktop) {
   desktopVersion = await getDesktopAppVersion();
   try {
    autostartOn = await isAutostartEnabled();
   } catch (err) {
    autostartErr = err?.message ?? String(err);
   }
  }
  try {
   const data = await api.get('/api/push/prefs');
   notifyPrefs = data.areas ?? [];
  } catch {
   /* sin preferencias: se muestran todos activos */
  }
  if (session.member?.is_admin) loadAdminStatus();
 });

 async function loadAdminStatus() {
  if (adminBusy) return;
  adminBusy = true;
  adminErr = '';
  try {
   const [statusRes, papraRes] = await Promise.allSettled([
    api.get('/api/admin/status'),
    api.get('/api/papra/status'),
   ]);
   if (statusRes.status === 'fulfilled') adminStatus = statusRes.value;
   else adminErr = statusRes.reason?.message ?? String(statusRes.reason);
   papraStatus = papraRes.status === 'fulfilled' ? papraRes.value : null;
  } finally {
   adminBusy = false;
  }
 }

 function fmtBytes(value) {
  const n = Number(value) || 0;
  if (n < 1024) return `${n} B`;
  const units = ['KB', 'MB', 'GB', 'TB'];
  let x = n;
  let i = -1;
  do {
   x /= 1024;
   i += 1;
  } while (x >= 1024 && i < units.length - 1);
  return `${x.toLocaleString('es-ES', { maximumFractionDigits: x >= 10 ? 0 : 1 })} ${units[i]}`;
 }

 function fmtUptime(seconds) {
  const total = Math.max(0, Number(seconds) || 0);
  const days = Math.floor(total / 86400);
  const hours = Math.floor((total % 86400) / 3600);
  const mins = Math.floor((total % 3600) / 60);
  if (days) return `${days} d ${hours} h`;
  if (hours) return `${hours} h ${mins} min`;
  return `${mins} min`;
 }

 function backupAgo(minutes) {
  const m = Math.max(0, Number(minutes) || 0);
  if (m < 60) return `hace ${m} min`;
  if (m < 1440) return `hace ${Math.floor(m / 60)} h`;
  return `hace ${Math.floor(m / 1440)} días`;
 }

 async function toggleAutostart(enabled) {
  if (autostartBusy) return;
  autostartBusy = true;
  autostartErr = '';
  const before = autostartOn;
  autostartOn = enabled;
  try {
   if (enabled) await enableAutostart();
   else await disableAutostart();
  } catch (err) {
   autostartOn = before;
   autostartErr = `No se pudo cambiar el inicio automático: ${err?.message ?? String(err)}`;
  } finally {
   autostartBusy = false;
  }
 }

 async function togglePref(area, enabled) {
  const before = notifyPrefs;
  notifyErr = '';
  notifyPrefs = notifyPrefs.map((p) => (p.key === area ? { ...p, enabled } : p));
  try {
   const data = await api.put('/api/push/prefs', { area, enabled });
   notifyPrefs = data.areas ?? notifyPrefs;
  } catch (err) {
   notifyPrefs = before;
   notifyErr = err?.message ?? String(err);
  }
 }

 async function toggleView(view, visible) {
  viewErr = '';
  viewBusy = true;
  try {
    await setViewHidden(view, !visible);
  } catch (err) {
    viewErr = err?.message ?? 'No se pudo guardar la sección.';
  } finally {
    viewBusy = false;
  }
 }

 async function restoreViews() {
  viewErr = '';
  viewBusy = true;
  try {
    await showAllViews();
  } catch (err) {
    viewErr = err?.message ?? 'No se pudieron mostrar las secciones.';
  } finally {
    viewBusy = false;
  }
 }

 async function checkUpdate() {
  if (updateBusy) return;
  updateBusy = true;
  updateMsg = '';
  updateErr = '';
  updateInfo = null;
  try {
   const res = await checkNativeUpdate();
   if (!res) {
    updateErr = 'Solo disponible en la app Android.';
    return;
   }
   updateInfo = res;
   if (res.available) {
    updateMsg = `Hay una versión nueva: ${res.latest.versionName}.`;
   } else {
    updateMsg = `Ya tienes la última versión (${appVersion || res.current?.version || 'actual'}).`;
   }
  } catch (err) {
   updateErr = err?.message ?? String(err);
  } finally {
   updateBusy = false;
  }
 }

 async function installUpdate() {
  if (installing || !updateInfo?.latest) return;
  installing = true;
  updateMsg = '';
  updateErr = '';
  try {
   await installNativeUpdate(updateInfo.latest);
   updateMsg = 'Descargando la actualización. Cuando termine, Android abrirá el instalador.';
  } catch (err) {
   updateErr = err?.message ?? String(err);
  } finally {
   installing = false;
  }
 }

 async function checkDesktopAppUpdate() {
  if (desktopUpdateBusy) return;
  desktopUpdateBusy = true;
  desktopUpdateMsg = '';
  desktopUpdateErr = '';
  desktopUpdateInfo = null;
  desktopUpdateHandle = null;
  desktopUpdateProgress = '';
  try {
   const found = await checkDesktopUpdate();
   if (!found) {
    desktopUpdateMsg = `Ya tienes la última versión (${desktopVersion || 'actual'}).`;
   } else {
    desktopUpdateHandle = found;
    desktopUpdateInfo = {
     version: found.version ?? '',
     currentVersion: found.currentVersion ?? desktopVersion,
     body: found.body ?? '',
     date: found.date ?? '',
    };
    desktopUpdateMsg = `Hay una versión nueva: ${found.version}.`;
   }
  } catch (err) {
   const msg = err?.message ?? String(err);
   desktopUpdateErr = /404|not found|could not fetch|no se pudo/i.test(msg)
    ? 'No se pudo comprobar la actualización. Puede que todavía no esté publicada para este equipo.'
    : `No se pudo comprobar la actualización: ${msg}`;
  } finally {
   desktopUpdateBusy = false;
  }
 }

 async function installDesktopAppUpdate() {
  if (desktopUpdateInstalling || !desktopUpdateHandle) return;
  desktopUpdateInstalling = true;
  desktopUpdateMsg = '';
  desktopUpdateErr = '';
  desktopUpdateProgress = 'Descargando…';
  try {
   let total = 0;
   let downloaded = 0;
   await installDesktopUpdate(desktopUpdateHandle, (event) => {
    if (!event || typeof event !== 'object') return;
    if (event.event === 'Started') {
     total = Number(event.data?.contentLength ?? 0);
     downloaded = 0;
     desktopUpdateProgress = total ? 'Descargando 0%' : 'Descargando…';
    } else if (event.event === 'Progress') {
     downloaded += Number(event.data?.chunkLength ?? 0);
     desktopUpdateProgress = total
      ? `Descargando ${Math.min(99, Math.round((downloaded / total) * 100))}%`
      : 'Descargando…';
    } else if (event.event === 'Finished') {
     desktopUpdateProgress = 'Instalando y reiniciando…';
    }
   });
   desktopUpdateMsg = 'Actualización instalada. Reiniciando…';
  } catch (err) {
   desktopUpdateErr = `No se pudo instalar la actualización: ${err?.message ?? err}`;
   desktopUpdateInstalling = false;
  }
 }

 async function enableFirebase() {
 if (nativePushBusy) return;
 nativePushBusy = true;
 nativePushMsg = '';
 nativePushErr = '';
 try {
 const res = await enableFirebasePush();
 pushMode = 'fcm';
 nativePushMsg = res?.fcmConfigured
 ? 'Notificaciones activadas con Firebase en este dispositivo.'
 : 'Token de Firebase registrado, pero falta la cuenta de servicio en el servidor (FIREBASE_SERVICE_ACCOUNT).';
 } catch (err) {
 pushMode = getNativePushMode();
 nativePushErr = err?.message ?? String(err);
 } finally {
 nativePushBusy = false;
 }
 }

 async function enableSelfHosted() {
 if (nativePushBusy) return;
 nativePushBusy = true;
 nativePushMsg = '';
 nativePushErr = '';
 try {
 const res = await enableSelfHostedPush();
 if (res?.error) {
 nativePushErr = res.error;
 pushMode = getNativePushMode();
 } else {
 pushMode = 'self';
 nativePushMsg =
 res?.notificationsAllowed === false
 ? 'Activadas. Acepta el permiso de notificaciones de Android cuando lo pida.'
 : 'Notificaciones activadas (sin Firebase) en este dispositivo.';
 }
 } catch (err) {
 nativePushErr = err?.message ?? String(err);
 } finally {
 nativePushBusy = false;
 }
 }

 async function disablePush() {
 if (nativePushBusy) return;
 nativePushBusy = true;
 nativePushMsg = '';
 nativePushErr = '';
 try {
 await disableNativePush();
 pushMode = '';
 nativePushMsg = 'Notificaciones desactivadas.';
 } catch (err) {
 nativePushErr = err?.message ?? String(err);
 } finally {
 nativePushBusy = false;
 }
 }


 async function testReminders() {
 reminderMsg = '';
 try {
 const r = await api.post('/api/reminders/check', {});
 reminderMsg = `Avisos enviados: ${r.sent}`;
 } catch (err) {
 reminderMsg = err.message;
 }
 }

 // --- Añadir miembro (admin) ---
 let newName = $state('');
 let newUsername = $state('');
 let newPassword = $state('');
 let memberError = $state('');
 let memberMsg = $state('');
 let memberBusy = $state(false);

 async function addMember(e) {
 e.preventDefault();
 memberError = '';
 memberMsg = '';
 const name = newName.trim();
 const username = newUsername.trim().toLowerCase();
 if (!name || !username) {
 memberError = 'Escribe el nombre y el usuario.';
 return;
 }
 if (newPassword.length < 8) {
 memberError = 'La contraseña debe tener al menos 8 caracteres.';
 return;
 }
 memberBusy = true;
 const typed = { name: newName, username: newUsername, password: newPassword };
 const tmp = {
 id: tempId('m'),
 name,
 username,
 color: '#94a3b8',
 is_admin: false,
 birthday: null,
 avatar: '',
 };
 onadded?.(tmp); // optimista: ya está en la familia
 newName = newUsername = newPassword = '';
 try {
 const created = await api.post('/api/auth/members', {
 name,
 username,
 password: typed.password,
 });
 onremoved?.(tmp.id);
 onadded?.(created);
 memberMsg = `${created.name ?? name} ya forma parte de la familia.`;
 setTimeout(() => (memberMsg = ''), 4000);
 } catch (err) {
 onremoved?.(tmp.id);
 newName = typed.name;
 newUsername = typed.username;
 newPassword = typed.password;
 memberError = err.message;
 } finally {
 memberBusy = false;
 }
 }

 let reportMonth = $state(new Date().toISOString().slice(0, 7));
 let reportBusy = $state(false);
 let reportMsg = $state('');
 let reportErr = $state('');
 let calendarMsg = $state('');
 let pushMsg = $state('');
 let pushError = $state('');

 async function downloadReport() {
 reportMsg = reportErr = '';
 if (!reportMonth) {
  reportErr = 'Elige un mes.';
  return;
 }
 reportBusy = true;
 try {
  const name = await api.download(
   `/api/reports/monthly?month=${encodeURIComponent(reportMonth)}`,
   `informe-${reportMonth}.pdf`
  );
  reportMsg = `Descargado: ${name}`;
 } catch (err) {
  reportErr = err.message;
 } finally {
  reportBusy = false;
 }
 }
 $effect(() => {
 familyName = settings.family_name;
 currency = settings.currency;
 theme = settings.theme;
 allowRegistration = settings.allow_registration ?? false;
 reminderDays = settings.reminder_days ?? 7;
 archiveDays = settings.list_archive_days ?? 7;
 });

 async function save(e) {
 e.preventDefault();
 error = saved = '';
 busy = true;
 const before = {
 family_name: settings.family_name,
 currency: settings.currency,
 theme: settings.theme,
 allow_registration: settings.allow_registration,
 reminder_days: settings.reminder_days,
 list_archive_days: settings.list_archive_days,
 };
 const next = {
 family_name: familyName,
 currency,
 theme,
 allow_registration: allowRegistration,
 reminder_days: Number(reminderDays),
 list_archive_days: Number(archiveDays),
 };
 // Optimista: el nombre, la moneda y el tema cambian al instante
 Object.assign(settings, next);
 try {
 const data = await api.patch('/api/settings', next);
 Object.assign(settings, data);
 saved = 'Ajustes guardados';
 setTimeout(() => (saved = ''), 2500);
 } catch (err) {
 Object.assign(settings, before);
 error = err.message;
 } finally {
 busy = false;
 }
 }

 async function toggleRegistration(e) {
 allowRegistration = e.currentTarget.checked;
 error = saved = '';
 try {
 const data = await api.patch('/api/settings', { allow_registration: allowRegistration });
 settings.allow_registration = data.allow_registration;
 saved = allowRegistration
 ? 'Registro abierto: cualquiera con la dirección puede crear una cuenta de miembro.'
: 'Registro cerrado: solo tú puedes añadir miembros.';
 setTimeout(() => (saved = ''), 3500);
 } catch (err) {
 error = err.message;
 allowRegistration = !allowRegistration;
 }
 }

 // --- ICS calendar subscription ---
 let icsUrl = $derived(
 session.member
 ? (calendarToken ? `${getServerBase() || location.origin}/api/calendar.ics?token=${calendarToken}` : '')
 : ''
);

 async function changeServer() {
 if (!confirm('¿Cambiar de servidor? Tendrás que iniciar sesión de nuevo.')) return;
 clearSession();
 history.replaceState(null, '', location.pathname + '?setup=1');
 location.reload();
 }

 async function rotateIcs() {
  if (!confirm('¿Generar un enlace nuevo? El anterior dejará de funcionar en Google Calendar y otras apps.')) return;
  try {
   const res = await api.post('/api/calendar/token/rotate', {});
   calendarToken = res?.token ?? '';
   calendarMsg = 'Enlace nuevo generado. Actualízalo en tus calendarios.';
   setTimeout(() => (calendarMsg = ''), 4000);
  } catch (err) {
   calendarMsg = err.message;
  }
 }

 async function copyIcs() {
 try {
 await navigator.clipboard.writeText(icsUrl);
 calendarMsg = 'Enlace copiado';
 setTimeout(() => (calendarMsg = ''), 2000);
 } catch {
 prompt('Copia este enlace:', icsUrl);
 }
 }

 // --- Web Push ---
 function urlB64ToUint8Array(b64) {
 const padding = '='.repeat((4 - (b64.length % 4)) % 4);
 const base64 = (b64 + padding).replace(/-/g, '+').replace(/_/g, '/');
 const raw = atob(base64);
 return Uint8Array.from([...raw].map((c) => c.charCodeAt(0)));
 }

 async function enablePush() {
 pushBusy = true;
 pushError = '';
 try {
 const perm = await Notification.requestPermission();
 if (perm !== 'granted') {
 pushError = 'Permiso de notificaciones denegado.';
 return;
 }
 const reg = await navigator.serviceWorker.ready;
 const { public_key } = await api.get('/api/push/public-key');
 const sub = await reg.pushManager.subscribe({
 userVisibleOnly: true,
 applicationServerKey: urlB64ToUint8Array(public_key),
 });
 await api.post('/api/push/subscribe', sub.toJSON());
 pushState = 'granted';
 pushMsg = 'Notificaciones activadas en este dispositivo';
 setTimeout(() => (pushMsg = ''), 2500);
 } catch (err) {
 pushError = err.message;
 } finally {
 pushBusy = false;
 }
 }
</script>

<div class="wrap">
  <header class="page-head">
    <h2>Ajustes</h2>
    <p class="sub">Familia, avisos, datos y este dispositivo.</p>
  </header>

  {#if session.member.is_admin}
    <section class="section">
      <h3 class="section-title">Familia</h3>
      <div class="grid">
      <form class="card span-2" onsubmit={save}>
        <div class="card-head">
          <Icon name="users" size={17} />
          <h3>Datos de la familia</h3>
        </div>

        <div class="fields">
          <div class="field">
            <label>
              Nombre de la familia
              <input type="text" bind:value={familyName} />
            </label>
            <p class="hint">Se muestra en la barra lateral y como título de la app.</p>
          </div>
          <div class="field">
            <label>
              Moneda
              <select bind:value={currency}>
                {#each CURRENCIES as c (c.symbol)}
                  <option value={c.symbol}>{c.label}</option>
                {/each}
              </select>
            </label>
            <p class="hint">Se usa en Gastos, en el muro y en el resumen del mes.</p>
          </div>
        </div>

        <div class="toggle-box">
          <label class="reg-toggle">
            <input
              type="checkbox"
              checked={allowRegistration}
              onchange={toggleRegistration}
            />
            Permitir que personas nuevas se registren solas
          </label>
          <p class="hint">
            Cerrado (recomendado): los miembros los añades tú desde Familia.
            Abierto: quien tenga la dirección puede crear una cuenta de miembro (sin admin).
          </p>
        </div>

        <div class="fields">
          <div class="field">
            <label>
              Avisar de vencimientos con antelación
              <select bind:value={reminderDays}>
                <option value={3}>3 días</option>
                <option value={7}>7 días</option>
                <option value={15}>15 días</option>
                <option value={30}>30 días</option>
              </select>
            </label>
            <p class="hint">
              Seguros, garantías, renovaciones y citas médicas. Los avisos llegan por push
              a los móviles con notificaciones activadas.
            </p>
            <div class="inline-action">
              <button type="button" class="ghost" onclick={testReminders}>Probar avisos ahora</button>
              {#if reminderMsg}<p class="ok">{reminderMsg}</p>{/if}
            </div>
          </div>
          <div class="field">
            <label>
              Archivar en Listas lo hecho o eliminado tras
              <select bind:value={archiveDays}>
                <option value={1}>1 día</option>
                <option value={3}>3 días</option>
                <option value={7}>7 días</option>
                <option value={14}>14 días</option>
                <option value={30}>30 días</option>
              </select>
            </label>
            <p class="hint">
              En Listas, los elementos hechos o eliminados pasan al archivo de la lista tras ese tiempo.
              También puedes mandarlos al archivo al momento con «Archivar».
            </p>
          </div>
        </div>

        {#if error}<p class="error">{error}</p>{/if}
        <div class="form-foot">
          {#if saved}<p class="ok">{saved}</p>{/if}
          <button class="primary" type="submit" disabled={busy}>Guardar cambios</button>
        </div>
      </form>

      <form class="card span-2" onsubmit={addMember}>
        <div class="card-head">
          <Icon name="users" size={17} />
          <h3>Añadir miembro</h3>
        </div>
        <div class="fields cols-3">
          <label>
            Nombre
            <input type="text" bind:value={newName} required placeholder="Ej. Marta" />
          </label>
          <label>
            Usuario
            <input type="text" bind:value={newUsername} required placeholder="martita" autocomplete="off" />
          </label>
          <label>
            Contraseña
            <input type="password" bind:value={newPassword} required minlength="8" autocomplete="new-password" />
          </label>
        </div>
        {#if memberError}<p class="error">{memberError}</p>{/if}
        <div class="form-foot">
          {#if memberMsg}<p class="ok">{memberMsg}</p>{/if}
          <button class="primary" type="submit" disabled={memberBusy}>
            {memberBusy ? 'Añadiendo…' : '+ Añadir a la familia'}
          </button>
        </div>
        <p class="hint">
          Cada miembro entra con su usuario y contraseña y tendrá su propio color en
          el calendario. También puedes abrir las inscripciones arriba para que se
          registren solos.
        </p>
      </form>
      </div>
    </section>
  {/if}

  <section class="section">
    <h3 class="section-title">Avisos</h3>
    <div class="grid" class:single={desktop}>
      {#if native}
        <div class="card">
          <div class="card-head">
            <Icon name="bell" size={17} />
            <h3>Notificaciones</h3>
          </div>
          {#if pushMode === 'fcm'}
            <p class="ok">Notificaciones activadas con Firebase en este dispositivo</p>
            <button type="button" class="ghost" onclick={disablePush} disabled={nativePushBusy}>
              {nativePushBusy ? 'Desactivando…' : 'Desactivar notificaciones'}
            </button>
            <p class="hint">
              Firebase entrega los avisos aunque la app esté cerrada (requiere Google Play
              Services). Si no llegan, revisa que el servidor tenga la cuenta de servicio de
              Firebase configurada.
            </p>
          {:else if pushMode === 'self'}
            <p class="ok">Notificaciones activadas (conexión propia, sin Firebase)</p>
            <button type="button" class="ghost" onclick={disablePush} disabled={nativePushBusy}>
              {nativePushBusy ? 'Desactivando…' : 'Desactivar notificaciones'}
            </button>
            <p class="hint">
              La app mantiene una conexión con tu servidor y muestra un aviso fijo de «Mi
              Familia conectada». Si Android la corta al dormir el teléfono, quita la
              optimización de batería para Mi Familia en los ajustes del sistema.
            </p>
          {:else}
            <p class="hint">
              Elige cómo recibir avisos en el teléfono. Los dos métodos son gratis y no
              requieren instalar otra app.
            </p>
            <button type="button" class="primary" onclick={enableFirebase} disabled={nativePushBusy}>
              {nativePushBusy ? 'Activando…' : 'Activar notificaciones (Firebase)'}
            </button>
            <button type="button" class="ghost" onclick={enableSelfHosted} disabled={nativePushBusy}>
              {nativePushBusy ? 'Activando…' : 'Usar conexión propia (sin Firebase)'}
            </button>
          {/if}
          {#if nativePushMsg}<p class="ok">{nativePushMsg}</p>{/if}
          {#if nativePushErr}<p class="error">{nativePushErr}</p>{/if}
        </div>
      {:else if !desktop}
        <div class="card">
          <div class="card-head">
            <Icon name="bell" size={17} />
            <h3>Notificaciones push</h3>
          </div>
          <p class="hint">
            Avisos en este dispositivo cuando alguien publique en el muro, añada
            eventos, suba fotos o registre gastos.
          </p>
          {#if pushState === 'granted'}
            <p class="ok">Notificaciones activadas en este dispositivo</p>
          {:else}
            <button class="primary" onclick={enablePush} disabled={pushBusy || !('serviceWorker' in navigator)}>
              {pushBusy ? 'Activando…' : 'Activar notificaciones en este dispositivo'}
            </button>
          {/if}
          {#if pushMsg}<p class="ok">{pushMsg}</p>{/if}
          {#if pushError}<p class="error">{pushError}</p>{/if}
          <p class="hint">Se activan por dispositivo: repite el paso en cada móvil y PC.</p>
        </div>
      {/if}

      <div class="card">
        <div class="card-head">
          <Icon name="bell" size={17} />
          <h3>Avisos que recibo</h3>
        </div>
        <p class="hint">
          Desmarca lo que no quieras recibir. No te avisamos de una sección que ya estás viendo.
        </p>
        {#each notifyPrefs as pref (pref.key)}
          <label class="reg-toggle">
            <input
              type="checkbox"
              checked={pref.enabled}
              onchange={(e) => togglePref(pref.key, e.currentTarget.checked)}
            />
            {pref.label}
          </label>
        {/each}
        {#if notifyErr}<p class="error">{notifyErr}</p>{/if}
      </div>
    </div>
  </section>

  <section class="section">
    <h3 class="section-title">Secciones visibles</h3>
    <div class="grid" class:single={desktop}>
      <div class="card span-2">
        <div class="card-head">
          <Icon name="monitor" size={17} />
          <h3>Lo que ves en el menú</h3>
        </div>
        <p class="hint">
          Elige las secciones que quieres tener a mano. Se guarda en tu usuario y se
          aplica en todos tus dispositivos. Inicio y Ajustes siempre están visibles.
        </p>
        <div class="view-groups">
          {#each VIEW_GROUPS as group (group.label)}
            <div class="view-group">
              <p class="group-caption">{group.label}</p>
              {#each group.items as item (item.key)}
                <label class="reg-toggle">
                  <input
                    type="checkbox"
                    checked={!viewPrefs.hidden.includes(item.key)}
                    disabled={viewBusy}
                    onchange={(e) => toggleView(item.key, e.currentTarget.checked)}
                  />
                  {item.label}
                </label>
              {/each}
            </div>
          {/each}
        </div>
        {#if viewErr}<p class="error">{viewErr}</p>{/if}
        <div class="form-foot">
          <button
            type="button"
            class="ghost"
            disabled={viewBusy || !viewPrefs.hidden.length}
            onclick={restoreViews}
          >Mostrar todas las secciones</button>
        </div>
      </div>
    </div>
  </section>

  <section class="section">
    <h3 class="section-title">Datos y calendario</h3>
    <div class="grid">
      <div class="card">
        <div class="card-head">
          <Icon name="file" size={17} />
          <h3>Informe mensual</h3>
        </div>
        <p class="hint">
          Descarga en PDF el resumen del mes: gastos e ingresos, presupuesto por
          categoría, tareas completadas, puntos, logros, retos, cupones, regalos,
          mantenimiento, vencimientos del hogar y citas médicas.
        </p>
        <label>
          Mes del informe
          <input type="month" bind:value={reportMonth} />
        </label>
        {#if reportErr}<p class="error">{reportErr}</p>{/if}
        {#if reportMsg}<p class="ok">{reportMsg}</p>{/if}
        <div class="form-foot">
          <button type="button" class="primary" onclick={downloadReport} disabled={reportBusy}>
            {reportBusy ? 'Generando PDF…' : 'Descargar informe PDF'}
          </button>
        </div>
      </div>

      <form class="card" onsubmit={(e) => { e.preventDefault(); copyIcs(); }}>
      <div class="card-head">
        <Icon name="calendar" size={17} />
        <h3>Sincronizar con Google Calendar</h3>
      </div>
      <p class="hint">
        Suscribe este enlace en Google Calendar (Otros calendarios → + → Suscribirse a
        un calendario → Desde URL), Apple Calendar u Outlook. Incluye eventos,
        repeticiones, citas médicas y seguimientos con siguiente cita.
      </p>
      <p class="hint">
        Google Calendar se actualiza solo cada pocas horas. La sincronización es en un
        solo sentido: lo que crees en Mi Familia aparece en Google; los cambios hechos
        en Google no vuelven a la app. El enlace es fijo y no caduca. Si lo compartiste
        por error, genera uno nuevo: el anterior dejará de funcionar.
      </p>
      <div class="copy-row">
        <input type="text" readonly value={icsUrl} onclick={(e) => e.currentTarget.select()} aria-label="Enlace de suscripción al calendario" />
        <button class="primary" type="submit">Copiar enlace de suscripción</button>
        <button type="button" onclick={rotateIcs}>Generar enlace nuevo</button>
      </div>
      {#if calendarMsg}<p class="ok">{calendarMsg}</p>{/if}
      </form>
    </div>
  </section>

  {#if native || desktop}
    <section class="section">
      <h3 class="section-title">Este dispositivo</h3>
      <div class="grid">
        {#if desktop}
          <div class="card">
            <div class="card-head">
              <Icon name="globe" size={17} />
              <h3>Servidor</h3>
            </div>
            <p class="hint">{desktop ? 'La app de escritorio está conectada a este servidor.' : 'La app móvil está conectada a este servidor.'}</p>
            <input type="text" readonly value={serverLabel} onclick={(e) => e.currentTarget.select()} aria-label="Servidor" />
            <div class="form-foot">
              <button class="primary" type="button" onclick={changeServer}>Cambiar servidor</button>
            </div>
          </div>

          <div class="card">
            <div class="card-head">
              <Icon name="monitor" size={17} />
              <h3>Inicio automático</h3>
            </div>
            <label class="auto-row">
              <input
                type="checkbox"
                checked={autostartOn}
                disabled={autostartBusy}
                onchange={(e) => toggleAutostart(e.currentTarget.checked)}
              />
              Abrir Mi Familia al iniciar el equipo
            </label>
            <p class="hint">
              La app se abre sola al entrar en tu sesión. Puedes activarlo o desactivarlo
              cuando quieras desde aquí.
            </p>
            {#if autostartErr}<p class="error">{autostartErr}</p>{/if}
          </div>
        {/if}

        {#if desktop}
          <div class="card span-2">
            <div class="card-head">
              <Icon name="download" size={17} />
              <h3>Actualizaciones</h3>
            </div>
            <p class="hint">
              {#if desktopVersion}
                Versión instalada: {desktopVersion}.
              {:else}
                Versión instalada: sin datos.
              {/if}
              {#if desktopCanUpdate}
                Comprueba si hay una versión nueva y se instala sin salir de la app.
              {:else}
                La actualización automática está disponible en las apps de Windows y macOS.
              {/if}
            </p>
            {#if desktopCanUpdate}
              <div class="actions-row">
                <button type="button" class="primary" onclick={checkDesktopAppUpdate} disabled={desktopUpdateBusy || desktopUpdateInstalling}>
                  {desktopUpdateBusy ? 'Buscando…' : 'Buscar actualización'}
                </button>
                {#if desktopUpdateInfo}
                  <button type="button" class="primary" onclick={installDesktopAppUpdate} disabled={desktopUpdateInstalling}>
                    {desktopUpdateInstalling ? (desktopUpdateProgress || 'Instalando…') : 'Descargar e instalar'}
                  </button>
                {/if}
              </div>
              {#if desktopUpdateInfo}
                <p class="hint">
                  Nueva versión {desktopUpdateInfo.version}{#if desktopUpdateInfo.body}: {desktopUpdateInfo.body}{/if}
                </p>
              {/if}
              {#if desktopUpdateMsg}<p class="ok">{desktopUpdateMsg}</p>{/if}
              {#if desktopUpdateErr}<p class="error">{desktopUpdateErr}</p>{/if}
              {#if desktopUpdateProgress && desktopUpdateInstalling}<p class="hint">{desktopUpdateProgress}</p>{/if}
              <p class="hint">
                La actualización se descarga desde GitHub y se verifica con la firma de Mi Familia.
              </p>
            {/if}
          </div>
        {/if}

        {#if native}
          <div class="card span-2">
            <div class="card-head">
              <Icon name="download" size={17} />
              <h3>Actualizaciones</h3>
            </div>
            <p class="hint">
              {#if appVersion}
                Versión instalada: {appVersion}{#if appBuild} ({appBuild}){/if}.
              {:else}
                Versión instalada: sin datos.
              {/if}
              La app descarga la nueva versión desde tu servidor familiar sin pasar por tiendas.
            </p>
            <div class="actions-row">
              <button type="button" class="primary" onclick={checkUpdate} disabled={updateBusy}>
                {updateBusy ? 'Buscando…' : 'Buscar actualización'}
              </button>
              {#if updateInfo?.available}
                <button type="button" class="primary" onclick={installUpdate} disabled={installing}>
                  {installing ? 'Descargando…' : 'Descargar e instalar'}
                </button>
              {/if}
            </div>
            {#if updateInfo?.available}
              <p class="hint">
                Nueva versión {updateInfo.latest.versionName} ({updateInfo.latest.versionCode}).
                {#if updateInfo.latest.notes}{updateInfo.latest.notes}{/if}
              </p>
            {/if}
            {#if updateMsg}<p class="ok">{updateMsg}</p>{/if}
            {#if updateErr}<p class="error">{updateErr}</p>{/if}
            <p class="hint">
              Android pedirá permitir «instalar apps desconocidas» para Mi Familia la primera vez.
            </p>
          </div>
        {/if}
      </div>
    </section>
  {/if}

  {#if session.member?.is_admin}
    <section class="section">
      <h3 class="section-title">Administración</h3>
      <div class="card">
        <div class="card-head">
          <Icon name="monitor" size={17} />
          <h3>Estado del servidor</h3>
          <span class="spacer"></span>
          <button type="button" class="ghost" onclick={loadAdminStatus} disabled={adminBusy}>
            {adminBusy ? 'Actualizando…' : 'Actualizar'}
          </button>
        </div>
        <p class="hint">Solo visible para administradores.</p>
        {#if adminErr}<p class="error">{adminErr}</p>{/if}
        {#if adminStatus}
          <dl class="status-list">
            <div class="status-row">
              <dt>Versión</dt>
              <dd>
                Mi Familia {adminStatus.version}
                {#if adminStatus.android_update?.versionName}
                  <span class="sub">Android publicada: {adminStatus.android_update.versionName} ({adminStatus.android_update.versionCode})</span>
                {/if}
              </dd>
            </div>
            <div class="status-row">
              <dt>Disco</dt>
              <dd>
                {fmtBytes(adminStatus.disk.free)} libres de {fmtBytes(adminStatus.disk.total)} ({adminStatus.disk.percent}% usado)
              </dd>
            </div>
            <div class="status-row">
              <dt>Datos</dt>
              <dd>
                {fmtBytes(adminStatus.data.total)}
                <span class="sub">
                  Base de datos {fmtBytes(adminStatus.data.database)} · Media {fmtBytes(adminStatus.data.media)} · Archivos {fmtBytes(adminStatus.data.files)}{#if adminStatus.data.whisper > 0} · Whisper {fmtBytes(adminStatus.data.whisper)}{/if}
                </span>
              </dd>
            </div>
            <div class="status-row">
              <dt>Última copia</dt>
              <dd>
                {#if adminStatus.backup}
                  {new Date(adminStatus.backup.modified_at).toLocaleString('es-ES', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })} · {backupAgo(adminStatus.backup.minutes_ago)}
                  <span class="sub">{adminStatus.backup.name} · {fmtBytes(adminStatus.backup.bytes)}</span>
                {:else if adminStatus.backup_configured}
                  Sin copias en la carpeta
                {:else}
                  No configurada
                  <span class="sub">Monta tu carpeta de copias en BACKUPS_DIR para verla aquí</span>
                {/if}
              </dd>
            </div>
            <div class="status-row">
              <dt>Papra</dt>
              <dd>
                {#if papraStatus?.connected}
                  Conectada
                  <span class="sub">{papraStatus.url}</span>
                {:else}
                  {papraStatus?.error ? `Sin conexión (${papraStatus.error})` : 'No configurada'}
                {/if}
              </dd>
            </div>
            <div class="status-row">
              <dt>Familia</dt>
              <dd>
                {adminStatus.members} {adminStatus.members === 1 ? 'miembro' : 'miembros'} · {adminStatus.push.web} push web · {adminStatus.push.android} push Android
              </dd>
            </div>
            <div class="status-row">
              <dt>Activo</dt>
              <dd>desde hace {fmtUptime(adminStatus.uptime_seconds)}</dd>
            </div>
          </dl>
        {/if}
      </div>
    </section>
  {/if}
</div>

<style>
  .wrap {
    display: flex;
    flex-direction: column;
    gap: 1.35rem;
    max-width: 980px;
  }

  .page-head {
    display: flex;
    flex-direction: column;
    gap: 0.15rem;
  }

  h2 {
    margin: 0;
    font-size: 1.35rem;
  }

  .page-head .sub {
    margin: 0;
    color: var(--muted);
    font-size: 0.88rem;
  }

  .section {
    display: flex;
    flex-direction: column;
    gap: 0.6rem;
  }

  .section-title {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    margin: 0;
    padding-left: 0.1rem;
    color: var(--muted);
    font-size: 0.68rem;
    font-weight: 600;
    letter-spacing: 0.14em;
    text-transform: uppercase;
  }

  .section-title::after {
    content: '';
    flex: 1;
    height: 1px;
    background: var(--border);
  }

  .grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0.85rem;
    align-items: start;
  }

  .grid.single {
    grid-template-columns: 1fr;
  }

  .span-2 {
    grid-column: 1 / -1;
  }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 1.15rem 1.2rem;
    display: flex;
    flex-direction: column;
    gap: 0.65rem;
    min-width: 0;
  }

  .card-head {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    min-width: 0;
  }

  .card-head :global(.ico) {
    color: var(--muted);
  }

  .card-head h3 {
    margin: 0;
    font-size: 0.95rem;
    font-weight: 600;
    letter-spacing: -0.01em;
  }

  .spacer {
    flex: 1;
  }

  .fields {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0.85rem 1rem;
    align-items: start;
  }

  .fields.cols-3 {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .field {
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
    min-width: 0;
  }

  label {
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
    font-size: 0.9rem;
    font-weight: 600;
  }

  .toggle-box {
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
    padding: 0.7rem 0.85rem;
    border: 1px solid var(--border);
    border-radius: var(--radius);
    background: var(--surface-2);
  }

  .toggle-box .hint {
    margin: 0;
  }

  .reg-toggle {
    flex-direction: row;
    align-items: center;
    gap: 0.55rem;
    font-weight: 500;
    cursor: pointer;
  }

  .reg-toggle input[type='checkbox'] {
    width: 18px;
    height: 18px;
    min-width: 18px;
    margin: 0;
    accent-color: var(--primary);
    flex-shrink: 0;
    cursor: pointer;
  }

  .auto-row {
    flex-direction: row;
    align-items: center;
    gap: 0.55rem;
    font-weight: 500;
    cursor: pointer;
  }

  .auto-row input {
    width: auto;
    margin: 0;
    flex-shrink: 0;
    accent-color: var(--primary);
  }

  .inline-action {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    flex-wrap: wrap;
  }

  .inline-action .ok {
    margin: 0;
  }

  .copy-row {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    flex-wrap: wrap;
  }

  .copy-row input {
    flex: 1;
    min-width: 12rem;
  }

  .actions-row {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    flex-wrap: wrap;
  }

  .form-foot {
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 0.75rem;
    flex-wrap: wrap;
    margin-top: 0.15rem;
  }

  .form-foot .ok {
    margin: 0;
  }

  .status-list {
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
    margin: 0;
  }

  .status-row {
    display: grid;
    grid-template-columns: 6.2rem minmax(0, 1fr);
    gap: 0.5rem;
    font-size: 0.85rem;
    align-items: baseline;
    padding: 0.45rem 0;
    border-top: 1px solid var(--border);
  }

  .status-row:first-child {
    border-top: none;
    padding-top: 0;
  }

  .status-row dt {
    color: var(--muted);
  }

  .status-row dd {
    margin: 0;
    overflow-wrap: anywhere;
  }

  .status-row .sub {
    display: block;
    color: var(--muted);
    font-size: 0.78rem;
  }

  .hint {
    margin: 0;
    color: var(--muted);
    font-size: 0.8rem;
    line-height: 1.5;
  }

  .ok {
    color: var(--ok);
    font-size: 0.86rem;
    margin: 0;
  }

  .error {
    margin: 0;
  }

  button.primary {
    align-self: flex-start;
    margin-top: 0;
  }

  .actions-row button.primary,
  .form-foot button.primary {
    margin-top: 0;
  }

  h3 {
    margin: 0;
  }

  @media (max-width: 760px) {
    .grid,
    .fields,
    .fields.cols-3 {
      grid-template-columns: 1fr;
    }

    .span-2 {
      grid-column: auto;
    }
  }

  .view-groups {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
    gap: 0.9rem 1.2rem;
    margin: 0.4rem 0 0.2rem;
  }

  .view-group {
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
  }

  .group-caption {
    margin: 0 0 0.1rem;
    font-size: 0.72rem;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--muted);
  }

</style>
