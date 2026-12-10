"""Phase 2 smoke test: recipes, plan, ingredients -> shopping list."""
import json
import sys
import urllib.request

BASE = "http://localhost:8001"
failures = []


def check(name, cond, extra=""):
    print(f"[{'OK ' if cond else 'FAIL'}] {name} {extra}")
    if not cond:
        failures.append(name)


def req(method, path, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    data = json.dumps(body).encode() if body is not None else None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(r) as res:
        return json.loads(res.read().decode())


reg = req("POST", "/api/auth/register", body={
    "name": "T", "username": "t", "password": "pw12345",
})
token = reg["access_token"]

# recipes
r1 = req("POST", "/api/recipes", body={
    "title": "Pasta boloñesa",
    "ingredients": ["Pasta 400g", "Tomate triturado", "Carne picada"],
    "steps": "Cocinar la pasta. Rehogar. Mezclar.",
}, token=token)
check("create recipe", r1["ingredients"] == ["Pasta 400g", "Tomate triturado", "Carne picada"])

r2 = req("POST", "/api/recipes", body={"title": "Tortilla", "ingredients": ["Huevos 3", "Patata"], "steps": ""},
         token=token)
recipes = req("GET", "/api/recipes", token=token)
check("two recipes sorted", [r["title"] for r in recipes] == ["Pasta boloñesa", "Tortilla"])

r1 = req("PATCH", f"/api/recipes/{r1['id']}", body={
    "title": "Pasta boloñesa", "ingredients": ["Pasta 500g", "Tomate triturado", "Carne picada"], "steps": "x",
}, token=token)
check("update recipe", r1["ingredients"][0] == "Pasta 500g")

# to-list: creates "Compra semanal" and adds ingredients
res = req("POST", f"/api/recipes/{r1['id']}/to-list", body={}, token=token)
check("to-list creates list", res["list_name"] == "Compra semanal" and res["added"] == 3)

lists = req("GET", "/api/lists", token=token)
shopping = next(l for l in lists if l["kind"] == "shopping")
check("items in list", [i["text"] for i in shopping["items"]] == ["Pasta 500g", "Tomate triturado", "Carne picada"])

# second recipe -> same list, appended
res2 = req("POST", f"/api/recipes/{r2['id']}/to-list", body={"list_id": shopping["id"]}, token=token)
check("to-list reuses list", res2["list_id"] == shopping["id"] and res2["added"] == 2)

# plan
week = req("POST", "/api/plan", body={"date": "2026-12-14", "slot": "lunch", "recipe_id": r1["id"]}, token=token)
check("plan entry with recipe", week["label"] == "Pasta boloñesa")

week2 = req("POST", "/api/plan", body={"date": "2026-12-14", "slot": "dinner", "note": "Sobras"}, token=token)
check("plan free text", week2["label"] == "Sobras")

# same slot replaced
week3 = req("POST", "/api/plan", body={"date": "2026-12-14", "slot": "lunch", "note": "Pizza"}, token=token)
plan = req("GET", "/api/plan?start=2026-12-14&end=2026-12-20", token=token)
check("slot replaced", len(plan) == 2 and
      {e["label"] for e in plan} == {"Pizza", "Sobras"})

# invalid slot rejected
try:
    req("POST", "/api/plan", body={"date": "2026-12-14", "slot": "brunch", "note": "x"}, token=token)
    check("invalid slot rejected", False)
except urllib.error.HTTPError as e:
    check("invalid slot rejected", e.code == 422)

# delete entry
entry_lunch = next(e for e in plan if e["slot"] == "lunch")
req("DELETE", f"/api/plan/{entry_lunch['id']}", token=token)
plan = req("GET", "/api/plan?start=2026-12-14&end=2026-12-20", token=token)
check("delete entry", len(plan) == 1)

# delete recipe
req("DELETE", f"/api/recipes/{r2['id']}", token=token)
check("delete recipe", len(req("GET", "/api/recipes", token=token)) == 1)

print()
if failures:
    print(f"FAILURES: {failures}")
    sys.exit(1)
print("ALL PHASE 2 CHECKS PASSED")
