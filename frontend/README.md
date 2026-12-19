# Frontend — Mi Familia

Svelte 5 (runes) + Vite app, PWA manifest and service worker, plus the native
wrappers (`android/` with Capacitor and `src-tauri/` with Tauri 2).

This folder is part of [Mi Familia](../README.md) ([Español](../README.es.md)).
See the root README for the full feature list, configuration and self-hosting
guide.

```bash
pnpm install
pnpm dev            # http://localhost:5173 (proxies /api to the backend on :8000)
pnpm check          # svelte-check, must report 0 errors
pnpm build          # production build into dist/
pnpm desktop:dev    # Tauri desktop app in development
pnpm desktop:build  # native installer for the current OS (macOS .app/.dmg, Linux bundles)
pnpm desktop:build:win  # Windows NSIS installer (x64)
pnpm android:sync   # build + sync Capacitor project
pnpm android:release    # signed release APK (needs Android SDK + JDK 21)
```

UI copy is in Spanish; the app is mobile-first and designed to work from
Android as an installed PWA.
