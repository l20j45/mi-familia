import io
import json
import uuid

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from PIL import Image
from pydantic import BaseModel
from sqlmodel import select

from app.database import DATA_DIR
from app.media import media_url
from app.deps import CurrentMember, SessionDep
from app.models import ListItem, Member, Recipe, RecipePhoto, TaskList, full_name, utcnow
from app.ws import manager

router = APIRouter(prefix="/api/recipes", tags=["recipes"])

DEFAULT_SHOPPING_LIST = "Compra semanal"
RECIPES_MEDIA_DIR = DATA_DIR / "media" / "recipes"
RECIPES_MEDIA_DIR.mkdir(parents=True, exist_ok=True)


class RecipeInput(BaseModel):
    title: str
    ingredients: list[str] = []
    steps: str = ""


class CaptionInput(BaseModel):
    caption: str = ""


class ToListInput(BaseModel):
    list_id: int | None = None
    list_name: str = DEFAULT_SHOPPING_LIST


def _serialize_photo(photo: RecipePhoto, session) -> dict:
    member = session.get(Member, photo.created_by)
    return {
        "id": photo.id,
        "url": f"/api/media/recipes/{photo.filename}",
        "caption": photo.caption,
        "created_by_name": full_name(member) if member else "?",
        "created_at": photo.created_at.isoformat(),
    }


def _serialize(recipe: Recipe, session=None) -> dict:
    ingredients = [line.strip() for line in recipe.ingredients.splitlines() if line.strip()]
    photos = []
    if session is not None:
        rows = session.exec(
            select(RecipePhoto).where(RecipePhoto.recipe_id == recipe.id).order_by(RecipePhoto.id)
        ).all()
        photos = [_serialize_photo(p, session) for p in rows]
    return {
        "id": recipe.id,
        "title": recipe.title,
        "ingredients": ingredients,
        "steps": recipe.steps,
        "created_by": recipe.created_by,
        "photos": photos,
    }


@router.get("")
def list_recipes(session: SessionDep, _: CurrentMember) -> list[dict]:
    rows = session.exec(select(Recipe).order_by(Recipe.title)).all()
    return [_serialize(r, session) for r in rows]


@router.post("")
async def create_recipe(
    body: RecipeInput, session: SessionDep, member: CurrentMember
) -> dict:
    if not body.title.strip():
        raise HTTPException(status_code=422, detail="El título es obligatorio")
    recipe = Recipe(
        title=body.title.strip(),
        ingredients="\n".join(i.strip() for i in body.ingredients if i.strip()),
        steps=body.steps,
        created_by=member.id,
    )
    session.add(recipe)
    session.commit()
    session.refresh(recipe)
    data = _serialize(recipe, session)
    await manager.broadcast("recipe.created", data)
    return data


@router.post("/{recipe_id}/photos")
async def add_recipe_photo(
    recipe_id: int,
    session: SessionDep,
    member: CurrentMember,
    file: UploadFile = File(...),
    caption: str = Form(""),
) -> dict:
    recipe = session.get(Recipe, recipe_id)
    if recipe is None:
        raise HTTPException(status_code=404, detail="Receta no encontrada")
    try:
        raw = await file.read()
        with Image.open(io.BytesIO(raw)) as img:
            img = img.convert("RGB")
            img.thumbnail((1400, 1400))
            filename = f"recipe_{recipe_id}_{uuid.uuid4().hex[:8]}.jpg"
            img.save(RECIPES_MEDIA_DIR / filename, "JPEG", quality=85)
    except Exception:
        raise HTTPException(status_code=422, detail="No se pudo procesar la imagen")
    photo = RecipePhoto(
        recipe_id=recipe_id,
        filename=filename,
        caption=caption.strip()[:200],
        created_by=member.id,
    )
    session.add(photo)
    session.commit()
    session.refresh(photo)
    data = _serialize(recipe, session)
    await manager.broadcast("recipe.updated", data)
    return data


@router.patch("/photos/{photo_id}")
async def update_recipe_photo(
    photo_id: int, body: CaptionInput, session: SessionDep, _: CurrentMember
) -> dict:
    photo = session.get(RecipePhoto, photo_id)
    if photo is None:
        raise HTTPException(status_code=404, detail="Foto no encontrada")
    photo.caption = body.caption.strip()[:200]
    session.add(photo)
    session.commit()
    session.refresh(photo)
    recipe = session.get(Recipe, photo.recipe_id)
    if recipe is None:
        raise HTTPException(status_code=404, detail="Receta no encontrada")
    data = _serialize(recipe, session)
    await manager.broadcast("recipe.updated", data)
    return data


