"""Deudas con personas fuera de la app, tarjeta y meses sin intereses."""


def test_external_people_and_loan(client, admin, member):
    # Crear persona externa
    r = client.post("/api/debts/people", headers=admin, json={"name": "Juan Pérez"})
    assert r.status_code == 200, r.text
    juan = r.json()
    assert juan["name"] == "Juan Pérez"

    # Duplicada (sin distinguir mayúsculas) y vacía
    assert client.post(
        "/api/debts/people", headers=admin, json={"name": "juan pérez"}
    ).status_code == 409
    assert client.post(
        "/api/debts/people", headers=admin, json={"name": "   "}
    ).status_code == 422

    # Préstamo de un miembro a alguien fuera de la app
    r = client.post(
        "/api/debts",
        headers=admin,
        json={
            "lender_id": 1,
            "debtor_person_id": juan["id"],
            "amount": 500,
            "description": "Préstamo para la moto",
            "kind": "prestamo",
        },
    )
    assert r.status_code == 200, r.text
    debt = r.json()
    assert debt["lender_id"] == 1
    assert debt["debtor_id"] is None
    assert debt["debtor_person_id"] == juan["id"]
    assert debt["debtor_name"] == "Juan Pérez"
    assert debt["debtor_external"] is True
    assert debt["lender_external"] is False

    # El balance interno entre miembros no se contamina con deudas externas
    data = client.get("/api/debts", headers=admin).json()
    assert data["balances"] == []
    assert data["people"][0]["name"] == "Juan Pérez"
    assert data["summary"]["pending_total"] == 500

    # La persona con deudas no se puede borrar; una sin deudas sí
    assert client.delete(f"/api/debts/people/{juan['id']}", headers=admin).status_code == 400
    other = client.post("/api/debts/people", headers=admin, json={"name": "Ana"}).json()
    assert client.delete(f"/api/debts/people/{other['id']}", headers=admin).status_code == 200

    # Un miembro también puede tener una deuda con otra persona fuera
    r = client.post(
        "/api/debts",
        headers=member["headers"],
        json={
            "lender_person_id": juan["id"],
            "debtor_id": member["id"],
            "amount": 200,
            "kind": "familiar",
        },
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["lender_name"] == "Juan Pérez" and out["lender_external"] is True
    assert out["debtor_id"] == member["id"]

    # Validaciones de partes
    bad = client.post(
        "/api/debts",
        headers=admin,
        json={"lender_id": 1, "debtor_id": 1, "amount": 10},
    )
    assert bad.status_code == 422
    missing = client.post(
        "/api/debts", headers=admin, json={"lender_id": 1, "amount": 10}
    )
    assert missing.status_code == 422


def test_credit_card_and_installments(client, admin):
    card = client.post(
        "/api/debts/people", headers=admin, json={"name": "Tarjeta BBVA"}
    ).json()

    # Deuda de tarjeta de crédito (debe el miembro, acreedor banco/tarjeta)
    r = client.post(
        "/api/debts",
        headers=admin,
        json={
            "lender_person_id": card["id"],
            "debtor_id": 1,
            "amount": 3500,
            "kind": "tarjeta",
            "description": "Saldo de la tarjeta",
        },
    )
    assert r.status_code == 200, r.text
    card_debt = r.json()
    assert card_debt["kind_label"] == "Tarjeta de crédito"
    assert card_debt["lender_name"] == "Tarjeta BBVA"
    assert card_debt["installments"] == 0

    # Compra a meses sin intereses: 12 meses de 100
    r = client.post(
        "/api/debts",
        headers=admin,
        json={
            "lender_person_id": card["id"],
            "debtor_id": 1,
            "amount": 1200,
            "kind": "meses",
            "installments": 12,
            "description": "Televisor",
        },
    )
    assert r.status_code == 200, r.text
    msi = r.json()
    assert msi["installments"] == 12
    assert msi["monthly_amount"] == 100
    assert msi["installments_paid"] == 0 and msi["installments_left"] == 12
    assert msi["kind_label"] == "Meses sin intereses"

    # Un pago mensual descuenta un mes
    r = client.post(
        f"/api/debts/{msi['id']}/payments",
        headers=admin,
        json={"amount": 100, "day": "2026-12-15"},
    )
    assert r.status_code == 200, r.text
    after = r.json()
    assert after["paid"] == 100 and after["remaining"] == 1100
    assert after["installments_paid"] == 1 and after["installments_left"] == 11

    # Al liquidar quedan los 12 meses
    r = client.post(f"/api/debts/{msi['id']}/settle", headers=admin)
    assert r.status_code == 200
    done = r.json()
    assert done["settled"] is True and done["installments_paid"] == 12

    # Meses sin intereses exige número de meses válido
    bad = client.post(
        "/api/debts",
        headers=admin,
        json={
            "lender_person_id": card["id"],
            "debtor_id": 1,
            "amount": 1200,
            "kind": "meses",
            "installments": 1,
        },
    )
    assert bad.status_code == 422
    bad = client.post(
        "/api/debts",
        headers=admin,
        json={
            "lender_person_id": card["id"],
            "debtor_id": 1,
            "amount": 1200,
            "kind": "meses",
        },
    )
    assert bad.status_code == 422
