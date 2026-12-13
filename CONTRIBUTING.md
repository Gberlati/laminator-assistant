# Contribuir a Laminator Assistant

## Preparar el entorno

Usá Python 3.11 o superior y [uv](https://docs.astral.sh/uv/). Las pruebas usan datos sintéticos, un ejecutable simulado y una conexión MCP local por `stdio`. Podés correrlas sin instalar un laminador.

```sh
uv sync --locked
uv run ruff check
uv run ruff format --check
uv run pytest -q
uv build
```

## Extender el proyecto

- Para crear una **operación**, registrá la función con `@tool` y asegurate de importar su módulo desde [api.py](src/laminator/api.py). Los tipos y la descripción de la función definen el contrato compartido por la terminal y MCP.
- Para integrar un **motor**, agregá el identificador a `Backend` en [core.py](src/laminator/core.py), registrá el ejecutable en [engines.py](src/laminator/engines.py) y definí los comandos en [jobs.py](src/laminator/jobs.py).
- Incluí una **prueba** que reproduzca el problema o demuestre la función nueva. Para cambios en el contrato, revisá [las pruebas de la terminal y MCP](tests/test_transports.py).

Guardá las salidas locales en `out/`. Evitá incluir perfiles personales, configuraciones, proyectos y G-code en los commits.
