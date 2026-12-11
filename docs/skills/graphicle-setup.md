---
name: graphicle-setup
description: Instala y conecta Graphicle (grafo de conocimiento del código) en un proyecto — construye el grafo, instala hooks de git, conecta el MCP a OpenCode y actualiza AGENTS.md. Úsala al iniciar un proyecto o cuando el usuario pida "agrega graphicle", "conecta graphicle" o "haz el grafo".
---

# Añadir Graphicle a un proyecto

Graphicle (https://github.com/graphicle-ai/graphicle) es el grafo de código en
Rust. **No usar graphify** (el paquete Python antiguo). El grafo de código no
necesita API key ni modelo; todo queda local en `%LOCALAPPDATA%\Graphicle`
(Windows) o `~/.local/share/graphicle`.

## 1. Instalar

**Windows (preview)**, PowerShell:
```powershell
irm https://github.com/graphicle-ai/graphicle/releases/latest/download/install.ps1 | iex
```
Instala `graphicle.exe` y `graphicle-graph.exe` en
`%LOCALAPPDATA%\Programs\Graphicle\bin` y lo añade al PATH de usuario.
Tras instalar, en la sesión actual hay que refrescar el PATH:
```powershell
$env:Path = "$env:LOCALAPPDATA\Programs\Graphicle\bin;$env:Path"
```

**macOS**: `brew install graphicle-ai/tap/graphicle`
**Linux/macOS sin brew**: `curl -fsSL https://github.com/graphicle-ai/graphicle/releases/latest/download/install.sh | sh`

Verificar: `graphicle --version` y `graphicle doctor`.

## 2. Construir el grafo y los hooks

```bash
cd <proyecto>
graphicle setup --yes
```

Hace tres cosas:
1. Extrae el grafo de código (tree-sitter, local, sin modelo).
2. Instala hooks de git (`post-commit`, `post-merge`, `post-checkout`) para
   mantener el grafo al día.
3. Añade una sección `## Graphicle` a `AGENTS.md` entre marcadores
   `<!-- graphicle:start -->` / `<!-- graphicle:end -->` y deja un backup
   `AGENTS.md.graphicle-bak`.

## 3. Conectar el MCP a OpenCode

```bash
graphicle setup --yes --clients opencode
```
Escribe la entrada `graphicle-<proyecto>` en
`~/.config/opencode/opencode.json`. La sesión debe reiniciarse para que el
servidor MCP aparezca; luego las herramientas están en `tools["graphicle-<proyecto>"]`
(`query_graph`, `get_neighbors`, `shortest_path`, `god_nodes`, `recall_project`…).

Opcional — skill del motor para OpenCode:
```bash
graphicle graph install --platform opencode
```

## 4. Ajustes del repo

Añadir a `.gitignore`:
```
*.graphicle-bak
```
No ignorar `.graphicle/` si el equipo quiere compartir el grafo; ignorarlo si
prefiere reconstruirlo por máquina.

## 5. Verificar de verdad

1. `graphicle doctor` → `"ok": true`.
2. `graphicle setup` termina con `"freshness": {"state": "fresh"}`.
3. Consultar el grafo desde el agente:
   ```js
   await tools["graphicle-<proyecto>"].query_graph({ question: "donde se manejan los errores" })
   ```
   Debe devolver nodos con `src=` y `loc=L<número>`.
4. `graphicle ask "¿cómo está organizado el proyecto?"` en terminal.

## Notas y problemas

- **No** hace falta `GEMINI_API_KEY` ni `OPENAI_API_KEY` para el grafo de
  código. Solo la extracción semántica de documentos/imágenes usa modelo.
- Windows: usar `127.0.0.1` (no `localhost`) al hablar con el servidor local;
  los programas no están firmados con certificado de confianza (SmartScreen
  puede avisar).
- Si se actualiza graphicle, volver a ejecutar `graphicle setup` en cada repo y
  `graphicle doctor --fix`.
- `graphicle disconnect` deshace lo que añadió a agentes y repos (incluidos
  backups); `graphicle open` abre el grafo visual en el navegador.
- Tras cada commit los hooks sincronizan el grafo en segundo plano; no hace
  falta re-ejecutar `setup`.
