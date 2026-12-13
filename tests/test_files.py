from zipfile import ZipFile

import pytest

from laminator.api import run

CODE = b"""; total layer number: 2
; </script><script>alert(1)</script>
M104 S210
G90
M82
G92 E5
;LAYER_CHANGE
G1 X1 Y2 Z0.2 E6
G1 E5
G92 E0
G1 X2 Y0 E0
;LAYER_CHANGE
G91
G1 X1 E1
G90
M83
G3 X5 Y0 I1 J0 E1
"""


@pytest.fixture
def example(tmp_path):
    path = tmp_path / "model.3mf"
    with ZipFile(path, "w") as z:
        z.writestr("Metadata/plate_2.gcode", CODE)
        z.writestr(
            "Metadata/project_settings.config", '{"layer_height":"0.2","printhost_apikey":"secret"}'
        )
        z.writestr("../../unexpected", "x")
    return str(path)


def test_summary_and_view(example):
    opts = {"input": example, "plate": 2}
    assert run("gcode", {"input": example})["error"]["code"] == "plate"
    summary = run("gcode", opts)["result"]
    assert summary["layers"] == 2
    assert summary["extrusions"] == 3
    assert summary["arcs"] == 1
    assert summary["endpoint_bounds_mm"]["X"] == [1.0, 5.0]
    assert summary["max_temperatures_c"] == {"M104": 210}
    result = run("view", {**opts, "layer": 2, "limit": 1})["result"]
    assert result["lines"][0]["number"] == 12
    assert result["next_start"] == 13
    assert run("view", {**opts, "query": "G3"})["result"]["lines"][0]["layer"] == 2


def test_preview_is_numeric_only(example, tmp_path):
    html = tmp_path / "viewer.html"
    result = run("preview", dict(input=example, output=str(html), plate=2))
    assert result["result"]["count"] == 2
    assert "alert(1)" not in html.read_text()
    assert "/*DATA*/" not in html.read_text()


def test_selective_extraction(example, tmp_path):
    assert run("inspect_project", {"input": example})["result"]["plates"] == [2]
    assert run("settings", {"input": example})["result"]["total"] == 1
    gcode = tmp_path / "test.gcode"
    assert run("extract", dict(input=example, plate=2, output=str(gcode)))["ok"]
    assert gcode.read_bytes() == CODE
    settings = tmp_path / "out.json"
    assert run("extract", dict(input=example, output=str(settings)))["ok"]
    assert "secret" not in settings.read_text()


@pytest.mark.parametrize("ext,error", [("3mf", "archive"), ("gcode", "format"), ("exe", "format")])
def test_reject_bad_files(tmp_path, ext, error):
    file = tmp_path / ("bad." + ext)
    file.write_bytes(b"\x00\x00")
    assert run("gcode", {"input": str(file)})["error"]["code"] == error


def test_settings_from_plain_gcode(tmp_path):
    file = tmp_path / "sample.gcode"
    file.write_text(
        "; not_a_setting = 10\n; CONFIG_BLOCK_START\n; layer_height = 0.2\n; CONFIG_BLOCK_END\nG1X1Y2E1"
    )
    data = run("settings", {"input": str(file)})["result"]
    assert data["items"] == [{"key": "layer_height", "value": "0.2"}]
    assert run("gcode", {"input": str(file)})["result"]["extrusions"] == 1
