"""Fotos del recetario: subir, editar pie, borrar y limpieza al borrar receta."""
import io

from PIL import Image

from app.database import DATA_DIR


def _png_bytes(color=(200, 120, 60)):
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), color).save(buf, format="PNG")
    buf.seek(0)
    return buf


def _create_recipe(client, headers, title="Pasta boloñesa"):
    r = client.post(
        "/api/recipes",
        headers=headers,
        json={"title": title, "ingredients": ["Pasta", "Tomate"], "steps": "Cocer."},
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_recipe_photos_flow(client, admin):
    recipe = _create_recipe(client, admin)
    rid = recipe["id"]
    assert recipe["photos"] == []

    # Subir foto
    r = client.post(
        f"/api/recipes/{rid}/photos",
        headers=admin,
        files={"file": ("foto.png", _png_bytes(), "image/png")},
        data={"caption": "  Así debe quedar  "},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert len(data["photos"]) == 1
    photo = data["photos"][0]
    assert photo["url"].startswith("/api/media/recipes/recipe_")
    assert photo["url"].endswith(".jpg")
    assert photo["caption"] == "Así debe quedar"
    assert photo["created_by_name"] == "Admin"
    filename = photo["url"].rsplit("/", 1)[1]
    disk_path = DATA_DIR / "media" / "recipes" / filename
    assert disk_path.exists()

    # La imagen se sirve en la URL indicada
    served = client.get(photo["url"])
    assert served.status_code == 200
    assert served.headers["content-type"].startswith("image/jpeg")

    # Listado con fotos
    listed = client.get("/api/recipes", headers=admin).json()
    assert listed[0]["photos"][0]["id"] == photo["id"]

    # Editar pie
    r = client.patch(
        f"/api/recipes/photos/{photo['id']}",
        headers=admin,
        json={"caption": "  Con perejil  "},
    )
    assert r.status_code == 200, r.text
    assert r.json()["photos"][0]["caption"] == "Con perejil"

    # Subir segunda foto
    r = client.post(
        f"/api/recipes/{rid}/photos",
        headers=admin,
        files={"file": ("otra.png", _png_bytes((20, 140, 220)), "image/png")},
        data={"caption": "Detalle"},
    )
    assert len(r.json()["photos"]) == 2
    second = r.json()["photos"][1]
    assert second["id"] > photo["id"]

    # Borrar una foto: quita fila y archivo
    r = client.delete(f"/api/recipes/photos/{photo['id']}", headers=admin)
    assert r.status_code == 200, r.text
    photos = r.json()["photos"]
    assert [p["id"] for p in photos] == [second["id"]]
    assert not disk_path.exists()

    # Borrar la receta elimina sus fotos y archivos
    second_path = DATA_DIR / "media" / "recipes" / second["url"].rsplit("/", 1)[1]
    assert second_path.exists()
    r = client.delete(f"/api/recipes/{rid}", headers=admin)
    assert r.status_code == 200
    assert not second_path.exists()
    assert client.get("/api/recipes", headers=admin).json() == []


def test_recipe_photo_errors(client, admin):
    recipe = _create_recipe(client, admin)
    rid = recipe["id"]

    # Archivo que no es imagen
    r = client.post(
        f"/api/recipes/{rid}/photos",
        headers=admin,
        files={"file": ("malo.png", b"no soy imagen", "image/png")},
        data={"caption": ""},
    )
    assert r.status_code == 422
    assert r.json()["detail"] == "No se pudo procesar la imagen"

    # Receta inexistente
    r = client.post(
        "/api/recipes/999/photos",
        headers=admin,
        files={"file": ("foto.png", _png_bytes(), "image/png")},
        data={"caption": ""},
    )
    assert r.status_code == 404

    # Pie de foto inexistente
    r = client.patch("/api/recipes/photos/999", headers=admin, json={"caption": "x"})
    assert r.status_code == 404
    r = client.delete("/api/recipes/photos/999", headers=admin)
    assert r.status_code == 404
