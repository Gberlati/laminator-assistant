# Laminator Assistant

CLI y servidor MCP local para trabajar con laminadores de impresión 3D. Ambos usan los mismos esquemas y devuelven JSON. Podés consultar perfiles de máquina, proceso y filamento, guardar revisiones, laminar y revisar el G-code por capa. Los archivos se procesan en tu computadora. No se envían trabajos a impresoras.

[![Tests](https://github.com/Gberlati/laminator-assistant/actions/workflows/tests.yml/badge.svg)](https://github.com/Gberlati/laminator-assistant/actions/workflows/tests.yml)

## Inicio rápido

Necesitás Python 3.11 o superior, [uv](https://docs.astral.sh/uv/) y el laminador que vayas a usar. El visor y las herramientas de lectura de G-code funcionan sin laminador.

```sh
git clone https://github.com/Gberlati/laminator-assistant.git
cd laminator-assistant
uv sync --locked
uv run laminator doctor
uv run laminator current
uv run laminator profiles --kind process --user-only
```

Para probar Flash Studio con la última selección guardada en la aplicación, revisá primero el plan. Agregá `--execute` para escribir en un directorio nuevo.

```sh
uv run laminator slice examples/cube.obj out/prueba --active
uv run laminator slice examples/cube.obj out/prueba --active --execute
uv run laminator gcode out/prueba/plate_1.gcode
uv run laminator view out/prueba/plate_1.gcode --layer 2 --limit 12
uv run laminator preview out/prueba/plate_1.gcode out/prueba.html
uv run laminator verify out/prueba
```

Abrí `out/prueba.html` en tu navegador para ver las trayectorias XY. Cada trabajo registra comandos, versiones, hashes SHA-256 y archivos resultantes en `manifest.json`. Revisá siempre la compatibilidad de máquina, boquilla, superficie y material antes de imprimir. El análisis es estático y no simula el firmware.

## Motores

| ID | Motor | Alcance |
| --- | --- | --- |
| `flash` | Flash Studio / Orca-Flashforge | Predeterminado. Probado en macOS con Flash Studio 1.7.24 |
| `orca` | OrcaSlicer | Probado en macOS con 2.5.3 |
| `bambu` | Bambu Studio | Adaptador experimental de la familia Orca |
| `prusa` | PrusaSlicer | Adaptador experimental para G-code con `--config perfil.ini` |
| `cura` | CuraEngine | Adaptador experimental para G-code con `--config maquina.def.json` |

Para ver las opciones reales de tu versión usá `uv run laminator capabilities --backend orca`. Se pueden indicar rutas con `FLASHSTUDIO_BIN`, `ORCASLICER_BIN`, `BAMBUSTUDIO_BIN`, `PRUSASLICER_BIN` y `CURAENGINE_BIN`. Para cambiar la carpeta de preferencias o de perfiles JSON reemplazá el sufijo `_BIN` por `_DATA` o `_PROFILES`.

En Linux también se buscan lanzadores ejecutables como `~/Applications/flash-studio` después del PATH. Si usás una AppImage con versión en el nombre, indicá su ruta con `FLASHSTUDIO_BIN` o apuntá al lanzador que configura sus bibliotecas. Las consultas de versión se ejecutan en una carpeta temporal porque algunos motores escriben `result.json` incluso con `--help`.

Probado con Flash Studio 1.7.6 en Linux, motor Orca-Flashforge 2.3.2 y Creator 5. Para ese motor en Linux, revisá `profile_adjustments` en el plan de laminado. El valor `null` indica que se omitió un selector de paredes o relleno en cero para que el motor use el del modelo o su valor predeterminado. Se completan los campos de elevación de retracción ausentes con `["nil"]` y se extiende la variante de proceso única cuando todos los extrusores usan la misma variante. Estos cambios se aplican a las copias del trabajo antes de calcular los hashes. Los perfiles del catálogo se conservan intactos.

Algunas compilaciones de Orca usan catálogos binarios OPC. Si faltan perfiles, `uv run python scripts/orca_profiles.py --version 2.5.3` descarga el código de esa versión del [repositorio de OrcaSlicer](https://github.com/OrcaSlicer/OrcaSlicer) e instala únicamente los JSON en el directorio local de Laminator. Usá la versión de tu motor. En macOS se detecta la versión del bundle si omitís el parámetro.

## Perfiles con historial

`profiles` busca en los catálogos de la aplicación. `profile` resuelve la herencia de un perfil y permite filtrar claves con `--query`. Podés usar un nombre exacto, la ruta del JSON individual o una revisión guardada. Si hay nombres duplicados, usá la ruta devuelta por `profiles`.

```sh
uv run laminator profiles --kind process --query 'Standard'
uv run laminator profile process '0.20mm Standard @FF C5' --query speed
uv run laminator import-profile process '0.20mm Standard @FF C5' detalle
uv run laminator edit-profile detalle --expected 1 --set layer_height=0.16 --set wall_loops=3
uv run laminator history --tag detalle
uv run laminator diff detalle 1 2
uv run laminator export-profile process '@detalle:2' out/detalle.json --name 'Detalle 0.16'
uv run laminator restore detalle 1 --expected 2
```

El ejemplo usa un perfil de Creator 5. Elegí perfiles de tu impresora. `@detalle` apunta a la revisión más reciente y `@detalle:2` siempre recupera la segunda. `restore` crea una revisión adicional. `--expected` detecta cambios simultáneos. Para ajustes por extrusor, pasá la lista completa en JSON, por ejemplo `--set 'nozzle_temperature=["210","215"]'`. Cada revisión contiene una copia de los ajustes heredados y su hash. Los datos se guardan en SQLite dentro de `~/.local/share/laminator` o `LAMINATOR_HOME`.

Para añadir una copia al catálogo de usuario existente, cerrá la aplicación y revisá el destino con `uv run laminator install-profile process '@detalle:2' 'Detalle local'`. Agregá `--execute` para crear el JSON y volvé a abrir el laminador. El comando rechaza nombres ocupados. El reconocimiento del archivo depende de la versión y la cuenta elegidas. Podés usar `export-profile` para importar la copia desde la interfaz gráfica.

## Laminado, ajustes y proyectos

`slice` admite STL, OBJ y proyectos 3MF sin laminar. Con `--extra` podés agregar modelos. `--plate 0` procesa todas las placas. En la familia Orca podés repetir `--filament` para especificar más de uno. La selección guardada de `--active` se puede combinar con perfiles explícitos. Los cambios de una sesión de GUI sin guardar pueden no figurar en esa selección.

```sh
uv run laminator slice examples/cube.obj out/orca-demo --backend orca \
  --machine 'Flashforge Creator 5 0.4 nozzle' \
  --process '0.20mm Standard @FF C5' --filament 'Generic PLA @FF C5' \
  --set layer_height=0.16 --set 'sparse_infill_density=18%' \
  --option rotate=45 --option scale=1.1 --action bundle
```

Revisá el plan y repetí el comando con `--execute`. Si agregás `--plan-hash` con el valor de `result.plan_hash`, se cancela la ejecución ante cambios de entradas, perfiles resueltos, versiones registradas, directorio o comandos. Los ajustes de `--set` se envían al motor como argumentos de configuración. `--option` admite opciones de trabajo como `arrange=1`, `orient=1` y `ensure-on-bed=true`. Revisá `settings.json` para conocer los valores efectivos.

| `--action` | Resultado en el directorio del trabajo |
| --- | --- |
| `gcode` | G-code por placa y, en la familia Orca, ajustes efectivos |
| `project` | Proyecto editable `project.3mf` |
| `bundle` | Proyecto 3MF con G-code incorporado, G-code plano y ajustes |
| `settings` | Ajustes combinados de máquina, proceso, filamentos y proyecto |
| `stl`, `stls` | Exportación nativa de STL |
| `info` | Información de geometría del motor |
| `mesh`, `paint` | Inspección estructurada cuando la versión de Orca lo admite |

En macOS con Flash Studio 1.7.24, exportar un 3MF desde una malla o laminarla con rotación o escala requiere OrcaSlicer como auxiliar. El plan muestra los dos motores. Orca prepara geometría y miniaturas, se incorporan los ajustes originales de Flash y Flash realiza la operación final. Revisá `project_adjustments` si aparecen ajustes que el motor cambió al leer el proyecto, en particular la torre de purga y los volúmenes de purga. Para G-code sin esas transformaciones alcanza con Flash Studio.

```sh
uv run laminator inspect-project out/orca-demo/project.3mf
uv run laminator settings out/orca-demo/settings.json --query support
uv run laminator settings out/orca-demo/plate_1.gcode --query speed
uv run laminator extract out/orca-demo/project.3mf out/copia.gcode --plate 1
uv run laminator extract out/orca-demo/project.3mf out/proyecto.json
uv run laminator open out/orca-demo/project.3mf --backend orca
```

Los ajustes combinados y los comentarios del G-code sirven para inspección. Para reutilizar perfiles individuales usá los JSON de `presets/` del trabajo. Los 3MF ya laminados se pueden inspeccionar y extraer. El visor cuenta las capas desde 1 y separa el inicio como 0. Los arcos XY con centro I/J se aproximan por segmentos. Para trabajos de más de un millón de segmentos, generá una vista con `--layer N`.

`uv run laminator native --backend orca -- --info examples/cube.obj` muestra cómo pasar argumentos nativos sin un shell. Para ejecutarlos, agregá `--execute` **antes** del separador `--`. Este acceso directo y `open` son exclusivos del CLI. Los argumentos nativos no tienen los controles de rutas, scripts ni manifiestos del flujo gestionado. Usá únicamente entradas de confianza.

## MCP por stdio

```sh
codex mcp add laminator -- "$PWD/.venv/bin/laminator-mcp"
uv run laminator schema slice
```

En Linux, si además tenés OrcaSlicer instalado con Flatpak, podés registrar ambos motores con este comando desde la raíz del repositorio. Flash Studio sigue siendo el motor predeterminado. Usá `backend: "orca"` para elegir OrcaSlicer y guardá las entradas y salidas en rutas accesibles desde Flatpak, por ejemplo dentro de tu directorio personal. Flatpak tiene su propio `/tmp`.

```sh
codex mcp add laminator \
  --env FLASHSTUDIO_BIN="$HOME/Applications/flash-studio" \
  --env ORCASLICER_BIN="$PWD/scripts/orca-flatpak" \
  --env ORCASLICER_DATA="$HOME/.var/app/com.orcaslicer.OrcaSlicer/config/OrcaSlicer" \
  -- "$PWD/.venv/bin/laminator-mcp"
```

Otros clientes pueden ejecutar `uv --directory /ruta/absoluta/laminator-assistant run --locked laminator-mcp`. Usá rutas absolutas en las consultas. El servidor tiene los permisos locales de quien lo inicia. Conectalo únicamente a clientes de confianza.

### Flujo para agentes

1. Consultá `doctor`, `capabilities` y `current`. Buscá perfiles con `profiles` y confirmá los valores con `profile`.
2. Planificá con `slice`. Revisá `result.commands`, `result.profiles`, `result.engines` y `result.output`.
3. Repetí los argumentos con `execute: true` y el `plan_hash` recibido. Usá un directorio nuevo en cada trabajo.
4. Consultá `verify`, `settings`, `gcode`, `view` y `preview` antes de compartir el resultado.

Ejemplo de argumentos MCP para `slice` con Flash Studio.

```json
{
  "input": "/ruta/pieza.stl",
  "output": "/ruta/trabajos/pieza-001",
  "backend": "flash",
  "active": true,
  "action": "gcode",
  "changes": {"wall_loops": 3, "sparse_infill_density": "18%"},
  "options": {"arrange": 1},
  "execute": false
}
```

Las operaciones usan guiones bajos en MCP y guiones medios en el CLI. `uv run laminator schema` lista el contrato de las 20 herramientas. La respuesta incluye `schema_version`, `version`, `operation`, `ok` y `result` o `error`. El CLI devuelve código 2 ante un error. El servidor devuelve `structuredContent` e indica los errores con `isError`. Un resultado de `verify` con `matches: false` identifica archivos cambiados o ausentes. Los hashes comprueban igualdad con el manifiesto local y no certifican que una pieza sea imprimible.

## Desarrollo

```sh
uv run pytest -q
uv run ruff check
uv run ruff format --check
uv build
```

Las pruebas usan datos sintéticos, un ejecutable de prueba y una conexión MCP real por stdio. Para extender la integración, registrá el motor en `engines.py`, agregá su ID al tipo `Backend` y conectá la construcción del comando en `jobs.py`. Las funciones registradas con `@tool` se exponen automáticamente en ambos transportes. Mantené los archivos personales, proyectos y perfiles locales fuera de los commits.

## Licencia

[MIT](LICENSE) para el código de este proyecto. Cada laminador y sus perfiles se distribuyen por separado bajo sus propias licencias.