@router.delete("/photos/{photo_id}")
async def delete_recipe_photo(
    photo_id: int, session: SessionDep, _: CurrentMember
) -> dict:
    photo = session.get(RecipePhoto, photo_id)
    if photo is None:
        raise HTTPException(status_code=404, detail="Foto no encontrada")
    recipe_id = photo.recipe_id
    filename = photo.filename
    session.delete(photo)
    session.commit()
    (RECIPES_MEDIA_DIR / filename).unlink(missing_ok=True)
    recipe = session.get(Recipe, recipe_id)
    if recipe is None:
        raise HTTPException(status_code=404, detail="Receta no encontrada")
    data = _serialize(recipe, session)
    await manager.broadcast("recipe.updated", data)
    return data


@router.patch("/{recipe_id}")
async def update_recipe(
    recipe_id: int, body: RecipeInput, session: SessionDep, _: CurrentMember
) -> dict:
    recipe = session.get(Recipe, recipe_id)
    if recipe is None:
        raise HTTPException(status_code=404, detail="Receta no encontrada")
    recipe.title = body.title.strip()
    recipe.ingredients = "\n".join(i.strip() for i in body.ingredients if i.strip())
    recipe.steps = body.steps
    session.add(recipe)
    session.commit()
    session.refresh(recipe)
    data = _serialize(recipe, session)
    await manager.broadcast("recipe.updated", data)
    return data


@router.delete("/{recipe_id}")
async def delete_recipe(recipe_id: int, session: SessionDep, _: CurrentMember) -> dict:
    recipe = session.get(Recipe, recipe_id)
    if recipe is None:
        raise HTTPException(status_code=404, detail="Receta no encontrada")
    photos = session.exec(
        select(RecipePhoto).where(RecipePhoto.recipe_id == recipe_id)
    ).all()
    for photo in photos:
        (RECIPES_MEDIA_DIR / photo.filename).unlink(missing_ok=True)
        session.delete(photo)
    session.delete(recipe)
    session.commit()
    await manager.broadcast("recipe.deleted", {"id": recipe_id})
    return {"ok": True}


@router.post("/{recipe_id}/to-list")
async def add_to_list(
    recipe_id: int, session: SessionDep, member: CurrentMember,
    body: ToListInput | None = None,
) -> dict:
    """Send every ingredient of the recipe to a shopping list."""
    recipe = session.get(Recipe, recipe_id)
    if recipe is None:
        raise HTTPException(status_code=404, detail="Receta no encontrada")
    body = body or ToListInput()

    if body.list_id is not None:
        lst = session.get(TaskList, body.list_id)
        if (
            lst is None
            or lst.kind != "shopping"
            or (lst.private and lst.created_by != member.id)
        ):
            raise HTTPException(status_code=404, detail="Lista de compras no encontrada")
    else:
        all_lists = session.exec(select(TaskList)).all()
        lst = next(
            (
                l for l in all_lists
                if l.kind == "shopping"
                and l.name.lower() == body.list_name.lower()
                and (not l.private or l.created_by == member.id)
            ),
            None,
        )
        if lst is None:
            next_pos = max((l.position or 0) for l in all_lists) + 1 if all_lists else 0
            lst = TaskList(
                name=body.list_name, kind="shopping", created_by=member.id, position=next_pos
            )
            session.add(lst)
            session.commit()
            session.refresh(lst)
            await manager.broadcast("list.created", {
                "id": lst.id, "name": lst.name, "kind": lst.kind, "rotates": bool(lst.rotates),
                "position": lst.position, "private": bool(lst.private),
                "created_by": lst.created_by, "items": [],
            })

    ingredients = [line.strip() for line in recipe.ingredients.splitlines() if line.strip()]
    position = len(session.exec(select(ListItem).where(ListItem.list_id == lst.id)).all())
    added = []
    for ingredient in ingredients:
        item = ListItem(
            list_id=lst.id, text=ingredient, position=position, created_by=member.id
        )
        lst.updated_at = utcnow()
        session.add(item)
        session.commit()
        session.refresh(item)
        position += 1
        data = {
            "id": item.id,
            "list_id": lst.id,
            "text": item.text,
            "done": False,
            "member_id": None,
            "member_name": None,
            "member_color": None,
        }
        added.append(data)
        await manager.broadcast(
            "item.created", data,
            only_member_id=lst.created_by if lst.private else None,
        )

    return {"list_id": lst.id, "list_name": lst.name, "added": len(added)}
