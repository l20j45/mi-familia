"""Smoke test for the home registry + search indexing."""
import json
import sys
import urllib.error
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


admin = req("POST", "/api/auth/register", body={"name": "T", "username": "th", "password": "pw12345"})
t = admin["access_token"]
me = admin["member"]["id"]

# vehicles with expiring insurance
v = req("POST", "/api/home", body={
    "category": "vehiculo", "title": "Coche rojo ABC-1234", "provider": "SegurosSur",
    "cost": 450, "day_start": "2026-01-15", "day_expires": "2027-01-15",
}, token=t)
print("vehiculo ok:", v["icon"] == "🚗" and v["category_label"] == "Vehículos")

s = req("POST", "/api/home", body={
    "category": "suscripcion", "title": "Netflix", "provider": "Netflix",
    "cost": 12.99, "day_expires": "2026-12-20",
}, token=t)
print("suscripcion ok:", s["expires_soon"] is True)

expired = req("POST", "/api/home", body={
    "category": "poliza", "title": "Seguro de casa", "day_expires": "2026-11-01",
}, token=t)
print("vencido detectado:", expired["expired"] is True)

pets = req("POST", "/api/home", body={
    "category": "mascota", "title": "Rocky", "detail": "Perro, chip 9812, vet: Clínica Sur",
    "day_start": "2022-05-10", "member_id": me,
}, token=t)
print("mascota ok:", pets["member_name"] is not None)

# filtering by category
veh = req("GET", "/api/home?category=vehiculo", token=t)
print("filtro ok:", len(veh) == 1 and veh[0]["title"] == "Coche rojo ABC-1234")

# search finds home items and medical records
res = req("GET", "/api/search?q=netflix", token=t)
print("busca suscripcion:", any(r["view"] == "casa" for r in res))
res = req("GET", "/api/search?q=coche", token=t)
print("busca vehiculo:", any(r["view"] == "casa" for r in res))

# appointment visible in search
a = req("POST", "/api/medical/appointments", body={
    "member_id": me, "title": "Oculista", "at": "2027-02-10T09:00",
}, token=t)
res = req("GET", "/api/search?q=oculis", token=t)
print("busca cita:", any(r["view"] == "salud" for r in res))

# invalid category rejected
try:
    req("POST", "/api/home", body={"category": "nave", "title": "x"}, token=t)
    print("categoria invalida rechazada: False")
except urllib.error.HTTPError as err:
    print("categoria invalida rechazada:", err.code == 422)

# delete
req("DELETE", f"/api/home/{expired['id']}", token=t)
print("delete ok:", len(req("GET", "/api/home?category=poliza", token=t)) == 0)
