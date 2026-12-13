# Laminator Assistant

[![Tests](https://github.com/Gberlati/laminator-assistant/actions/workflows/tests.yml/badge.svg)](https://github.com/Gberlati/laminator-assistant/actions/workflows/tests.yml)

Prepará modelos para impresión 3D desde la terminal o desde Codex. Laminator usa tu laminador local para generar G-code y proyectos 3MF. También podés comparar perfiles y ver las trayectorias capa por capa en el navegador.

**Flash Studio** es el motor predeterminado. Podés elegir [OrcaSlicer u otro motor](docs/motores.md). Los trabajos quedan en tu computadora y no se envían a la impresora.

## Instalación

Necesitás [uv](https://docs.astral.sh/uv/) y Python 3.11 o superior. Para laminar, instalá también el motor que quieras usar. El visor y el análisis de G-code funcionan de forma independiente.

```sh
git clone https://github.com/Gberlati/laminator-assistant.git
cd laminator-assistant
uv sync --locked
uv run laminator doctor
```

Buscá `available: true` en el motor elegido. Si no aparece, [configurá la ruta del ejecutable](docs/motores.md).

## Usar con Codex

Desde la raíz del repositorio, registrá el servidor MCP y comprobá la configuración.

```sh
codex mcp add laminator -- "$PWD/.venv/bin/laminator-mcp"
codex mcp get laminator
```

En una sesión nueva de Codex, podés pedirle algo así.

> Usá Laminator para revisar mi perfil de Flash Studio. Prepará un plan para laminar `examples/cube.obj` y mostrame qué máquina, material y altura de capa usarías.

## Laminar desde la terminal

Guardá tu selección de máquina, proceso y filamento en Flash Studio. Consultá la selección y revisá el plan del cubo de ejemplo.

```sh
uv run laminator current
uv run laminator slice examples/cube.obj out/cubo --active
```

Si los perfiles son correctos, ejecutá el plan y abrí `out/cubo.html` en el navegador. Elegí un directorio de salida nuevo para cada trabajo.

```sh
uv run laminator slice examples/cube.obj out/cubo --active --execute
uv run laminator verify out/cubo
uv run laminator preview out/cubo/plate_1.gcode out/cubo.html
```

## Guías

- [Motores](docs/motores.md) · Rutas, AppImage, Flatpak y compatibilidad.
- [Uso desde la terminal](docs/uso.md) · Perfiles, revisiones, laminado, proyectos 3MF y G-code.
- [Integración MCP](docs/mcp.md) · Configuración, herramientas y ejecución de un plan desde un agente.
- [Desarrollo](CONTRIBUTING.md) · Pruebas, empaquetado y nuevos motores.

[Licencia MIT](LICENSE). Cada laminador y sus perfiles tienen su propia licencia.
