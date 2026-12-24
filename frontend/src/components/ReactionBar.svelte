<script>
  import { SmilePlus } from 'lucide-svelte';
  import { session } from '../lib/api.svelte.js';

  let { item, onreact = null, compact = false } = $props();

  const EMOJIS = ['❤️', '👍', '😂', '🎉', '😮', '🙏'];
  let open = $state(false);

  const groups = $derived.by(() => {
    const map = new Map();
    for (const r of item?.reactions ?? []) {
      const g = map.get(r.emoji) ?? { emoji: r.emoji, count: 0, mine: false };
      g.count += 1;
      if (r.member_id === session.member?.id) g.mine = true;
      map.set(r.emoji, g);
    }
    return [...map.values()];
  });

  function choose(emoji) {
    open = false;
    onreact?.(item, emoji);
  }
</script>

<div class="reactions" class:compact>
  {#each groups as g (g.emoji)}
    <button
      type="button"
      class="reaction-chip"
      class:mine={g.mine}
      aria-pressed={g.mine}
      title={g.mine ? 'Quitar tu reacción' : 'Reaccionar con este emoji'}
      onclick={() => choose(g.emoji)}
    >
      <span>{g.emoji}</span><b>{g.count}</b>
    </button>
  {/each}
  <div class="picker-wrap">
    <button
      type="button"
      class="reaction-add"
      class:active={open}
      aria-expanded={open}
      aria-label="Elegir reacción"
      title="Reaccionar"
      onclick={() => (open = !open)}
    >
      <SmilePlus size={15} strokeWidth={1.5} />
    </button>
    {#if open}
      <div class="picker" role="menu" aria-label="Reacciones">
        {#each EMOJIS as e (e)}
          <button type="button" role="menuitem" onclick={() => choose(e)} title={`Reaccionar con ${e}`}>
            {e}
          </button>
        {/each}
      </div>
    {/if}
  </div>
</div>

<style>
  .reactions {
    position: relative;
    margin-top: 0.45rem;
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.35rem;
  }

  .reaction-chip,
  .reaction-add {
    display: inline-flex;
    align-items: center;
    gap: 0.25rem;
    height: 1.75rem;
    padding: 0 0.5rem;
    border: 1px solid var(--border);
    border-radius: 999px;
    background: var(--surface-soft, var(--surface));
    color: var(--text);
    font-size: 0.8rem;
    line-height: 1;
    cursor: pointer;
  }

  .reaction-add {
    width: 1.75rem;
    padding: 0;
    justify-content: center;
    color: var(--muted);
  }

  .reaction-chip:hover,
  .reaction-add:hover {
    border-color: var(--primary);
    color: var(--text);
  }

  .reaction-chip.mine {
    border-color: var(--primary);
    background: var(--primary-soft);
  }

  .reaction-chip b {
    font-family: var(--font-mono);
    font-size: 0.72rem;
    font-weight: 500;
    font-variant-numeric: tabular-nums;
  }

  .reaction-add.active {
    border-color: var(--primary);
    color: var(--primary);
  }

  .picker-wrap {
    position: relative;
  }

  .picker {
    position: absolute;
    left: 0;
    bottom: calc(100% + 0.35rem);
    z-index: 8;
    display: flex;
    gap: 0.15rem;
    padding: 0.3rem;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    box-shadow: var(--shadow);
  }

  .picker button {
    width: 2rem;
    height: 2rem;
    padding: 0;
    background: transparent;
    border: none;
    border-radius: 6px;
    font-size: 1.1rem;
    cursor: pointer;
  }

  .picker button:hover {
    background: var(--bg);
  }

  .reactions.compact {
    margin-top: 0;
  }

  .compact .reaction-chip,
  .compact .reaction-add {
    height: 1.55rem;
    font-size: 0.75rem;
  }

  .compact .reaction-add {
    width: 1.55rem;
  }
</style>
