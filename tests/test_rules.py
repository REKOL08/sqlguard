from pathlib import Path

import pytest

from sqlguard import Config, Severity, lint_sql

FIX = Path(__file__).parent / "fixtures"


def ids(sql, dialect="generic"):
    return [f.rule_id for f in lint_sql(sql, Config(dialect=dialect))]


@pytest.mark.parametrize("sql, rule", [
    ("DROP TABLE usuarios;", "SG001"),
    ("drop table if exists public.\"Usuarios\";", "SG001"),
    ("DROP SCHEMA ventas CASCADE;", "SG001"),
    ("ALTER TABLE u DROP COLUMN email;", "SG002"),
    ("ALTER TABLE u DROP email;", "SG002"),
    ("UPDATE u SET a = 1;", "SG003"),
    ("DELETE FROM u;", "SG003"),
    ("ALTER TABLE u ADD COLUMN doc TEXT NOT NULL;", "SG004"),
    ("ALTER TABLE u RENAME COLUMN a TO b;", "SG006"),
    ("ALTER TABLE u RENAME TO usuarios;", "SG006"),
    ("ALTER TABLE u ALTER COLUMN a TYPE BIGINT;", "SG007"),
    ("ALTER TABLE u MODIFY COLUMN a BIGINT;", "SG007"),
    ("TRUNCATE TABLE u;", "SG008"),
    ("CREATE VIEW v AS SELECT * FROM u;", "SG011"),
])
def test_detecta(sql, rule):
    assert rule in ids(sql)


@pytest.mark.parametrize("sql", [
    "ALTER TABLE u DROP CONSTRAINT u_pk;",
    "ALTER TABLE u ALTER COLUMN a DROP DEFAULT;",
    "UPDATE u SET a = 1 WHERE id = 3;",
    "DELETE FROM u WHERE creado < now();",
    "ALTER TABLE u ADD COLUMN doc TEXT NOT NULL DEFAULT '';",
    "ALTER TABLE u ADD COLUMN doc TEXT;",
    "ALTER TABLE u ADD CONSTRAINT ck CHECK (a > 0);",
    "CREATE VIEW v AS SELECT id, nombre FROM u;",
    "SELECT 'DROP TABLE x';",
])
def test_no_hay_falsos_positivos(sql):
    assert ids(sql) == []


def test_reglas_solo_postgres():
    sql = "CREATE INDEX ix ON u (a);"
    assert "SG005" not in ids(sql)
    assert "SG005" in ids(sql, "postgres")
    assert "SG005" not in ids("CREATE INDEX CONCURRENTLY ix ON u (a);", "postgres")
    fk = "ALTER TABLE p ADD CONSTRAINT fk FOREIGN KEY (c) REFERENCES c(id);"
    assert "SG010" in ids(fk, "postgres")
    assert "SG010" not in ids(fk.replace(";", " NOT VALID;"), "postgres")


def test_fk_sin_indice_y_con_indice():
    sql = "CREATE TABLE p (id INT PRIMARY KEY, c INT REFERENCES c(id), d INT, FOREIGN KEY (d) REFERENCES d(id));"
    found = [f for f in lint_sql(sql) if f.rule_id == "SG009"]
    assert len(found) == 2
    sql += "\nCREATE INDEX ix_c ON p (c);\nCREATE INDEX ix_d ON public.p USING btree (d, id);"
    assert "SG009" not in ids(sql)


def test_fk_en_alter_table():
    assert "SG009" in ids("ALTER TABLE p ADD COLUMN c INT REFERENCES c(id);")
    assert "SG009" in ids("ALTER TABLE p ADD CONSTRAINT f FOREIGN KEY (c) REFERENCES c(id);")


def test_supresiones():
    assert ids("DROP TABLE x; -- sqlguard: ignore SG001") == []
    assert ids("-- sqlguard: ignore drop-object\nDROP TABLE x;") == []
    assert ids("-- sqlguard: ignore SG003\nDROP TABLE x;") == ["SG001"]


def test_config_desactiva_y_cambia_severidad():
    cfg = Config.from_mapping({"dialect": "postgres", "disable": ["truncate"], "severity": {"SG001": "info"}})
    findings = lint_sql("TRUNCATE t; DROP TABLE x;", cfg)
    assert [f.rule_id for f in findings] == ["SG001"]
    assert findings[0].severity is Severity.INFO


def test_config_invalida():
    with pytest.raises(ValueError):
        Config.from_mapping({"dialect": "oracle"})
    with pytest.raises(ValueError):
        Config.from_mapping({"disable": ["SG999"]})


def test_fixture_peligrosa_completa():
    found = set(ids((FIX / "peligrosa.sql").read_text(encoding="utf-8"), "postgres"))
    assert {"SG001", "SG002", "SG003", "SG004", "SG005", "SG006", "SG007", "SG008", "SG009"} <= found


def test_fixture_segura_limpia():
    assert ids((FIX / "segura.sql").read_text(encoding="utf-8"), "postgres") == []


def test_lineas_correctas():
    findings = lint_sql((FIX / "peligrosa.sql").read_text(encoding="utf-8"))
    drop = next(f for f in findings if f.rule_id == "SG001")
    assert drop.line == 11


def test_concurrently_en_transaccion():
    sql = "BEGIN;\nCREATE INDEX CONCURRENTLY ix ON t (a);\nCOMMIT;\nCREATE INDEX CONCURRENTLY ix2 ON t (b);"
    found = [f for f in lint_sql(sql, Config(dialect="postgres")) if f.rule_id == "SG012"]
    assert [f.line for f in found] == [2]
    assert "SG012" not in ids("START TRANSACTION; DROP INDEX CONCURRENTLY ix; ROLLBACK;")
    assert "SG012" in ids("START TRANSACTION; DROP INDEX CONCURRENTLY ix; ROLLBACK;", "postgres")
