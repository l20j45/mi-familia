<script>
  import { Lock, Users } from 'lucide-svelte';

  let {
    value = false,
    onchange = null,
    disabled = false,
    ariaLabel = 'Privacidad',
  } = $props();
</script>

<div class="privacy-toggle" role="group" aria-label={ariaLabel}>
  <button
    type="button"
    class:active={!value}
    onclick={() => onchange?.(false)}
    {disabled}
    title="Visible para toda la familia"
  >
    <Users size={14} strokeWidth={1.5} /> Compartida
  </button>
  <button
    type="button"
    class:active={value}
    onclick={() => onchange?.(true)}
    {disabled}
    title="Solo tú puedes verlo"
  >
    <Lock size={14} strokeWidth={1.5} /> Privada
  </button>
</div>

<style>
  .privacy-toggle {
    display: inline-flex;
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 2px;
    background: var(--surface-2);
    gap: 2px;
    flex-shrink: 0;
  }

  button {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    border: none;
    background: transparent;
    color: var(--muted);
    border-radius: 999px;
    padding: 0.28rem 0.6rem;
    font-size: 0.78rem;
    font-family: inherit;
    cursor: pointer;
    line-height: 1.2;
  }

  button:hover:not(:disabled) {
    color: var(--text);
  }

  button.active {
    background: var(--primary);
    color: var(--on-primary);
  }

  button:disabled {
    opacity: 0.55;
    cursor: not-allowed;
  }
</style>
