---
name: human-commit
description: Hace commits tras cada iteración de trabajo como lo haría un humano: atómicos, verificados, en español y sin rastro de IA. Úsala al terminar una feature, un fix o una tanda de cambios, antes de pasar a la siguiente tarea.
---

# Commit humano por iteración

Un commit por **unidad lógica de trabajo terminada y verificada**. No un commit
por archivo, no un commit gigante al final del día.

## Cuándo

- Al terminar una feature completa (backend + frontend + docs).
- Al terminar un fix que se puede describir en una frase.
- Antes de empezar otra tarea no relacionada.
- Nunca a mitad de una migración o con el build roto.

## Flujo

1. **Verificar antes de commitear** (lo que aplique al proyecto):
   ```bash
   cd frontend && pnpm build
   cd frontend && pnpm check   # svelte-check: 0 errores (detecta nombres no declarados)
   cd backend && .venv/Scripts/python -c "from app.main import app; print(len(app.routes))"
   ```
   Si hay tests o smoke tests, correrlos. Build roto = no hay commit.

2. **Revisar qué entra**:
   ```bash
   git status --short
   git diff --stat
   git diff            # leer lo que se va a commitear
   ```
   - No mezclar cambios propios con cambios ajenos o de otra tarea.
   - Si hay archivos que no van (`.env`, `data/`, `dist/`, `node_modules/`,
     `*.graphicle-bak`), corregir `.gitignore` antes.

3. **Añadir y commitear**:
   ```bash
   git add -A            # o rutas concretas si el resto no pertenece al commit
   git -c user.name="<nombre>" -c user.email="<email>" commit -m "<asunto>" -m "<cuerpo>"
   ```
   Usar el autor del repo (`git log -1 --format='%an <%ae>'`); si no existe,
   el usuario configurado en el proyecto.

4. **Publicar** si hay remoto:
   ```bash
   git push
   ```
   Sin `--force`. Nunca `--amend` de un commit ya publicado.

5. **Confirmar** que quedó: `git log --oneline -1` y `git status --short` vacío.

## Formato del mensaje

- **Asunto**: máximo ~72 caracteres, imperativo, en español, sin punto final.
  Ejemplos: `Finanzas: ingresos y presupuesto por categoría`,
  `Listas: arregla el alta de categorías`, `Papra: filtra por tag family`.
- **Cuerpo** (si hace falta contexto): qué cambia y por qué, en bullets o
  párrafo corto. Explicar decisiones no obvias, no narrar el diff.
- Mencionar módulos con su nombre real (`Casa`, `Finanzas`, `Papra`).

```
Finanzas: ingresos, límites por categoría y balance

- Nuevo router /api/finance: ingresos, resumen y vista anual
- Límite mensual por categoría con alerta de exceso
- Presupuesto.svelte reescrito con gráfico anual
```

## Prohibiciones

- Nada de `Co-authored-by`, `Generated with`, emojis de IA ni firmas
  automáticas: el commit debe parecer de una persona.
- Nada de "wip", "fix", "cambios", "update" como asunto.
- Nada de commitear secretos, tokens, claves de API o bases de datos.
- Nada de `git add .` sin mirar antes `git status` si hay archivos sospechosos.
- Nada de commits que rompan el build "para arreglarlo después".

## Ejemplo de iteración completa

```bash
# ... terminar el módulo de finanzas ...
cd frontend && npm run build          # ✓ compila
cd .. && git status --short           # revisar
git add -A
git -c user.name="daniel rojas" -c user.email="l20j45@users.noreply.github.com" \
    commit -m "Finanzas: ingresos, presupuesto por categoría y balance" \
           -m "- Router /api/finance (ingresos, resumen, anual)
- Límites mensuales con alerta de exceso
- Vista con balance y gráfico anual"
git push
git log --oneline -1
```
