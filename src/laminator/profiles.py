"""Read-only native catalogs, materialized presets and append-only local revisions."""

import hashlib
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .core import (
    Backend,
    Error,
    Kind,
    Settings,
    encode,
    home,
    page,
    read_json,
    source,
    target,
    tool,
    write_json,
)
from .engines import ENGINES

IDS = {
    "machine": "printer_settings_id",
    "process": "print_settings_id",
    "filament": "filament_settings_id",
}
PRIVATE = {
    "print_host",
    "print_host_webui",
    "flashforge_serial_number",
    "printer_agent",
    "printhost_apikey",
    "printhost_password",
    "printhost_user",
    "printhost_cafile",
}


def clean(data):
    return {key: value for key, value in data.items() if key not in PRIVATE}


def no_scripts(data):
    for key, value in data.items():
        if key.replace("-", "_") in {"post_process", "post_processing_scripts"} and value not in (
            None,
            "",
            [],
            [""],
        ):
            raise Error("post_process", "El perfil contiene scripts de posprocesamiento externos")


@contextmanager
def database():
    home().mkdir(exist_ok=True, parents=True, mode=0o700)
    conn = sqlite3.connect(home() / "profiles.sqlite", timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS revisions (
                tag TEXT, revision INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP,
                backend TEXT, kind TEXT, message TEXT, sha256 TEXT, body TEXT,
                PRIMARY KEY(tag, revision))""")
            yield conn
    finally:
        conn.close()


def save(tag, backend, kind, body, message, expected):
    if not re.fullmatch(r"[\w.-]{1,96}", tag):
        raise Error("tag", "Usá de 1 a 96 letras, números, guiones, puntos o guiones bajos")
    text = encode(body)
    digest = hashlib.sha256(text.encode()).hexdigest()
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT * FROM revisions WHERE tag=? ORDER BY revision DESC LIMIT 1", (tag,)
        ).fetchone()
        number = row["revision"] if row else 0
        if expected is not None and number != expected:
            raise Error(
                "conflict",
                "El historial cambió o el nombre ya existe",
                expected=expected,
                current=number,
            )
        if row and (row["kind"], row["backend"]) != (kind, backend):
            raise Error("conflict", "El motor y el tipo son fijos para cada historial")
        db.execute(
            """INSERT INTO revisions(tag, revision, backend, kind, message, sha256, body)
                      VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (tag, number + 1, backend, kind, message, digest, text),
        )
    return dict(
        ref=f"@{tag}:{number + 1}", revision=number + 1, sha256=digest, kind=kind, backend=backend
    )


def revision(tag, number=None):
    with database() as db:
        row = db.execute(
            """SELECT * FROM revisions WHERE tag=? AND (? IS NULL OR revision=?)
                             ORDER BY revision DESC LIMIT 1""",
            (tag, number, number),
        ).fetchone()
    if not row:
        raise Error("missing_revision", f"No existe la revisión de {tag}", revision=number)
    return row


@dataclass(frozen=True)
class Preset:
    kind: str
    name: str
    vendor: str
    path: Path
    origin: str


def roots(backend):
    engine = ENGINES[backend]
    yield engine.data() / "system"
    if configured := os.getenv(engine.env.removesuffix("_BIN") + "_PROFILES"):
        yield Path(configured).expanduser().resolve()
    if binary := engine.path():
        yield binary.parent.parent / "Resources/profiles"
        yield binary.parent.parent / "resources/profiles"
    if backend == "orca":
        yield home() / "profiles" / "orca" / (engine.app_version() or "current")


