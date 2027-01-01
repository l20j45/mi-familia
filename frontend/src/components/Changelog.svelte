<script>
  import { Sparkles } from 'lucide-svelte';
  import { APP_VERSION, CHANGELOG, formatChangelogDate } from '../lib/changelog.js';
</script>

<div class="changelog">
  <header class="page-head">
    <div>
      <h2>Novedades</h2>
      <p class="muted">
        Registro de cambios de Mi Familia. Versión actual: <strong>{APP_VERSION}</strong>.
      </p>
    </div>
  </header>

  {#if CHANGELOG.length}
    <div class="entries">
      {#each CHANGELOG as entry (entry.version)}
        <section class="card entry" class:current={entry.version === APP_VERSION}>
          <header class="entry-head">
            <h3>Versión {entry.version}</h3>
            {#if entry.version === APP_VERSION}<span class="current-pill">Actual</span>{/if}
            {#if entry.date}<time datetime={entry.date}>{formatChangelogDate(entry.date)}</time>{/if}
          </header>
          {#if entry.changes.length}
            <ul>
              {#each entry.changes as change, i (i)}
                <li>{change}</li>
              {/each}
            </ul>
          {:else}
            <p class="muted">Sin detalles de esta versión.</p>
          {/if}
        </section>
      {/each}
    </div>
  {:else}
    <section class="card empty">
      <Sparkles size={18} strokeWidth={1.5} />
      <p class="muted">Todavía no hay cambios registrados.</p>
    </section>
  {/if}
</div>

<style>
  .changelog {
    display: flex;
    flex-direction: column;
    gap: 0.85rem;
    max-width: 760px;
  }

  .page-head h2 {
    margin: 0 0 0.15rem;
    font-size: 1.25rem;
  }

  .page-head p {
    margin: 0;
  }

  .entries {
    display: flex;
    flex-direction: column;
    gap: 0.7rem;
  }

  .entry {
    padding: 0.9rem 1rem;
  }

  .entry.current {
    border-color: var(--primary);
  }

  .entry-head {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.5rem;
    margin-bottom: 0.45rem;
  }

  .entry-head h3 {
    margin: 0;
    font-size: 0.98rem;
  }

  .entry-head time {
    margin-left: auto;
    color: var(--muted);
    font-size: 0.75rem;
  }

  .current-pill {
    font-size: 0.68rem;
    font-weight: 600;
    color: var(--on-primary);
    background: var(--primary);
    border-radius: 999px;
    padding: 0.06rem 0.5rem;
    text-transform: uppercase;
    letter-spacing: 0.05em;
  }

  .entry ul {
    margin: 0;
    padding-left: 1.2rem;
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
    color: var(--body);
    font-size: 0.88rem;
  }

  .empty {
    display: flex;
    align-items: center;
    gap: 0.5rem;
  }
</style>
