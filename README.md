# Mi Familia — organizador familiar auto-alojado

Clon funcional auto-alojado de un organizador familiar tipo FamilyWall,
preparado para correr en una Raspberry Pi con Docker Compose.

## Fase 1 (implementada)

- **Calendario familiar** compartido, con un color por miembro (o "toda la familia")
- **Listas de compras y tareas** compartidas, con asignación a miembros
- **Actualización en tiempo real** (WebSocket): lo que añade uno, aparece en el resto
- **Login por miembro** (JWT). El primer registro crea la familia y su admin

## Fase 2 (implementada)

- **Recetario**: recetas con ingredientes y preparación, editables por todos
- **Plan de comidas semanal**: rejilla Desayuno/Comida/Cena × 7 días, navegación por semanas
- **Receta → lista de compra**: un clic manda los ingredientes a la lista "Compra semanal"
  (o a la lista de compras que elijas)

## Fase 3 (implementada)

- **Chat familiar** en tiempo real (WebSocket), con avatar y color por miembro;
  puedes borrar tus mensajes (o el admin cualquiera)
- **Galería de fotos y vídeos** con subida múltiple, cuadrícula, visor a pantalla
  completa, pies de foto y borrado (autor o admin). Almacenamiento local en `data/media`
- **Gestión de miembros**: el admin añade y elimina miembros; al eliminar, los
  eventos pasan a "toda la familia" y sus listas quedan sin asignar

## Fase 4 (implementada)

- **Presupuesto**: gastos por mes con categorías, quién pagó, total y barras por categoría
- **Documentos**: carpetas (colegio, salud, casa…), subida múltiple, descarga y borrado
- **Contactos**: directorio familiar con teléfono/email clicables
- **Cumpleaños**: fecha por miembro, chip 🎂 en el calendario cada año y
  contador de "Próximos cumpleaños" en la pestaña Familia

## Stack

| Capa      | Tecnología                                        |
| --------- | ------------------------------------------------- |
| Backend   | FastAPI + SQLModel + SQLite + WebSockets (Python) |
| Frontend  | Svelte 5 + Vite (PWA-ready, ligero)               |
| Despliegue| Docker Compose (nginx + uvicorn)                  |

## Desarrollo local

```bash
# Terminal 1 — backend
cd backend
uv venv .venv
uv pip install --python .venv -r requirements.txt   # o pip install -r requirements.txt
.venv/Scripts/uvicorn app.main:app --reload         # Windows
# .venv/bin/uvicorn app.main:app --reload           # Linux/Mac

# Terminal 2 — frontend
cd frontend
npm install
npm run dev        # http://localhost:5173 (proxyea /api al 8000)
```

Abre http://localhost:5173, registra el primer usuario (será el admin) y
añade miembros.

## Producción (Raspberry Pi / cualquier Docker host)

```bash
# Genera una clave propia ANTES:
#   python -c "import secrets; print(secrets.token_hex(32))"
# y ponla en docker-compose.yml (SECRET_KEY)

docker compose up -d --build
```

- App en `http://<ip-de-la-pi>:8080`
- API y WebSocket se sirven bajo la misma URL (`/api/...`) vía nginx
- Los datos (SQLite) persisten en el volumen `backend-data`

## Fase 6 (implementada) — "CRM del hogar"

- **Registro del hogar 🏠**: vehículos (seguro), inventario con garantías,
  suscripciones (renovaciones), pólizas y mascotas — con coste, proveedor y
  **estados de vencimiento** (⚠️ en 30 días / vencido)
- **Tarjeta "Esta semana"** en el muro: eventos, citas médicas y vencimientos de los próximos 7 días
- **Buscador global** indexa también Salud y Registro del hogar

## Fase 5 (implementada)

- **Muro de Actividad (Dashboard inicial)**: feed cronológico estilo red social
  familiar — mensajes, fotos, eventos y gastos unificados, con editor para publicar
  y barra lateral (próximos eventos, cumpleaños, compras, gasto del mes)
- **Salud 🩺**: citas médicas por miembro (doctor, lugar, estado, notas) y
  **expediente médico** por persona: alergias, condiciones, medicación, vacunas y notas
- **Perfil de usuario**: nombre, apellidos y foto de perfil (recorte cuadrado
  automático), visibles en el menú, el chat y el muro

## Asistente de comandos (muro)

El editor del muro entiende frases en español y las convierte en acciones
(todo local, sin servicios de IA):

- **Gastos** — *"pagué 20 de gasolina"* → gasto de 20€ en Coche
  (detecta supermercado, gasolina, taller, farmacia, restaurante, regalos, colegio…)
- **Listas** — *"añade leche a la lista"*, *"compra pan"*, *"se acabó el papel"* → ítem en Compras o Tareas
- **Tareas** — *"recuérdame llamar al fontanero"*, *"tengo que pagar el agua"* → lista Tareas
- **Eventos** — *"agenda partido el jueves a las 5 de la tarde"*, *"el 15 de enero"*,
  *"la semana que viene"*, *"todos los lunes"* → evento en el calendario, con recurrencia
- **Citas médicas** — *"cita con el dentista el martes a las 10"* → cita en Salud
- **Expediente médico** — *"anota alergia a la penicilina para daniel"* → entrada en su expediente
- **Deudas** — *"le debo 20 a Juan"*, *"Juan me debe 15"* → registro en Deudas
- **Despensa** — *"mete 2 litros de leche en la nevera"* → ítem en la ubicación indicada
- **Asignación** — *"… para daniel"* al final asigna el evento/ítem a ese miembro
- Si no reconoce comando, lo publica como mensaje del muro como siempre

El intent detectado se muestra como tarjeta antes de crear ("Crear" para
confirmar). Funciona también con el dictado por voz del muro.

## Documentos con Papra 🗂️

- La pestaña **Documentos** está conectada a tu instancia de Papra
  (https://documentos.l20j45.us): listar, subir (múltiple), descargar y borrar,
  con búsqueda a texto completo y OCR de Papra
- **Papra es el repositorio central**: todo lo subido desde la app lleva
  automáticamente el tag **`family`** (más una etiqueta opcional que escribas
  al subir); listar y buscar **solo alcanza documentos con tag `family`** —
  lo que subas directo en Papra sin tag queda privado e invisible a la app
- **Ingesta por carpeta**: `papra-data/ingestion/<org>/` en la Pi — suelta
  ahí escaneos/archivos y Papra los procesa y les asigna `family` solo
  (regla de etiquetado `ingesta → family`, sin condiciones)
- La **API key de Papra vive solo en el backend** (`PAPRA_API_KEY` en `.env`
  junto al compose); el frontend nunca la ve — todo pasa por `/api/papra/*`
- Variables: `PAPRA_URL`, `PAPRA_API_KEY`, `PAPRA_ORG_ID` (opcional; por defecto
  se usa la primera organización de la clave)

## Próximas fases

7. Horario (rejilla semanal recurrente tipo "semana A/semana B") y Mapa (Tauri Android con GPS real)

## Estructura

```
backend/          FastAPI (app/, Dockerfile, requirements.txt)
frontend/         Svelte 5 (src/, Dockerfile, nginx.conf)
docker-compose.yml
```
