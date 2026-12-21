"""Dietas por miembro e ideas de comida según un ingrediente.

Todo es local y sin servicios externos: un catálogo de dietas con pautas
básicas, ideas de comidas por ingrediente y una comprobación sencilla de
compatibilidad (por etiquetas) que también se aplica a las recetas del
recetario. Las recomendaciones son orientativas, no consejo médico.
"""
import re
import unicodedata


def normalize(text: str) -> str:
    s = unicodedata.normalize("NFD", str(text or "").lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn").strip()


# Etiquetas de alimentos y qué dietas las excluyen.
DIET_TYPES = [
    {
        "key": "omnivora",
        "label": "Sin restricciones",
        "summary": "Dieta equilibrada con todos los grupos de alimentos.",
        "eat": [
            "Verduras y frutas de temporada",
            "Proteínas variadas: huevo, pescado, carne y legumbres",
            "Cereales integrales y tubérculos",
        ],
        "limit": ["Ultraprocesados y bebidas azucaradas", "Fritos y salsas industriales"],
        "avoid": [],
        "excludes": [],
    },
    {
        "key": "mediterranea",
        "label": "Mediterránea",
        "summary": "Aceite de oliva, pescado, legumbres, verduras y cereales integrales.",
        "eat": [
            "Aceite de oliva virgen extra",
            "Pescado azul 2-3 veces por semana",
            "Legumbres, verduras y fruta",
            "Frutos secos y cereales integrales",
        ],
        "limit": ["Carnes rojas y embutidos", "Dulces y fritos"],
        "avoid": [],
        "excludes": [],
    },
    {
        "key": "vegetariana",
        "label": "Vegetariana",
        "summary": "Sin carne ni pescado; incluye huevo y lácteos.",
        "eat": [
            "Legumbres, tofu y huevo",
            "Lácteos",
            "Verduras, frutas, cereales y frutos secos",
        ],
        "limit": ["Ultraprocesados vegetarianos (fritos, bollería)"],
        "avoid": ["Carne, pescado y marisco"],
        "excludes": ["meat", "fish", "seafood"],
    },
    {
        "key": "vegana",
        "label": "Vegana",
        "summary": "Solo alimentos de origen vegetal.",
        "eat": [
            "Legumbres, tofu, tempeh y seitán",
            "Bebidas y derivados vegetales enriquecidos",
            "Verduras, frutas, cereales integrales y frutos secos",
        ],
        "limit": ["Ultraprocesados y dulces"],
        "avoid": ["Carne, pescado, marisco, huevo, lácteos y miel"],
        "excludes": ["meat", "fish", "seafood", "egg", "dairy", "honey"],
    },
    {
        "key": "pescetariana",
        "label": "Pescetariana",
        "summary": "Vegetariana que incluye pescado y marisco.",
        "eat": [
            "Pescado y marisco",
            "Huevo y lácteos",
            "Verduras, legumbres, cereales y fruta",
        ],
        "limit": ["Carnes y embutidos"],
        "avoid": ["Carne y aves"],
        "excludes": ["meat"],
    },
    {
        "key": "baja_carbos",
        "label": "Baja en carbohidratos",
        "summary": "Menos cereales, tubérculos y azúcares; más proteína y verdura.",
        "eat": [
            "Proteínas: huevo, pescado, carne o tofu",
            "Verduras y ensaladas",
            "Legumbres en porciones pequeñas",
        ],
        "limit": ["Arroz, pasta, pan y patata en porciones pequeñas", "Fruta muy dulce"],
        "avoid": ["Azúcares y bebidas azucaradas"],
        "excludes": ["sugar"],
    },
    {
        "key": "keto",
        "label": "Cetogénica (keto)",
        "summary": "Muy baja en carbohidratos, con más grasa y proteína.",
        "eat": [
            "Huevos, carnes magras y pescado",
            "Aceite de oliva, aguacate y frutos secos",
            "Verduras bajas en hidratos: hoja verde, calabacín, brócoli",
        ],
        "limit": ["Lácteos enteros y frutos secos en exceso", "Sal y embutidos"],
        "avoid": ["Pan, pasta, arroz, patata, legumbres y azúcar"],
        "excludes": ["high_carb", "sugar"],
    },
    {
        "key": "baja_grasa",
        "label": "Baja en grasa",
        "summary": "Cocina ligera: plancha, vapor u horno y poca grasa añadida.",
        "eat": [
            "Verduras, frutas y cereales integrales",
            "Pollo, pavo, pescado blanco y legumbres",
            "Lácteos desnatados",
        ],
        "limit": ["Aceites, aguacate, frutos secos y quesos grasos"],
        "avoid": ["Fritos, rebozados y embutidos"],
        "excludes": ["high_fat"],
    },
    {
        "key": "sin_gluten",
        "label": "Sin gluten",
        "summary": "Sin trigo, cebada, centeno ni avena contaminada.",
        "eat": [
            "Arroz, maíz, quinoa, patata y legumbres",
            "Carnes, pescado, huevo, fruta y verdura",
            "Pan y pasta sin gluten certificados",
        ],
        "limit": ["Productos procesados con trazas"],
        "avoid": ["Pan, pasta, harina de trigo, cebada, centeno y cerveza"],
        "excludes": ["gluten"],
    },
    {
        "key": "sin_lactosa",
        "label": "Sin lactosa",
        "summary": "Sin leche ni derivados lácteos con lactosa.",
        "eat": [
            "Leches y yogures sin lactosa o bebidas vegetales",
            "Carnes, pescado, huevo y legumbres",
            "Verduras, frutas y cereales",
        ],
        "limit": ["Quesos curados y mantequilla (según tolerancia)"],
        "avoid": ["Leche, nata, yogur y queso con lactosa"],
        "excludes": ["dairy"],
    },
    {
        "key": "diabetes",
        "label": "Baja en azúcar (diabetes)",
        "summary": "Sin azúcares añadidos; hidratos repartidos y con fibra.",
        "eat": [
            "Verduras, legumbres y cereales integrales",
            "Proteínas magras y frutos secos sin sal",
            "Fruta entera entre comidas",
        ],
        "limit": ["Pan, pasta, arroz y patata en raciones pequeñas", "Frutas muy dulces"],
        "avoid": ["Azúcar, miel, dulces y bebidas azucaradas"],
        "excludes": ["sugar"],
    },
    {
        "key": "hipertension",
        "label": "Baja en sodio (hipertensión)",
        "summary": "Poca sal; especias y hierbas para dar sabor.",
        "eat": [
            "Verduras, frutas y legumbres",
            "Carnes y pescados frescos sin salar",
            "Aceite de oliva, especias y hierbas",
        ],
        "limit": ["Sal en la mesa", "Pan y conservas con sal añadida"],
        "avoid": ["Embutidos, salazones, precocinados y caldos concentrados"],
        "excludes": ["high_sodium"],
    },
]

DIET_BY_KEY = {d["key"]: d for d in DIET_TYPES}
DIET_KEYS = tuple(DIET_BY_KEY)


def diet_info(key: str) -> dict:
    return DIET_BY_KEY.get(key) or DIET_BY_KEY["omnivora"]


def diet_catalog() -> list[dict]:
    return [
        {k: d[k] for k in ("key", "label", "summary", "eat", "limit", "avoid")}
        for d in DIET_TYPES
    ]


# Ideas de comida por ingrediente. flags: meat, fish, seafood, egg, dairy, honey,
# gluten, sugar, high_carb, high_fat, high_sodium.
INGREDIENTS = {
    "huevo": {
        "label": "Huevo",
        "aliases": ["huevos", "claras", "yema"],
        "ideas": [
            {"title": "Tortilla francesa con ensalada", "detail": "Dos huevos batidos a la plancha y ensalada verde aliñada.", "flags": ["egg"]},
            {"title": "Huevos revueltos con espinacas", "detail": "Revuelto cremoso con espinacas salteadas.", "flags": ["egg"]},
            {"title": "Huevos cocidos con aguacate", "detail": "Huevo duro partido sobre aguacate con limón y pimienta.", "flags": ["egg"]},
            {"title": "Huevo poché sobre arroz", "detail": "Arroz caliente con huevo poché y un poco de cebollino.", "flags": ["egg", "high_carb"]},
        ],
    },
    "pollo": {
        "label": "Pollo",
        "aliases": ["pechuga", "muslo", "pechugas", "alitas"],
        "ideas": [
            {"title": "Pollo al horno con verduras", "detail": "Muslo o pechuga con calabacín, pimiento y cebolla.", "flags": ["meat"]},
            {"title": "Pollo a la plancha con ensalada", "detail": "Pechuga en tiras con ensalada verde y limón.", "flags": ["meat"]},
            {"title": "Pollo salteado con arroz y verduras", "detail": "Salteado rápido con arroz y verduras al gusto.", "flags": ["meat", "high_carb"]},
            {"title": "Pollo al limón con puré de patata", "detail": "Pechuga al limón con puré de patata casero.", "flags": ["meat", "high_carb"]},
        ],
    },
    "carne": {
        "label": "Carne",
        "aliases": ["res", "ternera", "cerdo", "filete", "bistec", "carne de res", "carne de cerdo", "pavo"],
        "ideas": [
            {"title": "Filete a la plancha con verduras al vapor", "detail": "Pieza magra con brócoli y zanahoria.", "flags": ["meat"]},
            {"title": "Carne guisada con patatas", "detail": "Guiso lento con zanahoria, cebolla y patata.", "flags": ["meat", "high_carb"]},
            {"title": "Tiras de carne salteadas con pimientos", "detail": "Salteado rápido con pimiento y cebolla.", "flags": ["meat"]},
        ],
    },
    "pescado": {
        "label": "Pescado blanco",
        "aliases": ["merluza", "lubina", "dorada", "bacalao", "pescado blanco", "robalo", "tilapia"],
        "ideas": [
            {"title": "Pescado al horno con limón", "detail": "Merluza o lubina con rodajas de limón y perejil.", "flags": ["fish"]},
            {"title": "Pescado a la plancha con verduras", "detail": "Filete a la plancha con calabacín y pimiento.", "flags": ["fish"]},
            {"title": "Pescado al vapor con ensalada", "detail": "Cocción al vapor y ensalada de temporada.", "flags": ["fish"]},
        ],
    },
    "salmon": {
        "label": "Salmón",
        "aliases": ["salmon fresco", "salmon ahumado"],
        "ideas": [
            {"title": "Salmón al horno con brócoli", "detail": "Lomo de salmón con brócoli al vapor.", "flags": ["fish"]},
            {"title": "Salmón a la plancha con ensalada", "detail": "Salmón marcado con ensalada verde y limón.", "flags": ["fish"]},
            {"title": "Salmón con arroz y verduras", "detail": "Salmón desmenuzado con arroz y pimientos.", "flags": ["fish", "high_carb"]},
        ],
    },
    "atun": {
        "label": "Atún",
        "aliases": ["atun fresco", "atun en lata", "lata de atun"],
        "ideas": [
            {"title": "Atún a la plancha con verduras", "detail": "Lomo de atún marcado y pimientos asados.", "flags": ["fish"]},
            {"title": "Ensalada de atún, huevo y lechuga", "detail": "Atún escurrido con huevo duro, lechuga y tomate.", "flags": ["fish", "egg", "high_sodium"]},
            {"title": "Atún con arroz y tomate", "detail": "Arroz con atún escurrido, tomate y un chorrito de limón.", "flags": ["fish", "high_carb", "high_sodium"]},
        ],
    },
    "marisco": {
        "label": "Marisco",
        "aliases": ["mariscos", "gambas", "camaron", "langostinos", "mejillones", "calamar", "pulpo", "almejas"],
        "ideas": [
            {"title": "Gambas al ajillo con ensalada", "detail": "Salteadas con ajo y unas gotas de aceite.", "flags": ["seafood"]},
            {"title": "Mejillones al vapor con limón", "detail": "Mejillones abiertos al vapor con limón fresco.", "flags": ["seafood"]},
            {"title": "Calamares a la plancha con verduras", "detail": "Calamares con pimiento y calabacín.", "flags": ["seafood"]},
        ],
    },
    "arroz": {
        "label": "Arroz",
        "aliases": ["arroz integral", "arroz basmati"],
        "ideas": [
            {"title": "Arroz salteado con verduras y huevo", "detail": "Tipo wok con zanahoria, pimiento, cebolla y huevo.", "flags": ["high_carb", "egg"]},
            {"title": "Arroz con pollo y pimientos", "detail": "Arroz cocido con tiras de pollo y pimiento.", "flags": ["high_carb", "meat"]},
            {"title": "Ensalada de arroz con atún y tomate", "detail": "Arroz frío con atún, tomate y aceite de oliva.", "flags": ["high_carb", "fish", "high_sodium"]},
            {"title": "Arroz caldoso con champiñones", "detail": "Arroz meloso con champiñones y caldo de verduras.", "flags": ["high_carb"]},
        ],
    },
    "pasta": {
        "label": "Pasta",
        "aliases": ["espaguetis", "macarrones", "fideos", "tallarines"],
        "ideas": [
            {"title": "Pasta con tomate y albahaca", "detail": "Salsa de tomate natural con aceite de oliva y albahaca.", "flags": ["high_carb", "gluten"]},
            {"title": "Pasta con atún y tomate", "detail": "Pasta con tomate y atún escurrido.", "flags": ["high_carb", "gluten", "fish", "high_sodium"]},
            {"title": "Pasta con verduras salteadas", "detail": "Calabacín, pimiento y cebolla salteados.", "flags": ["high_carb", "gluten"]},
        ],
    },
    "pan": {
        "label": "Pan",
        "aliases": ["tostada", "tostadas", "baguette", "pan integral", "bocadillo"],
        "ideas": [
            {"title": "Tostada de aguacate y huevo", "detail": "Pan tostado con aguacate machacado y huevo.", "flags": ["gluten", "high_carb", "egg"]},
            {"title": "Bocadillo de pollo y lechuga", "detail": "Pan con pechuga a la plancha, lechuga y tomate.", "flags": ["gluten", "high_carb", "meat"]},
            {"title": "Tostada de queso fresco y tomate", "detail": "Queso fresco con rodajas de tomate y orégano.", "flags": ["gluten", "high_carb", "dairy"]},
        ],
    },
    "patata": {
        "label": "Patata",
        "aliases": ["papa", "papas", "patatas", "boniato"],
        "ideas": [
            {"title": "Patatas al horno con hierbas", "detail": "Gajos al horno con romero y pimentón.", "flags": ["high_carb"]},
            {"title": "Puré de patata y zanahoria", "detail": "Puré casero con aceite de oliva y una pizca de nuez moscada.", "flags": ["high_carb"]},
            {"title": "Ensalada de patata, huevo y verduras", "detail": "Patata cocida con huevo duro, pimiento y cebolla.", "flags": ["high_carb", "egg"]},
            {"title": "Patatas con carne guisada", "detail": "Guiso de carne con patata y zanahoria.", "flags": ["high_carb", "meat"]},
        ],
    },
    "tomate": {
        "label": "Tomate",
        "aliases": ["jitomate", "tomates"],
        "ideas": [
            {"title": "Ensalada de tomate y aguacate", "detail": "Tomate en rodajas con aguacate y limón.", "flags": []},
            {"title": "Tomate relleno de atún", "detail": "Tomates rellenos de atún escurrido y cebolla picada.", "flags": ["fish", "high_sodium"]},
            {"title": "Salteado de tomate y pimientos", "detail": "Tomate y pimiento cocinados a fuego suave.", "flags": []},
            {"title": "Sopa fría de tomate", "detail": "Tomate, pepino y un chorrito de aceite de oliva.", "flags": []},
        ],
    },
    "cebolla": {
        "label": "Cebolla",
        "aliases": ["cebollas", "cebolleta", "puerro"],
        "ideas": [
            {"title": "Sopa de cebolla caramelizada", "detail": "Cebolla pochada lentamente con caldo de verduras.", "flags": ["high_sodium"]},
            {"title": "Ensalada de cebolla y tomate", "detail": "Cebolla en juliana, tomate y aceite de oliva.", "flags": []},
            {"title": "Salteado de cebolla y pimientos", "detail": "Cebolla y pimiento a la plancha.", "flags": []},
        ],
    },
    "ajo": {
        "label": "Ajo",
        "aliases": ["ajos", "diente de ajo"],
        "ideas": [
            {"title": "Verduras salteadas con ajo", "detail": "Calabacín, pimiento y ajo laminado.", "flags": []},
            {"title": "Pollo al ajillo", "detail": "Pollo dorado con ajos laminados y perejil.", "flags": ["meat"]},
            {"title": "Gambas al ajillo", "detail": "Gambas salteadas con ajo y un poco de aceite.", "flags": ["seafood"]},
            {"title": "Espinacas con ajos", "detail": "Espinacas salteadas con ajo laminado.", "flags": []},
        ],
    },
    "pimiento": {
        "label": "Pimiento",
        "aliases": ["pimientos", "morron", "pimiento rojo", "pimiento verde"],
        "ideas": [
            {"title": "Pimientos asados con aceite de oliva", "detail": "Pimientos al horno con aceite y sal.", "flags": []},
            {"title": "Salteado de pimientos y pollo", "detail": "Pollo en tiras con pimientos y cebolla.", "flags": ["meat"]},
            {"title": "Ensalada de pimiento y garbanzos", "detail": "Garbanzos cocidos con pimiento asado.", "flags": ["high_carb"]},
        ],
    },
    "zanahoria": {
        "label": "Zanahoria",
        "aliases": ["zanahorias"],
        "ideas": [
            {"title": "Crema de zanahoria y calabaza", "detail": "Crema suave con aceite de oliva y pimienta.", "flags": []},
            {"title": "Zanahoria al vapor con limón", "detail": "Bastones al vapor aliñados con limón.", "flags": []},
            {"title": "Ensalada rallada de zanahoria y manzana", "detail": "Zanahoria y manzana ralladas con un toque de limón.", "flags": []},
        ],
    },
    "calabacin": {
        "label": "Calabacín",
        "aliases": ["calabacines", "zucchini"],
        "ideas": [
            {"title": "Calabacín salteado con ajo", "detail": "Calabacín en dados con ajo laminado.", "flags": []},
            {"title": "Crema de calabacín", "detail": "Calabacín, puerro y caldo de verduras.", "flags": []},
            {"title": "Calabacín relleno de carne", "detail": "Medio calabacín al horno relleno de carne picada.", "flags": ["meat"]},
            {"title": "Calabacín al horno con tomate", "detail": "Rodajas al horno con tomate y orégano.", "flags": []},
        ],
    },
    "brocoli": {
        "label": "Brócoli",
        "aliases": ["brocoli", "brocolis"],
        "ideas": [
            {"title": "Brócoli al vapor con limón", "detail": "Ramos al vapor con aceite de oliva y limón.", "flags": []},
            {"title": "Brócoli salteado con ajo y pimiento", "detail": "Salteado rápido con pimiento rojo.", "flags": []},
            {"title": "Ensalada templada de brócoli y huevo", "detail": "Brócoli cocido con huevo duro y tomate.", "flags": ["egg"]},
        ],
    },
    "espinaca": {
        "label": "Espinaca",
        "aliases": ["espinacas", "acelgas", "hoja verde"],
        "ideas": [
            {"title": "Espinacas salteadas con ajo", "detail": "Espinacas con ajo laminado y aceite de oliva.", "flags": []},
            {"title": "Ensalada de espinacas, manzana y nueces", "detail": "Espinacas frescas con manzana y nueces.", "flags": ["high_fat"]},
            {"title": "Revuelto de espinacas y huevo", "detail": "Huevos revueltos con espinacas salteadas.", "flags": ["egg"]},
            {"title": "Crema de espinacas", "detail": "Crema ligera con puerro y caldo de verduras.", "flags": []},
        ],
    },
    "lechuga": {
        "label": "Lechuga",
        "aliases": ["ensalada", "ensaladas", "rucula", "escarola"],
        "ideas": [
            {"title": "Ensalada verde con limón", "detail": "Lechuga con aceite de oliva y limón.", "flags": []},
            {"title": "Ensalada de lechuga, tomate y aguacate", "detail": "Ensalada fresca con aguacate.", "flags": []},
            {"title": "Ensalada de lechuga con pollo a la plancha", "detail": "Lechuga con tiras de pollo y tomate.", "flags": ["meat"]},
        ],
    },
    "aguacate": {
        "label": "Aguacate",
        "aliases": ["aguacates", "palta"],
        "ideas": [
            {"title": "Tostada de aguacate", "detail": "Pan tostado con aguacate machacado y limón.", "flags": ["gluten", "high_carb"]},
            {"title": "Ensalada de aguacate y tomate", "detail": "Aguacate y tomate con aceite de oliva.", "flags": []},
            {"title": "Aguacate relleno de atún", "detail": "Medio aguacate con atún escurrido y cebolla.", "flags": ["fish", "high_sodium"]},
            {"title": "Guacamole con bastones de verdura", "detail": "Aguacate machacado con limón, zanahoria y pepino.", "flags": []},
        ],
    },
    "lentejas": {
        "label": "Lentejas",
        "aliases": ["lenteja"],
        "ideas": [
            {"title": "Lentejas guisadas con verduras", "detail": "Guiso con zanahoria, cebolla y pimiento.", "flags": ["high_carb"]},
            {"title": "Ensalada de lentejas con tomate y cebolla", "detail": "Lentejas cocidas con tomate, cebolla y limón.", "flags": ["high_carb"]},
            {"title": "Lentejas con arroz", "detail": "Lentejas guisadas con un puñado de arroz.", "flags": ["high_carb"]},
            {"title": "Hamburguesas de lentejas", "detail": "Lentejas machacadas con cebolla y al horno.", "flags": ["high_carb"]},
        ],
    },
    "garbanzos": {
        "label": "Garbanzos",
        "aliases": ["garbanzo"],
        "ideas": [
            {"title": "Ensalada de garbanzos con tomate y pepino", "detail": "Garbanzos cocidos con tomate, pepino y limón.", "flags": ["high_carb"]},
            {"title": "Hummus con bastones de verdura", "detail": "Garbanzos triturados con limón, ajo y aceite de oliva.", "flags": ["high_carb"]},
            {"title": "Garbanzos guisados con espinacas", "detail": "Guiso con espinacas y pimentón.", "flags": ["high_carb"]},
            {"title": "Garbanzos salteados con pimientos", "detail": "Garbanzos con pimiento asado y ajo.", "flags": ["high_carb"]},
        ],
    },
    "frijoles": {
        "label": "Frijoles",
        "aliases": ["frijol", "alubias", "habichuelas", "judias", "porotos"],
        "ideas": [
            {"title": "Frijoles guisados con cebolla", "detail": "Guiso con cebolla, ajo y pimentón.", "flags": ["high_carb"]},
            {"title": "Ensalada de frijoles con maíz y tomate", "detail": "Frijoles cocidos con maíz, tomate y limón.", "flags": ["high_carb"]},
            {"title": "Frijoles con arroz", "detail": "Frijoles guisados acompañados de arroz.", "flags": ["high_carb"]},
        ],
    },
    "queso": {
        "label": "Queso",
        "aliases": ["quesos", "queso fresco", "queso manchego", "requeson"],
        "ideas": [
            {"title": "Ensalada con queso fresco y tomate", "detail": "Queso fresco en dados con tomate y orégano.", "flags": ["dairy"]},
            {"title": "Queso a la plancha con verduras", "detail": "Loncha de queso a la plancha con calabacín.", "flags": ["dairy", "high_fat", "high_sodium"]},
            {"title": "Tostada de queso fresco y tomate", "detail": "Pan tostado con queso fresco y rodajas de tomate.", "flags": ["dairy", "gluten", "high_carb"]},
        ],
    },
    "yogur": {
        "label": "Yogur",
        "aliases": ["yogurt", "yogures", "kefir"],
        "ideas": [
            {"title": "Yogur con fresas y avena", "detail": "Yogur natural con fresas troceadas y copos de avena.", "flags": ["dairy", "high_carb", "gluten"]},
            {"title": "Yogur natural con fruta picada", "detail": "Yogur con manzana o plátano en dados.", "flags": ["dairy"]},
            {"title": "Salsa de yogur para verduras", "detail": "Yogur con limón y hierbas para acompañar verduras.", "flags": ["dairy"]},
        ],
    },
    "leche": {
        "label": "Leche",
        "aliases": ["lacteos", "lacteo", "nata"],
        "ideas": [
            {"title": "Batido de leche, plátano y avena", "detail": "Bebida cremosa sin azúcar añadido.", "flags": ["dairy", "high_carb", "gluten"]},
            {"title": "Leche con fruta", "detail": "Vaso de leche fría o caliente con fruta troceada.", "flags": ["dairy"]},
            {"title": "Crema de verduras con leche", "detail": "Puré suave de calabacín y patata con leche.", "flags": ["dairy", "high_carb"]},
        ],
    },
    "platano": {
        "label": "Plátano",
        "aliases": ["banana", "banano", "platanos"],
        "ideas": [
            {"title": "Plátano con yogur natural", "detail": "Plátano en rodajas con yogur y canela.", "flags": ["dairy"]},
            {"title": "Batido de plátano y leche", "detail": "Plátano batido con leche fría.", "flags": ["dairy"]},
            {"title": "Plátano asado con canela", "detail": "Plátano al horno con una pizca de canela.", "flags": []},
            {"title": "Avena con plátano y nueces", "detail": "Copos de avena cocidos con plátano y nueces.", "flags": ["high_carb", "gluten", "high_fat"]},
        ],
    },
    "manzana": {
        "label": "Manzana",
        "aliases": ["manzanas", "pera", "peras"],
        "ideas": [
            {"title": "Manzana con yogur y canela", "detail": "Manzana en dados con yogur natural.", "flags": ["dairy"]},
            {"title": "Ensalada de manzana, apio y nueces", "detail": "Manzana crujiente con apio y nueces.", "flags": ["high_fat"]},
            {"title": "Manzana asada con canela", "detail": "Manzana al horno con canela.", "flags": []},
            {"title": "Manzana con crema de cacahuete", "detail": "Rodajas de manzana con una cucharada de crema de cacahuete.", "flags": ["high_fat"]},
        ],
    },
    "fresa": {
        "label": "Fresas",
        "aliases": ["fresa", "frutos rojos", "frambuesas", "arandanos"],
        "ideas": [
            {"title": "Fresas con yogur natural", "detail": "Fresas troceadas con yogur y menta.", "flags": ["dairy"]},
            {"title": "Batido de fresas con leche", "detail": "Fresas batidas con leche fría.", "flags": ["dairy"]},
            {"title": "Ensalada de fresas y espinacas", "detail": "Espinacas frescas con fresas y un toque de limón.", "flags": []},
        ],
    },
    "avena": {
        "label": "Avena",
        "aliases": ["copos de avena", "porridge"],
        "ideas": [
            {"title": "Porridge de avena con fruta", "detail": "Copos cocidos con agua o bebida vegetal y fruta.", "flags": ["high_carb", "gluten"]},
            {"title": "Avena con leche y canela", "detail": "Avena cocida con leche y canela.", "flags": ["high_carb", "gluten", "dairy"]},
            {"title": "Galletas de avena y plátano", "detail": "Solo avena y plátano machacado, al horno.", "flags": ["high_carb", "gluten"]},
            {"title": "Avena con yogur y fresas", "detail": "Avena remojada con yogur y fresas.", "flags": ["high_carb", "gluten", "dairy"]},
        ],
    },
    "harina": {
        "label": "Harina",
        "aliases": ["harina de trigo", "trigo"],
        "ideas": [
            {"title": "Pan casero de harina integral", "detail": "Pan sencillo con harina integral, agua, sal y levadura.", "flags": ["gluten", "high_carb"]},
            {"title": "Tortitas de harina y huevo", "detail": "Tortitas a la plancha con harina, huevo y leche.", "flags": ["gluten", "high_carb", "egg", "dairy"]},
            {"title": "Verduras rebozadas al horno con harina de garbanzo", "detail": "Rebozado ligero sin gluten y al horno.", "flags": ["high_carb"]},
        ],
    },
    "tofu": {
        "label": "Tofu",
        "aliases": ["soja", "tempeh", "seitan"],
        "ideas": [
            {"title": "Tofu salteado con verduras", "detail": "Tofu en dados con pimiento, calabacín y salsa de soja.", "flags": ["high_sodium"]},
            {"title": "Tofu a la plancha con ensalada", "detail": "Tofu dorado con ensalada verde y limón.", "flags": []},
            {"title": "Tofu con arroz y pimientos", "detail": "Tofu salteado con arroz y pimiento.", "flags": ["high_carb", "high_sodium"]},
        ],
    },
    "champinon": {
        "label": "Champiñones",
        "aliases": ["champinon", "champinones", "setas", "hongo", "hongos"],
        "ideas": [
            {"title": "Champiñones salteados con ajo", "detail": "Champiñones laminados con ajo y perejil.", "flags": []},
            {"title": "Crema de champiñones", "detail": "Crema con caldo de verduras y un chorrito de aceite.", "flags": []},
            {"title": "Champiñones al horno con hierbas", "detail": "Bandaza al horno con romero y pimienta.", "flags": []},
            {"title": "Champiñones salteados con pollo", "detail": "Pollo en tiras con champiñones y cebolla.", "flags": ["meat"]},
        ],
    },
    "calabaza": {
        "label": "Calabaza",
        "aliases": ["auyama", "calabazas"],
        "ideas": [
            {"title": "Crema de calabaza", "detail": "Crema suave con puerro y aceite de oliva.", "flags": []},
            {"title": "Calabaza asada con canela", "detail": "Trozos al horno con canela.", "flags": []},
            {"title": "Calabaza salteada con pimientos", "detail": "Salteado de calabaza y pimiento.", "flags": []},
        ],
    },
    "pepino": {
        "label": "Pepino",
        "aliases": ["pepinos"],
        "ideas": [
            {"title": "Ensalada de pepino y tomate", "detail": "Pepino y tomate con aceite de oliva y limón.", "flags": []},
            {"title": "Pepino con yogur y eneldo", "detail": "Pepino en rodajas con salsa de yogur.", "flags": ["dairy"]},
            {"title": "Pepino salteado con ajo", "detail": "Pepino en bastones salteado con ajo.", "flags": []},
        ],
    },
    "maiz": {
        "label": "Maíz",
        "aliases": ["maiz", "mazorca", "elote", "palomitas"],
        "ideas": [
            {"title": "Ensalada de maíz, tomate y aguacate", "detail": "Maíz cocido con tomate, aguacate y limón.", "flags": ["high_carb"]},
            {"title": "Elote asado con limón", "detail": "Mazorca a la parrilla con limón y pimienta.", "flags": ["high_carb"]},
            {"title": "Maíz salteado con pimientos", "detail": "Maíz con pimiento y cebolla salteados.", "flags": ["high_carb"]},
        ],
    },
    "limon": {
        "label": "Limón",
        "aliases": ["limon", "limones", "lima"],
        "ideas": [
            {"title": "Limonada de agua y limón", "detail": "Agua con zumo de limón, sin azúcar añadido.", "flags": []},
            {"title": "Pollo al limón", "detail": "Pechuga al horno con zumo y rodajas de limón.", "flags": ["meat"]},
            {"title": "Pescado al limón", "detail": "Pescado blanco al horno con limón y perejil.", "flags": ["fish"]},
            {"title": "Ensalada con aliño de limón", "detail": "Ensalada verde con aceite de oliva y limón.", "flags": []},
        ],
    },
}

INGREDIENT_LABELS = sorted(item["label"] for item in INGREDIENTS.values())


# Palabras que delatan cada etiqueta en el texto de una receta.
FLAG_KEYWORDS = {
    "meat": [
        "pollo", "carne", "cerdo", "res", "ternera", "pavo", "cordero", "jamon",
        "chorizo", "salchicha", "tocino", "bacon", "embutido", "higado", "pato",
        "conejo", "costilla", "lomo", "albondiga", "morcilla", "salami",
    ],
    "fish": [
        "pescado", "salmon", "atun", "merluza", "bacalao", "tilapia", "sardina",
        "anchoa", "trucha", "dorada", "lubina", "jurel", "bonito", "robalo", "boqueron",
    ],
    "seafood": [
        "marisco", "gamba", "camaron", "langostino", "mejillon", "almeja",
        "calamar", "pulpo", "cangrejo", "jaiba", "ostion", "vieira",
    ],
    "egg": ["huevo", "clara", "yema"],
    "dairy": [
        "leche", "queso", "mantequilla", "nata", "yogur", "yogurt", "requeson",
        "kefir", "parmesano", "manchego", "cuajada", "lacteo",
    ],
    "honey": ["miel"],
    "gluten": [
        "trigo", "harina", "pan", "pasta", "fideo", "espagueti", "macarron",
        "cuscus", "cebada", "centeno", "avena", "cerveza", "galleta", "bizcocho",
        "seitan", "empanado", "rebozado",
    ],
    "sugar": [
        "azucar", "miel", "mermelada", "dulce", "postre", "pastel", "bizcocho",
        "galleta", "jarabe", "sirope", "panela", "refresco", "golosina", "chocolate",
    ],
    "high_carb": [
        "arroz", "pasta", "pan", "patata", "papa", "harina", "fideo", "espagueti",
        "lenteja", "garbanzo", "frijol", "alubia", "maiz", "avena", "platano",
        "quinoa", "cuscus", "tortilla", "boniato", "mijo", "panela",
    ],
    "high_fat": [
        "aceite", "mantequilla", "nata", "manteca", "frito", "frita", "freir",
        "rebozado", "rebozada", "empanado", "tocino", "chorizo", "mayonesa",
        "nuez", "nueces", "almendra", "almendras", "cacahuete", "pistacho",
        "avellana", "aguacate", "queso",
    ],
    "high_sodium": [
        "sal", "salado", "salada", "jamon", "chorizo", "tocino", "salami",
        "salchicha", "embutido", "anchoa", "aceituna", "soja", "caldo", "consome",
        "salsa", "queso", "precocinado", "conserva", "bacalao salado",
    ],
}

FLAG_LABELS = {
    "meat": "carne",
    "fish": "pescado",
    "seafood": "marisco",
    "egg": "huevo",
    "dairy": "lácteos",
    "honey": "miel",
    "gluten": "gluten",
    "sugar": "azúcar",
    "high_carb": "hidratos",
    "high_fat": "grasas",
    "high_sodium": "sodio",
}


def _word_re(word: str) -> re.Pattern:
    w = normalize(word)
    return re.compile(rf"(?<!\w){re.escape(w)}(?:s|es)?(?!\w)")


_FLAG_PATTERNS = {
    flag: [_word_re(w) for w in words] for flag, words in FLAG_KEYWORDS.items()
}


def text_flags(text: str) -> set[str]:
    clean = normalize(text)
    found = set()
    for flag, patterns in _FLAG_PATTERNS.items():
        if any(p.search(clean) for p in patterns):
            found.add(flag)
    return found


def find_ingredient(query: str) -> str | None:
    q = normalize(query)
    if not q:
        return None
    candidates = {q}
    if q.endswith("es") and len(q) > 3:
        candidates.add(q[:-2])
    if q.endswith("s") and len(q) > 3:
        candidates.add(q[:-1])
    for key, item in INGREDIENTS.items():
        names = {key, normalize(item["label"]), *(normalize(a) for a in item.get("aliases", []))}
        if names & candidates:
            return key
    # Búsqueda parcial: "pechuga de pollo" -> pollo, "queso fresco" -> queso.
    best: tuple[str, int] | None = None
    for key, item in INGREDIENTS.items():
        names = [key, normalize(item["label"]), *(normalize(a) for a in item.get("aliases", []))]
        for name in names:
            if len(name) < 3:
                continue
            if name in q or any(c in name for c in candidates if len(c) >= 3):
                if best is None or len(name) > best[1]:
                    best = (key, len(name))
    return best[0] if best else None


def _ingredient_terms(key: str | None, query: str) -> list[str]:
    terms = {normalize(query)}
    if key:
        item = INGREDIENTS[key]
        terms.add(key)
        terms.add(normalize(item["label"]))
        terms.update(normalize(a) for a in item.get("aliases", []))
    return [t for t in terms if len(t) >= 3]


def suggest(ingredient: str, diet_type: str = "omnivora", recipes: list[dict] | None = None) -> dict:
    """Ideas compatibles con la dieta para un ingrediente y recetas que lo usan."""
    info = diet_info(diet_type)
    excludes = set(info["excludes"])
    query = str(ingredient or "").strip()[:80]
    key = find_ingredient(query)

    result = {
        "query": query,
        "ingredient": INGREDIENTS[key]["label"] if key else query,
        "matched": key is not None,
        "diet_type": info["key"],
        "diet_label": info["label"],
        "ideas": [],
        "recipes": [],
        "message": "",
    }

    if key:
        ideas = [
            {"title": i["title"], "detail": i["detail"]}
            for i in INGREDIENTS[key]["ideas"]
            if not (excludes & set(i.get("flags", [])))
        ]
        result["ideas"] = ideas
        if not ideas:
            result["message"] = (
                f"«{result['ingredient']}» no encaja con la dieta {info['label'].lower()}. "
                "Prueba con otro ingrediente o consulta las pautas de la dieta."
            )
    elif query:
        result["message"] = (
            "No tengo ideas para ese ingrediente todavía. Prueba con otro o mira el recetario."
        )

    terms = _ingredient_terms(key, query) if query else []
    if terms and recipes:
        patterns = [re.compile(rf"(?<!\w){re.escape(t)}(?:s|es)?(?!\w)") for t in terms]
        for recipe in recipes:
            text = normalize(f"{recipe.get('title', '')}\n{recipe.get('ingredients', '')}")
            if not any(p.search(text) for p in patterns):
                continue
            flags = text_flags(text)
            if flags & excludes:
                continue
            result["recipes"].append({
                "id": recipe.get("id"),
                "title": recipe.get("title", ""),
                "ingredients": recipe.get("ingredients", ""),
            })

    return result
