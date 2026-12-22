// Actualizaciones de la app de escritorio (Tauri updater).
// El plugin solo se invoca en la app de escritorio; en la web no hace nada.

import { isDesktopApp } from './server.js';

export function desktopUpdaterSupported() {
  if (!isDesktopApp()) return false;
  // Actualizador publicado para Windows x64 y macOS (Apple Silicon).
  const ua = typeof navigator !== 'undefined' ? navigator.userAgent || '' : '';
  return /Windows/i.test(ua) || /Macintosh|Mac OS X/i.test(ua);
}

export async function getDesktopAppVersion() {
  if (!isDesktopApp()) return '';
  try {
    const { getVersion } = await import('@tauri-apps/api/app');
    return String(await getVersion());
  } catch {
    return '';
  }
}

/** Devuelve el objeto Update de Tauri o null si ya está al día. */
export async function checkDesktopUpdate() {
  if (!isDesktopApp()) throw new Error('Solo disponible en la app de escritorio.');
  const { check } = await import('@tauri-apps/plugin-updater');
  return await check();
}

export async function installDesktopUpdate(update, onEvent = null) {
  if (!update || typeof update.downloadAndInstall !== 'function') {
    throw new Error('No hay una actualización lista para instalar.');
  }
  await update.downloadAndInstall((event) => {
    try {
      onEvent?.(event);
    } catch {
      /* la vista de progreso nunca debe romper la instalación */
    }
  });
  try {
    const { relaunch } = await import('@tauri-apps/plugin-process');
    await relaunch();
  } catch {
    /* en Windows el instalador ya cerró la app; si no, se reinicia al abrirla */
  }
}
