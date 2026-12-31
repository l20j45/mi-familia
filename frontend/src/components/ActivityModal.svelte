<script>
  import { CalendarDays, X } from 'lucide-svelte';
  import { backguard } from '../lib/backguard.js';
  import { money } from '../lib/api.svelte.js';
  import ReactionBar from './ReactionBar.svelte';

  let {
    item,
    summary = '',
    onclose,
    onreact = null,
    onopencalendar = null,
    onopen = null,
    openLabel = '',
  } = $props();

  const DAY_NAMES = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo'];

  function fmtDate(iso) {
    if (!iso) return '';
    const raw = String(iso);
    const dateOnly = raw.length <= 10;
    const d = new Date(dateOnly ? `${raw}T00:00:00` : raw);
    if (Number.isNaN(d.getTime())) return raw;
    const date = d.toLocaleDateString('es-ES', {
      weekday: 'short', day: 'numeric', month: 'short', year: 'numeric',
    });
    return dateOnly ? date : `${date} · ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
  }

  function ago(iso) {
    if (!iso) return '';
    const diff = (Date.now() - new Date(iso).getTime()) / 1000;
    if (diff < 60) return 'ahora';
    if (diff < 3600) return `hace ${Math.floor(diff / 60)} min`;
    if (diff < 86400) return `hace ${Math.floor(diff / 3600)} h`;
    const days = Math.floor(diff / 86400);
    if (days === 1) return 'ayer';
    if (days < 7) return `hace ${days} días`;
    return fmtDate(iso);
  }

  const rows = $derived.by(() => {
    const out = [];
    const add = (label, value) => {
      if (value !== undefined && value !== null && value !== '' && value !== false) {
        out.push({ label, value: String(value) });
      }
    };
    switch (item?.type) {
      case 'event':
        add('Fecha', fmtDate(item.start));
        if (!item.all_day && item.end && item.end !== item.start) add('Fin', fmtDate(item.end));
        add('Quién', item.member_name);
        add('Repetición', item.recurrence);
        add('Notas', item.notes);
        if (item.source_type) add('Origen', item.source_type === 'appointment' ? 'Cita médica' : 'Seguimiento médico');
        break;
      case 'location':
        add('Lugar', item.label);
        break;
      case 'photo':
        add('Descripción', item.caption);
        break;
      case 'expense':
        add('Importe', money(item.amount));
        add('Categoría', item.category);
        add('Pagó', item.member_name);
        break;
      case 'debt':
        add('Deudor', item.debtor_name);
        add('Acreedor', item.lender_name);
        add('Importe', money(item.amount));
        add('Pagado', money(item.paid));
        add('Pendiente', money(item.remaining));
        add('Vence', item.due_date ? fmtDate(item.due_date) : '');
        add('Tipo', item.kind);
        break;
      case 'debt_payment':
        add('Importe del abono', money(item.amount));
        add('Deudor', item.debtor_name);
        add('Acreedor', item.lender_name);
        add('Día', item.day ? fmtDate(item.day) : '');
        break;
      case 'list_item':
        add('Lista', item.list_name);
        add('Acción', item.action === 'done' ? 'Marcado como hecho' : 'Añadido a la lista');
        add('Puntos', item.action === 'done' && item.points ? `+${item.points} pts` : '');
        break;
      case 'list_created':
        add('Lista', item.list_name);
        add('Tipo', item.list_kind === 'shopping' ? 'Compra' : item.list_kind === 'todo' ? 'Tareas' : item.list_kind);
        break;
      case 'points':
        add('Para', item.target_name);
        add('Ajuste', `${item.delta > 0 ? '+' : ''}${item.delta} pts`);
        add('Motivo', item.reason);
        break;
      case 'coupon':
        add('Cupón', item.title);
        add('Estado', item.status);
        add('Coste', item.cost ? `${item.cost} pts` : '');
        add('Dueño', item.owner_name);
        add('Cumple', item.fulfiller_name);
        break;
      case 'achievement':
        add('Logro', item.title);
        add('Descripción', item.description);
        add('Puntos', item.points ? `+${item.points} pts` : '');
        break;
      case 'challenge':
        add('Reto', item.title);
        add('Descripción', item.description);
        add('Puntos', item.points ? `+${item.points} pts` : '');
        break;
      case 'gift':
        add('Para', item.recipient_name);
        add('Puntos', `${item.amount} pts`);
        add('Mensaje', item.message);
        break;
      case 'medical':
        add('Paciente', item.patient_name);
        if (item.medical_kind === 'appointment') {
          add('Fecha', fmtDate(item.at));
          const apptStatus = {
            scheduled: 'Programada',
            done: 'Asistida',
            missed: 'No asistida',
            rescheduled: 'Reagendada',
            cancelled: 'Cancelada',
          }[item.status] || 'Programada';
          add('Estado', apptStatus);
        } else if (item.medical_kind === 'followup') {
          add('Tipo', item.kind);
          add('Día', item.day ? fmtDate(item.day) : '');
          add('Próxima cita', item.next_date ? fmtDate(item.next_date) : '');
          if (item.status) add('Estado', item.status_label || item.status);
        } else {
          add('Día', item.day ? fmtDate(item.day) : '');
          add('Proveedor', item.provider);
        }
        add('Doctor/a', item.doctor);
        add('Lugar', item.place);
        break;
      case 'pantry':
        add('Producto', item.name);
        add('Ubicación', item.location);
        break;
      case 'schedule':
        add('Día', DAY_NAMES[item.weekday] ?? '');
        add('Hora', item.start_time);
        break;
      case 'recipe':
        add('Receta', item.title);
        break;
      default:
        break;
    }
    add('Cuándo', rowsWhen(item.created_at));
    return out;
  });

  function rowsWhen(iso) {
    return iso ? fmtDate(iso) : '';
  }

  const eventTarget = $derived(
    item?.type === 'event'
      ? item.event_id
      : item?.calendar_event_id ?? null
  );
  const eventWhen = $derived(
    item?.type === 'event' ? item.start : item?.calendar_event_start ?? null
  );
</script>

<!-- unslop-anything-ignore clickable-div -->
<div
  class="overlay"
  use:backguard={onclose}
  role="dialog"
  aria-modal="true"
  tabindex="-1"
  onclick={(e) => e.target === e.currentTarget && onclose()}
  onkeydown={(e) => e.key === 'Escape' && onclose()}
>
  <div class="modal" role="document">
    <header>
      <span class="avatar" style={item.member_avatar ? '' : `background:${item.member_color || 'var(--muted)'}`}>
        {#if item.member_avatar}
          <img src={item.member_avatar} alt={item.member_name} />
        {:else}
          {(item.member_name ?? '·').trim().slice(0, 1).toUpperCase()}
        {/if}
      </span>
      <div class="who">
        <strong>{item.member_name}</strong>
        <small>{ago(item.created_at)}</small>
      </div>
      <button type="button" class="ghost close" onclick={onclose} aria-label="Cerrar">
        <X size={16} strokeWidth={1.5} />
      </button>
    </header>

    <p class="lead">{summary}</p>

    {#if rows.length}
      <dl>
        {#each rows as row (row.label)}
          <div>
            <dt>{row.label}</dt>
            <dd>{row.value}</dd>
          </div>
        {/each}
      </dl>
    {/if}

    {#if eventTarget}
      <button
        type="button"
        class="primary calendar-link"
        onclick={() => {
          const id = eventTarget;
          onclose();
          onopencalendar?.(id);
        }}
      >
        <CalendarDays size={16} strokeWidth={1.5} />
        {eventWhen ? `Abrir en calendario · ${fmtDate(eventWhen)}` : 'Abrir en calendario'}
      </button>
    {/if}

    <ReactionBar {item} onreact={onreact} />

    {#if (item.comments ?? []).length}
      <section class="modal-comments">
        <h4>Comentarios <span>{item.comments.length}</span></h4>
        {#each item.comments as c (c.id)}
          <div class="comment-row">
            <strong>{c.member_name}</strong>
            <p>{c.text}</p>
            <small>{ago(c.created_at)}</small>
          </div>
        {/each}
      </section>
    {/if}

    <div class="actions">
      {#if onopen && openLabel}
        <button type="button" class="ghost" onclick={() => onopen?.()}>{openLabel}</button>
      {/if}
      <span class="spacer"></span>
      <button type="button" onclick={onclose}>Cerrar</button>
    </div>
  </div>
</div>

<style>
  .overlay {
    position: fixed;
    inset: 0;
    background: rgb(0 0 0 / 0.62);
    display: grid;
    place-items: center;
    padding: 1rem;
    z-index: 60;
  }

  .modal {
    width: min(480px, 100%);
    max-height: calc(100dvh - 2rem);
    overflow-y: auto;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 1.1rem;
    display: flex;
    flex-direction: column;
    gap: 0.85rem;
  }

  header {
    display: flex;
    align-items: center;
    gap: 0.6rem;
  }

  .avatar {
    width: 2.1rem;
    height: 2.1rem;
    border-radius: 50%;
    overflow: hidden;
    display: grid;
    place-items: center;
    flex: 0 0 auto;
    color: #fff;
    font-weight: 600;
    font-size: 0.85rem;
  }

  .avatar img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }

  .who {
    display: flex;
    flex-direction: column;
    min-width: 0;
    flex: 1;
  }

  .who small {
    color: var(--muted);
    font-size: 0.76rem;
  }

  .close {
    padding: 0.25rem 0.45rem;
    line-height: 1;
  }

  .lead {
    margin: 0;
    font-size: 0.95rem;
    line-height: 1.45;
  }

  dl {
    margin: 0;
    display: flex;
    flex-direction: column;
    gap: 0.4rem;
    padding: 0.7rem 0.8rem;
    background: var(--bg);
    border: 1px solid var(--border);
    border-radius: var(--radius-sm, 6px);
  }

  dl > div {
    display: grid;
    grid-template-columns: 7.2rem 1fr;
    gap: 0.5rem;
    font-size: 0.82rem;
  }

  dt {
    color: var(--muted);
  }

  dd {
    margin: 0;
    overflow-wrap: anywhere;
    white-space: pre-wrap;
  }

  .calendar-link {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 0.4rem;
    align-self: flex-start;
  }

  .modal-comments {
    border-top: 1px solid var(--border);
    padding-top: 0.65rem;
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
  }

  .modal-comments h4 {
    margin: 0;
    font-size: 0.8rem;
    font-weight: 600;
    color: var(--muted);
  }

  .modal-comments h4 span {
    font-family: var(--font-mono);
  }

  .comment-row {
    background: var(--bg);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 0.45rem 0.55rem;
    display: flex;
    flex-direction: column;
    gap: 0.15rem;
  }

  .comment-row strong {
    font-size: 0.78rem;
  }

  .comment-row p {
    margin: 0;
    font-size: 0.84rem;
    overflow-wrap: anywhere;
  }

  .comment-row small {
    color: var(--muted);
    font-size: 0.7rem;
  }

  .actions {
    display: flex;
    align-items: center;
    gap: 0.4rem;
    padding-top: 0.2rem;
  }

  .spacer {
    flex: 1;
  }
</style>
