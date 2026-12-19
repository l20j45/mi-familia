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
      form.append('file', blob, 'nota.webm');
      const res = await fetch(apiUrl('/api/transcribe'), {
        method: 'POST',
        headers: { Authorization: `Bearer ${session.token}` },
        body: form,
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail ?? 'No se pudo transcribir el audio');
      }
      const data = await res.json();
      return data.text ?? '';
    },
  };
}
