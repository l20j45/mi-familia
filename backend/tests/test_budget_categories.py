"""Categorías de gasto definidas por el usuario y quién pagó."""


def test_create_and_list_categories(client, admin):
    r = client.post("/api/budget/categories", headers=admin, json={"name": "  Comida  "})
    assert r.status_code == 200, r.text
    cat = r.json()
    assert cat["name"] == "Comida" and cat["id"]
    client.post("/api/budget/categories", headers=admin, json={"name": "transporte"})
    client.post("/api/budget/categories", headers=admin, json={"name": "Alquiler"})
    r = client.get("/api/budget/categories", headers=admin)
    assert r.status_code == 200
    names = [c["name"] for c in r.json()]
    assert names == ["Alquiler", "Comida", "transporte"]


def test_duplicate_and_invalid_category(client, admin):
    assert client.post(
        "/api/budget/categories", headers=admin, json={"name": "Comida"}
    ).status_code == 200
    dup = client.post(
        "/api/budget/categories", headers=admin, json={"name": "COMIDA"}
    )
    assert dup.status_code == 409
    assert "ya existe" in dup.json()["detail"]
    assert client.post(
        "/api/budget/categories", headers=admin, json={"name": "   "}
    ).status_code == 422
    assert client.post(
        "/api/budget/categories", headers=admin, json={"name": "x" * 31}
    ).status_code == 422
    assert client.get("/api/budget/categories", headers=admin).json()[0]["name"] == "Comida"


def test_expense_requires_existing_category(client, admin, member):
    r = client.post(
        "/api/budget",
        headers=admin,
        json={"title": "Pan", "amount": 10, "day": "2026-12-02"},
    )
    assert r.status_code == 422
    r = client.post(
        "/api/budget",
        headers=admin,
        json={"title": "Pan", "amount": 10, "category": "Inexistente", "day": "2026-12-02"},
    )
    assert r.status_code == 422
    assert "categoría" in r.json()["detail"].lower()


def test_expense_payer_and_totals(client, admin, member):
    cat = client.post(
        "/api/budget/categories", headers=admin, json={"name": "Supermercado"}
    ).json()
    r = client.post(
        "/api/budget",
        headers=admin,
        json={
            "title": "Compra",
            "amount": 120.555,
            "category": "supermercado",
            "day": "2026-12-02",
            "member_id": 1,
        },
    )
    assert r.status_code == 200, r.text
    exp = r.json()
    assert exp["category"] == "Supermercado"
    assert exp["member_id"] == 1
    assert exp["member_name"] == "Admin"
    assert exp["member_color"]
    assert set(exp) == {
        "id",
        "title",
        "amount",
        "category",
        "day",
        "member_id",
        "member_name",
        "member_color",
    }

    # Gasto pagado por María
    r = client.post(
        "/api/budget",
        headers=admin,
        json={
            "title": "Cine",
            "amount": 30,
            "category": cat["name"],
            "day": "2026-12-03",
            "member_id": 2,
        },
    )
    assert r.status_code == 200
    cine = r.json()
    assert cine["member_id"] == 2
    assert cine["member_name"] == "Maria"
    assert cine["member_color"]

    data = client.get("/api/budget?year=2026&month=12", headers=admin).json()
    assert data["total"] == 150.56
    assert data["by_category"]["Supermercado"] == 150.56
    assert data["by_member"] == {"Admin": 120.56, "Maria": 30.0}
    assert "by_spender" not in data
    assert [c["name"] for c in data["categories"]] == ["Supermercado"]
    assert len(data["expenses"]) == 2


def test_delete_category_keeps_expenses(client, admin):
    cat = client.post(
        "/api/budget/categories", headers=admin, json={"name": "Ocio"}
    ).json()
    client.post(
        "/api/budget",
        headers=admin,
        json={"title": "Cena", "amount": 25, "category": "Ocio", "day": "2026-12-05"},
    )
    r = client.delete(f"/api/budget/categories/{cat['id']}", headers=admin)
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert client.get("/api/budget/categories", headers=admin).json() == []
    data = client.get("/api/budget?year=2026&month=12", headers=admin).json()
    assert len(data["expenses"]) == 1
    assert data["expenses"][0]["category"] == "Ocio"
    r = client.delete(f"/api/budget/categories/{cat['id']}", headers=admin)
    assert r.status_code == 404
