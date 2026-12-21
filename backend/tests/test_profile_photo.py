"""Foto de perfil: subida, URL con versión anti-caché y errores claros."""
import io

from PIL import Image


def _jpeg(color: str) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (320, 240), color).save(buf, "JPEG")
    return buf.getvalue()


def test_profile_photo_upload_versions_url_and_revalidates(client, admin):
    r = client.post(
        "/api/auth/profile/photo",
        headers=admin,
        files={"file": ("foto.jpg", _jpeg("red"), "image/jpeg")},
    )
    assert r.status_code == 200, r.text
    avatar = r.json()["avatar"]
    assert avatar.startswith("/api/media/avatar_1.jpg?v=")

    # La media se sirve con Cache-Control: no-cache para que el navegador
    # revalide y no muestre la foto vieja al reemplazarla.
    media = client.get(avatar.split("?")[0])
    assert media.status_code == 200
    assert media.headers.get("cache-control") == "no-cache"
    assert media.content[:2] == b"\xff\xd8"

    # Reemplazarla devuelve la misma ruta con (posiblemente) otra versión
    r2 = client.post(
        "/api/auth/profile/photo",
        headers=admin,
        files={"file": ("otra.png", _jpeg("blue"), "image/png")},
    )
    assert r2.status_code == 200
    assert r2.json()["avatar"].startswith("/api/media/avatar_1.jpg?v=")


def test_profile_photo_rejects_non_image_with_spanish_detail(client, admin):
    r = client.post(
        "/api/auth/profile/photo",
        headers=admin,
        files={"file": ("notas.txt", b"hola", "text/plain")},
    )
    assert r.status_code == 422
    assert "imagen" in r.json()["detail"].lower()

    r2 = client.post(
        "/api/auth/profile/photo",
        headers=admin,
        files={"file": ("rota.jpg", b"no es una foto", "image/jpeg")},
    )
    assert r2.status_code == 422
    assert "No se pudo leer la imagen" in r2.json()["detail"]
