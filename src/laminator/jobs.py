"""Plan native commands and keep each execution in a fresh, verifiable directory."""

import hashlib
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from zipfile import ZipFile

from . import __version__
from .core import Backend, Error, Settings, encode, read_json, sha, source, tool, write_json
from .engines import probe
from .files import PROJECT, project
from .gcode import scan
from .profiles import PRIVATE, Catalog, current, no_scripts

Action = Literal["gcode", "project", "bundle", "settings", "stl", "stls", "info", "mesh", "paint"]
MODELS = (".stl", ".obj", ".3mf")
# Paths, actions, logging and transport flags are owned by the job, not by model input.
OPTIONS = {
    "arrange",
    "orient",
    "scale",
    "rotate",
    "rotate-x",
    "rotate-y",
    "assemble",
    "convert-unit",
    "ensure-on-bed",
    "repetitions",
    "clone-objects",
    "allow-rotations",
    "allow-multicolor-oneplate",
    "avoid-extrusion-cali-region",
    "align-to-y-axis",
    "ground-face-normal",
    "ground-face-point",
    "ground-largest-face",
    "repair",
    "load-filament-ids",
    "skip-objects",
    "enable-timelapse",
    "min-save",
    "allow-newer-file",
    "skip-modified-gcodes",
    "load-defaultfila",
    "export-statistics",
    "mstpp",
    "mtcpp",
    "strict",
    "normative-check",
    "metadata-name",
    "metadata-value",
    "makerlab-name",
    "makerlab-version",
    "allow-mix-temp",
}
FINAL = {
    "strict",
    "export-statistics",
    "mstpp",
    "mtcpp",
    "normative-check",
    "enable-timelapse",
    "min-save",
}


def value(v):
    if isinstance(v, bool):
        return str(int(v))
    if isinstance(v, (str, int, float)) and not str(v).startswith("--"):
        return str(v)
    raise Error("setting", "Usá un valor de texto, booleano o numérico")


def flags(options, available):
    args = []
    for key, val in options.items():
        key = key.replace("_", "-")
        if key not in OPTIONS or key not in available:
            raise Error(
                "option",
                f"Opción de trabajo no disponible: {key}",
                allowed=sorted(OPTIONS & set(available)),
            )
        if isinstance(val, bool) and key not in ("arrange", "orient"):
            if val:
                args.append("--" + key)
        else:
            args.extend(["--" + key, value(val)])
    return args


def overrides(changes, available):
    args = []
    for name, val in changes.items():
        flag = name.replace("_", "-")
        if (
            not re.fullmatch("[a-z][a-z0-9-]*", flag)
            or flag in available
            or flag.replace("-", "_") in PRIVATE
            or flag.startswith(("post-process", "printhost", "output-"))
        ):
            raise Error("setting", f"Ajuste no permitido: {name}")
        args.append("--" + flag + "=" + value(val))
    return args


def resolve(backend, machine, process, filament, active, embedded, required, changes):
    if active:
        cfg = current(backend)
        if (
            (not machine or machine == cfg["machine"])
            and cfg["bed"]
            and "curr-bed-type" not in changes
        ):
            changes.setdefault("curr_bed_type", cfg["bed"])
        machine = machine or cfg["machine"]
        process = process or cfg["process"]
        filament = filament or cfg["filament"]
    if required and not embedded and not (machine and process and filament):
        raise Error(
            "profiles", "Indicá machine, process y filament, o active para la selección guardada"
        )
    files = {}
    if not (machine or process or filament):
        return files
    cat = Catalog(backend)
    for kind, ref in [("machine", machine), ("process", process)]:
        if ref:
            files[kind + ".json"] = cat.resolve(kind, ref)
    for index, ref in enumerate(filament):
        files[f"filament_{index + 1}.json"] = cat.resolve("filament", ref)
    for name, preset in files.items():
        no_scripts(preset)
        compatible = preset.get("compatible_printers", [])
        if (
            machine
            and name != "machine.json"
            and compatible
            and files["machine.json"]["name"] not in compatible
        ):
            raise Error(
                "incompatible",
                f"{preset['name']} no incluye la máquina elegida",
                compatible=compatible,
            )
    return files


def loaders(files):
    params = []
    for flag, prefix in (
        ("load-settings", ("machine", "process")),
        ("load-filaments", ("filament",)),
    ):
        paths = ["presets/" + name for name in files if name.startswith(prefix)]
        if paths:
            params += ["--" + flag, ";".join(paths)]
    return params


def identity(info):
    return {k: v for k, v in info.items() if k not in ("flags", "help")}


