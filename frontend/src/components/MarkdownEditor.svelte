<script>
  import {
    Bold, Italic, Heading2, List, ListOrdered, ListTodo, Link, Code,
    Eye, Pencil,
  } from 'lucide-svelte';
  import { renderMarkdown } from '../lib/markdown.js';

  let {
    value = $bindable(''),
    label = '',
    ariaLabel = 'Texto',
    placeholder = 'Escribe aquí…',
    maxlength = 2000,
    rows = 5,
  } = $props();

  let mode = $state('edit');
  let textarea = $state(null);

  const html = $derived(renderMarkdown(value ?? ''));

  function setValue(next) {
    value = String(next ?? '').slice(0, maxlength);
  }

  function focusSelection(start, end) {
    queueMicrotask(() => {
      if (!textarea) return;
      textarea.focus();
      textarea.setSelectionRange(start, end);
    });
  }

  function wrap(before, after = before, placeholderText = 'texto') {
    if (mode !== 'edit') mode = 'edit';
    const raw = value ?? '';
    const start = textarea?.selectionStart ?? raw.length;
    const end = textarea?.selectionEnd ?? raw.length;
    const selected = raw.slice(start, end) || placeholderText;
    const next = raw.slice(0, start) + before + selected + after + raw.slice(end);
    setValue(next);
    const selStart = start + before.length;
    focusSelection(selStart, selStart + selected.length);
  }

  function prefixLines(prefix) {
    if (mode !== 'edit') mode = 'edit';
    const raw = value ?? '';
    const start = textarea?.selectionStart ?? raw.length;
    const end = textarea?.selectionEnd ?? raw.length;
    const lineStart = raw.lastIndexOf('\n', Math.max(0, start - 1)) + 1;
    let lineEnd = raw.indexOf('\n', end);
    if (lineEnd === -1) lineEnd = raw.length;
    const block = raw.slice(lineStart, lineEnd) || 'texto';
    const lines = block.split('\n').map((line, i) => {
      if (!line.trim()) return prefix;
      if (prefix === '1. ') return `${i + 1}. ${line}`;
      return `${prefix}${line}`;
    });
    const next = raw.slice(0, lineStart) + lines.join('\n') + raw.slice(lineEnd);
    setValue(next);
    focusSelection(lineStart, lineStart + Math.min(maxlength, lines.join('\n').length));
  }

  function insertLink() {
    wrap('[', '](https://)', 'texto');
  }

  function onKeydown(e) {
    if (!(e.metaKey || e.ctrlKey)) return;
    const key = e.key.toLowerCase();
    if (key === 'b') {
      e.preventDefault();
      wrap('**', '**', 'texto');
    } else if (key === 'i') {
      e.preventDefault();
      wrap('_', '_', 'texto');
    } else if (key === 'k') {
      e.preventDefault();
      insertLink();
    }
  }

  const tools = [
    { label: 'Negrita', icon: Bold, action: () => wrap('**', '**', 'texto') },
    { label: 'Cursiva', icon: Italic, action: () => wrap('_', '_', 'texto') },
    { label: 'Título', icon: Heading2, action: () => prefixLines('## ') },
    { label: 'Lista', icon: List, action: () => prefixLines('- ') },
    { label: 'Lista numerada', icon: ListOrdered, action: () => prefixLines('1. ') },
    { label: 'Tarea', icon: ListTodo, action: () => prefixLines('- [ ] ') },
    { label: 'Enlace', icon: Link, action: insertLink },
    { label: 'Código', icon: Code, action: () => wrap('`', '`', 'código') },
  ];
</script>

<div class="md-editor">
  <div class="md-head">
    {#if label}<span class="md-label">{label}</span>{/if}
    <div class="md-tabs" role="group" aria-label="Modo del editor">
      <button
        type="button"
        class:active={mode === 'edit'}
        onclick={() => (mode = 'edit')}
        aria-pressed={mode === 'edit'}
      ><Pencil size={13} strokeWidth={1.5} /> Escribir</button>
      <button
        type="button"
        class:active={mode === 'preview'}
        onclick={() => (mode = 'preview')}
        aria-pressed={mode === 'preview'}
      ><Eye size={13} strokeWidth={1.5} /> Vista previa</button>
    </div>
  </div>

  {#if mode === 'edit'}
    <div class="md-toolbar" role="toolbar" aria-label="Formato Markdown">
      {#each tools as tool (tool.label)}
        {@const TI = tool.icon}
        <button
          type="button"
          class="md-tool"
          onclick={tool.action}
          title={tool.label}
          aria-label={tool.label}
        ><TI size={14} strokeWidth={1.5} /></button>
      {/each}
    </div>
    <textarea
      bind:this={textarea}
      {rows}
      {placeholder}
      aria-label={ariaLabel}
      value={value ?? ''}
      maxlength={maxlength}
      oninput={(e) => setValue(e.currentTarget.value)}
      onkeydown={onKeydown}
    ></textarea>
    <small class="md-hint">Markdown: **negrita**, _cursiva_, títulos con #, listas, enlaces y código.</small>
  {:else}
    {#if html}
      <div class="md-preview markdown-body" aria-label="Vista previa de la nota">{@html html}</div>
    {:else}
      <p class="md-empty">La vista previa aparecerá aquí al escribir.</p>
    {/if}
  {/if}
</div>

<style>
  .md-editor {
    display: flex;
    flex-direction: column;
    gap: 0.4rem;
  }

  .md-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
    flex-wrap: wrap;
  }

  .md-label {
    font-size: 0.85rem;
    color: var(--body);
  }

  .md-tabs {
    display: inline-flex;
    gap: 0.2rem;
    margin-left: auto;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 0.15rem;
  }

  .md-tabs button {
    display: inline-flex;
    align-items: center;
    gap: 0.25rem;
    padding: 0.2rem 0.55rem;
    border: none;
    background: transparent;
    border-radius: 999px;
    color: var(--muted);
    font-size: 0.75rem;
  }

  .md-tabs button:hover {
    background: var(--surface);
    border-color: transparent;
  }

  .md-tabs button.active {
    background: var(--primary);
    color: var(--on-primary);
    font-weight: 600;
  }

  .md-toolbar {
    display: flex;
    flex-wrap: wrap;
    gap: 0.2rem;
  }

  .md-toolbar .md-tool {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 1.85rem;
    height: 1.85rem;
    padding: 0;
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
    background: var(--surface-2);
    color: var(--muted);
  }

  .md-toolbar .md-tool:hover {
    color: var(--text);
    border-color: var(--border-strong);
  }

  textarea {
    width: 100%;
    min-height: 7rem;
    resize: vertical;
    font-family: var(--font-code);
    font-size: 0.86rem;
  }

  .md-hint {
    color: var(--muted);
    font-size: 0.72rem;
  }

  .md-preview {
    min-height: 7rem;
    max-height: 16rem;
    overflow-y: auto;
    padding: 0.6rem 0.75rem;
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
    background: var(--surface-2);
  }

  .md-empty {
    margin: 0;
    min-height: 7rem;
    padding: 0.6rem 0.75rem;
    border: 1px dashed var(--border);
    border-radius: var(--radius-sm);
    color: var(--muted);
    font-size: 0.85rem;
  }
</style>
