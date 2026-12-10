"""Quick smoke test for the medical module."""
import json
import urllib.request

BASE = "http://localhost:8001"


def req(method, path, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    data = json.dumps(body).encode() if body is not None else None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(r) as res:
        return json.loads(res.read().decode())


admin = req("POST", "/api/auth/register", body={"name": "T", "username": "tsalud", "password": "pw12345"})
t = admin["access_token"]
me = admin["member"]["id"]

a = req("POST", "/api/medical/appointments", body={
    "member_id": me, "title": "Pediatría", "doctor": "Dra. Ruiz", "at": "2027-01-20T10:30",
}, token=t)
print("cita ok:", a["doctor"] == "Dra. Ruiz")

e = req("POST", "/api/medical/records", body={
    "member_id": me, "kind": "alergia", "title": "Penicilina",
    "detail": "Erupción cutánea", "day": "2020-03-10",
}, token=t)
print("expediente ok:", e["kind"] == "alergia")

lst = req("GET", f"/api/medical/records?member_id={me}", token=t)
print("listado ok:", len(lst) == 1)

patched = req("PATCH", f"/api/medical/appointments/{a['id']}", body={
    "member_id": me, "title": "Pediatría", "doctor": "Dra. Ruiz",
    "at": "2027-01-20T10:30", "status": "done", "notes": "",
}, token=t)
print("estado ok:", patched["status"] == "done")

bad = None
try:
    req("POST", "/api/medical/records", body={"member_id": me, "kind": "quimica", "title": "x"}, token=t)
except urllib.error.HTTPError as err:
    bad = err.code
print("kind invalido rechazado:", bad == 422)