def prepare_flash_presets(engine, files):
    """Adapt only the job's resolved copies before computing the plan and preset hashes."""
    if (
        sys.platform != "linux"
        or engine["backend"] != "flash"
        or engine["engine_version"] != "Orca-Flashforge-2.3.2"
    ):
        return {}

    adjustments = {}
    process = files.get("process.json", {})
    # The GUI's automatic selectors are zero. Let the CLI inherit the model/default
    # assignment instead of forcing a particular spool or overriding a 3MF.
    for key in ("wall_filament", "solid_infill_filament", "sparse_infill_filament"):
        if process.get(key) in ("0", 0):
            del process[key]
            adjustments.setdefault("process.json", {})[key] = None

    machine = files.get("machine.json", {})
    ids = machine.get("printer_extruder_id", [])
    variants = machine.get("printer_extruder_variant", [])
    if (
        isinstance(ids, list)
        and len(ids) > 1
        and process.get("print_extruder_id") == ids[:1]
        and isinstance(variants, list)
        and len(variants) == len(ids)
        and process.get("print_extruder_variant") == variants[:1]
        and variants == variants[:1] * len(ids)
    ):
        expanded = {"print_extruder_id": ids, "print_extruder_variant": variants}
        process.update(expanded)
        adjustments.setdefault("process.json", {}).update(expanded)

    # Flash dereferences missing nullable lift options when expanding filament variants.
    for name, preset in files.items():
        if name.startswith("filament_"):
            for suffix in ("above", "below", "enforce"):
                key = "filament_retract_lift_" + suffix
                if key not in preset:
                    preset[key] = ["nil"]
                    adjustments.setdefault(name, {})[key] = preset[key]
    return adjustments


def orca_commands(engine, action, paths, files, plate, changes, options, directory):
    exporting = action in ("project", "bundle")
    slicing = action in ("gcode", "bundle")
    backend = engine["backend"]
    options = {k.replace("_", "-"): v for k, v in options.items()}
    mesh_input = all(p.suffix.lower() != ".3mf" for p in paths)
    transforming = bool(
        options.keys() & {"rotate", "rotate-x", "rotate-y", "scale", "convert-unit"}
    )
    if mesh_input and transforming:
        # These transforms may leave half of a centered object under the build surface.
        options.setdefault("ensure-on-bed", True)
    if mesh_input and action not in (
        "info",
        "mesh",
        "paint",
    ):
        options.setdefault("arrange", 1)
    available = engine["flags"]
    inputs = list(map(str, paths))
    commands, engines = [], [identity(engine)]
    load = loaders(files)
    # On macOS Flash 1.7.24 hangs in GLFW when asked to render thumbnails from a raw mesh.
    # Let Orca prepare an unsliced project once. Flash still applies its presets and slices.
    bootstrap = (
        backend == "flash"
        and sys.platform == "darwin"
        and (exporting or (transforming and slicing))
        and engine["app_version"] == "1.7.24"
        and mesh_input
    )
    if bootstrap:
        if transforming and not options.get("ensure-on-bed"):
            raise Error("option", "Flash 1.7.24 requiere ensure-on-bed al transformar una malla")
        helper = probe("orca")
        engines.append(identity(helper))
        setup = {k: v for k, v in options.items() if k not in FINAL}
        commands.append(
            [
                engine["path"],
                *load,
                *overrides(changes, available),
                "--outputdir",
                str(directory),
                "--export-settings",
                "flash-settings.json",
                *inputs,
            ]
        )
        commands.append(
            [
                helper["path"],
                *load,
                *flags(setup, helper["flags"]),
                "--outputdir",
                str(directory),
                "--export-3mf",
                "geometry.3mf",
                *inputs,
            ]
        )
        inputs = ["prepared.3mf"]
        options = {k: v for k, v in options.items() if k in FINAL}
        options["allow-newer-file"] = True
    args = [
        engine["path"],
        *load,
        *flags(options, available),
        *overrides(changes, available),
        "--outputdir",
        str(directory),
    ]
    if action in ("settings", "gcode", "project", "bundle"):
        args += ["--export-settings", "settings.json"]
    if slicing:
        args += ["--slice", str(plate)]
    if exporting:
        args += ["--export-3mf", "project.3mf"]
    if action in ("info", "mesh", "paint", "stl", "stls"):
        flag = {
            "mesh": "inspect-mesh",
            "paint": "inspect-paint",
            "info": "info",
            "stl": "export-stl",
            "stls": "export-stls",
        }[action]
        if flag not in available:
            raise Error("unsupported", f"{backend} no admite --{flag}")
        args += ["--" + flag]
        if action == "stls":
            args += [str(directory / "stl")]
    commands.append(args + inputs)
    return commands, engines


