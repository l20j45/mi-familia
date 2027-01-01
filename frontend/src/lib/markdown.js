// Renderizador Markdown pequeño y seguro para las notas del tablero.
// Todo el texto se escapa antes de generar HTML; solo se permiten enlaces
// http(s), mailto y tel. No se interpreta HTML crudo del usuario.

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function renderInline(text) {
  const tokens = [];
  const token = (html) => {
    tokens.push(html);
    return `\u0000${tokens.length - 1}\u0000`;
  };
  let s = escapeHtml(text);

  // Código en línea: se protege con un marcador para no aplicar énfasis dentro.
  s = s.replace(/`([^`\n]+)`/g, (_, code) => token(`<code>${code}</code>`));

  // Enlaces [texto](url) con esquemas permitidos.
  s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, label, url) => {
    const allowed = /^(https?:\/\/|mailto:|tel:)/i.test(url);
    const href = allowed ? url : '#';
    return token(
      `<a href="${href}" target="_blank" rel="noopener noreferrer">${label}</a>`
    );
  });

  s = s.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>');
  s = s.replace(/__([^_\n]+)__/g, '<strong>$1</strong>');
  s = s.replace(/~~([^~\n]+)~~/g, '<del>$1</del>');
  s = s.replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>');
  s = s.replace(/(^|[^_])_([^_\n]+)_/g, '$1<em>$2</em>');

  return s.replace(/\u0000(\d+)\u0000/g, (_, i) => tokens[Number(i)] ?? '');
}

export function renderMarkdown(value) {
  const source = String(value ?? '').replace(/\r\n?/g, '\n');
  if (!source.trim()) return '';
  const lines = source.split('\n');
  const out = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i++;
      continue;
    }

    const fence = line.match(/^\s*```(\w+)?\s*$/);
    if (fence) {
      i++;
      const code = [];
      while (i < lines.length && !/^\s*```\s*$/.test(lines[i])) {
        code.push(lines[i]);
        i++;
      }
      if (i < lines.length) i++;
      const cls = fence[1] ? ` class="language-${escapeHtml(fence[1])}"` : '';
      out.push(`<pre><code${cls}>${escapeHtml(code.join('\n'))}</code></pre>`);
      continue;
    }

    const heading = line.match(/^\s*(#{1,4})\s+(.+?)\s*#*\s*$/);
    if (heading) {
      const level = heading[1].length;
      out.push(`<h${level}>${renderInline(heading[2])}</h${level}>`);
      i++;
      continue;
    }

    if (/^\s*([-*_])(?:\s*\1){2,}\s*$/.test(line)) {
      out.push('<hr />');
      i++;
      continue;
    }

    if (/^\s*>\s?/.test(line)) {
      const quote = [];
      while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
        quote.push(lines[i].replace(/^\s*>\s?/, ''));
        i++;
      }
      out.push(`<blockquote>${quote.map(renderInline).join('<br />')}</blockquote>`);
      continue;
    }

    const listItem = line.match(/^(\s*)([-*+]|\d+\.)\s+(.*)$/);
    if (listItem) {
      const ordered = /^\d+\.$/.test(listItem[2]);
      const items = [];
      while (i < lines.length) {
        const m = lines[i].match(/^(\s*)([-*+]|\d+\.)\s+(.*)$/);
        if (!m) break;
        if (/^\d+\.$/.test(m[2]) !== ordered) break;
        let content = m[3];
        let checkbox = '';
        const task = content.match(/^\[([ xX])\]\s+(.*)$/);
        if (task) {
          const checked = task[1].toLowerCase() === 'x';
          checkbox = `<input type="checkbox" disabled${checked ? ' checked' : ''} aria-label="${checked ? 'Hecha' : 'Pendiente'}" />`;
          content = task[2];
        }
        const cls = task ? ' class="task-item"' : '';
        items.push(`<li${cls}>${checkbox}${renderInline(content)}</li>`);
        i++;
      }
      out.push(ordered ? `<ol>${items.join('')}</ol>` : `<ul>${items.join('')}</ul>`);
      continue;
    }

    const paragraph = [];
    while (i < lines.length) {
      const l = lines[i];
      if (!l.trim()) break;
      if (
        /^\s*(#{1,4})\s+/.test(l) ||
        /^\s*```/.test(l) ||
        /^\s*([-*_])(?:\s*\1){2,}\s*$/.test(l) ||
        /^\s*>\s?/.test(l) ||
        /^(\s*)([-*+]|\d+\.)\s+/.test(l)
      ) {
        break;
      }
      paragraph.push(l.trim());
      i++;
    }
    if (paragraph.length) {
      out.push(`<p>${paragraph.map(renderInline).join('<br />')}</p>`);
    } else {
      i++;
    }
  }

  return out.join('\n');
}
