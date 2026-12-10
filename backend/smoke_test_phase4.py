"""Phase 4 smoke test: budget, documents, contacts, birthdays."""
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid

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
        return json.loads(res.read().decode())


def multipart(path, fields, filename, file_bytes, token):
    boundary = uuid.uuid4().hex
    body = b""
    for k, v in fields.items():
        body += (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n"
        ).encode()
    body += (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
        f"Content-Type: application/octet-stream\r\n\r\n"
    ).encode() + file_bytes + f"\r\n--{boundary}--\r\n".encode()
    r = urllib.request.Request(BASE + path, data=body, method="POST", headers={
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "Authorization": f"Bearer {token}",
    })
    with urllib.request.urlopen(r) as res:
        return json.loads(res.read().decode())


admin = req("POST", "/api/auth/register", body={"name": "A", "username": "a", "password": "pw12345"})
adm = admin["access_token"]

# --- budget ---
req("POST", "/api/budget", body={"title": "Compra", "amount": 85.30, "category": "Supermercado", "day": "2026-12-05", "member_id": admin["member"]["id"]}, token=adm)
req("POST", "/api/budget", body={"title": "Gasolina", "amount": 50, "category": "Coche", "day": "2026-12-10"}, token=adm)
dec = req("GET", "/api/budget?year=2026&month=12", token=adm)
check("budget month summary", dec["total"] == 135.3 and dec["by_category"]["Supermercado"] == 85.3)
check("budget by member", dec["by_member"].get("A") == 85.3, json.dumps(dec["by_member"]))
nov = req("GET", "/api/budget?year=2026&month=11", token=adm)
check("other month empty", nov["total"] == 0 and nov["expenses"] == [])

try:
    req("POST", "/api/budget", body={"title": "x", "amount": -5, "day": "2026-12-05"}, token=adm)
    check("negative amount rejected", False)
except urllib.error.HTTPError as e:
    check("negative amount rejected", e.code == 422)

e1 = next(e for e in dec["expenses"] if e["title"] == "Compra")
req("DELETE", f"/api/budget/{e1['id']}", token=adm)
dec = req("GET", "/api/budget?year=2026&month=12", token=adm)
check("delete expense", dec["total"] == 50, f"(total={dec['total']})")

# --- contacts ---
c = req("POST", "/api/contacts", body={"name": "Abuela Lola", "relation": "abuela", "phone": "600111222"}, token=adm)
check("create contact", c["phone"] == "600111222")
c = req("PATCH", f"/api/contacts/{c['id']}", body={"name": "Abuela Lola", "relation": "abuela", "phone": "600333444", "email": "", "address": "C/ Mayor 1", "notes": ""}, token=adm)
check("update contact", c["phone"] == "600333444")
check("list contacts", len(req("GET", "/api/contacts", token=adm)) == 1)

# --- documents ---
doc = multipart("/api/documents", {"folder": "Colegio"}, "boletin.pdf", b"%PDF-1.4 fake", adm)
check("upload doc", doc["folder"] == "Colegio" and doc["original_name"] == "boletin.pdf")
r = urllib.request.Request(BASE + doc["url"])
with urllib.request.urlopen(r) as res:
    check("doc served", res.read() == b"%PDF-1.4 fake")
docs = req("GET", "/api/documents", token=adm)
check("list docs grouped", len(docs) == 1 and docs[0]["folder"] == "Colegio")
req("DELETE", f"/api/documents/{doc['id']}", token=adm)
check("delete doc", req("GET", "/api/documents", token=adm) == [])

# --- birthdays ---
me = admin["member"]
patched = req("PATCH", f"/api/auth/members/{me['id']}", body={"birthday": "1990-05-14"}, token=adm)
check("set birthday", patched["birthday"] == "1990-05-14")
patched = req("PATCH", f"/api/auth/members/{me['id']}", body={"birthday": ""}, token=adm)
check("clear birthday", patched["birthday"] is None)
patched = req("PATCH", f"/api/auth/members/{me['id']}", body={"birthday": "1988-02-29"}, token=adm)

try:
    req("PATCH", f"/api/auth/members/{me['id']}", body={"birthday": "nope"}, token=adm)
    check("bad birthday rejected", False)
except urllib.error.HTTPError as e:
    check("bad birthday rejected", e.code in (422, 500))

print()
if failures:
    print(f"FAILURES: {failures}")
    sys.exit(1)
print("ALL PHASE 4 CHECKS PASSED")