def prepare_flash(directory):
    """Keep the helper's geometry and thumbnails, but replace its defaults with Flash settings."""
    settings = (directory / "flash-settings.json").read_bytes()
    with (
        ZipFile(directory / "geometry.3mf") as original,
        ZipFile(directory / "prepared.3mf", "x") as dest,
    ):
        if PROJECT not in original.namelist():
            raise Error("incomplete", "Orca no produjo ajustes de proyecto")
        for item in original.infolist():
            data = settings if item.filename == PROJECT else original.read(item)
            if item.filename == "3D/3dmodel.model":
                # Flash otherwise appends its engine tag alongside Orca's, then rejects
                # the duplicate when reopening its own export. Retain helper provenance.
                data = data.replace(
                    b'<metadata name="OrcaSlicer">', b'<metadata name="LaminatorHelper">'
                )
            dest.writestr(item, data)


def other_command(engine, paths, config, action, changes):
    if not config or action != "gcode" or len(paths) != 1:
        raise Error("unsupported", "Prusa/Cura requieren un modelo, config y action=gcode")
    if engine["family"] == "prusa":
        path = source(config, (".ini",))
        if re.search(r"(?im)^\s*post_process\s*=\s*\S", path.read_text("utf-8-sig")):
            raise Error("post_process", "Se detectó posprocesamiento externo en el INI")
        args = ["--load", str(path), "--export-gcode", "--output", "plate_1.gcode", str(paths[0])]
        if changes:
            raise Error("unsupported", "Configurá los ajustes de PrusaSlicer en el INI")
    else:
        path = source(config, (".json",))
        args = ["slice", "-j", str(path)]
        for key, val in changes.items():
            if not re.fullmatch("[a-z][a-z0-9_]*", key):
                raise Error("setting", key)
            args += ["-s", key + "=" + value(val)]
        args += ["-l", str(paths[0]), "-o", "plate_1.gcode"]
    return [[engine["path"], *args]], [identity(engine)], path


