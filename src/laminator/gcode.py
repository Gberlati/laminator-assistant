"""Layer-aware text inspection and an offline XY preview for plain and embedded G-code."""

import json
import math
import re
from pathlib import Path

from .core import Error, source, target, tool
from .files import GCODE, gcode_stream

MARKER = re.compile(r"^;\s*(?:LAYER_CHANGE\b|CHANGE_LAYER\b|LAYER\s*:\s*-?\d+\b)", re.I)
CMD = re.compile(r"^(?:N\d+\s*)?([GMT])0*(\d+)(?![\d.])", re.I)
PARAM = re.compile(r"([XYZEFIJSR])\s*([-+]?(?:\d+\.?\d*|\.\d+))", re.I)
META = re.compile(
    r"^;\s*(total layers count|total layer number|filament used \[\w+\]|"
    r"filament cost|estimated printing time[^=:]*|filament_type|filament_diameter|"
    r"printer_settings_id|nozzle_diameter|layer_height|TIME|LAYER_COUNT)\s*[:=]\s*(.*)",
    re.I,
)


def lines(path, plate):
    with gcode_stream(path, plate) as stream:
        number = layer = 0
        while line := stream.readline(2_000_001):
            if len(line) > 2_000_000:
                raise Error("size", "Línea de G-code demasiado larga")
            if b"\x00" in line:
                raise Error("format", "Se necesita G-code de texto")
            text = line.decode("utf-8", errors="replace").rstrip("\r\n")
            number += 1
            if MARKER.match(text):
                layer += 1
            yield number, layer, text


@tool("input")
def view(
    input: str,
    plate: int = 1,
    layer: int | None = None,
    start: int = 1,
    limit: int = 60,
    query: str = "",
):
    """Lee líneas de G-code. Capas desde 1, inicio previo en 0. start es el número de línea absoluto."""
    if not 1 <= limit <= 500 or start < 1 or (layer is not None and layer < 0):
        raise Error("range", "Se requiere start >= 1, layer >= 0 y limit entre 1 y 500")
    result = []
    remaining = 50000
    for n, current, text in lines(source(input, GCODE), plate):
        if layer is not None and current > layer:
            break
        if (
            n < start
            or (layer is not None and current != layer)
            or query.lower() not in text.lower()
        ):
            continue
        if len(result) >= limit or remaining <= 0:
            return dict(lines=result, next_start=n)
        result.append(dict(number=n, layer=current, text=text[:4096], truncated=len(text) > 4096))
        remaining -= len(text)
    return dict(lines=result, next_start=None)


def arc(a, b, fields, clockwise):
    """Approximate G17 center-offset arcs. Other arc forms are reported as chords."""
    cx, cy = a[0] + fields.get("I", 0), a[1] + fields.get("J", 0)
    radius = math.hypot(a[0] - cx, a[1] - cy)
    start = math.atan2(a[1] - cy, a[0] - cx)
    end = math.atan2(b[1] - cy, b[0] - cx)
    angle = (end - start) % math.tau
    if clockwise:
        angle -= math.tau
    elif not angle:
        angle = math.tau
    count = min(360, max(2, math.ceil(abs(angle) * radius / 0.5)))
    for i in range(1, count):
        t = start + angle * i / count
        yield cx + radius * math.cos(t), cy + radius * math.sin(t)
    yield b


