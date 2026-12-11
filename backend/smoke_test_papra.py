"""Test the Papra proxy end-to-end (uses the real Papra instance via API key)."""
import json
import urllib.request

BASE = "http://localhost:8001"

admin = json.loads(urllib.request.urlopen(urllib.request.Request(
    BASE + "/api/auth/register",
    data=json.dumps({"name": "T", "username": "tp", "password": "pw12345"}).encode(),
    headers={"Content-Type": "application/json"},
)).read())
t = admin["access_token"]

status = json.loads(urllib.request.urlopen(urllib.request.Request(
    BASE + "/api/papra/status", headers={"Authorization": f"Bearer {t}"}
)).read())
print("status ok:", status["configured"] is True and "papra" in status["url"])

res = json.loads(urllib.request.urlopen(urllib.request.Request(
    BASE + "/api/papra/search?q=verificacion", headers={"Authorization": f"Bearer {t}"}
)).read())
print("busqueda ok:", len(res) >= 1, "| nombre:", res[0]["name"] if res else "-")
print("url:", res[0]["url"] if res else "-")
