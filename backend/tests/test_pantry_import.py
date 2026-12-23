"""Despensa: plantilla CSV e importación rápida de productos."""
from datetime import date


def test_pantry_template_csv(client, admin):
    r = client.get("/api/pantry/template.csv", headers=admin)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/csv")
    assert "plantilla-despensa.csv" in r.headers.get("content-disposition", "")
    text = r.content.decode("utf-8-sig")
    assert text.startswith("nombre;cantidad;ubicacion;caduca\r\n")
    assert "Leche entera;1 l;Nevera;2027-01-15" in text
    assert "Arroz redondo;1 kg;Despensa;" in text
    assert client.get("/api/pantry/template.csv").status_code == 401


def test_pantry_import_csv_semicolon_and_errors(client, admin, monkeypatch):
    calls = []

    async def fake_broadcast(event, payload):
        calls.append((event, payload))

    monkeypatch.setattr("app.routers.pantry.manager.broadcast", fake_broadcast)
    csv_text = "\ufeffnombre;cantidad;ubicacion;caduca\r\n" \
        "Leche;1 l;Nevera;15/01/2027\r\n" \
        "Pan;2;despensa;\r\n" \
        ";1 kg;;\r\n" \
        "Yogur;4;Garaje;\r\n" \
        "Galletas;1 caja;Despensa;31/02/2027\r\n"
    r = client.post(
        "/api/pantry/import",
        headers=admin,
        files={"file": ("despensa.csv", csv_text.encode("utf-8"), "text/csv")},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["created_count"] == 2
    assert data["total"] == 5
    assert len(data["errors"]) == 3
    assert "Fila 4" in data["errors"][0] and "falta el nombre" in data["errors"][0]
    assert "Fila 5" in data["errors"][1] and "Garaje" in data["errors"][1]
    assert "Fila 6" in data["errors"][2] and "no válida" in data["errors"][2]

    items = client.get("/api/pantry", headers=admin).json()
    by_name = {i["name"]: i for i in items}
    assert set(by_name) == {"Leche", "Pan"}
    assert by_name["Leche"]["location"] == "Nevera"
    assert by_name["Leche"]["quantity"] == "1 l"
    assert by_name["Leche"]["expires"] == date(2027, 1, 15).isoformat()
    assert by_name["Pan"]["location"] == "Despensa"
    assert by_name["Pan"]["expires"] is None

    assert calls and calls[0][0] == "pantry.imported"
    assert len(calls[0][1]["items"]) == 2


def test_pantry_import_comma_header_aliases_and_sep(client, admin):
    csv_text = "sep=,\r\nProducto,Cant,Ubicación,Fecha\r\n" \
        "Yogur natural,4,Nevera,2026-12-31\r\n" \
        "Lentejas,1 kg,Alacena,\r\n"
    r = client.post(
        "/api/pantry/import",
        headers=admin,
        files={"file": ("lista.csv", csv_text.encode("utf-8"), "text/csv")},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["created_count"] == 2
    assert data["errors"] == []
    items = client.get("/api/pantry", headers=admin).json()
    by_name = {i["name"]: i for i in items}
    assert by_name["Yogur natural"]["location"] == "Nevera"
    assert by_name["Yogur natural"]["expires"] == "2026-12-31"
    assert by_name["Lentejas"]["location"] == "Despensa"


def test_pantry_import_without_header_uses_template_order(client, admin):
    csv_text = "Aceite;1 l;Despensa;\r\nAtún;3 latas;Despensa;2028-06-30\r\n"
    r = client.post(
        "/api/pantry/import",
        headers=admin,
        files={"file": ("sin.csv", csv_text.encode("utf-8"), "text/csv")},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["created_count"] == 2
    names = {i["name"] for i in data["created"]}
    assert names == {"Aceite", "Atún"}
    exp = {i["name"]: i["expires"] for i in data["created"]}
    assert exp["Atún"] == "2028-06-30"
    assert exp["Aceite"] is None


def test_pantry_import_rejects_empty_or_broken_file(client, admin):
    r = client.post(
        "/api/pantry/import",
        headers=admin,
        files={"file": ("vacio.csv", b"", "text/csv")},
    )
    assert r.status_code == 422
    r = client.post(
        "/api/pantry/import",
        headers=admin,
        files={"file": ("solo.csv", "nombre;cantidad;ubicacion;caduca\n".encode(), "text/csv")},
    )
    assert r.status_code == 422
    assert "No hay productos" in r.json()["detail"]
    assert client.post(
        "/api/pantry/import",
        files={"file": ("x.csv", b"a,b", "text/csv")},
    ).status_code == 401
