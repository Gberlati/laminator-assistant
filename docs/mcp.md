# Usar Laminator desde un agente

Seguí la [instalación](../README.md#instalación) y registrá el servidor desde la raíz del repositorio. Codex inicia el proceso local por entrada y salida estándar (`stdio`).

```sh
codex mcp add laminator -- "$PWD/.venv/bin/laminator-mcp"
codex mcp get laminator
```

Si necesitás [rutas personalizadas](motores.md), agregá las variables al registro. Este ejemplo combina Flash Studio y OrcaSlicer de Flatpak en Linux.

```sh
codex mcp add laminator \
  --env FLASHSTUDIO_BIN="$HOME/Applications/flash-studio" \
  --env ORCASLICER_BIN="$PWD/scripts/orca-flatpak" \
  --env ORCASLICER_DATA="$HOME/.var/app/com.orcaslicer.OrcaSlicer/config/OrcaSlicer" \
  -- "$PWD/.venv/bin/laminator-mcp"
```

Otros clientes pueden ejecutar `uv --directory /ruta/absoluta/laminator-assistant run --locked laminator-mcp`. El proceso usa los permisos de quien lo inicia. Conectalo únicamente a clientes de confianza.

## Planificar y ejecutar

1. Consultá `doctor`, `capabilities` y `current`. Para elegir otros perfiles, buscá con `profiles` y revisá los ajustes con `profile`.
2. Llamá a `slice` con rutas absolutas y un directorio de salida nuevo. El ejemplo genera un plan.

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

3. Revisá `commands`, `engines`, `profiles`, `profile_adjustments` y `output` en `result`. Para ejecutar, repetí la solicitud con `execute` en `true` y copiá `result.plan_hash` en `plan_hash`. Si cambia el plan, revisá la nueva versión.
4. Comprobá que `verify` devuelva `matches: true`. Inspeccioná los ajustes con `settings` y las trayectorias con `gcode`, `view` o `preview`.

## Consultar las herramientas

```sh
uv run laminator schema
uv run laminator schema slice
```

La terminal y MCP comparten esquemas. Los nombres usan guiones en la terminal y guiones bajos en MCP, por ejemplo `inspect-project` e `inspect_project`. Los comandos `native` y `open` son exclusivos de la terminal.

Cada respuesta incluye `schema_version`, `version`, `operation`, `ok` y `result` o `error`. MCP entrega el objeto en `structuredContent` y marca los errores con `isError`. La terminal devuelve código de salida 2 si hay un error.

[Volver al inicio](../README.md)
