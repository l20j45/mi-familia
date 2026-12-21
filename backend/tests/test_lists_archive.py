"""Archivo de listas: lo hecho o eliminado pasa al archivo tras N días."""
from datetime import datetime, timedelta, timezone

from sqlmodel import Session

from app import database
from app.models import ListItem


def _old(days=30):
    return datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)


def _list(client, headers, name="Compras"):
    r = client.post(
        "/api/lists", headers=headers, json={"name": name, "kind": "shopping"}
    )
    assert r.status_code == 200, r.text
    return r.json()


def _item(client, headers, list_id, text):
    r = client.post(f"/api/lists/{list_id}/items", headers=headers, json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


def test_archive_setting_and_done_flow(client, admin, member):
    # Ajuste de días en Ajustes.
    assert client.patch("/api/settings", headers=admin, json={"list_archive_days": 0}).status_code == 422
    r = client.patch("/api/settings", headers=admin, json={"list_archive_days": 3})
    assert r.status_code == 200 and r.json()["list_archive_days"] == 3
    assert client.get("/api/settings", headers=admin).json()["list_archive_days"] == 3

    lst = _list(client, admin)
    item = _item(client, admin, lst["id"], "Leche")

    # Marcar hecho guarda done_at; desmarcar lo limpia.
    r = client.patch(f"/api/lists/items/{item['id']}", headers=admin, json={"done": True})
    assert r.status_code == 200 and r.json()["done_at"] is not None
    r = client.patch(f"/api/lists/items/{item['id']}", headers=admin, json={"done": False})
    assert r.json()["done_at"] is None

    # Hecho: se queda en la lista hasta que pasan los días.
    client.patch(f"/api/lists/items/{item['id']}", headers=admin, json={"done": True})
    lists = client.get("/api/lists", headers=admin).json()
    active = next(x for x in lists if x["id"] == lst["id"])
    assert [i["id"] for i in active["items"]] == [item["id"]]

    # Envejecemos done_at directamente en la base de datos.
    with Session(database.engine) as s:
        row = s.get(ListItem, item["id"])
        row.done_at = _old(10)
        s.add(row)
        s.commit()

    # Al listar, el autoarchivo lo saca de la lista activa y lo deja en el archivo.
    lists = client.get("/api/lists", headers=admin).json()
    active = next(x for x in lists if x["id"] == lst["id"])
    assert active["items"] == []
    archive = client.get(f"/api/lists/archive?list_id={lst['id']}", headers=admin).json()
    assert len(archive) == 1
    assert archive[0]["id"] == item["id"]
    assert archive[0]["deleted"] is False
    assert archive[0]["archived_at"] is not None

    # Restaurar lo devuelve a la lista como pendiente.
    r = client.post(f"/api/lists/items/{item['id']}/restore", headers=admin)
    assert r.status_code == 200, r.text
    restored = r.json()
    assert restored["done"] is False and restored["status"] == "todo"
    lists = client.get("/api/lists", headers=admin).json()
    active = next(x for x in lists if x["id"] == lst["id"])
    assert [i["id"] for i in active["items"]] == [item["id"]]
    assert client.get(f"/api/lists/archive?list_id={lst['id']}", headers=admin).json() == []


def test_deleted_item_goes_to_archive_after_days_and_can_be_purged(client, admin, member):
    lst = _list(client, admin)
    item = _item(client, admin, lst["id"], "Pan")
    assert client.delete(f"/api/lists/items/{item['id']}", headers=admin).status_code == 200

    # Desaparece de la lista activa, pero aún no está en el archivo (es reciente).
    lists = client.get("/api/lists", headers=admin).json()
    active = next(x for x in lists if x["id"] == lst["id"])
    assert active["items"] == []
    assert client.get(f"/api/lists/archive?list_id={lst['id']}", headers=admin).json() == []

    # Al envejecer el borrado, aparece en el archivo como eliminado.
    with Session(database.engine) as s:
        row = s.get(ListItem, item["id"])
        assert row is not None and row.deleted_at is not None
        row.deleted_at = _old(10)
        s.add(row)
        s.commit()

    archive = client.get(f"/api/lists/archive?list_id={lst['id']}", headers=admin).json()
    assert len(archive) == 1
    assert archive[0]["deleted"] is True

    # Eliminar desde el archivo es definitivo.
    assert client.delete(f"/api/lists/items/{item['id']}", headers=admin).status_code == 200
    assert client.get(f"/api/lists/archive?list_id={lst['id']}", headers=admin).json() == []
    with Session(database.engine) as s:
        assert s.get(ListItem, item["id"]) is None
    assert client.post(f"/api/lists/items/{item['id']}/restore", headers=admin).status_code == 404


def test_archive_done_now_and_private_lists(client, admin, member):
    lst = _list(client, admin)
    a = _item(client, admin, lst["id"], "Huevos")
    b = _item(client, admin, lst["id"], "Café")
    client.patch(f"/api/lists/items/{a['id']}", headers=admin, json={"done": True})

    r = client.post(f"/api/lists/{lst['id']}/archive-done", headers=admin)
    assert r.status_code == 200 and r.json()["archived"] == 1
    lists = client.get("/api/lists", headers=admin).json()
    active = next(x for x in lists if x["id"] == lst["id"])
    assert [i["id"] for i in active["items"]] == [b["id"]]
    archive = client.get(f"/api/lists/archive?list_id={lst['id']}", headers=admin).json()
    assert [x["id"] for x in archive] == [a["id"]]

    # Una lista privada no expone su archivo a otros miembros.
    r = client.post(
        "/api/lists", headers=admin, json={"name": "Secretos", "kind": "todo", "private": True}
    )
    priv = r.json()
    assert client.get(
        f"/api/lists/archive?list_id={priv['id']}", headers=member["headers"]
    ).status_code == 404
