<script>
  import Icon from './Icon.svelte';
  import PasswordModal from './PasswordModal.svelte';
 import { api, session, settings, updateSessionMember } from '../lib/api.svelte.js';
 import { prepareImage } from '../lib/image.js';
 import { on } from '../lib/realtime.js';
 import { Award } from 'lucide-svelte';
 import { onMount } from 'svelte';

 let { members, onadded, onremoved, goto = null } = $props();

 let error = $state('');
 let pwdMember = $state(null);

 // --- mis puntos (Fase 1) ---
 let myPoints = $state(null);
 let myPointsLoading = $state(true);

 async function loadMyPoints() {
 try {
 myPoints = await api.get('/api/points/history');
 } catch {
 /* 401 se gestiona globalmente */
 } finally {
 myPointsLoading = false;
 }
 }

 $effect(() => {
 loadMyPoints();
 const off = on('points.updated', loadMyPoints);
 return off;
 });

 function fmtDelta(n) {
 const v = Number(n ?? 0);
 return `${v > 0 ? '+' : ''}${v}`;
 }

 function fmtPointDate(iso) {
 if (!iso) return '';
 const d = new Date(iso);
 if (Number.isNaN(d.getTime())) return '';
 return d.toLocaleDateString('es-ES', { day: 'numeric', month: 'short' });
 }

 // --- contraseña propia ---
 let pwdCurrent = $state('');
 let pwdNew = $state('');
 let pwdRepeat = $state('');
 let pwdMsg = $state('');

 async function changePassword(e) {
 e.preventDefault();
 pwdMsg = '';
 if (pwdNew.length < 8) { pwdMsg = 'Mínimo 8 caracteres.'; return; }
 if (pwdNew !== pwdRepeat) { pwdMsg = 'Las contraseñas no coinciden.'; return; }
 try {
 await api.post('/api/auth/password', { current_password: pwdCurrent, new_password: pwdNew });
 pwdCurrent = pwdNew = pwdRepeat = '';
 pwdMsg = 'Contraseña cambiada';
 } catch (err) {
 pwdMsg = err.message;
 }
 }

 // --- own profile ---
 let myName = $state(session.member.name);
 let myLastName = $state(session.member.last_name ?? '');
 let myUsername = $state(session.member.username ?? '');
 let profileBusy = $state(false);
 let profileMsg = $state('');
 let profileError = $state('');
 let photoInput = $state(null);

 // --- sesiones activas ---
 let sessions = $state([]);
 let sessionsLoading = $state(true);
 let sessionsBusy = $state(false);
 let sessionsError = $state('');
 let sessionsMsg = $state('');

 async function loadSessions() {
 sessionsLoading = true;
 sessionsError = '';
 try {
 sessions = await api.get('/api/auth/sessions');
 } catch (err) {
 sessionsError = `No se lograron cargar las sesiones: ${err?.message ?? err}`;
 } finally {
 sessionsLoading = false;
 }
 }

 onMount(() => {
 loadSessions();
 });

 async function revokeSession(row) {
 if (sessionsBusy) return;
 sessionsBusy = true;
 sessionsError = '';
 sessionsMsg = '';
 const before = sessions;
 sessions = sessions.filter((s) => s.id !== row.id);
 try {
 await api.del(`/api/auth/sessions/${row.id}`);
 sessionsMsg = `Sesión de ${row.device} cerrada.`;
 } catch (err) {
 sessions = before;
 sessionsError = `No se logró cerrar la sesión: ${err?.message ?? err}`;
 } finally {
 sessionsBusy = false;
 }
 }

 async function closeOtherSessions() {
 if (sessionsBusy) return;
 const others = sessions.filter((s) => !s.current);
 if (!others.length) return;
 sessionsBusy = true;
 sessionsError = '';
 sessionsMsg = '';
 const before = sessions;
 sessions = sessions.filter((s) => s.current);
 try {
 const res = await api.post('/api/auth/sessions/close-others', {});
 sessionsMsg = res.closed
 ? `${res.closed} ${res.closed === 1 ? 'sesión cerrada' : 'sesiones cerradas'}.`
 : 'No había otras sesiones.';
 } catch (err) {
 sessions = before;
 sessionsError = `No se lograron cerrar las sesiones: ${err?.message ?? err}`;
 } finally {
 sessionsBusy = false;
 }
 }

 function fmtSessionDate(iso) {
 if (!iso) return '';
 const d = new Date(iso);
 if (Number.isNaN(d.getTime())) return '';
 return d.toLocaleString('es-ES', {
 day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
 });
 }

 async function saveProfile(e) {
 e.preventDefault();
 profileMsg = '';
 profileBusy = true;
 const before = {
 name: session.member.name,
 last_name: session.member.last_name,
 username: session.member.username,
 };
 const next = {
 name: myName.trim(),
 last_name: myLastName.trim(),
 username: myUsername.trim().toLowerCase(),
 };
 // Optimista: el menú y el chat ya muestran el nombre nuevo
 updateSessionMember({ ...session.member, ...next });
 try {
 const updated = await api.patch('/api/auth/profile', next);
 updateSessionMember(updated);
 myUsername = updated.username ?? next.username;
 profileMsg = 'Perfil guardado';
 setTimeout(() => (profileMsg = ''), 2500);
 } catch (err) {
 updateSessionMember({ ...session.member, ...before });
 profileError = `No se logró guardar el perfil: ${err.message}`;
 } finally {
 profileBusy = false;
 }
 }

 async function uploadPhoto(e) {
 const file = e.currentTarget.files?.[0];
 e.currentTarget.value = '';
 if (!file) return;
 profileMsg = '';
 profileError = '';
 if (!file.type.startsWith('image/') && !/\.(jpe?g|png|webp|gif|bmp|avif|heic|heif)$/i.test(file.name || '')) {
 profileError = 'No se logró cambiar la foto: el archivo elegido no es una imagen.';
 return;
 }
 profileBusy = true;
 const before = session.member.avatar;
 const preview = URL.createObjectURL(file);
 let queued = false;
 // Optimista: la foto se ve ya mientras se sube
 updateSessionMember({ ...session.member, avatar: preview });
 try {
 const ready = await prepareImage(file, { maxSide: 1024 });
 const form = new FormData();
 form.append('file', ready);
 const updated = await api.postForm('/api/auth/profile/photo', form);
 if (updated?.queued) {
 queued = true;
 profileMsg = 'Foto guardada en cola; se enviará al recuperar la conexión';
 } else {
 updateSessionMember(updated);
 profileMsg = 'Foto actualizada';
 }
 setTimeout(() => (profileMsg = ''), 2500);
 } catch (err) {
 updateSessionMember({ ...session.member, avatar: before });
 profileError = `No se logró cambiar la foto: ${err.message}`;
 } finally {
 if (!queued) URL.revokeObjectURL(preview);
 profileBusy = false;
 }
 }

 async function removePhoto() {
 const before = session.member.avatar;
 updateSessionMember({ ...session.member, avatar: '' }); // optimista
 profileBusy = true;
 profileError = '';
 try {
 const updated = await api.del('/api/auth/profile/photo');
 updateSessionMember(updated);
 } catch (err) {
 updateSessionMember({ ...session.member, avatar: before });
 profileError = `No se logró quitar la foto: ${err.message}`;
 } finally {
 profileBusy = false;
 }
 }

 function nextBirthday(member) {
 if (!member.birthday) return null;
 const [, m, d] = member.birthday.split('-').map(Number);
 const today = new Date();
 let next = new Date(today.getFullYear(), m - 1, d);
 if (next < new Date(today.getFullYear(), today.getMonth(), today.getDate())) {
 next = new Date(today.getFullYear() + 1, m - 1, d);
 }
 const days = Math.round((next.getTime() - new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime()) / 86400000);
 return { date: next, days, turning: next.getFullYear() - Number(member.birthday.slice(0, 4)) };
 }

 const birthdays = $derived.by(() => {
 const list = members
.map((m) => ({ member: m, next: nextBirthday(m) }))
.filter((x) => x.next)
.sort((a, b) => a.next.days - b.next.days);
 return list;
 });

 async function removeMember(m) {
 if (!confirm(`¿Quitar a ${m.name} de la familia? Sus eventos pasarán a ser de toda la familia.`)) return;
 error = '';
 const gone = { ...m };
 onremoved(m.id); // optimista
 try {
 await api.del(`/api/auth/members/${m.id}`);
 } catch (err) {
 onadded(gone);
 error = err.message;
 }
 }
 async function setBirthday(m, value) {
 error = '';
 const before = m.birthday;
 m.birthday = value; // optimista
 try {
 await api.patch(`/api/auth/members/${m.id}`, { birthday: value });
 } catch (err) {
 m.birthday = before;
 error = err.message;
 }
 }
