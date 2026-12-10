"""Phase 3 smoke test: chat, gallery (upload/delete), member deletion."""
import io
import json
import sys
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


def multipart_upload(path, filename, file_bytes, caption, token):
    boundary = uuid.uuid4().hex
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: image/png\r\n\r\n"
    ).encode() + file_bytes + (
        f"\r\n--{boundary}\r\n"
        f'Content-Disposition: form-data; name="caption"\r\n\r\n{caption}\r\n'
        f"--{boundary}--\r\n"
    ).encode()
    r = urllib.request.Request(
        BASE + path, data=body, method="POST",
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Authorization": f"Bearer {token}",
        },
    )
    with urllib.request.urlopen(r) as res:
        return json.loads(res.read().decode())


# Setup: admin + member
admin = req("POST", "/api/auth/register", body={"name": "Admin", "username": "a", "password": "pw12345"})
adm_token = admin["access_token"]
member = req("POST", "/api/auth/members", body={"name": "Pepa", "username": "pepa", "password": "pw23456"}, token=adm_token)
pep_token = req("POST", "/api/auth/token", form=False) if False else None
# login as pepa via form
import urllib.parse
r = urllib.request.Request(BASE + "/api/auth/token",
    data=urllib.parse.urlencode({"username": "pepa", "password": "pw23456"}).encode(),
    headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
with urllib.request.urlopen(r) as res:
    pep_token = json.loads(res.read().decode())["access_token"]

# --- chat ---
m1 = req("POST", "/api/chat", body={"text": "Hola familia"}, token=adm_token)
check("send message", m1["text"] == "Hola familia" and m1["member_name"] == "Admin")
req("POST", "/api/chat", body={"text": "Buenas"}, token=pep_token)
msgs = req("GET", "/api/chat", token=pep_token)
check("recent messages ordered", [x["text"] for x in msgs] == ["Hola familia", "Buenas"])

# pepa cannot delete admin's message
try:
    req("DELETE", f"/api/chat/{m1['id']}", token=pep_token)
    check("foreign message delete blocked", False)
except urllib.error.HTTPError as e:
    check("foreign message delete blocked", e.code == 403)
# admin can
req("DELETE", f"/api/chat/{m1['id']}", token=adm_token)
check("admin deletes message", len(req("GET", "/api/chat", token=adm_token)) == 1)

# empty message rejected
try:
    req("POST", "/api/chat", body={"text": "   "}, token=adm_token)
    check("empty message rejected", False)
except urllib.error.HTTPError as e:
    check("empty message rejected", e.code == 422)

# --- gallery ---
png = base64 = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d4944415478da63fcffff3f0300050001a5f6454000"
    "00000049454e44ae426082"
)
p1 = multipart_upload("/api/gallery", "test.png", png, "Verano 2026", pep_token)
check("upload photo", p1["caption"] == "Verano 2026" and p1["member_name"] == "Pepa")

# file actually served
r = urllib.request.Request(BASE + p1["url"])
with urllib.request.urlopen(r) as res:
    served = res.read()
check("media served", served == png)

# non-admin pepa edits own caption
form = "--X\r\nContent-Disposition: form-data; name=\"caption\"\r\n\r\nPlaya\r\n--X--\r\n".encode()
r = urllib.request.Request(BASE + f"/api/gallery/{p1['id']}", data=form, method="PATCH",
    headers={"Content-Type": "multipart/form-data; boundary=X", "Authorization": f"Bearer {pep_token}"})
with urllib.request.urlopen(r) as res:
    p1b = json.loads(res.read().decode())
check("edit own caption", p1b["caption"] == "Playa")

# rejected format
try:
    multipart_upload("/api/gallery", "evil.exe", b"MZ", "", pep_token)
    check("bad format rejected", False)
except urllib.error.HTTPError as e:
    check("bad format rejected", e.code == 422)

# pepa deletes own photo
req("DELETE", f"/api/gallery/{p1['id']}", token=pep_token)
check("delete photo", len(req("GET", "/api/gallery", token=adm_token)) == 0)

# --- member deletion ---
# pepa creates an event assigned to herself, then admin deletes pepa
ev = req("POST", "/api/events", body={
    "title": "Evento de Pepa", "all_day": True, "start": "2027-01-10", "end": "2027-01-10",
    "member_id": member["id"],
}, token=pep_token)
deleted = req("DELETE", f"/api/auth/members/{member['id']}", token=adm_token)
check("delete member", deleted["username"] == "pepa")

# her event became a family event, her chat was wiped
events = req("GET", "/api/events?start=2027-01-01&end=2027-01-31", token=adm_token)
check("event kept as family", len(events) == 1 and events[0]["member_id"] is None)
check("pepa messages wiped", len(req("GET", "/api/chat", token=adm_token)) == 0)

# pepa can no longer log in
try:
    r2 = urllib.request.Request(BASE + "/api/auth/token",
        data=urllib.parse.urlencode({"username": "pepa", "password": "pw23456"}).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
    urllib.request.urlopen(r2)
    check("deleted member cannot login", False)
except urllib.error.HTTPError as e:
    check("deleted member cannot login", e.code == 401)

# admin cannot delete self
try:
    req("DELETE", f"/api/auth/members/{admin['member']['id']}", token=adm_token)
    check("self-delete blocked", False)
except urllib.error.HTTPError as e:
    check("self-delete blocked", e.code == 400)

print()
if failures:
    print(f"FAILURES: {failures}")
    sys.exit(1)
print("ALL PHASE 3 CHECKS PASSED")
