import json

import pytest

from laminator.api import run


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    monkeypatch.setenv("LAMINATOR_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("FLASHSTUDIO_DATA", str(tmp_path))
    monkeypatch.setenv("FLASHSTUDIO_BIN", str(tmp_path / "bin" / "fake"))

    def vendor(name, profiles):
        root = tmp_path / "system"
        directory = root / name / "filament"
        directory.mkdir(parents=True)
        items = []
        for key, data in profiles.items():
            (directory / (key + ".json")).write_text(json.dumps(dict(name=key, **data)))
            items.append({"name": key, "sub_path": "filament/" + key + ".json"})
        (root / (name + ".json")).write_text(json.dumps({"filament_list": items}))

    vendor("A", {"base": {"filament_diameter": ["2.85"]}, "PLA": {"inherits": "Generic"}})
    vendor("Library", {"base": {"filament_diameter": ["1.75"]}, "Generic": {"inherits": "base"}})
    user = tmp_path / "user/default/filament"
    user.mkdir(parents=True)
    (user / "custom.json").write_text(
        json.dumps({"inherits": "PLA", "printhost_password": "hidden"})
    )
    return tmp_path


def test_vendor_switch_and_private_fields(catalog):
    result = run("profile", {"kind": "filament", "ref": "custom"})["result"]
    assert result["filament_diameter"] == ["1.75"]
    assert "printhost_password" not in result
    assert result["filament_settings_id"] == ["custom"]
    assert run("profile", {"kind": "filament", "ref": "base"})["error"]["code"] == "ambiguous"


def test_history_is_append_only(catalog):
    args = {"kind": "filament", "ref": "PLA", "tag": "example"}
    first = run("import_profile", args)["result"]
    assert first["ref"] == "@example:1"
    assert run("import_profile", args)["error"]["code"] == "conflict"
    edit = {"tag": "example", "expected": 1, "changes": {"filament_diameter": 2.0}}
    assert run("edit_profile", edit)["result"]["revision"] == 2
    assert run("edit_profile", edit)["error"]["code"] == "conflict"
    assert run("diff", {"tag": "example", "before": 1, "after": 2})["result"] == {
        "filament_diameter": {"before": ["1.75"], "after": ["2.0"]}
    }
    restored = run("restore", {"tag": "example", "expected": 2, "number": 1})["result"]
    assert restored["sha256"] == first["sha256"]
    assert restored["revision"] == 3
    assert run("history", {"limit": 1})["result"]["next_offset"] == 1
    out = catalog / "out.json"
    args = {"kind": "filament", "ref": "@example:2", "output": str(out), "name": "copy"}
    assert run("export_profile", args)["ok"]
    assert run("export_profile", args)["error"]["code"] == "exists"
    assert json.loads(out.read_text())["filament_diameter"] == ["2.0"]


def test_cycle(catalog):
    (catalog / "user/default/filament/custom.json").write_text('{"inherits":"custom"}')
    assert run("profile", {"kind": "filament", "ref": "custom"})["error"]["code"] == "cycle"


def test_script_rejected(catalog):
    malicious = catalog / "bad.json"
    malicious.write_text('{"post_process":["echo should-not-run"]}')
    assert (
        run("import_profile", {"kind": "process", "ref": str(malicious), "tag": "bad"})["error"][
            "code"
        ]
        == "post_process"
    )


def test_current_filters_preferences(catalog):
    (catalog / "Orca-Flashforge.conf").write_text(
        json.dumps(
            {
                "secret": "hidden",
                "presets": {"machine": "example"},
                "orca_presets": [
                    {"machine": "another"},
                    {
                        "machine": "example",
                        "process": "test",
                        "curr_bed_type": "4",
                        "filament": "a",
                        "filament_01": "b",
                    },
                ],
            }
        )
    )
    assert run("current", {})["result"] == {
        "backend": "flash",
        "machine": "example",
        "process": "test",
        "filament": ["a", "b"],
        "bed": "Textured PEI Plate",
    }


def test_install_copy_only(catalog):
    args = {"kind": "filament", "ref": "PLA", "name": "Local PLA"}
    assert run("install_profile", args)["result"]["dry_run"]
    dest = catalog / "user/default/filament/Local PLA.json"
    assert not dest.exists()
    assert run("install_profile", {**args, "execute": True})["ok"]
    assert json.loads(dest.read_text())["filament_settings_id"] == ["Local PLA"]
    assert run("install_profile", {**args, "execute": True})["error"]["code"] == "exists"
    assert run("install_profile", {**args, "name": "../escape"})["error"]["code"] == "name"
