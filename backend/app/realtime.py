"""Authenticated WebSocket realtime gateway (spec section 5).

Primary realtime mechanism (polling /events/since remains as fallback for
reconnect gap-fill). Protocol:

  connect:  GET /ws?token=<access JWT>
  server →  {"type":"hello","couple_id":...}
  client →  {"type":"ping"}                → server {"type":"pong"}
  client →  {"type":"sync","since":<seq>}  → server replays missed events
  server →  {"type":"event","seq":N,"kind":...,"payload":{...}}

Every event carries a monotonically increasing `seq` so clients can
deduplicate (idempotency) and gap-fill after reconnect.
"""
import asyncio
import json
from fastapi import WebSocket, WebSocketDisconnect
from . import models
from .database import SessionLocal
from .security import decode_token
from .engines import set_ws_broadcaster


class ConnectionManager:
    def __init__(self):
        # couple_id -> set of live sockets
        self.rooms: dict[str, set[WebSocket]] = {}
        self.loop: asyncio.AbstractEventLoop | None = None

    def register_loop(self):
        try:
            self.loop = asyncio.get_running_loop()
        except RuntimeError:
            self.loop = None

    async def connect(self, ws: WebSocket, couple_id: str):
        await ws.accept()
        self.rooms.setdefault(couple_id, set()).add(ws)
        self.register_loop()

    def disconnect(self, ws: WebSocket, couple_id: str):
        room = self.rooms.get(couple_id)
        if room:
            room.discard(ws)
            if not room:
                self.rooms.pop(couple_id, None)

    async def _send_room(self, couple_id: str, message: dict):
        room = list(self.rooms.get(couple_id, ()))
        for ws in room:
            try:
                await ws.send_text(json.dumps(message))
            except Exception:
                self.disconnect(ws, couple_id)

    def broadcast_threadsafe(self, couple_id: str, event: dict):
        """Called from sync request handlers (emit()) — schedule onto the loop."""
        if self.loop is None or self.loop.is_closed():
            return
        message = {"type": "event", **event}
        asyncio.run_coroutine_threadsafe(
            self._send_room(couple_id, message), self.loop)


manager = ConnectionManager()
set_ws_broadcaster(manager.broadcast_threadsafe)


async def websocket_endpoint(ws: WebSocket):
    token = ws.query_params.get("token", "")
    db = SessionLocal()
    try:
        try:
            payload = decode_token(token)
            if payload.get("typ") != "access":
                raise ValueError("wrong token type")
        except Exception:
            await ws.close(code=4401)
            return
        user = db.get(models.User, payload.get("sub", ""))
        if not user:
            await ws.close(code=4401)
            return
        member = (db.query(models.CoupleMember)
                  .filter_by(user_id=user.id).first())
        couple_id = member.couple_id if member else f"solo:{user.id}"

        await manager.connect(ws, couple_id)
        await ws.send_text(json.dumps({
            "type": "hello", "couple_id": couple_id, "user_id": user.id}))
        try:
            while True:
                raw = await ws.receive_text()
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                mtype = msg.get("type")
                if mtype == "ping":
                    await ws.send_text(json.dumps({"type": "pong"}))
                elif mtype == "sync":
                    # replay events missed while disconnected (idempotent —
                    # clients dedupe by seq)
                    since = int(msg.get("since", 0))
                    rows = (db.query(models.AppEvent)
                            .filter(models.AppEvent.couple_id == couple_id,
                                    models.AppEvent.seq > since)
                            .order_by(models.AppEvent.seq.asc())
                            .limit(100).all())
                    for e in rows:
                        await ws.send_text(json.dumps({
                            "type": "event", "seq": e.seq, "kind": e.kind,
                            "payload": json.loads(e.payload),
                            "created_at": e.created_at.isoformat() + "Z"}))
        except WebSocketDisconnect:
            pass
        finally:
            manager.disconnect(ws, couple_id)
    finally:
        db.close()
