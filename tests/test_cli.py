import io
import json
from pathlib import Path

from sqlguard.cli import main

FIX = Path(__file__).parent / "fixtures"


def test_exit_codes(capsys):
    assert main([str(FIX / "segura.sql"), "-d", "postgres"]) == 0
    assert "sin hallazgos" in capsys.readouterr().out
    assert main([str(FIX / "peligrosa.sql")]) == 1
    assert main([]) == 2
    assert main(["no-existe.sql"]) == 2


def test_fail_on_error_ignora_advertencias(tmp_path):
    f = tmp_path / "m.sql"
    f.write_text("ALTER TABLE u RENAME COLUMN a TO b;", encoding="utf-8")
    assert main([str(f), "--fail-on", "error"]) == 0
    assert main([str(f)]) == 1


def test_json_y_sarif(tmp_path, capsys):
    main([str(FIX / "peligrosa.sql"), "-f", "json"])
    data = json.loads(capsys.readouterr().out)
    assert data["findings"][0]["file"].endswith("peligrosa.sql")
    out = tmp_path / "r.sarif"
    main([str(FIX), "-f", "sarif", "-o", str(out)])
    sarif = json.loads(out.read_text(encoding="utf-8"))
    assert sarif["version"] == "2.1.0"
    assert sarif["runs"][0]["results"]


def test_formato_github(capsys):
    main([str(FIX / "peligrosa.sql"), "-f", "github"])
    assert "::error file=" in capsys.readouterr().out


def test_stdin(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("DELETE FROM x;"))
    assert main(["-"]) == 1
    assert "SG003" in capsys.readouterr().out


def test_disable_y_list_rules(tmp_path, capsys):
    f = tmp_path / "m.sql"
    f.write_text("TRUNCATE t;", encoding="utf-8")
    assert main([str(f), "--disable", "SG008"]) == 0
    assert main(["--list-rules"]) == 0
    assert "SG009" in capsys.readouterr().out
    assert main([str(f), "--disable", "nada"]) == 2


def test_exclude(tmp_path):
    (tmp_path / "legacy").mkdir()
    (tmp_path / "legacy" / "V1__vieja.sql").write_text("DROP TABLE x;", encoding="utf-8")
    (tmp_path / "V2__nueva.sql").write_text("SELECT 1;", encoding="utf-8")
    assert main([str(tmp_path)]) == 1
    assert main([str(tmp_path), "--exclude", "legacy/*"]) == 0
    assert main([str(tmp_path), "--exclude", "V1__*.sql"]) == 0


def test_config_en_pyproject(tmp_path, monkeypatch):
    (tmp_path / "pyproject.toml").write_text('[tool.sqlguard]\ndisable = ["SG008"]\n', encoding="utf-8")
    (tmp_path / "m.sql").write_text("TRUNCATE t;", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert main(["m.sql"]) == 0
