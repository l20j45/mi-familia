"""Phase 5 smoke test: recurring events, ICS, pantry, debts, maintenance, rotation, search, push."""
import json
import sys
import urllib.error
import urllib.request

BASE = "http://localhost:8001"
failures = []


def check(name, cond, extra=""):
    print(f"[{'OK ' if cond else 'FAIL'}] {name} {extra}")
    if not cond:
        failures.append(name)


def req(method, path, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    data = json.dumps(body).encode() if body is not None else None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(r) as res:
        ctype = res.headers.get("Content-Type", "")
        raw = res.read().decode()
        if "json" in ctype:
            return json.loads(raw)
        return raw


admin = req("POST", "/api/auth/register", body={"name": "A", "username": "a", "password": "pw12345"})
adm = admin["access_token"]
m2 = req("POST", "/api/auth/members", body={"name": "B", "username": "b", "password": "pw23456"}, token=adm)

# --- 1. recurring events ---
ev = req("POST", "/api/events", body={
    "title": "Entrenamiento", "all_day": False,
    "start": "2026-12-15T18:00", "end": "2026-12-15T19:00",
    "recurrence": "weekly", "member_id": admin["member"]["id"],
}, token=adm)
check("create recurring", ev["recurrence"] == "weekly")

events = req("GET", "/api/events?start=2026-12-01&end=2027-01-31", token=adm)
occ = [e for e in events if e["title"] == "Entrenamiento"]
check("weekly expansion", len(occ) == 7, f"({len(occ)} ocurrencias)")
check("virtual ids", any(e["recurring"] for e in occ))

# monthly with day 31 edge (jan 31 -> feb 28)
ev2 = req("POST", "/api/events", body={
    "title": "Fin de mes", "all_day": True,
    "start": "2027-01-31", "end": "2027-01-31", "recurrence": "monthly",
}, token=adm)
events = req("GET", "/api/events?start=2027-01-01&end=2027-03-31", token=adm)
fin = [e for e in events if e["title"] == "Fin de mes"]
check("monthly clamp", len(fin) == 3 and fin[1]["start"].startswith("2027-02-28"))

# --- 2. ICS ---
ics = req("GET", f"/api/calendar.ics?token={adm}")
check("ics content", "BEGIN:VCALENDAR" in ics and "Entrenamiento" in ics)
try:
    req("GET", "/api/calendar.ics?token=bad")
    check("ics bad token", False)
except urllib.error.HTTPError as e:
    check("ics bad token", e.code == 401)

# --- 5. pantry ---
p = req("POST", "/api/pantry", body={"name": "Guisantes", "location": "Congelador", "quantity": "2 bolsas",
                                     "expires": "2027-06-01"}, token=adm)
check("pantry create", p["location"] == "Congelador")
req("PATCH", f"/api/pantry/{p['id']}", body={"name": "Guisantes", "location": "Nevera", "quantity": "1",
                                             "expires": None}, token=adm)
pantry = req("GET", "/api/pantry", token=adm)
check("pantry update", pantry[0]["location"] == "Nevera" and pantry[0]["expires"] is None)
try:
    req("POST", "/api/pantry", body={"name": "x", "location": "Luna"}, token=adm)
    check("pantry bad location", False)
except urllib.error.HTTPError as e:
    check("pantry bad location", e.code == 422)

# --- 6. debts ---
d = req("POST", "/api/debts", body={"lender_id": admin["member"]["id"], "debtor_id": m2["id"],
                                    "amount": 12.5, "description": "Cine"}, token=adm)
check("debt create", d["amount"] == 12.5 and d["debtor_name"] == "B")
bal = req("GET", "/api/debts", token=adm)
check("balances", any(b["member_id"] == m2["id"] and b["amount"] == -12.5 for b in bal["balances"]))
req("POST", f"/api/debts/{d['id']}/settle", token=adm)
bal = req("GET", "/api/debts", token=adm)
check("settle clears balance", bal["balances"] == [])
try:
    req("POST", "/api/debts", body={"lender_id": 1, "debtor_id": 1, "amount": 5}, token=adm)
    check("self debt rejected", False)
except urllib.error.HTTPError as e:
    check("self debt rejected", e.code == 422)

# --- 7. maintenance ---
mt = req("POST", "/api/maintenance", body={"title": "Cambio de filtro", "interval_days": 90,
                                           "last_done": "2026-08-01"}, token=adm)
check("maintenance next due", mt["next_due"] == "2026-10-30" and mt["overdue"] is True)
req("POST", f"/api/maintenance/{mt['id']}/done", token=adm)
items = req("GET", "/api/maintenance", token=adm)
check("mark done resets", items[0]["next_due"] == "2027-03-10" and items[0]["overdue"] is False)

# --- 8. rotation ---
lst = req("POST", "/api/lists", body={"name": "Tareas rotativas", "kind": "todo", "rotates": True}, token=adm)
req("POST", f"/api/lists/{lst['id']}/items", body={"text": "Fregar"}, token=adm)
req("POST", f"/api/lists/{lst['id']}/items", body={"text": "Barrer"}, token=adm)
rot = req("POST", f"/api/lists/{lst['id']}/rotate", token=adm)
check("rotate assigns", rot["count"] == 2 and rot["assigned_to"] == "A")
lists = req("GET", "/api/lists", token=adm)
rl = next(l for l in lists if l["id"] == lst["id"])
check("items assigned", all(i["member_id"] == admin["member"]["id"] for i in rl["items"]))
rot2 = req("POST", f"/api/lists/{lst['id']}/rotate", token=adm)
check("rotation advances", rot2["assigned_to"] == "B")

# --- 10. search ---
res = req("GET", "/api/search?q=fregar", token=adm)
check("search finds item", any(r["label"] == "Fregar" for r in res))
res = req("GET", "/api/search?q=entrenamiento", token=adm)
check("search finds event", any(r["type"] == "event" for r in res))
res = req("GET", "/api/search?q=guisan", token=adm)
check("search finds pantry", any(r["type"] == "pantry" for r in res))

# --- 3. push public key ---
pk = req("GET", "/api/push/public-key", token=adm)
check("vapid public key", len(pk["public_key"]) > 40 and json.dumps(pk))

print()
if failures:
    print(f"FAILURES: {failures}")
    sys.exit(1)
print("ALL PHASE 5 CHECKS PASSED")
