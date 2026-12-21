from app.diet import find_ingredient, suggest, text_flags


def test_diet_catalog_and_save(client, admin, member):
    r = client.get("/api/medical/diets", headers=admin)
    assert r.status_code == 200
    data = r.json()
    keys = [t["key"] for t in data["types"]]
    assert "vegana" in keys and "sin_gluten" in keys
    assert "Pollo" in data["ingredients"]

    # Guarda la dieta de María (id 2) y luego la actualiza sin duplicar.
    r = client.put(
        f"/api/medical/diets/{member['id']}",
        headers=member["headers"],
        json={"diet_type": "vegana", "notes": "Sin frutos secos"},
    )
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["diet_type"] == "vegana" and d["diet_label"] == "Vegana"
    assert d["notes"] == "Sin frutos secos"

    r = client.put(
        f"/api/medical/diets/{member['id']}",
        headers=admin,
        json={"diet_type": "sin_gluten", "notes": ""},
    )
    assert r.status_code == 200
    listed = client.get("/api/medical/diets", headers=admin).json()["diets"]
    assert len([x for x in listed if x["member_id"] == member["id"]]) == 1

    o = client.get("/api/medical/overview", headers=admin).json()
    m = next(x for x in o["members"] if x["member_id"] == member["id"])
    assert m["diet"]["diet_type"] == "sin_gluten"


def test_diet_validation_and_unknown_member(client, admin):
    r = client.put(
        "/api/medical/diets/1", headers=admin, json={"diet_type": "inventada"}
    )
    assert r.status_code == 422
    r = client.put(
        "/api/medical/diets/999", headers=admin, json={"diet_type": "vegana"}
    )
    assert r.status_code == 404


def test_diet_suggestions_filter_by_diet(client, admin, member):
    url = f"/api/medical/diets/suggestions?ingredient=pollo&member_id={member['id']}"
    r = client.get(url, headers=admin)
    assert r.status_code == 200
    data = r.json()
    assert data["matched"] is True and data["ingredient"] == "Pollo"
    assert data["ideas"]

    # Vegana: el pollo no encaja y se explica.
    client.put(
        f"/api/medical/diets/{member['id']}",
        headers=admin,
        json={"diet_type": "vegana", "notes": ""},
    )
    data = client.get(url, headers=admin).json()
    assert data["ideas"] == [] and "no encaja" in data["message"]

    # Lentejas sí encaja en vegana.
    data = client.get(
        f"/api/medical/diets/suggestions?ingredient=lentejas&member_id={member['id']}",
        headers=admin,
    ).json()
    assert data["ideas"]

    # Keto excluye las ideas con hidratos (arroz).
    client.put(
        f"/api/medical/diets/{member['id']}",
        headers=admin,
        json={"diet_type": "keto", "notes": ""},
    )
    data = client.get(
        f"/api/medical/diets/suggestions?ingredient=huevos&member_id={member['id']}",
        headers=admin,
    ).json()
    assert data["ideas"]
    assert not any("arroz" in i["title"].lower() for i in data["ideas"])

    # Ingrediente sin ideas: mensaje, sin error.
    data = client.get(
        f"/api/medical/diets/suggestions?ingredient=kiwi&member_id={member['id']}",
        headers=admin,
    ).json()
    assert data["matched"] is False and "No tengo ideas" in data["message"]

    assert client.get(
        "/api/medical/diets/suggestions", headers=admin
    ).status_code == 422


def test_diet_suggestions_include_family_recipes(client, admin, member):
    client.post(
        "/api/recipes",
        headers=admin,
        json={"title": "Lentejas de la abuela", "ingredients": ["lentejas", "cebolla", "tomate"]},
    )
    client.post(
        "/api/recipes",
        headers=admin,
        json={"title": "Pollo al horno", "ingredients": ["pollo", "pimiento"]},
    )
    data = client.get(
        f"/api/medical/diets/suggestions?ingredient=lentejas&member_id={member['id']}",
        headers=admin,
    ).json()
    titles = [r["title"] for r in data["recipes"]]
    assert "Lentejas de la abuela" in titles
    assert "Pollo al horno" not in titles

    # Con dieta vegana, la receta de pollo se descarta al buscar pollo.
    client.put(
        f"/api/medical/diets/{member['id']}",
        headers=admin,
        json={"diet_type": "vegana", "notes": ""},
    )
    data = client.get(
        f"/api/medical/diets/suggestions?ingredient=pollo&member_id={member['id']}",
        headers=admin,
    ).json()
    assert data["recipes"] == []


def test_diet_helpers():
    assert find_ingredient("huevos") == "huevo"
    assert find_ingredient("pechuga de pollo") == "pollo"
    assert find_ingredient("queso fresco") == "queso"
    assert "gluten" in text_flags("Pan con harina de trigo")
    assert "gluten" not in text_flags("Ensalada de tomate y aguacate")
    assert "high_sodium" not in text_flags("Ensalada de lechuga")  # "sal" no está en "ensalada"
    # Sugerencia directa sin recetas
    res = suggest("tomate", "vegana")
    assert res["ideas"]
