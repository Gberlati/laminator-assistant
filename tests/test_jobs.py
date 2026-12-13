import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from laminator.api import run


@pytest.fixture
def params(tmp_path, monkeypatch):
    folder = tmp_path / "folder with spaces"
    folder.mkdir()
    monkeypatch.setenv("FLASHSTUDIO_DATA", str(folder))
    engine = folder / "fake"
    engine.write_text("""#!/usr/bin/env python3
from pathlib import Path
import sys
if '--help' in sys.argv:
 print('Fake-1.2.3: --load-settings --slice --arrange --outputdir --scale --export-settings')
else:
 assert Path('presets/machine.json').is_file()
 assert '--layer-height=0.15' in sys.argv
 Path('plate_1.gcode').write_text('M104 S210\\nG1 X2 E1\\n')
 Path('settings.json').write_text('{"layer_height":"0.15"}')
""")
    engine.chmod(0o700)
    monkeypatch.setenv("FLASHSTUDIO_BIN", str(engine))
    src = folder / "input file.obj"
    src.write_text("v 0 0 0")
    args = {"input": str(src), "output": str(folder / "new job"), "changes": {"layer_height": 0.15}}
    for name in ["machine", "process", "filament"]:
        path = folder / (name + ".json")
        path.write_text(json.dumps({"name": name, "type": name}))
        args[name] = [str(path)] if name == "filament" else str(path)
    return args


def test_plan_execution_and_detection_of_modified_artifacts(params):
    plan = run("slice", params)["result"]
    assert plan["dry_run"]
    assert plan["commands"][0][-1] == params["input"]
    assert not Path(params["output"]).exists()
    result = run("slice", {**params, "execute": True})["result"]
    assert "plate_1.gcode" in result["files"]
    assert run("slice", params)["error"]["code"] == "exists"
    assert run("verify", {"directory": params["output"]})["result"]["matches"]
    (Path(params["output"]) / "plate_1.gcode").write_text("changed")
    assert run("verify", {"directory": params["output"]})["result"]["changed_or_missing"] == [
        "plate_1.gcode"
    ]


@pytest.mark.parametrize(
    "change,code",
    [
        ({"machine": None}, "profiles"),
        ({"timeout": -1}, "range"),
        ({"changes": {"post_process": "x"}}, "setting"),
        ({"changes": {"outputdir": "x"}}, "setting"),
        ({"options": {"load-settings": "x"}}, "option"),
        ({"execute": "false"}, "arguments"),
        ({"unknown_flag": True}, "arguments"),
    ],
)
def test_errors(params, change, code):
    assert run("slice", {**params, **change})["error"]["code"] == code
    assert not Path(params["output"]).exists()


def test_no_reslice(params, tmp_path):
    job = tmp_path / "printed.3mf"
    with ZipFile(job, "w") as z:
        z.writestr("Metadata/plate_1.gcode", "G1 X1 E1")
    result = run("slice", {**params, "input": str(job), "execute": True})
    assert result["error"]["code"] == "already_sliced"


def test_hash_pins_profile_contents(params):
    plan = run("slice", params)["result"]
    path = Path(params["process"])
    original = path.read_bytes()
    path.write_text('{"name":"process","layer_height":"0.3"}')
    request = {**params, "execute": True, "plan_hash": plan["plan_hash"]}
    assert run("slice", request)["error"]["code"] == "plan_changed"
    assert not Path(params["output"]).exists()
    path.write_bytes(original)
    assert run("slice", request)["result"]["plan_hash"] == plan["plan_hash"]
