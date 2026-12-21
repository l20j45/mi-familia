"""Seguimientos médicos y botiquín: CRUD, fotos, privacidad y limpieza."""
import io

from PIL import Image
from sqlmodel import select

from app import database
from app.database import DATA_DIR
from app.models import FirstAidItem, FollowUpPhoto


def _jpeg(color=(200, 120, 60)):
    buf = io.BytesIO()
    Image.new("RGB", (120, 90), color).save(buf, format="JPEG")
    return buf.getvalue()


def _followup(client, headers, **overrides):
    body = {
        "member_id": 1,
        "kind": "receta",
        "title": "Receta bariatra",
        "doctor": "Dra. Pérez",
        "day": "2026-12-20",
        "notes": "Tomar una cápsula diaria",
        "next_date": "2027-01-15",
    }
    body.update(overrides)
    r = client.post("/api/medical/followups", headers=headers, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_followup_flow_with_photos_and_privacy(client, admin, member):
    other = member["headers"]
    f = _followup(client, admin)
    fid = f["id"]
    assert f["kind_label"] == "Receta"
    assert f["next_date"] == "2027-01-15"
    assert f["photos"] == []

    # Foto de la receta (subida multipart)
    r = client.post(
        f"/api/medical/followups/{fid}/photos",
        headers=admin,
        files={"file": ("receta.jpg", _jpeg(), "image/jpeg")},
        data={"caption": "  Receta del bariatra  "},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert len(data["photos"]) == 1
    photo = data["photos"][0]
    assert photo["url"].startswith("/api/medical/followup-photos/followup_")
    assert photo["caption"] == "Receta del bariatra"
    filename = photo["url"].rsplit("/", 1)[1]
    assert (DATA_DIR / "followups" / filename).exists()
    # No se expone por la media estática pública
    assert client.get(f"/api/media/followups/{filename}").status_code == 404

    token = admin["Authorization"].split()[1]
    served = client.get(f"{photo['url']}?token={token}")
    assert served.status_code == 200
    assert served.headers["content-type"].startswith("image/jpeg")
    assert client.get(photo["url"]).status_code == 422
    assert client.get(f"{photo['url']}?token=basura").status_code == 401

    # Editar pie de foto
    r = client.patch(
        f"/api/medical/followup-photos/{photo['id']}",
        headers=admin,
        json={"caption": "Con indicaciones"},
    )
    assert r.status_code == 200
    assert r.json()["photos"][0]["caption"] == "Con indicaciones"

    # El otro miembro ve el seguimiento compartido y su foto
    listed = client.get("/api/medical/followups", headers=other).json()
    assert [x["id"] for x in listed] == [fid]
    mtoken = other["Authorization"].split()[1]
    assert client.get(f"{photo['url']}?token={mtoken}").status_code == 200

    # Editar datos
    r = client.patch(
        f"/api/medical/followups/{fid}",
        headers=admin,
        json={
            "member_id": 1,
            "kind": "consulta",
            "title": "Consulta bariatra",
            "doctor": "Dra. Pérez",
            "place": "Clínica",
            "day": "2026-12-20",
            "notes": "Revisión correcta",
            "next_date": "2027-02-01",
        },
    )
    assert r.status_code == 200, r.text
    updated = r.json()
    assert updated["title"] == "Consulta bariatra"
    assert updated["next_date"] == "2027-02-01"
    assert updated["photos"][0]["id"] == photo["id"]

    # Hacerlo privado: el otro miembro deja de verlo (y su foto da 404)
    r = client.patch(
        f"/api/medical/followups/{fid}",
        headers=admin,
        json={
            "member_id": 1,
            "kind": "consulta",
            "title": "Consulta bariatra",
            "day": "2026-12-20",
            "private": True,
        },
    )
    assert r.status_code == 200, r.text
    assert client.get("/api/medical/followups", headers=other).json() == []
    assert client.get(f"{photo['url']}?token={mtoken}").status_code == 404

    # Dos fotos y borrar una
    r = client.post(
        f"/api/medical/followups/{fid}/photos",
        headers=admin,
        files={"file": ("otra.jpg", _jpeg((20, 140, 220)), "image/jpeg")},
        data={"caption": "Comprobante"},
    )
    assert len(r.json()["photos"]) == 2
    second = r.json()["photos"][1]
    r = client.delete(f"/api/medical/followup-photos/{photo['id']}", headers=admin)
    assert r.status_code == 200
    assert [p["id"] for p in r.json()["photos"]] == [second["id"]]
    assert not (DATA_DIR / "followups" / filename).exists()

    # Borrar el seguimiento elimina fotos y archivos
    second_path = DATA_DIR / "followups" / second["url"].rsplit("/", 1)[1]
    assert second_path.exists()
    assert client.delete(f"/api/medical/followups/{fid}", headers=admin).status_code == 200
    assert not second_path.exists()
    with database.Session(database.engine) as s:
        assert s.exec(select(FollowUpPhoto)).all() == []


def test_followup_errors(client, admin):
    r = client.post(
        "/api/medical/followups",
        headers=admin,
        json={"member_id": 1, "title": "  ", "kind": "receta"},
    )
    assert r.status_code == 422
    assert r.json()["detail"] == "El título es obligatorio"
    r = client.post(
        "/api/medical/followups",
        headers=admin,
        json={"member_id": 1, "title": "x", "kind": "inventado"},
    )
    assert r.status_code == 422
    r = client.post(
        "/api/medical/followups",
        headers=admin,
        json={"member_id": 999, "title": "x", "kind": "receta"},
    )
    assert r.status_code == 404
    r = client.post(
        "/api/medical/followups/999/photos",
        headers=admin,
        files={"file": ("x.jpg", _jpeg(), "image/jpeg")},
        data={"caption": ""},
    )
    assert r.status_code == 404
    r = client.patch(
        "/api/medical/followup-photos/999", headers=admin, json={"caption": "x"}
    )
    assert r.status_code == 404


def test_firstaid_crud_photo_and_cleanup(client, admin):
    r = client.post(
        "/api/medical/firstaid",
        headers=admin,
        json={
            "name": "  Ibuprofeno 400 mg ",
            "category": "medicamento",
            "uses": "Dolor e inflamación",
            "quantity": "1 caja",
            "location": "Baño",
            "expires_at": "2027-06-30",
            "notes": "Después de comer",
        },
    )
    assert r.status_code == 200, r.text
    item = r.json()
    iid = item["id"]
    assert item["name"] == "Ibuprofeno 400 mg"
    assert item["category_label"] == "Medicamento"
    assert item["image_url"] == ""
    assert item["expires_at"] == "2027-06-30"

    # Subir foto
    r = client.post(
        f"/api/medical/firstaid/{iid}/photo",
        headers=admin,
        files={"file": ("caja.jpg", _jpeg((40, 80, 160)), "image/jpeg")},
    )
    assert r.status_code == 200, r.text
    updated = r.json()
    url = updated["image_url"]
    assert url.startswith(f"/api/media/firstaid/firstaid_{iid}_")
    assert url.endswith(".jpg?v=" + url.rsplit("=", 1)[1])
    path = url.split("?")[0]
    served = client.get(path)
    assert served.status_code == 200
    assert served.headers.get("cache-control") == "no-cache"
    assert served.content[:2] == b"\xff\xd8"
    old_name = path.rsplit("/", 1)[1]

    # Reemplazar la foto borra la anterior y cambia la versión
    r = client.post(
        f"/api/medical/firstaid/{iid}/photo",
        headers=admin,
        files={"file": ("caja2.jpg", _jpeg((160, 80, 40)), "image/jpeg")},
    )
    assert r.status_code == 200
    new_url = r.json()["image_url"]
    new_name = new_url.split("?")[0].rsplit("/", 1)[1]
    assert new_name != old_name
    assert not (DATA_DIR / "media" / "firstaid" / old_name).exists()
    assert (DATA_DIR / "media" / "firstaid" / new_name).exists()

    # Listar y editar
    listed = client.get("/api/medical/firstaid", headers=admin).json()
    assert [x["id"] for x in listed] == [iid]
    r = client.patch(
        f"/api/medical/firstaid/{iid}",
        headers=admin,
        json={
            "name": "Ibuprofeno 600 mg",
            "category": "medicamento",
            "uses": "Dolor fuerte",
            "quantity": "1 caja",
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Ibuprofeno 600 mg"
    assert r.json()["image_url"].startswith("/api/media/firstaid/")

    # Quitar foto mantiene el elemento
    r = client.delete(f"/api/medical/firstaid/{iid}/photo", headers=admin)
    assert r.status_code == 200
    assert r.json()["image_url"] == ""
    assert not (DATA_DIR / "media" / "firstaid" / new_name).exists()

    # Borrar foto + elemento limpia archivo y fila
    r = client.post(
        f"/api/medical/firstaid/{iid}/photo",
        headers=admin,
        files={"file": ("caja3.jpg", _jpeg(), "image/jpeg")},
    )
    final_name = r.json()["image_url"].split("?")[0].rsplit("/", 1)[1]
    assert (DATA_DIR / "media" / "firstaid" / final_name).exists()
    assert client.delete(f"/api/medical/firstaid/{iid}", headers=admin).status_code == 200
    assert not (DATA_DIR / "media" / "firstaid" / final_name).exists()
    with database.Session(database.engine) as s:
        assert s.exec(select(FirstAidItem)).all() == []


def test_firstaid_errors(client, admin):
    r = client.post(
        "/api/medical/firstaid", headers=admin, json={"name": " ", "category": "otro"}
    )
    assert r.status_code == 422
    assert r.json()["detail"] == "El nombre es obligatorio"
    r = client.post(
        "/api/medical/firstaid", headers=admin, json={"name": "x", "category": "magia"}
    )
    assert r.status_code == 422
    assert client.delete("/api/medical/firstaid/999", headers=admin).status_code == 404
    r = client.post(
        "/api/medical/firstaid/999/photo",
        headers=admin,
        files={"file": ("x.jpg", _jpeg(), "image/jpeg")},
    )
    assert r.status_code == 404
    assert client.delete("/api/medical/firstaid/999/photo", headers=admin).status_code == 404
