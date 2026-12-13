"""Bounded 3MF reads. Never extract archive paths to disk."""

import json
import re
import shutil
from contextlib import contextmanager
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from .core import Error, page, read_json, sha, source, target, tool, write_json
from .profiles import clean, no_scripts

PLATE = re.compile(r"Metadata/plate_(\d+)\.gcode", re.I)
GCODE = (".gcode", ".gco", ".g", ".3mf")
PROJECT = "Metadata/project_settings.config"


@contextmanager
def archive(path):
    try:
        with ZipFile(path) as zipfile:
            names = zipfile.namelist()
            if len(names) != len(set(names)) or len(names) > 50000:
                raise Error("archive", "Contenido duplicado o demasiadas entradas en 3MF")
            yield zipfile
    except (BadZipFile, RuntimeError, NotImplementedError) as exc:
        raise Error("archive", f"3MF inválido: {exc}")


def project(path: Path):
    with archive(path) as z:
        names = z.namelist()
        plates = sorted(int(m[1]) for n in names if (m := PLATE.fullmatch(n)))
        data = {}
        if PROJECT in names:
            if z.getinfo(PROJECT).file_size > 16_000_000:
                raise Error("size", "Configuración de proyecto demasiado grande")
            data = json.loads(z.read(PROJECT).decode("utf-8-sig"))
            if not isinstance(data, dict):
                raise Error("format", "La configuración del proyecto debe ser un objeto JSON")
        return dict(
            plates=plates,
            models=[p for p in names if p.lower().endswith(".model")],
            settings=clean(data),
        )


@contextmanager
def gcode_stream(path: Path, plate: int):
    if path.suffix.lower() == ".3mf":
        with archive(path) as z:
            item = next(
                (
                    p
                    for p in z.infolist()
                    if (m := PLATE.fullmatch(p.filename)) and int(m[1]) == plate
                ),
                None,
            )
            if not item:
                raise Error("plate", f"No hay G-code en la placa {plate}")
            if item.file_size > 2_000_000_000:
                raise Error("size", "G-code de más de 2 GB")
            with z.open(item) as stream:
                yield stream
    else:
        if plate != 1:
            raise Error("plate", "Un G-code plano tiene una sola placa")
        with path.open("rb") as stream:
            yield stream


@tool("input")
def inspect_project(input: str):
    """Inspecciona un 3MF sin abrir el laminador. Identifica placas con G-code, modelos y perfiles."""
    path = source(input, (".3mf",))
    data = project(path)
    settings = data.pop("settings")
    keys = [
        "printer_settings_id",
        "print_settings_id",
        "filament_settings_id",
        "layer_height",
        "nozzle_diameter",
        "filament_diameter",
        "filament_type",
        "version",
    ]
    return dict(
        **data,
        path=str(path),
        settings_count=len(settings),
        presets={k: settings[k] for k in keys if k in settings},
    )


def file_settings(path):
    if path.suffix.lower() == ".3mf":
        return project(path)["settings"]
    if path.suffix.lower() == ".json":
        return clean(read_json(path))
    # Slicer comments preserve serialized text. Do not guess array delimiters or types.
    result = {}
    in_block = False
    with gcode_stream(path, 1) as stream:
        while line := stream.readline(2_000_001):
            if len(line) > 2_000_000:
                raise Error("size", "Línea demasiado larga")
            if not line.startswith(b";"):
                continue
            comment = line[1:].strip()
            if comment in (b"CONFIG_BLOCK_START", b"prusaslicer_config = begin"):
                in_block = True
            elif comment in (b"CONFIG_BLOCK_END", b"prusaslicer_config = end"):
                break
            elif in_block and b"=" in comment:
                key, value = comment.split(b"=", 1)
                if re.fullmatch(rb"[A-Za-z0-9_]+", key.strip()):
                    result[key.strip().decode()] = value.strip().decode(errors="replace")
                if len(result) > 5000:
                    raise Error("size", "Demasiados ajustes de G-code")
    return clean(result)


@tool("input")
def settings(input: str, query: str = "", offset: int = 0, limit: int = 50):
    """Busca ajustes en 3MF, JSON o en el bloque de configuración de un G-code de texto."""
    data = file_settings(source(input, (*GCODE, ".json")))
    return page(
        [dict(key=k, value=data[k]) for k in sorted(data) if query.casefold() in k.casefold()],
        offset,
        limit,
    )


@tool("input", "output", write=True)
def extract(input: str, output: str, plate: int = 1):
    """Exporta ajustes de un 3MF o G-code a .json o copia el G-code original de una placa a .gcode."""
    path = source(input, GCODE)
    if output.lower().endswith(".json"):
        data = file_settings(path)
        if not data:
            raise Error("settings", "El proyecto no contiene ajustes")
        no_scripts(data)
        dest = target(output, ".json")
        write_json(dest, data)
    else:
        with gcode_stream(path, plate) as stream:
            dest = target(output, ".gcode")
            with dest.open("xb") as out:
                try:
                    shutil.copyfileobj(stream, out)
                except Exception:
                    dest.unlink(missing_ok=True)
                    raise
    return dict(path=str(dest), sha256=sha(dest), bytes=dest.stat().st_size)
