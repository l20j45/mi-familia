"""Fotos de citas médicas: subir, editar pie, borrar y limpieza al borrar cita."""
import io

from PIL import Image
from sqlmodel import select

from app import database
from app.database import DATA_DIR
from app.models import AppointmentPhoto


def _png_bytes(color=(200, 120, 60)):
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), color).save(buf, format="PNG")
    buf.seek(0)
    return buf


def _create_appt(client, headers, title="Pediatría"):
    r = client.post(
        "/api/medical/appointments",
        headers=headers,
        json={"member_id": 1, "title": title, "at": "2026-12-20T10:00"},
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_appointment_photos_flow(client, admin):
    appt = _create_appt(client, admin)
    aid = appt["id"]
    assert appt["photos"] == []

    # Subir foto
    r = client.post(
        f"/api/medical/appointments/{aid}/photos",
        headers=admin,
        files={"file": ("receta.png", _png_bytes(), "image/png")},
        data={"caption": "  Receta del doctor  "},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert len(data["photos"]) == 1
    photo = data["photos"][0]
    assert photo["url"].startswith("/api/medical/photos/appt_")
    assert photo["url"].endswith(".jpg")
    assert photo["caption"] == "Receta del doctor"
    assert photo["created_by_name"] == "Admin"
    filename = photo["url"].rsplit("/", 1)[1]
    disk_path = DATA_DIR / "media" / "appointments" / filename
    assert disk_path.exists()

    # La imagen se sirve con el token de sesión en la URL
    token = admin["Authorization"].split()[1]
    served = client.get(f"{photo['url']}?token={token}")
    assert served.status_code == 200
    assert served.headers["content-type"].startswith("image/jpeg")

    # Sin token o con uno inválido no hay foto
    assert client.get(photo["url"]).status_code == 422
    assert client.get(f"{photo['url']}?token=basura").status_code == 401

    # La ruta pública antigua ya no sirve fotos de citas
    assert client.get(f"/api/media/appointments/{filename}").status_code == 404

    # Listado con fotos
    listed = client.get("/api/medical/appointments", headers=admin).json()
    assert listed[0]["photos"][0]["id"] == photo["id"]

    # Editar pie
    r = client.patch(
        f"/api/medical/appointment-photos/{photo['id']}",
        headers=admin,
        json={"caption": "  Con indicaciones  "},
    )
    assert r.status_code == 200, r.text
    assert r.json()["photos"][0]["caption"] == "Con indicaciones"

    # Subir segunda foto
    r = client.post(
        f"/api/medical/appointments/{aid}/photos",
        headers=admin,
        files={"file": ("otra.png", _png_bytes((20, 140, 220)), "image/png")},
        data={"caption": "Comprobante"},
    )
    assert r.status_code == 200, r.text
    assert len(r.json()["photos"]) == 2
    second = r.json()["photos"][1]
    assert second["id"] > photo["id"]

    # Borrar una foto: quita fila y archivo
    r = client.delete(
        f"/api/medical/appointment-photos/{photo['id']}", headers=admin
    )
    assert r.status_code == 200, r.text
    photos = r.json()["photos"]
    assert [p["id"] for p in photos] == [second["id"]]
    assert not disk_path.exists()

    # Borrar la cita elimina sus fotos y archivos
    second_path = (
        DATA_DIR / "media" / "appointments" / second["url"].rsplit("/", 1)[1]
    )
    assert second_path.exists()
    r = client.delete(f"/api/medical/appointments/{aid}", headers=admin)
    assert r.status_code == 200
    assert not second_path.exists()
    assert client.get("/api/medical/appointments", headers=admin).json() == []
    with database.Session(database.engine) as session:
        assert session.exec(select(AppointmentPhoto)).all() == []


def test_appointment_photos_delete_appt_cleans_all(client, admin):
    appt = _create_appt(client, admin, "Dentista")
    aid = appt["id"]
    paths = []
    for i in range(2):
        r = client.post(
            f"/api/medical/appointments/{aid}/photos",
            headers=admin,
            files={"file": (f"f{i}.png", _png_bytes((i * 80, 100, 50)), "image/png")},
            data={"caption": f"Foto {i}"},
        )
        assert r.status_code == 200, r.text
        url = r.json()["photos"][-1]["url"]
        paths.append(DATA_DIR / "media" / "appointments" / url.rsplit("/", 1)[1])
    for p in paths:
        assert p.exists()
    assert client.delete(f"/api/medical/appointments/{aid}", headers=admin).status_code == 200
    for p in paths:
        assert not p.exists()
    with database.Session(database.engine) as session:
        assert session.exec(select(AppointmentPhoto)).all() == []


def test_appointment_photo_errors(client, admin):
    appt = _create_appt(client, admin)
    aid = appt["id"]

    # Archivo que no es imagen
    r = client.post(
        f"/api/medical/appointments/{aid}/photos",
        headers=admin,
        files={"file": ("malo.png", b"no soy imagen", "image/png")},
        data={"caption": ""},
    )
    assert r.status_code == 422
    assert r.json()["detail"] == "No se pudo procesar la imagen"

    # Cita inexistente
    r = client.post(
        "/api/medical/appointments/999/photos",
        headers=admin,
        files={"file": ("foto.png", _png_bytes(), "image/png")},
        data={"caption": ""},
    )
    assert r.status_code == 404
    assert r.json()["detail"] == "Cita no encontrada"

    # Foto inexistente
    r = client.patch(
        "/api/medical/appointment-photos/999", headers=admin, json={"caption": "x"}
    )
    assert r.status_code == 404
    assert r.json()["detail"] == "Foto no encontrada"
    r = client.delete("/api/medical/appointment-photos/999", headers=admin)
    assert r.status_code == 404
    assert r.json()["detail"] == "Foto no encontrada"
