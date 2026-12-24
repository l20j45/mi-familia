// Voice recording -> /api/transcribe (local Whisper backend).

import { session } from './api.svelte.js';
import { apiUrl, isDesktopApp } from './server.js';

/** Traduce los errores del micrófono a mensajes claros en español. */
export function voiceErrorMessage(err) {
  const name = err?.name ?? '';
  const message = err?.message ?? String(err ?? '');
  if (
    name === 'NotAllowedError' ||
    name === 'PermissionDeniedError' ||
    name === 'SecurityError' ||
    /permission|permiso|denied|bloquead/i.test(message)
  ) {
    if (isDesktopApp()) {
      return 'El micrófono está bloqueado. Actívalo en Ajustes del sistema → Privacidad y seguridad → Micrófono → Mi Familia.';
    }
    return 'El micrófono está bloqueado. Actívalo en Ajustes de Android → Aplicaciones → Mi Familia → Permisos → Micrófono.';
  }
  if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
    return 'No se encontró ningún micrófono en este dispositivo.';
  }
  if (name === 'NotReadableError' || name === 'TrackStartError') {
    return 'El micrófono está en uso por otra aplicación.';
  }
  return message || 'No se pudo acceder al micrófono.';
}

const ALLOWED_EXT = new Set(['.webm', '.mp3', '.m4a', '.wav', '.ogg', '.mp4', '.mpeg', '.mpga']);
const TRANSCRIBE_TIMEOUT_MS = 120_000;

const MIME_EXT = {
  'audio/webm': 'webm',
  'audio/ogg': 'ogg',
  'audio/mp4': 'm4a',
  'audio/x-m4a': 'm4a',
  'audio/mpeg': 'mp3',
  'audio/wav': 'wav',
  'audio/x-wav': 'wav',
};

/** Extensión/nombre del archivo según el MIME real grabado (iOS usa mp4, Android webm/ogg). */
export function audioFilename(blob) {
  const type = String(blob?.type || '').split(';')[0].trim().toLowerCase();
  let ext = MIME_EXT[type];
  if (!ext && type.startsWith('audio/')) {
    ext = type.slice(6).replace(/[^a-z0-9]/g, '');
  }
  if (!ALLOWED_EXT.has(`.${ext}`)) ext = 'webm';
  return `nota.${ext}`;
}

export function createRecorder() {
  let rec = null;
  let chunks = [];
  let stream = null;
  let stopped = null;

  return {
    get active() {
      return rec !== null;
    },
    async start() {
      if (rec) return;
      if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
        throw new Error('Este dispositivo no permite grabar audio.');
      }
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      } catch (err) {
        throw new Error(voiceErrorMessage(err));
      }
      chunks = [];
      rec = new MediaRecorder(stream);
      rec.ondataavailable = (e) => chunks.push(e.data);
      stopped = new Promise((r) => (rec.onstop = r));
      rec.start();
    },
    async stop() {
      if (!rec) return '';
      rec.stop();
      await stopped;
      stream.getTracks().forEach((t) => t.stop());
      const blob = new Blob(chunks, { type: rec.mimeType || 'audio/webm' });
      rec = null;
      stream = null;

      const form = new FormData();
      form.append('file', blob, audioFilename(blob));
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), TRANSCRIBE_TIMEOUT_MS);
      let res;
      try {
        res = await fetch(apiUrl('/api/transcribe'), {
          method: 'POST',
          headers: { Authorization: `Bearer ${session.token}` },
          body: form,
          signal: ctrl.signal,
        });
      } catch (err) {
        if (err?.name === 'AbortError') {
          throw new Error('La transcripción tardó demasiado. Inténtalo de nuevo con una nota más corta.');
        }
        throw new Error('No se pudo conectar para transcribir el audio. Revisa la conexión.');
      } finally {
        clearTimeout(timer);
      }
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        const detail = Array.isArray(body.detail) ? body.detail[0]?.msg : body.detail;
        throw new Error(detail ?? 'No se pudo transcribir el audio');
      }
      const data = await res.json();
      const text = String(data.text ?? '').trim();
      if (!text) {
        throw new Error('No se detectó voz en el audio. Inténtalo de nuevo hablando más cerca del micrófono.');
      }
      return text;
    },
  };
}
