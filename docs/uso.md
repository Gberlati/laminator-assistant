# Guía de la terminal

Ejecutá los comandos desde la raíz del repositorio después de la [instalación](../README.md#instalación). Usá `uv run laminator --help` para listar las operaciones y `uv run laminator slice --help` para consultar las opciones de laminado.

## Crear un proyecto 3MF y G-code

`slice` acepta STL, OBJ y proyectos 3MF sin laminar. Con `--active` usa la última selección guardada en el laminador. Si cambiaste los ajustes en la aplicación, guardalos antes de consultar `current`.

```sh
uv run laminator current
uv run laminator slice examples/cube.obj out/proyecto --active --action bundle
```

Revisá los perfiles, el motor, los comandos y el directorio de destino. Para ejecutar exactamente el plan revisado, reemplazá `HASH_DEL_PLAN` por el valor de `result.plan_hash`.

```sh
uv run laminator slice examples/cube.obj out/proyecto --active --action bundle \
  --execute --plan-hash HASH_DEL_PLAN
uv run laminator verify out/proyecto
```

Si cambian las entradas, los perfiles resueltos, las versiones registradas, el destino o los comandos, la ejecución se cancela. Cada trabajo requiere un directorio nuevo. `manifest.json` registra los archivos y sus hashes SHA-256. Si `verify` devuelve `matches: false`, revisá `changed_or_missing`.

### Elegir la salida

| `--action` | Resultado |
| --- | --- |
| `gcode` | G-code por placa. Es la opción predeterminada |
| `project` | Proyecto editable `project.3mf` |
| `bundle` | Proyecto 3MF con G-code incorporado, G-code plano y ajustes |
| `settings` | Ajustes combinados de máquina, proceso, filamentos y proyecto |
| `stl`, `stls` | Exportación de geometría STL |
| `info` | Información del modelo |
| `mesh`, `paint` | Inspección estructurada si el motor la admite |

Con `--extra` podés añadir modelos. `--plate 0` procesa todas las placas. Consultá los [motores disponibles](motores.md) para elegir otro laminador.

### Cambiar los ajustes de un trabajo

Podés combinar `--active` con perfiles explícitos o elegir todos los perfiles por nombre. Reemplazá los nombres del ejemplo por los de tu catálogo. Para usar varios filamentos en la familia Orca, repetí `--filament`.

```sh
uv run laminator slice examples/cube.obj out/orca --backend orca \
  --machine 'Flashforge Creator 5 0.4 nozzle' \
  --process '0.20mm Standard @FF C5' --filament 'Generic PLA @FF C5' \
  --set layer_height=0.16 --set 'sparse_infill_density=18%' \
  --option rotate=45 --option scale=1.1
```

`--set` cambia ajustes de impresión. `--option` controla operaciones como rotación, escala y distribución en la placa. Consultá los valores efectivos en `settings.json` y los perfiles individuales en `presets/`.

## Inspeccionar un trabajo

También podés analizar un G-code existente sin instalar un laminador. El visor muestra las trayectorias XY y aproxima los arcos I/J con segmentos. La capa 0 corresponde al inicio y la primera capa impresa es la 1. Para archivos con más de un millón de segmentos, generá la vista con `--layer N`.

```sh
uv run laminator gcode out/proyecto/plate_1.gcode
uv run laminator view out/proyecto/plate_1.gcode --layer 2 --limit 12
uv run laminator preview out/proyecto/plate_1.gcode out/vista.html
uv run laminator settings out/proyecto/plate_1.gcode --query speed
```

Para revisar un 3MF ya laminado o extraer una placa, usá los siguientes comandos.

```sh
uv run laminator inspect-project out/proyecto/project.3mf
uv run laminator settings out/proyecto/settings.json --query support
uv run laminator extract out/proyecto/project.3mf out/copia.gcode --plate 1
uv run laminator extract out/proyecto/project.3mf out/ajustes.json
```

El análisis es estático. Antes de imprimir, comprobá que máquina, boquilla, superficie y material coincidan con tu equipo. La verificación de archivos no simula el firmware.

## Guardar y comparar perfiles

`profiles` busca en el catálogo. `profile` resuelve los valores heredados y permite filtrarlos con `--query`. Usá un nombre exacto, la ruta de un JSON individual o una revisión guardada. Si hay nombres duplicados, elegí la ruta que devuelve `profiles`.

```sh
uv run laminator profiles --kind process --query Standard
uv run laminator profile process '0.20mm Standard @FF C5' --query speed
uv run laminator import-profile process '0.20mm Standard @FF C5' detalle
uv run laminator edit-profile detalle --expected 1 --set layer_height=0.16 --set wall_loops=3
uv run laminator history --tag detalle
uv run laminator diff detalle 1 2
uv run laminator export-profile process '@detalle:2' out/detalle.json --name 'Detalle 0.16'
uv run laminator restore detalle 1 --expected 2
```

- `@detalle` apunta a la última revisión. `@detalle:2` conserva la referencia a la segunda.
- `restore` crea una revisión adicional. `--expected` detecta cambios simultáneos.
- Para editar valores por extrusor, pasá la lista completa en JSON, por ejemplo `--set 'nozzle_temperature=["210","215"]'`.
- Las revisiones se guardan en SQLite bajo `~/.local/share/laminator`. Usá `LAMINATOR_HOME` para elegir otra carpeta.

Para instalar una copia, cerrá el laminador y revisá el destino con `uv run laminator install-profile process '@detalle:2' 'Detalle local'`. Agregá `--execute` para crear el JSON y volvé a abrir la aplicación. Si tu versión o cuenta no reconoce la copia, importá el archivo generado con `export-profile` desde la interfaz gráfica.

## Acceso directo al motor

```sh
uv run laminator open out/proyecto/project.3mf
uv run laminator native --backend orca -- --info examples/cube.obj
```

`open` inicia la aplicación. `native` muestra el comando previsto. Agregá `--execute` antes del separador `--` para ejecutarlo. Usá solo entradas de confianza porque esta ruta omite los controles de archivos, scripts y manifiestos del flujo gestionado.

[Volver al inicio](../README.md)
