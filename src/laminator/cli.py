"""CLI generated from the exact input schemas advertised over MCP."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from . import __version__
from .api import operations, run
from .core import Error, encode, source
from .engines import ENGINES, probe


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Error("arguments", message)


class Pairs(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        settings = dict(getattr(namespace, self.dest, None) or {})
        if values.startswith("{"):
            try:
                settings.update(json.loads(values))
            except ValueError as exc:
                raise Error("json", str(exc))
        else:
            key, sep, val = values.partition("=")
            if not key or not sep:
                raise Error("arguments", f"{option_string} requiere clave=valor o un objeto JSON")
            try:
                settings[key] = json.loads(val)
            except ValueError:
                settings[key] = val
        setattr(namespace, self.dest, settings)


def build():
    parser = Parser(prog="laminator", description="Laminadores locales · CLI y MCP · salida JSON")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="operation", required=True)
    for name, op in operations.items():
        desc = op.description
        cmd = sub.add_parser(
            name.replace("_", "-"),
            help=desc.split(". ")[0],
            description=desc,
            argument_default=argparse.SUPPRESS,
            allow_abbrev=False,
        )
        schema = op.model.model_json_schema()
        for key, field in schema["properties"].items():
            args = {}
            spec = field.get("anyOf", [field])[0]
            kind = spec["type"]
            if "enum" in spec:
                args["choices"] = spec["enum"]
            if kind == "integer":
                args["type"] = int
            elif kind == "boolean":
                args["action"] = "store_true"
            elif kind == "object":
                args.update(action=Pairs, metavar="CLAVE=VALOR")
            elif kind == "array":
                args["action"] = "append"
            if key in op.positional:
                cmd.add_argument(key, **args)
            else:
                if "default" in field and field["default"] is not None:
                    args["help"] = "Por defecto: " + str(field["default"]).replace("%", "%%")
                flags = ["--" + key.replace("_", "-")]
                if key in ("changes", "options"):
                    flags.insert(0, "--set" if key == "changes" else "--option")
                cmd.add_argument(
                    *flags, dest=key, required=key in schema.get("required", []), **args
                )
    sub.add_parser("schema", help="Esquemas MCP/JSON de las operaciones").add_argument(
        "name", nargs="?"
    )
    sub.add_parser("mcp", help="Inicia el servidor MCP por stdio")
    native = sub.add_parser("native", help="Pasa argumentos literales al motor local después de --")
    native.add_argument("--backend", choices=ENGINES, default="flash")
    native.add_argument("--execute", action="store_true")
    native.add_argument("--timeout", type=int, default=300)
    native.add_argument("args", nargs=argparse.REMAINDER)
    launch = sub.add_parser("open", help="Abre un modelo o G-code en la interfaz del laminador")
    launch.add_argument("input")
    launch.add_argument("--backend", choices=ENGINES, default="flash")
    return parser


def local(command, args):
    if command == "schema":
        name = (args["name"] or "").replace("-", "_")
        if name and name not in operations:
            raise Error("unknown_tool", name)
        return {
            k: dict(
                description=op.description,
                inputSchema=op.model.model_json_schema(),
                readonly=op.readonly,
            )
            for k, op in operations.items()
            if not name or name == k
        }
    binary = probe(args["backend"])["path"]
    if command == "open":
        path = source(args["input"], (".gcode", ".gco", ".g", ".3mf", ".obj", ".stl"))
        if sys.platform == "darwin" and Path(binary).parents[2].suffix == ".app":
            argv = ["open", "-a", str(Path(binary).parents[2]), str(path)]
        else:
            argv = [binary, str(path)]
        proc = subprocess.Popen(
            argv,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
        return {"pid": proc.pid, "command": argv}
    argv = [binary, *args["args"][1:]] if args["args"][:1] == ["--"] else [binary, *args["args"]]
    if len(argv) < 2:
        raise Error("arguments", "Indicá argumentos nativos después de --")
    if not args["execute"]:
        return dict(dry_run=True, command=argv)
    try:
        proc = subprocess.run(
            argv, capture_output=True, timeout=args["timeout"], text=True, errors="replace"
        )
    except subprocess.TimeoutExpired:
        raise Error("timeout", "El proceso no terminó a tiempo")
    if proc.returncode:
        raise Error(
            "slicer",
            "Falló la CLI",
            exit_code=proc.returncode,
            stdout=proc.stdout[-4000:],
            stderr=proc.stderr[-4000:],
        )
    return dict(command=argv, stdout=proc.stdout, stderr=proc.stderr)


def main():
    payload = dict(version=__version__, schema_version=1)
    try:
        args = vars(build().parse_args())
        name = args.pop("operation").replace("-", "_")
        payload["operation"] = name
        if name == "mcp":
            from .server import main as serve

            return serve()
        if name in operations:
            payload = run(name, args)
        else:
            payload.update(ok=True, result=local(name, args))
    except Error as exc:
        payload.update(ok=False, error=exc.data)
    except (OSError, ValueError) as exc:
        payload.update(ok=False, error=dict(code="invalid_data", message=str(exc)))
    print(encode(payload), end="")
    return 0 if payload["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
