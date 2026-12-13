# Laminator Assistant

CLI y servidor MCP local para trabajar con laminadores de impresión 3D. Ambos usan los mismos esquemas y devuelven JSON. Podés consultar perfiles de máquina, proceso y filamento, guardar revisiones, laminar y revisar el G-code por capa. Los archivos se procesan en tu computadora. No se envían trabajos a impresoras.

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

Algunas compilaciones de Orca usan catálogos binarios OPC. Si faltan perfiles, `uv run python scripts/orca_profiles.py --version 2.5.3` descarga el código de esa versión del [repositorio de OrcaSlicer](https://github.com/OrcaSlicer/OrcaSlicer) e instala únicamente los JSON en el directorio local de Laminator. Usá la versión de tu motor. En macOS se detecta la versión del bundle si omitís el parámetro.

## MCP por stdio

```sh
codex mcp add laminator -- "$PWD/.venv/bin/laminator-mcp"
uv run laminator schema slice
```

Otros clientes pueden ejecutar `uv --directory /ruta/absoluta/laminator-assistant run --locked laminator-mcp`. Usá rutas absolutas en las consultas. El servidor tiene los permisos locales de quien lo inicia. Conectalo únicamente a clientes de confianza.

## Licencia

[MIT](LICENSE) para el código de este proyecto. Cada laminador y sus perfiles se distribuyen por separado bajo sus propias licencias.
