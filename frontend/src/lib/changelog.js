import pkg from '../../package.json';
import raw from './changelog.json';

export const APP_VERSION = String(pkg.version ?? '');

export const CHANGELOG = Array.isArray(raw)
  ? raw
      .filter((entry) => entry && entry.version)
      .map((entry) => ({
        version: String(entry.version),
        date: String(entry.date ?? ''),
        changes: Array.isArray(entry.changes)
          ? entry.changes.map((line) => String(line)).filter(Boolean)
          : [],
      }))
  : [];

function versionParts(value) {
  return String(value ?? '')
    .replace(/^v/i, '')
    .split(/[.\-+]/)
    .slice(0, 3)
    .map((part) => {
      const n = parseInt(part, 10);
      return Number.isFinite(n) ? n : 0;
    });
}

export function compareVersions(a, b) {
  const pa = versionParts(a);
  const pb = versionParts(b);
  for (let i = 0; i < 3; i++) {
    const x = pa[i] ?? 0;
    const y = pb[i] ?? 0;
    if (x !== y) return x > y ? 1 : -1;
  }
  return 0;
}

export function changelogEntry(version) {
  return CHANGELOG.find((entry) => entry.version === version) ?? null;
}

export function changesFromNotes(notes) {
  const lines = String(notes ?? '')
    .replace(/\r\n?/g, '\n')
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean);
  const bullets = lines
    .filter((line) => /^([-*•]|\d+[.)])\s+/.test(line))
    .map((line) => line.replace(/^([-*•]|\d+[.)])\s+/, '').trim())
    .filter(Boolean);
  if (bullets.length) return bullets;
  return lines.filter((line) => !/^#/.test(line));
}

export function formatChangelogDate(date) {
  if (!date) return '';
  const d = new Date(`${date}T00:00:00`);
  if (Number.isNaN(d.getTime())) return date;
  return d.toLocaleDateString('es-ES', {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  });
}
