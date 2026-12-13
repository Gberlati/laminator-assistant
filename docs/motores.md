# Configurar el laminador

Elegí el motor con `--backend` en la terminal o con `backend` en MCP. El identificador predeterminado es `flash`.

| Motor | Identificador | Variable del ejecutable | Perfiles o configuración |
| --- | --- | --- | --- |
| Flash Studio / Orca-Flashforge | `flash` | `FLASHSTUDIO_BIN` | Catálogo local o JSON |
| OrcaSlicer | `orca` | `ORCASLICER_BIN` | Catálogo local o JSON |
| Bambu Studio | `bambu` | `BAMBUSTUDIO_BIN` | Catálogo local o JSON, experimental |
| PrusaSlicer | `prusa` | `PRUSASLICER_BIN` | `--config perfil.ini`, experimental |
| CuraEngine | `cura` | `CURAENGINE_BIN` | `--config maquina.def.json`, experimental |

PrusaSlicer y CuraEngine admiten un único STL u OBJ y producen G-code. Para conocer las opciones que ofrece tu instalación, consultá el propio motor.

```sh
uv run laminator doctor
uv run laminator capabilities --backend orca
uv run laminator current --backend orca
```

## Si falta el ejecutable o el catálogo

La variable `_BIN` tiene prioridad sobre la detección automática. Usá `_DATA` para indicar la carpeta de preferencias y `_PROFILES` para añadir un catálogo de perfiles JSON. En Codex, pasá las variables con [`--env`](mcp.md).

### Flash Studio en Linux

Laminator busca los lanzadores en el `PATH` y luego en `~/Applications`. Si tu AppImage tiene un nombre con versión, indicá la ruta completa. Si usás un lanzador que carga bibliotecas adicionales, apuntá a ese lanzador.

```sh
export FLASHSTUDIO_BIN="$HOME/Applications/flash-studio"
uv run laminator capabilities --backend flash
```

Con el motor Orca-Flashforge 2.3.2, el plan muestra en `profile_adjustments` las adaptaciones de las copias de trabajo. Los originales del catálogo se conservan.

- Un selector de paredes o relleno en cero se omite para heredar la asignación del modelo o del motor. El plan lo marca con `null`.
- Los campos de elevación de retracción ausentes se completan con `["nil"]` para evitar un cierre del motor.
- Si todos los extrusores usan la misma variante y el proceso solo declara la primera, se extiende esa variante a los demás.

### Flash Studio en macOS

Flash Studio 1.7.24 necesita OrcaSlicer para exportar un 3MF desde una malla o para laminarla con rotación o escala. OrcaSlicer prepara la geometría y las miniaturas. Flash Studio aplica sus perfiles y realiza la operación final. Revisá `project_adjustments`, en especial los cambios en la torre y los volúmenes de purga. Para generar G-code sin esas transformaciones alcanza con Flash Studio.

### OrcaSlicer con Flatpak

Desde la raíz del repositorio, usá el lanzador incluido para conservar el directorio del trabajo y permitir que el motor encuentre los perfiles.

```sh
export ORCASLICER_BIN="$PWD/scripts/orca-flatpak"
export ORCASLICER_DATA="$HOME/.var/app/com.orcaslicer.OrcaSlicer/config/OrcaSlicer"
uv run laminator current --backend orca
```

Guardá modelos y salidas en una carpeta accesible desde Flatpak, por ejemplo dentro de tu directorio personal. Flatpak tiene su propio `/tmp`.

### Catálogos de OrcaSlicer en formato OPC

Si tu distribución solo incluye catálogos binarios, podés descargar los perfiles JSON del [repositorio oficial de OrcaSlicer](https://github.com/OrcaSlicer/OrcaSlicer). Reemplazá la versión del ejemplo por la de tu motor.

```sh
version=2.5.3
uv run python scripts/orca_profiles.py --version "$version"
export ORCASLICER_PROFILES="${LAMINATOR_HOME:-$HOME/.local/share/laminator}/profiles/orca/$version"
uv run laminator profiles --backend orca --kind machine
```

El script descarga el código de esa versión e instala solo los JSON. En macOS puede detectar la versión del paquete de la aplicación si omitís `--version`.

[Volver al inicio](../README.md)
