// Voice recording -> /api/transcribe (local Whisper backend).

import { session } from './api.svelte.js';
import { apiUrl } from './server.js';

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
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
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