def scan(path, plate, draw=False, layer=None):
    xyz = [0.0, 0.0, 0.0]
    relative = e_relative = False
    extruder = 0.0
    n = current = moves = extrusions = arcs = segments = 0
    low, high = [math.inf] * 3, [-math.inf] * 3
    temp, meta, warnings, layers = {}, {}, set(), {}
    for n, current, raw in lines(path, plate):
        if raw.startswith(";"):
            if m := META.match(raw):
                meta[m[1].strip()] = m[2][:300]
            continue
        code = raw.split(";", 1)[0].strip().upper()
        if not (m := CMD.match(code)):
            continue
        cmd = m[1] + str(int(m[2]))
        if cmd in {"G90", "G91"}:
            relative = e_relative = cmd == "G91"
        elif cmd in {"M82", "M83"}:
            e_relative = cmd == "M83"
        elif cmd in {"G20", "G18", "G19", "G53", "G54", "G55"}:
            warnings.add(f"{cmd} no se simula en la vista XY")
        elif cmd in {"M104", "M109", "M140", "M190", "G92", "G0", "G1", "G2", "G3"}:
            values = {k: float(v) for k, v in PARAM.findall(code[m.end() :])}
            if any(not math.isfinite(x) or abs(x) > 1e12 for x in values.values()):
                raise Error("range", f"Coordenada inválida en línea {n}")
            if cmd.startswith("M"):
                val = values.get("S", values.get("R", 0))
                if val > 0:
                    temp[cmd] = max(val, temp.get(cmd, 0))
                continue
            reset = cmd == "G92"
            a = tuple(xyz[:2])
            for i, key in enumerate("XYZ"):
                if key in values:
                    xyz[i] = values[key] + (xyz[i] if relative and not reset else 0)
                    if not reset:
                        low[i] = min(low[i], xyz[i])
                        high[i] = max(high[i], xyz[i])
            previous = extruder
            if "E" in values:
                extruder = values["E"] + (previous if e_relative and not reset else 0)
            if reset:
                continue
            printing = extruder > previous
            moves += 1
            extrusions += int(printing)
            is_arc = cmd in {"G2", "G3"}
            arcs += int(is_arc)
            if not draw or (layer is not None and current != layer):
                continue
            b = tuple(xyz[:2])
            if a == b and not is_arc:
                continue
            points = [b]
            if is_arc:
                if "I" in values or "J" in values:
                    points = arc(a, b, values, cmd == "G2")
                else:
                    warnings.add("Arcos sin I/J representados por cuerdas")
            dest = layers.setdefault(current, [])
            for end in points:
                segments += 1
                if segments > 1_000_000:
                    raise Error("size", "Más de un millón de segmentos. Indicá una sola capa.")
                dest.extend([*(round(v, 4) for v in (*a, *end)), int(printing)])
                a = end
    if not moves:
        raise Error("gcode", "No se encontraron movimientos de G-code")
    if not current:
        warnings.add("No se detectaron marcadores de capa")
    if not extrusions:
        warnings.add("Sin avances de extrusor")
    if not temp:
        warnings.add("Sin temperaturas positivas explícitas")
    bounds = {key: [lo, hi] for key, lo, hi in zip("XYZ", low, high) if lo <= hi}
    return dict(
        lines=n,
        layers=current,
        movements=moves,
        extrusions=extrusions,
        arcs=arcs,
        endpoint_bounds_mm=bounds,
        max_temperatures_c=temp,
        metadata=meta,
        warnings=sorted(warnings),
    ), layers


@tool("input")
def gcode(input: str, plate: int = 1):
    """Resume capas, tiempo y material declarados, movimientos, extrusiones y temperaturas. Sin simular firmware."""
    return scan(source(input, GCODE), plate)[0]


@tool("input", "output", write=True)
def preview(input: str, output: str, plate: int = 1, layer: int | None = None):
    """Genera un visor HTML local de trayectorias XY con selector de capa, zoom y viajes."""
    info, layers = scan(source(input, GCODE), plate, True, layer)
    if not layers:
        raise Error("layer", "No se encontraron trayectorias XY en esa capa")
    html = Path(__file__).with_name("viewer.html").read_text("utf-8")
    data = json.dumps(layers, separators=(",", ":"), allow_nan=False)
    path = target(output, ".html")
    with path.open("x", encoding="utf-8") as file:
        file.write(html.replace("/*DATA*/", data))
    return dict(
        path=str(path), layers=list(layers)[:10], count=len(layers), warnings=info["warnings"]
    )
