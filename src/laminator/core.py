"""Shared, typed operation registry for the CLI and MCP transports."""

import hashlib
import inspect
import json
import os
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError, create_model

from . import __version__

Backend = Literal["flash", "orca", "bambu", "prusa", "cura"]
Kind = Literal["machine", "process", "filament"]
Settings = dict[str, Any]


class Error(Exception):
    def __init__(self, code: str, message: str, **details):
        self.data = dict(code=code, message=message, **details)
        super().__init__(message)


def home() -> Path:
    return Path(os.getenv("LAMINATOR_HOME", "~/.local/share/laminator")).expanduser().resolve()


def source(path: str, extensions=()) -> Path:
    file = Path(path).expanduser().resolve()
    if not file.is_file():
        raise Error("missing_file", f"No existe el archivo {file}")
    if extensions and file.suffix.lower() not in extensions:
        raise Error("format", "Formato no admitido", allowed=list(extensions), path=str(file))
    return file


def target(path: str, extension: str) -> Path:
    file = Path(path).expanduser().absolute()
    if file.suffix.lower() != extension:
        raise Error("format", f"El destino debe terminar en {extension}")
    if file.exists() or file.is_symlink():
        raise Error("exists", f"El destino ya existe: {file}")
    file.parent.mkdir(parents=True, exist_ok=True)
    return file


def sha(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def encode(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"


def write_json(path: Path, data: Any):
    text = encode(data)
    with path.open("x", encoding="utf-8") as file:
        file.write(text)


def read_json(path: Path) -> dict:
    if path.stat().st_size > 32 * 1024 * 1024:
        raise Error("size", f"JSON demasiado grande: {path}")
    value = json.loads(path.read_text("utf-8-sig"))
    if not isinstance(value, dict):
        raise Error("format", f"Se esperaba un objeto JSON en {path}")
    return value


def page(data: list, offset: int, limit: int) -> dict:
    if offset < 0 or not 1 <= limit <= 500:
        raise Error("range", "offset >= 0 y limit entre 1 y 500")
    end = offset + limit
    return dict(
        total=len(data), next_offset=end if end < len(data) else None, items=data[offset:end]
    )


@dataclass
class Operation:
    fn: Callable
    model: type[BaseModel]
    description: str
    readonly: bool
    positional: tuple[str, ...]


operations: dict[str, Operation] = {}


def tool(*positional, write=False):
    def register(fn):
        fields = {}
        for name, param in inspect.signature(fn).parameters.items():
            default = ... if param.default is param.empty else param.default
            fields[name] = (param.annotation, default)
        model = create_model(
            fn.__name__ + "_args",
            __config__=ConfigDict(extra="forbid", strict=True, allow_inf_nan=False),
            **fields,
        )
        operations[fn.__name__] = Operation(fn, model, inspect.getdoc(fn), not write, positional)
        return fn

    return register


def run(name, arguments):
    base = {"schema_version": 1, "version": __version__, "operation": name}
    try:
        if name not in operations:
            raise Error("unknown_tool", "Operación desconocida", available=list(operations))
        op = operations[name]
        params = op.model.model_validate(arguments)
        result = op.fn(**params.model_dump())
        return {**base, "ok": True, "result": result}
    except Error as exc:
        detail = exc.data
    except ValidationError as exc:
        detail = {"code": "arguments", "message": str(exc)}
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, OverflowError) as exc:
        detail = {"code": "invalid_data", "message": str(exc)}
    return {**base, "ok": False, "error": detail}
