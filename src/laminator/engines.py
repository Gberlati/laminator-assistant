"""Slicer discovery. Binary overrides are part of the host configuration only."""

import os
import plistlib
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from .core import Backend, Error, home, tool


@dataclass(frozen=True)
class Engine:
    env: str
    app: str
    binary: str
    config: str
    commands: tuple[str, ...]
    family: str = "orca"

    def path(self) -> Path | None:
        if override := os.getenv(self.env):
            return Path(override).expanduser().resolve()
        for folder in (Path("/Applications"), Path.home() / "Applications", home() / "engines"):
            path = folder / (self.app + ".app") / "Contents/MacOS" / self.binary
            if path.is_file():
                return path
        for cmd in self.commands:
            if found := shutil.which(cmd):
                return Path(found).resolve()
        if sys.platform == "linux":
            for cmd in self.commands:
                launcher = Path.home() / "Applications" / cmd
                if launcher.is_file() and os.access(launcher, os.X_OK):
                    return launcher.resolve()
        return None

    def data(self):
        if root := os.getenv(self.env.removesuffix("_BIN") + "_DATA"):
            return Path(root).expanduser().resolve()
        if sys.platform == "darwin":
            base = Path.home() / "Library/Application Support"
        else:
            base = Path(
                os.getenv("APPDATA") or os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config"
            )
        return base / self.config

    def app_version(self):
        path = self.path()
        if path and (plist := path.parent.parent / "Info.plist").is_file():
            with plist.open("rb") as handle:
                return plistlib.load(handle).get("CFBundleShortVersionString")


ENGINES = {
    "flash": Engine(
        "FLASHSTUDIO_BIN",
        "Flash Studio",
        "Flash Studio",
        "Orca-Flashforge",
        ("orca-flashforge", "flash-studio", "Flash Studio"),
    ),
    "orca": Engine(
        "ORCASLICER_BIN",
        "OrcaSlicer",
        "OrcaSlicer",
        "OrcaSlicer",
        ("orca-slicer", "OrcaSlicer", "orcaslicer"),
    ),
    "bambu": Engine(
        "BAMBUSTUDIO_BIN",
        "BambuStudio",
        "BambuStudio",
        "BambuStudio",
        ("bambu-studio", "BambuStudio"),
    ),
    "prusa": Engine(
        "PRUSASLICER_BIN",
        "PrusaSlicer",
        "PrusaSlicer",
        "PrusaSlicer",
        ("prusa-slicer", "PrusaSlicer"),
        "prusa",
    ),
    "cura": Engine(
        "CURAENGINE_BIN",
        "UltiMaker Cura",
        "CuraEngine",
        "cura",
        ("CuraEngine", "cura-engine"),
        "cura",
    ),
}


def probe(backend):
    engine = ENGINES[backend]
    binary = engine.path()
    if not binary or not binary.is_file() or not os.access(binary, os.X_OK):
        raise Error(
            "unavailable", f"Configurá {engine.env} con la ruta al ejecutable de {engine.app}"
        )
    try:
        # Flash Studio writes result.json even for --help.
        with TemporaryDirectory(prefix="laminator-probe-") as directory:
            result = subprocess.run(
                [str(binary), "help" if backend == "cura" else "--help"],
                cwd=directory,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=12,
            )
    except subprocess.TimeoutExpired:
        raise Error("timeout", f"{engine.app} no respondió a la consulta de versión")
    help_text = result.stdout.decode(errors="replace").strip()
    header = next(
        (s.strip().rstrip(":") for s in help_text.splitlines() if re.search(r"\d+\.\d+\.\d+", s)),
        None,
    )
    flags = sorted(set(re.findall(r"(?<!\w)--([a-z][a-z0-9-]+)", help_text)))
    if not help_text or (engine.family == "orca" and "slice" not in flags):
        reason = "El ejecutable no publicó una CLI compatible"
        if result.returncode and help_text:
            reason += f" (código {result.returncode}): {help_text.splitlines()[0][:400]}"
        raise Error("unsupported", reason, path=str(binary))
    return dict(
        backend=backend,
        path=str(binary),
        family=engine.family,
        app_version=engine.app_version(),
        engine_version=header,
        flags=flags,
        help=help_text[:40000],
    )


@tool()
def doctor():
    """Detecta ejecutables, versiones de aplicación y motor, y rutas de configuración."""
    backends = []
    for name, engine in ENGINES.items():
        entry = dict(backend=name, env=engine.env, data=str(engine.data()), family=engine.family)
        try:
            info = probe(name)
            entry.update(
                available=True,
                path=info["path"],
                app_version=info["app_version"],
                engine_version=info["engine_version"],
                flags=len(info["flags"]),
            )
        except (Error, OSError) as exc:
            entry.update(available=False, reason=str(exc))
        backends.append(entry)
    return dict(home=str(home()), backends=backends)


@tool()
def capabilities(backend: Backend = "flash"):
    """Lee --help del motor local y devuelve todas sus opciones nativas y su versión."""
    return probe(backend)
