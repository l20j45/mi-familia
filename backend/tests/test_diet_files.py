"""Dieta del bariatra subida como PDF o imagen."""
from app.routers import medical as medical_router


def _upload(client, headers, member_id, name="dieta.pdf", data=b"%PDF-1.4 dieta", mime="application/pdf", title="Dieta bariatra"):
    return client.post(
        "/api/medical/diets/files",
        headers=headers,
        data={"member_id": str(member_id), "title": title},
        files={"file": (name, data, mime)},
    )


def test_diet_file_upload_view_and_delete(client, admin, member):
    rid = member["id"]
    pdf = b"%PDF-1.4 dieta del bariatra"
    r = _upload(client, admin, rid, data=pdf)
    assert r.status_code == 200, r.text
    f = r.json()
    assert f["member_id"] == rid
    assert f["title"] == "Dieta bariatra"
    assert f["original_name"] == "dieta.pdf"
    assert f["mime"] == "application/pdf"
    assert f["size"] == len(pdf)
    assert f["url"].startswith("/api/medical/diet-files/diet_")

    # Aparece en el listado de dietas (lo ve cualquier miembro de la familia).
    listed = client.get("/api/medical/diets", headers=member["headers"]).json()["files"]
    assert any(x["id"] == f["id"] for x in listed)

    # Se sirve con token en la URL, en línea y con su tipo.
    token = member["headers"]["Authorization"].split()[1]
    url = f["url"]
    r = client.get(f"{url}?token={token}")
    assert r.status_code == 200
    assert r.content == pdf
    assert "application/pdf" in r.headers["content-type"]
    assert "inline" in r.headers.get("content-disposition", "")
    assert client.get(f"{url}?token=malo").status_code == 401

    # Sin título usa el nombre del archivo.
    r = _upload(
        client, admin, rid, name="plan.jpg", data=b"\xff\xd8\xfffoto", mime="image/jpeg", title=""
    )
    assert r.status_code == 200
    assert r.json()["title"] == "plan"
    assert r.json()["mime"] == "image/jpeg"

    # Borrar elimina fila y archivo.
    r = client.delete(f"/api/medical/diet-files/{f['id']}", headers=admin)
    assert r.status_code == 200
    assert client.get(f"{url}?token={token}").status_code == 404
    listed = client.get("/api/medical/diets", headers=admin).json()["files"]
    assert not any(x["id"] == f["id"] for x in listed)


def test_diet_file_validation(client, admin, monkeypatch):
    rid = 2
    client.post(
        "/api/auth/members",
        headers=admin,
        json={"name": "Maria", "username": "maria", "password": "maria1234"},
    )
    r = _upload(client, admin, 999)
    assert r.status_code == 404
    r = _upload(client, admin, rid, name="virus.exe", data=b"x", mime="application/octet-stream")
    assert r.status_code == 422
    r = _upload(client, admin, rid, data=b"")
    assert r.status_code == 422
    monkeypatch.setattr(medical_router, "MAX_DIET_FILE_SIZE", 4)
    r = _upload(client, admin, rid, data=b"12345")
    assert r.status_code == 413