class Catalog:
    def __init__(self, backend):
        self.backend = backend
        self.entries = {}
        if ENGINES[backend].family != "orca":
            raise Error("unsupported", "Este motor utiliza --config con un archivo nativo")
        for path in sorted((ENGINES[backend].data() / "user").glob("*/*/*.json")):
            if path.parent.name in IDS:
                self.add(Preset(path.parent.name, path.stem, path.parent.parent.name, path, "user"))
        for root in dict.fromkeys(roots(backend)):
            for manifest in sorted(root.glob("*.json")):
                data = read_json(manifest)
                for kind in IDS:
                    for item in data.get(kind + "_list", []):
                        rel = Path(item["sub_path"])
                        if rel.is_absolute() or ".." in rel.parts or rel.suffix != ".json":
                            continue
                        self.add(
                            Preset(
                                kind,
                                item["name"],
                                manifest.stem,
                                root / manifest.stem / rel,
                                "system",
                            )
                        )

    def add(self, entry):
        self.entries.setdefault((entry.kind, entry.name, entry.vendor, entry.origin), entry)

    def lookup(self, kind, name, vendor=None):
        choices = [p for p in self.entries.values() if p.kind == kind and p.name == name]
        if vendor:
            local = [p for p in choices if p.vendor == vendor]
            choices = local or [p for p in choices if p.origin == "system"]
        if not choices:
            raise Error(
                "missing_profile",
                f"No se encontró {kind} «{name}»",
                backend=self.backend,
                hint="Usá profiles o una ruta JSON",
            )
        if len(choices) > 1:
            raise Error(
                "ambiguous", f"Usá la ruta completa de {name}", paths=[str(p.path) for p in choices]
            )
        return choices[0]

    def _flatten(self, entry, chain):
        if entry.path in chain or len(chain) >= 48:
            raise Error("cycle", f"Herencia circular o muy profunda en {entry.name}")
        data = clean(read_json(entry.path))
        if data.get("type", entry.kind) != entry.kind:
            raise Error("kind", f"El archivo no es un perfil {entry.kind}")
        if data.get("from") == "project" or data.get("name") == "project_settings":
            raise Error("kind", "Se esperaba un perfil individual, no la configuración combinada")
        merged = {}
        parent = data.pop("inherits", None)
        includes = data.pop("include", data.pop("includes", []))
        for name in ([parent] if parent else []) + (
            [includes] if isinstance(includes, str) else includes
        ):
            base = self.lookup(entry.kind, name, entry.vendor)
            merged.update(self._flatten(base, chain + [entry.path]))
        merged.update(data)
        merged.update(name=data.get("name", entry.name), type=entry.kind)
        return merged

    def resolve(self, kind, ref):
        if ref.startswith("@"):
            tag, _, number = ref[1:].partition(":")
            row = revision(tag, int(number) if number else None)
            if row["kind"] != kind or row["backend"] != self.backend:
                raise Error("kind", "La revisión corresponde a otro tipo de perfil o motor")
            return json.loads(row["body"])
        if ref.lower().endswith(".json"):
            path = source(ref, (".json",))
            entry = next(
                (p for p in self.entries.values() if p.path == path),
                Preset(kind, path.stem, "", path, "file"),
            )
            if entry.kind != kind:
                raise Error("kind", f"El archivo no es un perfil {kind}")
        else:
            entry = self.lookup(kind, ref)
        result = self._flatten(entry, [])
        result[IDS[kind]] = [result["name"]] if kind == "filament" else result["name"]
        return result


def apply(data, changes):
    result = dict(data)
    for key, value in changes.items():
        if not re.fullmatch("[a-zA-Z][a-zA-Z0-9_]*", key) or key in (
            PRIVATE
            | set(IDS.values())
            | {"inherits", "include", "includes", "type", "name", "from"}
        ):
            raise Error("setting", f"Clave reservada o inválida: {key}")
        if value is None:
            result.pop(key, None)
            continue
        if isinstance(result.get(key), list) and not isinstance(value, list):
            if len(result[key]) > 1:
                raise Error("setting", f"{key} requiere una lista explícita")
            value = [value]

        def scalar(v):
            if isinstance(v, bool):
                return str(int(v))
            if not isinstance(v, (str, float, int)):
                raise Error("setting", f"Valor inválido en {key}")
            return str(v)

        result[key] = [scalar(v) for v in value] if isinstance(value, list) else scalar(value)
    no_scripts(result)
    return result


@tool()
def current(backend: Backend = "flash"):
    """Lee la selección guardada al cerrar o guardar la aplicación, sin exponer credenciales."""
    engine = ENGINES[backend]
    path = engine.data() / (engine.config + ".conf")
    if not path.is_file():
        raise Error("no_selection", f"No hay una selección guardada en {path}")
    data = read_json(path)
    selected = data.get("presets", {})
    machine = selected.get("machine", selected.get("printer"))
    for preset in data.get("orca_presets", []) or []:
        if preset.get("machine") == machine:
            selected = {**selected, **preset}
            break
    materials = [
        v for k, v in sorted(selected.items()) if re.fullmatch(r"filament(_\d+)?", k) and v
    ]
    beds = {
        "1": "Cool Plate",
        "2": "Engineering Plate",
        "3": "High Temp Plate",
        "4": "Textured PEI Plate",
        "5": "Textured Cool Plate",
        "6": "Supertack Plate",
    }
    bed = beds.get(str(selected.get("curr_bed_type")))
    return dict(
        machine=machine,
        process=selected.get("process", selected.get("print")),
        bed=bed,
        filament=materials,
        backend=backend,
    )


@tool()
def profiles(
    backend: Backend = "flash",
    kind: Kind | None = None,
    query: str = "",
    user_only: bool = False,
    offset: int = 0,
    limit: int = 40,
):
    """Busca perfiles nativos por nombre, tipo o fabricante. Usá history para los versionados."""
    catalog = Catalog(backend)
    items = [
        dict(name=p.name, kind=p.kind, vendor=p.vendor, origin=p.origin, path=str(p.path))
        for p in catalog.entries.values()
        if (not kind or p.kind == kind)
        and (not user_only or p.origin == "user")
        and query.casefold() in (p.name + " " + p.vendor).casefold()
    ]
    return page(items, offset, limit)


