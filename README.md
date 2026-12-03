# sqlguard

[![CI](https://github.com/REKOL08/sqlguard/actions/workflows/ci.yml/badge.svg)](https://github.com/REKOL08/sqlguard/actions/workflows/ci.yml)
[![Licencia: MIT](https://img.shields.io/badge/licencia-MIT-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)

**Auditor de migraciones SQL.** Revisa tus archivos `.sql` antes de aplicarlos y detecta los cambios que tumban
producción: `DROP TABLE`, `UPDATE` sin `WHERE`, columnas `NOT NULL` sin `DEFAULT`, índices que bloquean
escrituras, llaves foráneas sin índice y más. Funciona en local, en pre-commit y en GitHub Actions (con
anotaciones en el PR o reporte SARIF para *code scanning*).

Sin dependencias en tiempo de ejecución (solo `tomli` en Python 3.10).

## Instalación

```bash
pip install git+https://github.com/REKOL08/sqlguard@v0.1.0
```

## Uso rápido

```bash
sqlguard migraciones/                   # audita todos los .sql de la carpeta
sqlguard -d postgres V12__pedidos.sql   # activa reglas específicas de PostgreSQL
sqlguard -f sarif -o sqlguard.sarif migraciones/
git diff --name-only main -- '*.sql' | xargs sqlguard --fail-on error
cat cambio.sql | sqlguard -             # desde stdin
sqlguard migraciones/ --exclude 'legacy/*' --exclude 'V1__*.sql'   # omite migraciones históricas
```

Ejemplo de salida:

```
migraciones/V12.sql:9: ERROR SG003 [unbounded-dml] UPDATE sobre clientes sin WHERE afecta todas las filas.
    sugerencia: Agrega un WHERE explícito; si de verdad son todas las filas usa WHERE TRUE y una supresión comentada.
```

Códigos de salida: `0` sin hallazgos sobre el umbral, `1` hay hallazgos (`--fail-on`, por defecto `warning`),
`2` error de uso.

## Reglas

| Id | Nombre | Severidad | Detecta | Dialectos |
|----|--------|-----------|---------|-----------|
| SG001 | drop-object | error | `DROP TABLE/SCHEMA/DATABASE/VIEW` | todos |
| SG002 | drop-column | error | `ALTER TABLE ... DROP COLUMN` | todos |
| SG003 | unbounded-dml | error | `UPDATE`/`DELETE` sin `WHERE` | todos |
| SG004 | not-null-without-default | error | Columna nueva `NOT NULL` sin `DEFAULT` | todos |
| SG005 | index-not-concurrent | warning | `CREATE INDEX` sin `CONCURRENTLY` | postgres |
| SG006 | rename | warning | Renombrar tabla o columna | todos |
| SG007 | alter-column-type | warning | Cambio de tipo de columna | todos |
| SG008 | truncate | error | `TRUNCATE` | todos |
| SG009 | fk-without-index | warning | Llave foránea sin índice en la misma migración | todos |
| SG010 | fk-not-valid | warning | FK agregada sin `NOT VALID` | postgres |
| SG011 | view-select-star | info | Vista definida con `SELECT *` | todos |
| SG012 | concurrently-in-transaction | error | `CONCURRENTLY` dentro de `BEGIN`/`COMMIT` | postgres |

`sqlguard --list-rules` muestra la lista desde la terminal.

## Suprimir un hallazgo a propósito

```sql
-- sqlguard: ignore SG001   (motivo: la tabla se vació y respaldó en V40)
DROP TABLE auditoria_2019;

DELETE FROM sesiones_temporales; -- sqlguard: ignore unbounded-dml
```

Un comentario `-- sqlguard: ignore` sin ids ignora todas las reglas para esa sentencia.

## Configuración

En `.sqlguard.toml` o en `pyproject.toml` bajo `[tool.sqlguard]`:

```toml
[tool.sqlguard]
dialect = "postgres"
disable = ["view-select-star"]

[tool.sqlguard.severity]
SG006 = "error"
```

## GitHub Actions

```yaml
permissions:
  contents: read
jobs:
  sql:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: REKOL08/sqlguard@v0.1.0
        with:
          paths: migraciones/
          dialect: postgres
```

Los hallazgos aparecen como anotaciones en los archivos del PR.

## pre-commit

```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/REKOL08/sqlguard
    rev: v0.1.0
    hooks:
      - id: sqlguard
        args: [--dialect, postgres]
```

## Desarrollo

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest
ruff check .
```

## Limitaciones

sqlguard usa un tokenizador ligero y expresiones regulares, no un parser completo de cada dialecto. Está pensado
para las sentencias típicas de migraciones; SQL muy dinámico (por ejemplo, SQL armado dentro de funciones) no se
analiza. Si encuentras un falso positivo o negativo, abre un issue con el fragmento.

---

## English summary

**sqlguard** is a zero-dependency linter for SQL migration files. It flags risky changes before they hit
production (dropped tables/columns, `UPDATE`/`DELETE` without `WHERE`, `NOT NULL` columns without defaults,
blocking index builds, unindexed foreign keys, renames and type changes). Output formats: text, JSON, SARIF 2.1.0
and GitHub Actions annotations. Configure it with `.sqlguard.toml` or `[tool.sqlguard]`, suppress findings
inline with `-- sqlguard: ignore SG001`, and use it as a GitHub Action. MIT licensed.
