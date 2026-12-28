"""Tests for the schema-diff CLI."""

import json

from schema_diff.cli import main

OLD = '{"type": "object", "properties": {"age": {"type": "integer"}}}'
NEW = '{"type": "object", "properties": {"age": {"type": "string"}}}'


def _write(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_reports_breaking_changes(tmp_path, capsys):
    old = _write(tmp_path, "old.json", OLD)
    new = _write(tmp_path, "new.json", NEW)
    assert main([str(old), str(new)]) == 0
    out = capsys.readouterr().out
    assert "1 breaking" in out
    assert "[BREAKING] age" in out


def test_fail_on_breaking_exits_one(tmp_path, capsys):
    old = _write(tmp_path, "old.json", OLD)
    new = _write(tmp_path, "new.json", NEW)
    assert main([str(old), str(new), "--fail-on-breaking"]) == 1
    capsys.readouterr()


def test_json_output_is_machine_readable(tmp_path, capsys):
    old = _write(tmp_path, "old.json", OLD)
    new = _write(tmp_path, "new.json", NEW)
    assert main([str(old), str(new), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["has_breaking"] is True
    assert payload["changes"][0]["path"] == "age"


def test_no_changes(tmp_path, capsys):
    old = _write(tmp_path, "old.json", OLD)
    new = _write(tmp_path, "new.json", OLD)
    assert main([str(old), str(new)]) == 0
    assert "No changes detected." in capsys.readouterr().out


def test_missing_file_exits_two(tmp_path, capsys):
    new = _write(tmp_path, "new.json", NEW)
    assert main([str(tmp_path / "missing.json"), str(new)]) == 2
    assert "error reading schema" in capsys.readouterr().err


def test_directory_exits_two(tmp_path, capsys):
    new = _write(tmp_path, "new.json", NEW)
    assert main([str(tmp_path), str(new)]) == 2
    assert "error reading schema" in capsys.readouterr().err


def test_invalid_utf8_exits_two(tmp_path, capsys):
    old = tmp_path / "old.json"
    old.write_bytes(bytes([0x7B, 0x22, 0xFF, 0x22, 0x7D]))
    new = _write(tmp_path, "new.json", NEW)
    assert main([str(old), str(new)]) == 2
    assert "error reading schema" in capsys.readouterr().err


def test_non_object_json_exits_two(tmp_path, capsys):
    old = _write(tmp_path, "old.json", "[]")
    new = _write(tmp_path, "new.json", NEW)
    assert main([str(old), str(new)]) == 2
    assert "object or boolean" in capsys.readouterr().err


def test_utf8_bom_is_accepted(tmp_path, capsys):
    old = tmp_path / "old.json"
    old.write_bytes(b"\xef\xbb\xbf{}")
    new = _write(tmp_path, "new.json", "{}")
    assert main([str(old), str(new)]) == 0
    assert "No changes detected." in capsys.readouterr().out