def invoke(command, directory, index, timeout):
    log = directory / f"command-{index}.log"
    with log.open("xb") as out:
        try:
            proc = subprocess.run(
                command,
                cwd=directory,
                stdout=out,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            raise Error("timeout", "El motor excedió el tiempo por comando", log=str(log))
    with log.open("rb") as f:
        f.seek(max(0, log.stat().st_size - 4000))
        tail = f.read().decode(errors="replace").strip()
    if proc.returncode:
        message = "El laminador informó un error"
        if proc.returncode < 0:
            message = f"El laminador se cerró por la señal {-proc.returncode}"
        raise Error(
            "slicer",
            message,
            exit_code=proc.returncode,
            log=str(log),
            tail=tail,
        )
    return tail


def check(directory, action, family, changes):
    report = {}
    if action in ("mesh", "paint"):
        report["inspection"] = read_json(directory / "command-1.log")
    if family == "orca" and action in ("settings", "gcode", "project", "bundle"):
        settings = read_json(source(str(directory / "settings.json")))
        no_scripts(settings)
        report["settings_count"] = len(settings)
        for name in changes:
            key = name.replace("-", "_")
            if key not in settings:
                raise Error("ignored", f"El motor omitió el ajuste {key}")
        if (directory / "flash-settings.json").is_file():
            original = read_json(directory / "flash-settings.json")
            report["project_adjustments"] = sorted(
                k for k, v in original.items() if settings.get(k) != v
            )
        report["effective"] = {
            k: settings.get(k)
            for k in dict.fromkeys(
                [
                    "printer_settings_id",
                    "print_settings_id",
                    "filament_settings_id",
                    "filament_diameter",
                    "nozzle_diameter",
                    "layer_height",
                    "curr_bed_type",
                    *(k.replace("-", "_") for k in changes),
                ]
            )
        }
    if action in ("project", "bundle"):
        contents = project(source(str(directory / "project.3mf")))
        if not contents["models"] or (action == "bundle" and not contents["plates"]):
            raise Error("incomplete", "3MF sin modelos o sin el G-code solicitado")
        report["embedded_plates"] = contents["plates"]
    if action in ("stl", "stls") and not any(p.stat().st_size for p in directory.rglob("*.stl")):
        raise Error("incomplete", "El motor no produjo STL")
    if action in ("gcode", "bundle"):
        paths = sorted(directory.glob("*.gcode"))
        if not paths:
            raise Error("incomplete", "El motor no produjo G-code")
        report["gcode"] = {p.name: scan(p, 1)[0] for p in paths}
        if any(not item["extrusions"] for item in report["gcode"].values()):
            raise Error("incomplete", "El G-code no contiene extrusiones")
    return report


@tool("input", "output", write=True)
def slice(
    input: str,
    output: str,
    backend: Backend = "flash",
    action: Action = "gcode",
    machine: str | None = None,
    process: str | None = None,
    filament: list[str] = [],
    active: bool = False,
    extra: list[str] = [],
    changes: Settings = {},
    options: Settings = {},
    config: str | None = None,
    plate: int = 0,
    timeout: int = 300,
    execute: bool = False,
    plan_hash: str | None = None,
):
    """Planifica o ejecuta en un directorio nuevo. Modelos STL/OBJ/3MF. Perfiles por nombre, JSON o @alias:n. active usa la selección guardada. changes contiene ajustes y options transformaciones. bundle incluye proyecto y G-code. plate=0 procesa todas. Sin execute solo devuelve el plan. Repetí plan_hash para exigir los mismos perfiles, modelos y comandos."""
    changes = dict(changes)
    if not 1 <= timeout <= 7200 or plate < 0:
        raise Error("range", "timeout de 1 a 7200 segundos y plate >= 0")
    directory = Path(output).expanduser().absolute()
    if directory.exists() or directory.is_symlink():
        raise Error("exists", f"Elegí un directorio nuevo. Ya existe {directory}")
    paths = [source(p, MODELS) for p in [input, *extra]]
    engine = probe(backend)
    embedded = False
    for path in paths:
        if path.suffix.lower() == ".3mf":
            data = project(path)
            if data["plates"]:
                raise Error("already_sliced", "El proyecto ya contiene G-code. Usá extract o view")
            no_scripts(data["settings"])
            embedded = bool(data["settings"])
    inputs = {str(p): sha(p) for p in paths}
    adjustments = {}
    if engine["family"] == "orca":
        if config:
            raise Error("arguments", "Usá machine, process y filament para este motor")
        files = resolve(
            backend,
            machine,
            process,
            filament,
            active,
            embedded,
            action in ("gcode", "bundle", "project", "settings"),
            changes,
        )
        adjustments = prepare_flash_presets(engine, files)
        commands, engines = orca_commands(
            engine, action, paths, files, plate, changes, options, directory
        )
    else:
        if machine or process or filament or active or options or plate:
            raise Error("unsupported", "Este motor usa config para los ajustes y la máquina")
        if any(p.suffix.lower() == ".3mf" for p in paths):
            raise Error("unsupported", "Usá STL/OBJ con estos adaptadores")
        files = {}
        commands, engines, path = other_command(engine, paths, config, action, changes)
        inputs[str(path)] = sha(path)
    plan = dict(
        dry_run=not execute,
        output=str(directory),
        action=action,
        inputs=inputs,
        engines=engines,
        commands=commands,
        profiles={k: v["name"] for k, v in files.items()},
    )
    if adjustments:
        plan["profile_adjustments"] = adjustments
    if len(engines) > 1:
        plan["preparation"] = (
            "Orca prepara la geometría. Se insertan los ajustes de Flash en prepared.3mf antes del último comando."
        )
    plan["profile_hashes"] = {
        key: hashlib.sha256(encode(data).encode()).hexdigest() for key, data in files.items()
    }
    digest = hashlib.sha256(
        encode({**plan, "dry_run": True, "version": __version__}).encode()
    ).hexdigest()
    if plan_hash is not None and plan_hash != digest:
        raise Error(
            "plan_changed", "Cambió el plan. Volvé a revisarlo antes de ejecutar.", current=digest
        )
    plan["plan_hash"] = digest
    if not execute:
        return plan
    directory.mkdir(parents=True, mode=0o700)
    if files:
        (directory / "presets").mkdir()
        for name, data in files.items():
            write_json(directory / "presets" / name, data)
    if action == "stls":
        (directory / "stl").mkdir()
    for number, command in enumerate(commands, 1):
        if len(engines) > 1 and number == 3:
            prepare_flash(directory)
        tail = invoke(command, directory, number, timeout)
    report = check(directory, action, engine["family"], changes)
    if tail and action not in ("mesh", "paint"):
        report["log_tail"] = tail
    artifacts = {
        str(p.relative_to(directory)): sha(p)
        for p in sorted(directory.rglob("*"))
        if p.is_file() and not p.is_symlink()
    }
    manifest = dict(
        **plan,
        artifacts=artifacts,
        report=report,
        schema_version=1,
        version=__version__,
        created=datetime.now(UTC).isoformat(),
    )
    write_json(directory / "manifest.json", manifest)
    return dict(
        output=str(directory),
        manifest=str(directory / "manifest.json"),
        plan_hash=digest,
        files=list(artifacts),
        engines=engines,
        **report,
    )


@tool("directory")
def verify(directory: str):
    """Comprueba los SHA-256 de modelos, perfiles y salidas de un trabajo ya ejecutado."""
    path = source(str(Path(directory) / "manifest.json"))
    data = read_json(path)
    differences = []
    for key, digest in {**data["inputs"], **data["artifacts"]}.items():
        file = path.parent / key
        if not file.is_file() or sha(file) != digest:
            differences.append(key)
    return dict(
        matches=not differences,
        changed_or_missing=differences,
        created=data["created"],
        engines=data["engines"],
    )