</script>

<div class="family">
 <h2>Tu familia</h2>

 <!-- Mi cuenta: perfil y contraseña -->
 <div class="account-grid">
 <form class="card profile" onsubmit={saveProfile}>
 <h3><Icon name="users" size={17} /> Mi perfil</h3>
 <div class="profile-row">
 <div class="avatar-big" style={session.member.avatar ? '': `background:${session.member.color}`}>
 {#if session.member.avatar}
 <img src={session.member.avatar} alt={session.member.name} />
 {:else}
 {session.member.name.slice(0, 1).toUpperCase()}
 {/if}
 </div>
 <div class="profile-fields">
 <label>
 Nombre
 <input type="text" bind:value={myName} required />
 </label>
 <label>
 Apellidos
 <input type="text" bind:value={myLastName} placeholder="Opcional" aria-label="Opcional" />
 </label>
 <label>
 Usuario
 <input
 type="text"
 bind:value={myUsername}
 required
 autocomplete="username"
 autocapitalize="none"
 spellcheck="false"
 />
 </label>
 </div>
 <div class="profile-actions">
 <input type="file" accept="image/*" hidden bind:this={photoInput} onchange={uploadPhoto} />
 <button type="button" onclick={() => photoInput.click()} disabled={profileBusy}> Foto</button>
 {#if session.member.avatar}
 <button type="button" class="ghost danger" onclick={removePhoto} disabled={profileBusy}>✕</button>
 {/if}
 <button class="primary" type="submit" disabled={profileBusy}>Guardar</button>
 </div>
 </div>
 {#if profileMsg}<p class="ok" role="status">{profileMsg}</p>{/if}
 {#if profileError}<p class="error" role="alert">{profileError}</p>{/if}
 <p class="hint">Tu foto y nombre aparecen en el menú, el chat y el muro. Con el usuario y tu contraseña entras en la app.</p>
 </form>

 <form class="card password-card" onsubmit={changePassword}>
 <h3><Icon name="lock" size={17} /> Contraseña</h3>
 <label>
 Contraseña actual
 <input type="password" bind:value={pwdCurrent} autocomplete="current-password" required />
 </label>
 <label>
 Nueva contraseña
 <input type="password" bind:value={pwdNew} autocomplete="new-password" required />
 </label>
 <label>
 Repite la nueva
 <input type="password" bind:value={pwdRepeat} autocomplete="new-password" required />
 </label>
 {#if pwdMsg}<p class={pwdMsg === 'Contraseña cambiada' ? 'ok' : 'error'}>{pwdMsg}</p>{/if}
 <div class="pwd-actions">
 <button class="primary" type="submit">Cambiar contraseña</button>
 </div>
 </form>
 </div>

 <section class="card sessions-card" aria-label="Sesiones activas">
 <header class="sessions-head">
 <h3><Icon name="globe" size={17} /> Sesiones activas</h3>
 <div class="sessions-actions">
 {#if sessions.some((s) => !s.current)}
 <button type="button" class="ghost" onclick={closeOtherSessions} disabled={sessionsBusy}>
 Cerrar las demás
 </button>
 {/if}
 <button type="button" class="ghost" onclick={loadSessions} disabled={sessionsLoading || sessionsBusy}>
 {sessionsLoading ? 'Actualizando…' : 'Actualizar'}
 </button>
 </div>
 </header>
 <p class="hint">
 Dispositivos donde tu cuenta tiene una sesión abierta. Si ves alguno que no reconoces, ciérralo.
 </p>
 {#if sessionsError}<p class="error" role="alert">{sessionsError}</p>{/if}
 {#if sessionsMsg}<p class="ok" role="status">{sessionsMsg}</p>{/if}
 {#if sessionsLoading && !sessions.length}
 <p class="hint">Cargando sesiones…</p>
 {:else if !sessions.length}
 <p class="hint">No hay sesiones registradas.</p>
 {:else}
 <ul class="sessions-list">
 {#each sessions as s (s.id)}
 <li class="session-row" class:current={s.current}>
 <span class="session-icon" aria-hidden="true">
 <Icon name={s.current ? 'monitor' : 'globe'} size={16} />
 </span>
 <div class="session-info">
 <strong>
 {s.device}
 {#if s.current}<span class="session-badge">Este dispositivo</span>{/if}
 </strong>
 <small>
 Inició {fmtSessionDate(s.created_at)}{#if !s.current} · última actividad {fmtSessionDate(s.last_seen_at)}{/if}
 </small>
 </div>
 {#if !s.current}
 <button
 type="button"
 class="ghost danger"
 onclick={() => revokeSession(s)}
 disabled={sessionsBusy}
 title={`Cerrar sesión de ${s.device}`}
 >
 Cerrar
 </button>
 {/if}
 </li>
 {/each}
 </ul>
 {/if}
 </section>

 <section class="card my-points" aria-label="Mis puntos">
 <header class="mp-head">
 <h3><Award size={17} strokeWidth={1.5} /> Mis puntos</h3>
 <button type="button" class="link" onclick={() => goto?.('points')}>Ver detalle</button>
 </header>
 {#if myPointsLoading && !myPoints}
 <p class="hint">Cargando puntos…</p>
 {:else if myPoints}
 <div class="mp-totals">
 <div><small>Saldo</small><strong>{myPoints.balance ?? 0} pts</strong></div>
 <div><small>Esta semana</small><strong>{myPoints.week ?? 0}</strong></div>
 <div><small>Este mes</small><strong>{myPoints.month ?? 0}</strong></div>
 </div>
 {#if myPoints.entries?.length}
 <ul class="mp-history">
 {#each myPoints.entries.slice(0, 6) as entry (entry.id)}
 <li>
 <span class="mp-delta" class:plus={(entry.delta ?? 0) > 0} class:minus={(entry.delta ?? 0) < 0}>
 {fmtDelta(entry.delta)}
 </span>
 <span class="mp-reason">{entry.reason || 'Movimiento'}</span>
 <small>{fmtPointDate(entry.created_at)}</small>
 </li>
 {/each}
 </ul>
 {:else}
 <p class="hint">Aún no tienes movimientos. Completa una tarea con puntos para empezar.</p>
 {/if}
 {:else}
 <p class="hint">No se pudieron cargar tus puntos.</p>
 {/if}
 </section>

 <div class="grid">
 {#each members as m (m.id)}
 <div class="member card" style={`border-left: 6px solid ${m.color}`}>
 <span class="avatar" style={m.avatar ? '': `background:${m.color}`}>
 {#if m.avatar}
 <img src={m.avatar} alt={m.name} />
 {:else}
 {m.name.slice(0, 1).toUpperCase()}
 {/if}
 </span>
 <div class="info">
 <strong>{m.name}{m.last_name ? ` ${m.last_name}`: ''}</strong>
 <small>@{m.username}{m.birthday ? ` · ${m.birthday.split('-').reverse().join('/')}`: ''}</small>
 </div>
 {#if m.is_admin}
 <span class="admin-badge">admin</span>
 {:else if session.member.is_admin}
 <button class="ghost" onclick={() => (pwdMember = m)} title="Resetear contraseña"><Icon name="lock" size={15} /></button>
 <button class="ghost danger" onclick={() => removeMember(m)} title="Quitar"><Icon name="trash" size={15} /></button>
 {/if}
 </div>
 {/each}
 </div>

 {#if birthdays.length}
 <div class="card bdays">
 <h3> Próximos cumpleaños</h3>
 {#each birthdays as b (b.member.id)}
 <div class="bd-row">
 <span class="dot" style={`background:${b.member.color}`}></span>
 <strong>{b.member.name}</strong>
 <span class="when">
 {b.next.date.getDate()}/{b.next.date.getMonth() + 1}
 - {b.next.days === 0 ? 'hoy': `en ${b.next.days} día${b.next.days === 1 ? '': 's'}`}
 (cumple {b.next.turning})
 </span>
 </div>
 {/each}
 </div>
 {/if}

 {#if session.member.is_admin}
 <div class="card bday-edit">
 <h3> Fechas de nacimiento</h3>
 {#each members as m (m.id)}
 <div class="brow">
 <span class="dot" style={`background:${m.color}`}></span>
 <span class="bname">{m.name}</span>
 <input
 type="date"
 value={m.birthday ?? ''}
 onchange={(e) => setBirthday(m, e.currentTarget.value)}
 />
 </div>
 {/each}
 <p class="hint">Con la fecha puesta, verás el en el calendario y el contador en "Próximos cumpleaños".</p>
 </div>
 {/if}
</div>

{#if pwdMember}
  <PasswordModal member={pwdMember} onclose={() => (pwdMember = null)} />
{/if}

<style>
.family {
 display: flex;
 flex-direction: column;
 gap: 1rem;
 max-width: 880px;
 }

.account-grid {
 display: grid;
 grid-template-columns: minmax(0, 1.15fr) minmax(0, 0.85fr);
 gap: 1rem;
 align-items: start;
 }

@media (max-width: 760px) {
 .account-grid {
 grid-template-columns: 1fr;
 }
}

.password-card {
 display: flex;
 flex-direction: column;
 gap: 0.6rem;
}

.password-card h3 {
 display: flex;
 align-items: center;
 gap: 0.4rem;
 margin: 0;
 font-size: 0.95rem;
 font-weight: 600;
}

.pwd-actions {
 display: flex;
 justify-content: flex-end;
 margin-top: 0.15rem;
}

.pwd-actions button {
 margin-top: 0;
}

 h2,
 h3 {
 margin: 0;
 }

.card {
 background: var(--surface);
 border: 1px solid var(--border);
 border-radius: var(--radius);
 box-shadow: var(--shadow);
 padding: 0.9rem 1rem;
 }

.grid {
 display: flex;
 flex-direction: column;
 gap: 0.6rem;
 }









.member {
 display: flex;
 align-items: center;
 gap: 0.75rem;
 }

.avatar {
 width: 38px;
 height: 38px;
 border-radius: 50%;
 display: grid;
 place-items: center;
 color: #fff;
 font-weight: 600;
 flex-shrink: 0;
 overflow: hidden;
 }

.avatar img {
 width: 100%;
 height: 100%;
 object-fit: cover;
 display: block;
 }

.info {
 display: flex;
 flex-direction: column;
 flex: 1;
 }

.info small {
 color: var(--muted);
 }

.admin-badge {
 font-size: 0.72rem;
 letter-spacing: 0;
 background: var(--bg);
 color: var(--muted);
 padding: 0.2rem 0.5rem;
 border-radius: 999px;
 }



 label {
 display: flex;
 flex-direction: column;
 gap: 0.3rem;
 font-size: 0.85rem;
 }

.hint {
 margin: 0;
 color: var(--muted);
 font-size: 0.8rem;
 }

.profile {
 display: flex;
 flex-direction: column;
 gap: 0.6rem;
 }

.profile h3 {
 margin: 0;
 }

.profile-row {
 display: flex;
 align-items: center;
 gap: 1rem;
 flex-wrap: wrap;
 }

.avatar-big {
 width: 72px;
 height: 72px;
 min-width: 72px;
 border-radius: 50%;
 display: grid;
 place-items: center;
 color: #fff;
 font-weight: 600;
 font-size: 1.6rem;
 overflow: hidden;
 box-shadow: var(--shadow);
 }

.avatar-big img {
 width: 100%;
 height: 100%;
 object-fit: cover;
 display: block;
 }

.profile-fields {
 display: flex;
 flex-direction: column;
 gap: 0.5rem;
 flex: 1;
 min-width: 180px;
 }

.profile-fields label {
 display: flex;
 flex-direction: column;
 gap: 0.25rem;
 font-size: 0.8rem;
 font-weight: 600;
 }

.profile-actions {
 display: flex;
 align-items: center;
 gap: 0.4rem;
 flex-wrap: wrap;
 }

.ok {
 color: var(--ok);
 font-size: 0.85rem;
 margin: 0;
 }

.bdays h3,
.bday-edit h3 {
 margin: 0 0 0.5rem;
 }

.bd-row {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 padding: 0.25rem 0;
 font-size: 0.9rem;
 }

.when {
 color: var(--muted);
 font-size: 0.85rem;
 }

.brow {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 padding: 0.2rem 0;
 }

.bname {
 flex: 1;
 }

.brow input {
 width: 11rem;
 }

.dot {
 width: 10px;
 height: 10px;
 border-radius: 50%;
 flex-shrink: 0;
 }

.sessions-card {
 display: flex;
 flex-direction: column;
 gap: 0.55rem;
}

.sessions-head {
 display: flex;
 align-items: center;
 justify-content: space-between;
 gap: 0.5rem;
 flex-wrap: wrap;
}

.sessions-head h3 {
 display: inline-flex;
 align-items: center;
 gap: 0.4rem;
 margin: 0;
 font-size: 0.95rem;
 font-weight: 600;
}

.sessions-actions {
 display: inline-flex;
 align-items: center;
 gap: 0.35rem;
 flex-wrap: wrap;
}

.sessions-actions button {
 font-size: 0.8rem;
 padding: 0.3rem 0.6rem;
}

.sessions-list {
 list-style: none;
 margin: 0.15rem 0 0;
 padding: 0;
 display: flex;
 flex-direction: column;
}

.session-row {
 display: flex;
 align-items: center;
 gap: 0.65rem;
 padding: 0.55rem 0;
 border-top: 1px solid var(--border);
 min-width: 0;
}

.session-row:first-child {
 border-top: none;
}

.session-icon {
 display: inline-grid;
 place-items: center;
 width: 30px;
 height: 30px;
 border-radius: 8px;
 background: var(--surface-2);
 color: var(--muted);
 flex-shrink: 0;
}

.session-row.current .session-icon {
 background: var(--primary-soft);
 color: var(--primary);
}

.session-info {
 display: flex;
 flex-direction: column;
 gap: 0.1rem;
 flex: 1;
 min-width: 0;
}

.session-info strong {
 display: flex;
 align-items: center;
 gap: 0.45rem;
 flex-wrap: wrap;
 font-size: 0.88rem;
 font-weight: 600;
}

.session-info small {
 color: var(--muted);
 font-size: 0.76rem;
}

.session-badge {
 padding: 0.05rem 0.45rem;
 border-radius: 999px;
 background: var(--primary-soft);
 color: var(--primary);
 font-size: 0.68rem;
 font-weight: 600;
}

.session-row button {
 font-size: 0.8rem;
 padding: 0.3rem 0.55rem;
 flex-shrink: 0;
}

.my-points {
 display: flex;
 flex-direction: column;
 gap: 0.6rem;
}

.mp-head {
 display: flex;
 align-items: center;
 justify-content: space-between;
 gap: 0.5rem;
}

.mp-head h3 {
 display: inline-flex;
 align-items: center;
 gap: 0.4rem;
 margin: 0;
 font-size: 1rem;
}

.mp-head .link {
 background: none;
 border: none;
 color: var(--primary);
 padding: 0;
 font-size: 0.82rem;
}

.mp-totals {
 display: grid;
 grid-template-columns: repeat(3, minmax(0, 1fr));
 gap: 0.5rem;
}

.mp-totals div {
 display: flex;
 flex-direction: column;
 gap: 0.1rem;
 padding: 0.45rem 0.55rem;
 border: 1px solid var(--border);
 border-radius: var(--radius);
}

.mp-totals small {
 color: var(--muted);
 font-size: 0.72rem;
}

.mp-totals strong {
 font-size: 1rem;
 font-weight: 600;
 font-variant-numeric: tabular-nums;
}

.mp-history {
 list-style: none;
 padding: 0;
 margin: 0;
 display: flex;
 flex-direction: column;
}

.mp-history li {
 display: flex;
 align-items: center;
 gap: 0.5rem;
 padding: 0.4rem 0;
 border-top: 1px solid var(--border);
 font-size: 0.84rem;
}

.mp-history li:first-child {
 border-top: none;
}

.mp-delta {
 min-width: 2.6rem;
 text-align: center;
 padding: 0.1rem 0.35rem;
 border-radius: 999px;
 background: var(--surface-2);
 color: var(--muted);
 font-size: 0.75rem;
 font-weight: 600;
 font-variant-numeric: tabular-nums;
}

.mp-delta.plus {
 background: var(--primary-soft);
 color: var(--primary);
}

.mp-delta.minus {
 background: rgb(180 35 24 / 0.12);
 color: var(--danger);
}

.mp-reason {
 flex: 1;
 min-width: 0;
 overflow: hidden;
 text-overflow: ellipsis;
 white-space: nowrap;
}

.mp-history small {
 color: var(--muted);
 font-size: 0.72rem;
}

</style>