@tool("kind", "ref")
def profile(kind: Kind, ref: str, backend: Backend = "flash", query: str = ""):
    """Lee todos los ajustes heredados por nombre nativo, ruta JSON o @alias[:revisión]."""
    data = Catalog(backend).resolve(kind, ref)
    return {k: v for k, v in data.items() if query.casefold() in k.casefold()}


@tool("kind", "ref", "tag", write=True)
def import_profile(kind: Kind, ref: str, tag: str, backend: Backend = "flash", message: str = ""):
    """Copia un perfil nativo, JSON o @alias en la primera revisión local de un alias nuevo."""
    body = Catalog(backend).resolve(kind, ref)
    no_scripts(body)
    return save(tag, backend, kind, body, message or f"Import {ref}", 0)


@tool("tag", write=True)
def edit_profile(tag: str, changes: Settings, expected: int, message: str = ""):
    """Crea una revisión con cambios clave/valor. expected es la revisión vigente. null quita la clave."""
    row = revision(tag)
    body = apply(json.loads(row["body"]), changes)
    return save(tag, row["backend"], row["kind"], body, message, expected)


@tool("tag", "number", write=True)
def restore(tag: str, number: int, expected: int):
    """Recupera una revisión creando otra, sin borrar el historial."""
    row = revision(tag, number)
    return save(
        tag, row["backend"], row["kind"], json.loads(row["body"]), f"Restore {number}", expected
    )


@tool()
def history(tag: str | None = None, offset: int = 0, limit: int = 40):
    """Lista revisiones locales, con hash SHA-256, fecha UTC y mensaje."""
    with database() as db:
        rows = db.execute(
            """SELECT tag, revision, created, backend, kind, message, sha256
                             FROM revisions WHERE ? IS NULL OR tag=? ORDER BY rowid DESC""",
            (tag, tag),
        )
        return page([dict(r) for r in rows], offset, limit)


@tool("tag", "before", "after")
def diff(tag: str, before: int, after: int):
    """Compara ajustes de dos revisiones de un perfil."""
    a, b = (json.loads(revision(tag, n)["body"]) for n in (before, after))
    return {
        key: dict(before=a.get(key), after=b.get(key))
        for key in sorted(a.keys() | b.keys())
        if a.get(key) != b.get(key)
    }


@tool("kind", "ref", "output", write=True)
def export_profile(
    kind: Kind, ref: str, output: str, backend: Backend = "flash", name: str | None = None
):
    """Exporta JSON nativo autónomo, con nombre opcional para importar una copia en la aplicación."""
    body = named_copy(kind, ref, backend, name)
    path = target(output, ".json")
    write_json(path, body)
    return dict(path=str(path), name=body["name"], settings=len(body))


def named_copy(kind, ref, backend, name):
    body = Catalog(backend).resolve(kind, ref)
    no_scripts(body)
    if name:
        body.update(name=name, **{"from": "User"})
        body[IDS[kind]] = [name] if kind == "filament" else name
        body.pop("setting_id", None)
    return body


@tool("kind", "ref", "name", write=True)
def install_profile(
    kind: Kind,
    ref: str,
    name: str,
    backend: Backend = "flash",
    account: str = "default",
    execute: bool = False,
):
    """Planifica instalar una copia JSON en un catálogo user existente. Con execute crea un perfil nuevo y nunca reemplaza archivos. Cerrá la aplicación antes de instalar y reabrila después."""
    if not re.fullmatch(r"[\w @().+-]{1,96}", name) or name.startswith(".") or name != name.strip():
        raise Error("name", "Nombre inválido para el perfil local")
    if not re.fullmatch(r"[\w-]+", account):
        raise Error("account", "Identificador de cuenta inválido")
    user = ENGINES[backend].data() / "user"
    directory = user / account
    if not directory.is_dir() or directory.is_symlink() or (directory / kind).is_symlink():
        raise Error("account", "Usá un directorio de usuario existente", path=str(directory))
    catalog = Catalog(backend)
    if any(
        p.kind == kind and p.name.casefold() == name.casefold() for p in catalog.entries.values()
    ):
        raise Error("exists", "Ya existe un perfil con ese nombre")
    body = named_copy(kind, ref, backend, name)
    path = directory / kind / (name + ".json")
    if path.exists() or path.is_symlink():
        raise Error("exists", "Ya existe el archivo")
    if execute:
        write_json(target(str(path), ".json"), body)
    return dict(dry_run=not execute, path=str(path), name=name, settings=len(body))
