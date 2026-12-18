"""Despensa: foto de producto, consumir ("Me lo comí") e histórico."""
import io

from PIL import Image

from app.database import DATA_DIR


def _png_bytes(color=(200, 120, 60)):
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), color).save(buf, format="PNG")
    buf.seek(0)
    return buf


def _create_item(client, headers, name="Guisantes", location="Congelador", quantity="2 bolsas"):
    r = client.post(
        "/api/pantry",
        headers=headers,
        json={"name": name, "location": location, "quantity": quantity},
    )
    assert r.status_code == 200, r.text
    return r.json()


def _upload_photo(client, headers, item_id, color=(200, 120, 60)):
    return client.post(
        f"/api/pantry/{item_id}/photo",
        headers=headers,
        files={"file": ("foto.png", _png_bytes(color), "image/png")},
    )


def test_pantry_photo_upload_and_replace(client, admin):
    item = _create_item(client, admin)
    iid = item["id"]
    assert item["image"] == ""

    r = _upload_photo(client, admin, iid)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["id"] == iid
    assert data["image"].startswith(f"/api/media/pantry/pantry_{iid}_")
    assert data["image"].endswith(".jpg")
    first_name = data["image"].rsplit("/", 1)[1]
    first_path = DATA_DIR / "media" / "pantry" / first_name
    assert first_path.exists()

    # La imagen se sirve en la URL indicada
    served = client.get(data["image"])
    assert served.status_code == 200
    assert served.headers["content-type"].startswith("image/jpeg")

    # El listado incluye la URL de la imagen
    listed = client.get("/api/pantry", headers=admin).json()
    assert listed[0]["image"] == data["image"]

    # Cambiar la foto borra el archivo anterior
    r = _upload_photo(client, admin, iid, (20, 140, 220))
    assert r.status_code == 200, r.text
    second = r.json()
    assert second["image"] != data["image"]
    second_name = second["image"].rsplit("/", 1)[1]
    assert (DATA_DIR / "media" / "pantry" / second_name).exists()
    assert not first_path.exists()


def test_pantry_photo_errors(client, admin):
    item = _create_item(client, admin)
    iid = item["id"]

    # Archivo que no es imagen
    r = client.post(
        f"/api/pantry/{iid}/photo",
        headers=admin,
        files={"file": ("malo.png", b"no soy imagen", "image/png")},
    )
    assert r.status_code == 422
    assert r.json()["detail"] == "No se pudo procesar la imagen"

    # Producto inexistente
    r = _upload_photo(client, admin, 999)
    assert r.status_code == 404
    assert r.json()["detail"] == "Producto no encontrado"


def test_pantry_consume_and_history(client, admin, member):
    item = _create_item(client, admin, name="Yogur", location="Nevera", quantity="4")
    iid = item["id"]

    r = _upload_photo(client, admin, iid)
    assert r.status_code == 200, r.text
    image_url = r.json()["image"]
    filename = image_url.rsplit("/", 1)[1]
    disk_path = DATA_DIR / "media" / "pantry" / filename
    assert disk_path.exists()

    # Consumir indicando quién se lo comió (Maria, id 2)
    r = client.post(
        f"/api/pantry/{iid}/consume",
        headers=admin,
        json={"member_id": member["id"]},
    )
    assert r.status_code == 200, r.text
    record = r.json()
    assert record["name"] == "Yogur"
    assert record["location"] == "Nevera"
    assert record["quantity"] == "4"
    assert record["image"] == image_url
    assert record["member_id"] == member["id"]
    assert record["member_name"] == "Maria"
    assert record["member_color"]
    assert record["consumed_at"]

    # Ya no está en la despensa
    assert client.get("/api/pantry", headers=admin).json() == []

    # Aparece en el histórico
    history = client.get("/api/pantry/history", headers=admin).json()
    assert len(history) == 1
    assert history[0]["id"] == record["id"]
    assert history[0]["name"] == "Yogur"
    assert history[0]["member_name"] == "Maria"
    assert history[0]["quantity"] == "4"
    assert history[0]["image"] == image_url

    # La foto sigue en disco mientras exista el registro
    assert disk_path.exists()
    assert client.get(image_url).status_code == 200

    # Borrar el registro del histórico elimina fila y archivo
    r = client.delete(f"/api/pantry/history/{record['id']}", headers=admin)
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True}
    assert client.get("/api/pantry/history", headers=admin).json() == []
    assert not disk_path.exists()

    # Borrar de nuevo da 404
    r = client.delete(f"/api/pantry/history/{record['id']}", headers=admin)
    assert r.status_code == 404
    assert r.json()["detail"] == "Registro no encontrado"


def test_pantry_consume_defaults_to_authenticated_member(client, admin, member):
    headers = member["headers"]
    item = _create_item(client, headers, name="Pan", location="Despensa", quantity="1")
    iid = item["id"]

    r = client.post(f"/api/pantry/{iid}/consume", headers=headers, json={})
    assert r.status_code == 200, r.text
    record = r.json()
    assert record["member_id"] == member["id"]
    assert record["member_name"] == "Maria"
    assert record["image"] == ""

    history = client.get("/api/pantry/history", headers=headers).json()
    assert len(history) == 1
    assert history[0]["id"] == record["id"]

    # También explícitamente null usa el miembro autenticado
    item2 = _create_item(client, headers, name="Leche", location="Nevera")
    r = client.post(
        f"/api/pantry/{item2['id']}/consume",
        headers=headers,
        json={"member_id": None},
    )
    assert r.status_code == 200, r.text
    assert r.json()["member_id"] == member["id"]

    # Orden del histórico: más reciente primero
    history = client.get("/api/pantry/history", headers=headers).json()
    assert [h["name"] for h in history] == ["Leche", "Pan"]


def test_pantry_consume_errors(client, admin):
    r = client.post("/api/pantry/999/consume", headers=admin, json={})
    assert r.status_code == 404
    assert r.json()["detail"] == "Producto no encontrado"

    item = _create_item(client, admin)
    r = client.post(
        f"/api/pantry/{item['id']}/consume",
        headers=admin,
        json={"member_id": 999},
    )
    assert r.status_code == 404
    assert r.json()["detail"] == "Miembro no encontrado"


def test_pantry_delete_item_removes_photo(client, admin):
    item = _create_item(client, admin)
    iid = item["id"]
    r = _upload_photo(client, admin, iid)
    assert r.status_code == 200, r.text
    filename = r.json()["image"].rsplit("/", 1)[1]
    disk_path = DATA_DIR / "media" / "pantry" / filename
    assert disk_path.exists()

    r = client.delete(f"/api/pantry/{iid}", headers=admin)
    assert r.status_code == 200, r.text
    assert not disk_path.exists()
    assert client.get("/api/pantry", headers=admin).json() == []


def test_pantry_compat_update_and_validation(client, admin):
    item = _create_item(client, admin, name="Arroz", location="Despensa")
    r = client.patch(
        f"/api/pantry/{item['id']}",
        headers=admin,
        json={"name": "Arroz integral", "location": "Nevera", "quantity": "1 kg"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Arroz integral"
    assert r.json()["location"] == "Nevera"

    r = client.post(
        "/api/pantry",
        headers=admin,
        json={"name": "X", "location": "Garaje"},
    )
    assert r.status_code == 422
