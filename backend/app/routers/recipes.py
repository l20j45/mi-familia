import json

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlmodel import select

from app.deps import CurrentMember, SessionDep
from app.models import ListItem, Recipe, TaskList, utcnow
from app.ws import manager

router = APIRouter(prefix="/api/recipes", tags=["recipes"])

DEFAULT_SHOPPING_LIST = "Compra semanal"


class RecipeInput(BaseModel):
    title: str
    ingredients: list[str] = []
    steps: str = ""


class ToListInput(BaseModel):
    list_id: int | None = None
    list_name: str = DEFAULT_SHOPPING_LIST


def _serialize(recipe: Recipe) -> dict:
    ingredients = [line.strip() for line in recipe.ingredients.splitlines() if line.strip()]
    return {
        "id": recipe.id,
        "title": recipe.title,
        "ingredients": ingredients,
        "steps": recipe.steps,
        "created_by": recipe.created_by,
    }


@router.get("")
def list_recipes(session: SessionDep, _: CurrentMember) -> list[dict]:
    rows = session.exec(select(Recipe).order_by(Recipe.title)).all()
    return [_serialize(r) for r in rows]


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
    data = _serialize(recipe)
    await manager.broadcast("recipe.created", data)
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
    data = _serialize(recipe)
    await manager.broadcast("recipe.updated", data)
    return data


@router.delete("/{recipe_id}")
async def delete_recipe(recipe_id: int, session: SessionDep, _: CurrentMember) -> dict:
    recipe = session.get(Recipe, recipe_id)
    if recipe is None:
        raise HTTPException(status_code=404, detail="Receta no encontrada")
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
        if lst is None or lst.kind != "shopping":
            raise HTTPException(status_code=404, detail="Lista de compras no encontrada")
    else:
        all_lists = session.exec(select(TaskList)).all()
        lst = next(
            (
                l for l in all_lists
                if l.kind == "shopping" and l.name.lower() == body.list_name.lower()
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
                "id": lst.id, "name": lst.name, "kind": lst.kind,
                "position": lst.position, "items": [],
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
        await manager.broadcast("item.created", data)

    return {"list_id": lst.id, "list_name": lst.name, "added": len(added)}
