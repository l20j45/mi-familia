"""Smoke test for phase 1: register -> login -> events + lists -> ws connect."""
import json
import sys
import threading
import time
import urllib.request

BASE = "http://localhost:8000"
failures = []


def check(name, cond, extra=""):
    status = "OK " if cond else "FAIL"
    print(f"[{status}] {name} {extra}")
    if not cond:
        failures.append(name)


def req(method, path, body=None, token=None, form=None):
    headers = {}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    if form is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        data = form.encode()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(r) as res:
        return json.loads(res.read().decode())


# 1. health
check("health", req("GET", "/api/health")["ok"] is True)

# 2. register admin
reg = req("POST", "/api/auth/register", body={
    "name": "Test Admin", "username": "admin", "password": "secret123",
})
check("register admin", reg["member"]["is_admin"] is True and reg["access_token"])
admin_token = reg["access_token"]

# 3. duplicate registration must fail
try:
    req("POST", "/api/auth/register", body={"name": "x", "username": "y", "password": "z"})
    check("duplicate register blocked", False)
except urllib.error.HTTPError as e:
    check("duplicate register blocked", e.code == 403)

# 4. login
login = req("POST", "/api/auth/token", form="username=admin&password=secret123")
check("login", login["member"]["username"] == "admin")

# 5. bad login rejected
try:
    req("POST", "/api/auth/token", form="username=admin&password=wrong")
    check("bad login rejected", False)
except urllib.error.HTTPError as e:
    check("bad login rejected", e.code == 401)

# 6. create event (family, all day)
ev = req("POST", "/api/events", body={
    "title": "Prueba familiar", "all_day": True,
    "start": "2026-12-25", "end": "2026-12-25", "member_id": None,
}, token=admin_token)
check("create family event", ev["member_color"] == "#475569" and ev["all_day"] is True)

# 7. create timed event assigned to admin
ev2 = req("POST", "/api/events", body={
    "title": "Partido", "all_day": False,
    "start": "2026-12-20T18:30", "end": "2026-12-20T20:00", "member_id": reg["member"]["id"],
}, token=admin_token)
check("create timed event", ev2["start"].startswith("2026-12-20T18:30"))

# 8. list events for range
events = req("GET", "/api/events?start=2026-12-01&end=2027-01-31", token=admin_token)
check("list events", len(events) == 2, f"({len(events)} eventos)")

# 9. update event
ev2 = req("PATCH", f"/api/events/{ev2['id']}", body={
    "title": "Partido cambiado", "all_day": False,
    "start": "2026-12-20T19:00", "end": "2026-12-20T21:00", "member_id": None,
}, token=admin_token)
check("update event", ev2["title"] == "Partido cambiado")

# 10. delete event
req("DELETE", f"/api/events/{ev['id']}", token=admin_token)
events = req("GET", "/api/events?start=2026-12-01&end=2027-01-31", token=admin_token)
check("delete event", len(events) == 1)

# 11. lists
lst = req("POST", "/api/lists", body={"name": "Supermercado", "kind": "shopping"}, token=admin_token)
check("create list", lst["kind"] == "shopping")

item = req("POST", f"/api/lists/{lst['id']}/items", body={"text": "Leche"}, token=admin_token)
check("add item", item["text"] == "Leche")

item = req("PATCH", f"/api/lists/items/{item['id']}", body={"done": True}, token=admin_token)
check("toggle item", item["done"] is True)

lst2 = req("POST", "/api/lists", body={"name": "Chores", "kind": "todo"}, token=admin_token)
lists = req("GET", "/api/lists", token=admin_token)
check("two lists", len(lists) == 2)

# 12. WebSocket receives broadcasts
ws_events = []


def ws_listener():
    try:
        from websockets.sync.client import connect

        with connect(f"ws://localhost:8000/api/ws?token={admin_token}") as ws:
            ws_events.append(json.loads(ws.recv(timeout=5)))
    except Exception as e:
        ws_events.append({"error": str(e)})


t = threading.Thread(target=ws_listener, daemon=True)
t.start()
time.sleep(0.5)
req("POST", f"/api/lists/{lst['id']}/items", body={"text": "Pan"}, token=admin_token)
t.join(timeout=6)
check("websocket broadcast", bool(ws_events) and ws_events[0].get("type") == "item.created",
      json.dumps(ws_events[:1]))

# 13. bad ws token rejected
try:
    from websockets.sync.client import connect as ws_connect

    with ws_connect("ws://localhost:8000/api/ws?token=bad") as ws:
        try:
            ws.recv(timeout=3)
            check("ws bad token rejected", False)
        except Exception:
            check("ws bad token rejected", True)
except Exception:
    check("ws bad token rejected", True)

print()
if failures:
    print(f"❌ {len(failures)} fallos: {failures}")
    sys.exit(1)
print("✅ Todos los checks pasaron")
