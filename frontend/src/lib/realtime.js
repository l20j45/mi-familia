// Realtime: one shared WebSocket, handlers subscribe by event type.

import { session, clearSession } from "./api.svelte.js";
import { apiUrl, getServerBase, rewriteUrls } from "./server.js";

const handlers = new Map();
const reconnectHandlers = [];
let socket = null;
let reconnectDelay = 1000;

export function onReconnect(fn) {
  reconnectHandlers.push(fn);
  return () => {
    const i = reconnectHandlers.indexOf(fn);
    if (i !== -1) reconnectHandlers.splice(i, 1);
  };
}

export function on(type, fn) {
  if (!handlers.has(type)) handlers.set(type, []);
  handlers.get(type).push(fn);
  return () => {
    handlers.set(type, (handlers.get(type) ?? []).filter((f) => f !== fn));
  };
}

function dispatch(type, payload) {
  for (const fn of handlers.get(type) ?? []) fn(payload);
  for (const fn of handlers.get("*") ?? []) fn({ type, payload });
}

export function connectWS() {
  if (socket && socket.readyState <= 1) return;
  if (!session.token) return;
  const attemptedToken = session.token;
  const base = getServerBase();
  let wsUrl;
  if (base) {
    const u = new URL(base);
    const proto = u.protocol === "https:" ? "wss:" : "ws:";
    wsUrl = `${proto}//${u.host}/api/ws?token=${encodeURIComponent(attemptedToken)}`;
  } else {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    wsUrl = `${proto}://${location.host}/api/ws?token=${encodeURIComponent(attemptedToken)}`;
  }
  socket = new WebSocket(wsUrl);

  socket.onmessage = (ev) => {
    try {
      const { type, payload } = JSON.parse(ev.data);
      dispatch(type, rewriteUrls(payload));
    } catch {
      /* ignore malformed */
    }
  };
  socket.onopen = () => {
    const wasDown = reconnectDelay > 1000;
    reconnectDelay = 1000;
    if (wasDown) for (const fn of reconnectHandlers) fn();
  };
  socket.onclose = async (ev) => {
    socket = null;
    if (ev.code === 1006 && reconnectDelay === 1000) {
      // First failure: if the API is alive but rejected the WS, the token is stale.
      try {
        const res = await fetch(apiUrl("/api/health"));
        if (res.ok) {
          const me = await fetch(apiUrl("/api/auth/me"), {
            headers: { Authorization: `Bearer ${attemptedToken}` },
          });
          if (me.status === 401) {
            clearSession();
            return;
          }
        }
      } catch {
        /* server down: just retry */
      }
    }
    setTimeout(connectWS, reconnectDelay);
    reconnectDelay = Math.min(reconnectDelay * 2, 15000);
  };
}

export function disconnectWS() {
  socket?.close();
  socket = null;
}
