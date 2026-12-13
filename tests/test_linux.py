import json
import subprocess
from pathlib import Path

import pytest

from laminator import engines
from laminator.api import run


def test_linux_launcher_and_probe_isolation(tmp_path, monkeypatch):
    monkeypatch.setattr(engines.sys, "platform", "linux")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("FLASHSTUDIO_BIN", raising=False)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.chdir(tmp_path)
    existing = tmp_path / "result.json"
    existing.write_text("keep")
    launcher = tmp_path / "Applications/flash-studio"
    launcher.parent.mkdir()
    launcher.write_text("#!/bin/sh\necho probe > result.json\necho 'Flash-2.3.2 --slice'\n")
    launcher.chmod(0o700)
    assert engines.probe("flash")["path"] == str(launcher)
    assert existing.read_text() == "keep"

    override = tmp_path / "explicit"
    override.write_text("#!/bin/sh\necho 'Missing GLIBC_2.38' >&2\nexit 1\n")
    override.chmod(0o700)
    monkeypatch.setenv("FLASHSTUDIO_BIN", str(override))
    with pytest.raises(engines.Error, match="Missing GLIBC_2.38"):
        engines.probe("flash")


def test_orca_flatpak_preserves_workdir_and_arguments(tmp_path, monkeypatch):
    wrapper = Path(__file__).resolve().parents[1] / "scripts/orca-flatpak"
    flatpak = tmp_path / "flatpak"
    flatpak.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
    flatpak.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path))
    folder = tmp_path / "job with spaces"
    folder.mkdir()

    def launch(*args):
        return subprocess.check_output([wrapper, *args], cwd=folder, text=True).splitlines()

    app = "com.orcaslicer.OrcaSlicer"
    assert launch("--help") == ["run", "--cwd=/tmp", app, "--help"]
    args = ["--load-settings", "a;b", "/home/model 1.obj"]
    assert launch(*args) == ["run", f"--cwd={folder}", app, *args]


def test_flash_232_job_copies_and_hashes(tmp_path, monkeypatch):
    monkeypatch.setattr(engines.sys, "platform", "linux")
    monkeypatch.setenv("FLASHSTUDIO_DATA", str(tmp_path))
    launcher = tmp_path / "flash"
    launcher.write_text("""#!/bin/sh
if [ "$1" = "--help" ]; then
    echo 'Orca-Flashforge-2.3.2:'
    echo '--arrange --slice --export-settings'
else
    echo '{}' > settings.json
    echo 'G1 X2 E1' > plate_1.gcode
fi
""")
    launcher.chmod(0o700)
    monkeypatch.setenv("FLASHSTUDIO_BIN", str(launcher))
    src = tmp_path / "test.obj"
    src.write_text("v 0 0 0")
    dest = tmp_path / "job"

    def profile(kind, **data):
        path = tmp_path / (kind + ".json")
        path.write_text(json.dumps(dict(type=kind, name=kind, **data)))
        return str(path)

    args = dict(
        input=str(src),
        output=str(dest),
        machine=profile(
            "machine", printer_extruder_id=["1", "2"], printer_extruder_variant=["A", "A"]
        ),
        process=profile(
            "process",
            print_extruder_id=["1"],
            print_extruder_variant=["A"],
            wall_filament="0",
            solid_infill_filament=0,
            sparse_infill_filament="2",
        ),
        filament=[profile("filament", filament_retract_lift_above=["0.2"])] * 2,
    )
    originals = {p: p.read_bytes() for p in tmp_path.glob("*.json")}
    plan = run("slice", args)["result"]
    assert not dest.exists()
    adjustments = plan["profile_adjustments"]
    assert adjustments["process.json"]["wall_filament"] is None
    assert adjustments["filament_2.json"]["filament_retract_lift_enforce"] == ["nil"]
    assert run("slice", dict(args, execute=True, plan_hash=plan["plan_hash"]))["ok"]
    process = json.loads((dest / "presets/process.json").read_text())
    assert process["print_extruder_id"] == ["1", "2"]
    assert process["print_extruder_variant"] == ["A", "A"]
    assert "wall_filament" not in process and "solid_infill_filament" not in process
    assert process["sparse_infill_filament"] == "2"
    for i in (1, 2):
        filament = json.loads((dest / f"presets/filament_{i}.json").read_text())
        assert filament["filament_retract_lift_above"] == ["0.2"]
        assert filament["filament_retract_lift_below"] == ["nil"]
    assert all(p.read_bytes() == content for p, content in originals.items())
    assert run("verify", {"directory": str(dest)})["result"]["matches"]


@pytest.mark.parametrize(
    "backend,version,platform",
    [
        ("orca", "Orca-Flashforge-2.3.2", "linux"),
        ("flash", "Orca-Flashforge-2.3.3", "linux"),
        ("flash", "Orca-Flashforge-2.3.2", "darwin"),
    ],
)
def test_other_engines_untouched(monkeypatch, backend, version, platform):
    from laminator.jobs import prepare_flash_presets

    monkeypatch.setattr(engines.sys, "platform", platform)
    files = {"process.json": {"wall_filament": "0"}, "filament_1.json": {}}
    assert prepare_flash_presets(dict(backend=backend, engine_version=version), files) == {}
    assert files == {"process.json": {"wall_filament": "0"}, "filament_1.json": {}}
