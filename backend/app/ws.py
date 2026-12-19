from fastapi import WebSocket
import asyncio


class ConnectionManager:
    """Broadcasts realtime updates to every authenticated client."""

    def __init__(self) -> None:
        self.active: list[WebSocket] = []
        self.members: dict[WebSocket, int] = {}
        self.loop: asyncio.AbstractEventLoop | None = None

    async def connect(self, websocket: WebSocket, member_id: int | None = None) -> None:
        await websocket.accept()
        self.active.append(websocket)
        if member_id is not None:
            self.members[websocket] = int(member_id)
        try:
            self.loop = asyncio.get_running_loop()
        except RuntimeError:
            pass

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self.active:
            self.active.remove(websocket)
        self.members.pop(websocket, None)

    async def broadcast(
        self,
        type_: str,
        payload: dict,
        *,
        only_member_id: int | None = None,
        except_member_id: int | None = None,
    ) -> None:
        """Envía a todos, o solo a un miembro / a todos menos a uno (privacidad)."""
        message = {"type": type_, "payload": payload}
        dead = []
        for ws in list(self.active):
            owner = self.members.get(ws)
            if only_member_id is not None and owner != int(only_member_id):
                continue
            if except_member_id is not None and owner == int(except_member_id):
                continue
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)

    def notify_members(
        self, member_ids: list[int], title: str, body: str, extra: dict | None = None
    ) -> None:
        """Envía un aviso a las conexiones WS (app Android en primer plano)."""
        targets = sorted({int(x) for x in member_ids if x is not None})
        if not targets or self.loop is None or not self.loop.is_running():
            return
        payload = {"targets": targets, "title": title, "body": body, **(extra or {})}
        async def _send() -> None:
            await self.broadcast("notify", payload)
        try:
            asyncio.run_coroutine_threadsafe(_send(), self.loop)
        except Exception:
            pass


manager = ConnectionManager()
