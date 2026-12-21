"""Galería agregada: fotos de todos los módulos con su origen y orden."""
import io
from datetime import datetime, timedelta, timezone

from PIL import Image
from sqlmodel import select

from app import database
from app.models import (
    Appointment,
    AppointmentPhoto,
    HomeItem,
    MaintenanceItem,
    Member,
    PantryConsumption,
    PantryItem,
)


def _png_bytes(color=(200, 120, 60)):
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), color).save(buf, format="PNG")
    buf.seek(0)
    return buf


def _upload_gallery_photo(client, headers, caption="Foto de galería"):
    r = client.post(
        "/api/gallery",
        headers=headers,
        files={"file": ("foto.png", _png_bytes(), "image/png")},
        data={"caption": caption},
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_gallery_aggregates_all_sources(client, admin):
    # 1. Foto propia de la galería por API
    gallery_photo = _upload_gallery_photo(client, admin)
    assert gallery_photo["uid"] == f"galeria-{gallery_photo['id']}"
    assert gallery_photo["source"] == "galeria"
    assert gallery_photo["source_label"] == "Galería"
    assert gallery_photo["member_avatar"] == ""

    # 2. Receta por API con dos fotos
    r = client.post(
        "/api/recipes",
        headers=admin,
        json={"title": "Tortilla de patatas", "ingredients": ["Patata", "Huevo"]},
    )
    assert r.status_code == 200, r.text
    recipe_id = r.json()["id"]

    r = client.post(
        f"/api/recipes/{recipe_id}/photos",
        headers=admin,
        files={"file": ("receta.png", _png_bytes((220, 180, 40)), "image/png")},
        data={"caption": "Recién hecha"},
    )
    assert r.status_code == 200, r.text
    recipe_photo = r.json()["photos"][0]

    # Otra foto sin pie: el caption cae al título de la receta
    r = client.post(
        f"/api/recipes/{recipe_id}/photos",
        headers=admin,
        files={"file": ("receta2.png", _png_bytes((90, 160, 90)), "image/png")},
        data={"caption": ""},
    )
    assert r.status_code == 200, r.text
    recipe_photo_no_caption = r.json()["photos"][1]

    # 3. Filas insertadas directamente en las demás tablas
    now = datetime.now(timezone.utc)
    with database.Session(database.engine) as session:
        session.add(HomeItem(
            category="electrodomestico",
            title="Heladera",
            image="home_test.jpg",
            created_by=1,
        ))
        session.add(MaintenanceItem(
            title="Revisión caldera",
            image="maint_test.jpg",
            created_by=1,
        ))
        session.add(PantryItem(
            name="Yogur natural",
            image="pantry_item.jpg",
            member_id=1,
        ))
        session.add(PantryConsumption(
            name="Leche entera",
            image="pantry_hist.jpg",
            member_id=1,
        ))
        appt = Appointment(
            member_id=1,
            title="Pediatría",
            at=now + timedelta(days=2),
            created_by=1,
        )
        session.add(appt)
        session.commit()
        session.refresh(appt)
        session.add(AppointmentPhoto(
            appointment_id=appt.id,
            filename="appt_test.jpg",
            caption="",
            created_by=1,
        ))
        session.add(AppointmentPhoto(
            appointment_id=appt.id,
            filename="appt_test2.jpg",
            caption="Indicaciones",
            created_by=1,
        ))
        # Un artículo sin imagen no debe aparecer
        session.add(HomeItem(
            category="mueble",
            title="Silla sin foto",
            image="",
            created_by=1,
        ))
        seen = session.exec(select(PantryConsumption)).all()[-1]
        session.commit()

        # Forzar fechas distintas para comprobar el orden descendente
        home = session.exec(select(HomeItem).where(HomeItem.image != "")).first()
        home.created_at = now - timedelta(hours=5)
        maint = session.exec(select(MaintenanceItem)).first()
        maint.created_at = now - timedelta(hours=4)
        pantry_item = session.exec(select(PantryItem)).first()
        pantry_item.created_at = now - timedelta(hours=3)
        consumption = session.get(PantryConsumption, seen.id)
        consumption.consumed_at = now - timedelta(hours=2)
        appt_photos = session.exec(select(AppointmentPhoto)).all()
        appt_photos[0].created_at = now - timedelta(hours=1)
        appt_photos[1].created_at = now - timedelta(minutes=30)
        session.add_all([home, maint, pantry_item, consumption, *appt_photos])
        session.commit()
        home_id = home.id
        maint_id = maint.id
        pantry_item_id = pantry_item.id
        consumption_id = consumption.id
        appt_photo_empty_id = appt_photos[0].id
        appt_photo_caption_id = appt_photos[1].id

    # Avatar del miembro para comprobar member_avatar
    with database.Session(database.engine) as session:
        admin_row = session.get(Member, 1)
        admin_row.avatar = "avatar_1.jpg"
        session.add(admin_row)
        session.commit()

    r = client.get("/api/gallery", headers=admin)
    assert r.status_code == 200, r.text
    items = r.json()
    by_uid = {p["uid"]: p for p in items}

    # Todos los orígenes esperados están presentes
    expected_uids = {
        gallery_photo["uid"],
        f"receta-{recipe_photo['id']}",
        f"receta-{recipe_photo_no_caption['id']}",
        f"casa-{home_id}",
        f"maint-{maint_id}",
        f"despensa-{pantry_item_id}",
        f"despensa-hist-{consumption_id}",
        f"cita-{appt_photo_empty_id}",
        f"cita-{appt_photo_caption_id}",
    }
    assert expected_uids.issubset(by_uid.keys())
    assert all(p["caption"] != "Silla sin foto" for p in items)

    # Contrato de cada origen
    recipe = by_uid[f"receta-{recipe_photo['id']}"]
    assert recipe["source"] == "recetas"
    assert recipe["source_label"] == "Recetas"
    assert recipe["url"] == f"/api/media/recipes/{recipe_photo['url'].rsplit('/', 1)[1]}"
    assert recipe["caption"] == "Recién hecha"
    assert recipe["member_name"] == "Admin"
    assert recipe["member_avatar"].startswith("/api/media/avatar_1.jpg?v=")

    recipe2 = by_uid[f"receta-{recipe_photo_no_caption['id']}"]
    assert recipe2["caption"] == "Tortilla de patatas"

    casa = by_uid[f"casa-{home_id}"]
    assert casa["source"] == "casa"
    assert casa["source_label"] == "Casa"
    assert casa["url"] == "/api/media/home/home_test.jpg"
    assert casa["thumb"] == casa["url"]
    assert casa["caption"] == "Heladera"
    assert casa["is_video"] is False

    maint_item = by_uid[f"maint-{maint_id}"]
    assert maint_item["source"] == "mantenimiento"
    assert maint_item["source_label"] == "Mantenimiento"
    assert maint_item["url"] == "/api/media/maintenance/maint_test.jpg"
    assert maint_item["caption"] == "Revisión caldera"

    pantry = by_uid[f"despensa-{pantry_item_id}"]
    assert pantry["source"] == "despensa"
    assert pantry["source_label"] == "Despensa"
    assert pantry["url"] == "/api/media/pantry/pantry_item.jpg"
    assert pantry["caption"] == "Yogur natural"

    hist = by_uid[f"despensa-hist-{consumption_id}"]
    assert hist["source"] == "despensa"
    assert hist["source_label"] == "Despensa"
    assert hist["url"] == "/api/media/pantry/pantry_hist.jpg"
    assert hist["caption"] == "Leche entera"

    cita = by_uid[f"cita-{appt_photo_empty_id}"]
    assert cita["source"] == "citas"
    assert cita["source_label"] == "Citas médicas"
    assert cita["url"] == "/api/medical/photos/appt_test.jpg"
    assert cita["caption"] == "Pediatría"

    cita2 = by_uid[f"cita-{appt_photo_caption_id}"]
    assert cita2["caption"] == "Indicaciones"

    # Orden descendente por created_at
    created = [p["created_at"] for p in items]
    assert created == sorted(created, reverse=True)
    assert all(isinstance(c, str) and c for c in created)

    # La foto de casa más antigua queda la última
    assert items[-1]["uid"] == f"casa-{home_id}"

    # limit corta el resultado global
    limited = client.get("/api/gallery?limit=3", headers=admin).json()
    assert len(limited) == 3
    assert [p["uid"] for p in limited] == [p["uid"] for p in items[:3]]
    assert client.get("/api/gallery?limit=0", headers=admin).json() == []

    # PATCH/DELETE de la galería propia siguen funcionando (JSON y form)
    r = client.patch(
        f"/api/gallery/{gallery_photo['id']}",
        headers=admin,
        json={"caption": "Pie nuevo"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["caption"] == "Pie nuevo"
    assert r.json()["uid"] == gallery_photo["uid"]

    r = client.patch(
        f"/api/gallery/{gallery_photo['id']}",
        headers=admin,
        data={"caption": "Pie formulario"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["caption"] == "Pie formulario"

    r = client.delete(f"/api/gallery/{gallery_photo['id']}", headers=admin)
    assert r.status_code == 200, r.text
    remaining = client.get("/api/gallery", headers=admin).json()
    assert gallery_photo["uid"] not in {p["uid"] for p in remaining}
