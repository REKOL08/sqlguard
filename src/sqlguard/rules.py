"""Reglas de auditoría para migraciones SQL.

Cada regla recibe la lista completa de sentencias del archivo (algunas reglas,
como la de llaves foráneas sin índice, necesitan ver el archivo entero) y
devuelve hallazgos.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import Enum

from .splitter import Statement


class Severity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"

    @property
    def rank(self) -> int:
        return {"info": 0, "warning": 1, "error": 2}[self.value]


@dataclass(frozen=True)
class Finding:
    rule_id: str
    name: str
    severity: Severity
    message: str
    line: int
    file: str = "<stdin>"
    hint: str = ""

    def to_dict(self) -> dict:
        return {
            "rule": self.rule_id,
            "name": self.name,
            "severity": self.severity.value,
            "message": self.message,
            "file": self.file,
            "line": self.line,
            "hint": self.hint,
        }


@dataclass(frozen=True)
class Rule:
    rule_id: str
    name: str
    severity: Severity
    description: str
    check: Callable[[list[Statement], str], Iterable[tuple[Statement, str, str]]]
    dialects: frozenset[str] = frozenset({"generic", "postgres", "mysql", "sqlite"})


IDENT = r'(?:"[^"]+"|`[^`]+`|\[[^\]]+\]|[A-Z_][A-Z0-9_$]*)'
QNAME = rf"{IDENT}(?:\s*\.\s*{IDENT})*"


def clean_ident(name: str) -> str:
    """Quita comillas y esquema: ``"public"."Users"`` -> ``USERS``."""
    last = re.split(r"\s*\.\s*", name.strip())[-1]
    return last.strip('"`[]').upper()


# --------------------------------------------------------------------------- reglas


def _drop_object(stmts, dialect):
    pat = re.compile(r"^DROP\s+(TABLE|SCHEMA|DATABASE|VIEW|MATERIALIZED VIEW)\b(?:\s+IF\s+EXISTS)?\s+(" + QNAME + ")")
    for s in stmts:
        m = pat.match(s.normalized)
        if m:
            yield s, f"DROP {m.group(1)} {clean_ident(m.group(2)).lower()} elimina datos de forma irreversible.", \
                "Renombra el objeto y elimínalo en una migración posterior, cuando confirmes que nada lo usa."


def _drop_column(stmts, dialect):
    pat = re.compile(r"^ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?(" + QNAME + r").*\bDROP\s+(?:COLUMN\s+)?(?!CONSTRAINT\b|INDEX\b|PRIMARY\b|FOREIGN\b|DEFAULT\b|NOT\b)(?:IF\s+EXISTS\s+)?(" + IDENT + ")")
    for s in stmts:
        m = pat.match(s.normalized)
        if m:
            yield s, f"Se elimina la columna {clean_ident(m.group(2)).lower()} de {clean_ident(m.group(1)).lower()}.", \
                "Despliega primero el código que deja de usar la columna y bórrala después (expand/contract)."


def _unbounded_dml(stmts, dialect):
    upd = re.compile(r"^UPDATE\s+(" + QNAME + r")\s+.*\bSET\b")
    dele = re.compile(r"^DELETE\s+FROM\s+(" + QNAME + ")")
    for s in stmts:
        norm = s.normalized
        m = upd.match(norm) or dele.match(norm)
        if m and not re.search(r"\bWHERE\b", norm):
            verb = norm.split()[0]
            yield s, f"{verb} sobre {clean_ident(m.group(1)).lower()} sin WHERE afecta todas las filas.", \
                "Agrega un WHERE explícito; si de verdad son todas las filas usa WHERE TRUE y una supresión comentada."


def _not_null_without_default(stmts, dialect):
    pat = re.compile(r"^ALTER\s+TABLE\s+.*\bADD\s+(?:COLUMN\s+)?(?:IF\s+NOT\s+EXISTS\s+)?(" + IDENT + r")\s+(.*)$")
    for s in stmts:
        norm = s.normalized
        m = pat.match(norm)
        if not m:
            continue
        rest = m.group(2)
        if re.match(r"(CONSTRAINT|PRIMARY|FOREIGN|UNIQUE|CHECK|INDEX)\b", m.group(1)):
            continue
        if re.search(r"\bNOT\s+NULL\b", rest) and not re.search(r"\bDEFAULT\b", rest) \
                and not re.search(r"\bGENERATED\b", rest):
            yield s, f"Columna {clean_ident(m.group(1)).lower()} NOT NULL sin DEFAULT: falla si la tabla ya tiene filas.", \
                "Agrega la columna como NULL, rellénala por lotes y luego aplica NOT NULL, o define un DEFAULT."


def _index_not_concurrent(stmts, dialect):
    pat = re.compile(r"^CREATE\s+(?:UNIQUE\s+)?INDEX\s+(?!CONCURRENTLY\b)")
    for s in stmts:
        if pat.match(s.normalized):
            yield s, "CREATE INDEX sin CONCURRENTLY bloquea escrituras en la tabla mientras se construye.", \
                "Usa CREATE INDEX CONCURRENTLY (fuera de una transacción)."


def _rename(stmts, dialect):
    pat = re.compile(r"^ALTER\s+TABLE\s+(" + QNAME + r").*\bRENAME\s+(COLUMN\s+|TO\b|" + IDENT + r"\s+TO\b)")
    for s in stmts:
        norm = s.normalized
        if pat.match(norm) or re.match(r"^RENAME\s+TABLE\b", norm) or re.match(r"^EXEC\s+SP_RENAME\b", norm):
            yield s, "Renombrar tablas o columnas rompe el código desplegado que aún usa el nombre anterior.", \
                "Crea el nuevo nombre, copia datos y retira el anterior en otra versión, o usa una vista de compatibilidad."


def _alter_type(stmts, dialect):
    pat = re.compile(r"^ALTER\s+TABLE\s+.*\b(ALTER\s+(?:COLUMN\s+)?" + IDENT + r"\s+(?:SET\s+DATA\s+)?TYPE\b|MODIFY\s+(?:COLUMN\s+)?" + IDENT + r"\s+\w+)")
    for s in stmts:
        if pat.match(s.normalized):
            yield s, "Cambiar el tipo de una columna puede reescribir la tabla completa y bloquearla.", \
                "Verifica si el cambio es binario-compatible; si no, usa una columna nueva y migra por lotes."


def _truncate(stmts, dialect):
    for s in stmts:
        if re.match(r"^TRUNCATE\b", s.normalized):
            yield s, "TRUNCATE borra todas las filas y en varios motores no se puede revertir.", \
                "Confirma que es intencional y deja una supresión comentada con el motivo."


def _fk_without_index(stmts, dialect):
    """Detecta llaves foráneas cuyas columnas no tienen índice en el mismo archivo."""
    fks: list[tuple[Statement, str, str]] = []  # (sentencia, tabla, columna)
    indexed: set[tuple[str, str]] = set()

    create_tbl = re.compile(r"^CREATE\s+(?:TEMP(?:ORARY)?\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(" + QNAME + r")\s*\((.*)\)")
    alter_fk = re.compile(r"^ALTER\s+TABLE\s+(?:ONLY\s+)?(" + QNAME + r").*\bFOREIGN\s+KEY\s*\(\s*(" + IDENT + ")")
    alter_add_ref = re.compile(r"^ALTER\s+TABLE\s+(?:ONLY\s+)?(" + QNAME + r")\s+ADD\s+(?:COLUMN\s+)?(" + IDENT + r")\s+[^,]*\bREFERENCES\b")
    create_idx = re.compile(r"^CREATE\s+(?:UNIQUE\s+)?INDEX\s+(?:CONCURRENTLY\s+)?(?:IF\s+NOT\s+EXISTS\s+)?(?:" + QNAME + r"\s+)?ON\s+(?:ONLY\s+)?(" + QNAME + r")\s*(?:USING\s+\w+\s*)?\(\s*(" + IDENT + ")")

    for s in stmts:
        norm = s.normalized
        if m := create_tbl.match(norm):
            table = clean_ident(m.group(1))
            for part in _split_top_level(m.group(2)):
                part = part.strip()
                if fm := re.match(r"(?:CONSTRAINT\s+" + IDENT + r"\s+)?FOREIGN\s+KEY\s*\(\s*(" + IDENT + ")", part):
                    fks.append((s, table, clean_ident(fm.group(1))))
                elif pm := re.match(r"(?:CONSTRAINT\s+" + IDENT + r"\s+)?(?:PRIMARY\s+KEY|UNIQUE)\s*\(\s*(" + IDENT + ")", part):
                    indexed.add((table, clean_ident(pm.group(1))))
                elif cm := re.match(r"(" + IDENT + r")\s+(.*)$", part):
                    col = clean_ident(cm.group(1))
                    if re.search(r"\bREFERENCES\b", cm.group(2)):
                        fks.append((s, table, col))
                    if re.search(r"\b(PRIMARY\s+KEY|UNIQUE)\b", cm.group(2)):
                        indexed.add((table, col))
        elif (m := alter_fk.match(norm)) or (m := alter_add_ref.match(norm)):
            fks.append((s, clean_ident(m.group(1)), clean_ident(m.group(2))))
        elif m := create_idx.match(norm):
            indexed.add((clean_ident(m.group(1)), clean_ident(m.group(2))))

    for s, table, col in fks:
        if (table, col) not in indexed:
            yield s, f"La llave foránea {table.lower()}.{col.lower()} no tiene índice en esta migración.", \
                f"Crea un índice: CREATE INDEX ix_{table.lower()}_{col.lower()} ON {table.lower()} ({col.lower()});"


def _fk_validated(stmts, dialect):
    pat = re.compile(r"^ALTER\s+TABLE\s+.*\bADD\s+(?:CONSTRAINT\s+" + IDENT + r"\s+)?FOREIGN\s+KEY\b")
    for s in stmts:
        norm = s.normalized
        if pat.match(norm) and not re.search(r"\bNOT\s+VALID\b", norm):
            yield s, "Agregar una FK valida toda la tabla bajo bloqueo.", \
                "Usa ADD CONSTRAINT ... NOT VALID y luego VALIDATE CONSTRAINT en otra sentencia."


def _select_star_view(stmts, dialect):
    pat = re.compile(r"^CREATE\s+(?:OR\s+REPLACE\s+)?(?:MATERIALIZED\s+)?VIEW\b.*\bSELECT\s+(?:DISTINCT\s+)?(?:" + IDENT + r"\.)?\*")
    for s in stmts:
        if pat.match(s.normalized):
            yield s, "La vista usa SELECT *: su forma cambia sin aviso cuando cambia la tabla.", \
                "Enumera las columnas explícitamente."


def _concurrent_in_transaction(stmts, dialect):
    """CONCURRENTLY no puede ejecutarse dentro de un bloque de transacción en PostgreSQL."""
    in_tx = False
    for s in stmts:
        norm = s.normalized
        if re.match(r"^(BEGIN|START\s+TRANSACTION)\b", norm) and not norm.startswith("BEGIN ATOMIC"):
            in_tx = True
        elif re.match(r"^(COMMIT|END|ROLLBACK)\b", norm) and not re.match(r"^ROLLBACK\s+TO\b", norm):
            in_tx = False
        elif in_tx and re.match(r"^(CREATE\s+(UNIQUE\s+)?INDEX|DROP\s+INDEX|REINDEX\s+\w+)\s+CONCURRENTLY\b", norm):
            yield s, "CONCURRENTLY dentro de BEGIN/COMMIT falla en PostgreSQL (no se permite en un bloque de transacción).",                 "Saca la sentencia del bloque de transacción o ponla en una migración aparte sin transacción."


def _split_top_level(body: str) -> list[str]:
    parts, depth, cur = [], 0, []
    for ch in body:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    if cur:
        parts.append("".join(cur))
    return parts


RULES: list[Rule] = [
    Rule("SG001", "drop-object", Severity.ERROR, "DROP TABLE/SCHEMA/DATABASE/VIEW", _drop_object),
    Rule("SG002", "drop-column", Severity.ERROR, "ALTER TABLE ... DROP COLUMN", _drop_column),
    Rule("SG003", "unbounded-dml", Severity.ERROR, "UPDATE o DELETE sin WHERE", _unbounded_dml),
    Rule("SG004", "not-null-without-default", Severity.ERROR, "Columna NOT NULL nueva sin DEFAULT", _not_null_without_default),
    Rule("SG005", "index-not-concurrent", Severity.WARNING, "CREATE INDEX sin CONCURRENTLY (PostgreSQL)", _index_not_concurrent,
         frozenset({"postgres"})),
    Rule("SG006", "rename", Severity.WARNING, "Renombrar tabla o columna", _rename),
    Rule("SG007", "alter-column-type", Severity.WARNING, "Cambio de tipo de columna", _alter_type),
    Rule("SG008", "truncate", Severity.ERROR, "TRUNCATE", _truncate),
    Rule("SG009", "fk-without-index", Severity.WARNING, "Llave foránea sin índice", _fk_without_index),
    Rule("SG010", "fk-not-valid", Severity.WARNING, "FK agregada sin NOT VALID (PostgreSQL)", _fk_validated,
         frozenset({"postgres"})),
    Rule("SG011", "view-select-star", Severity.INFO, "Vista definida con SELECT *", _select_star_view),
    Rule("SG012", "concurrently-in-transaction", Severity.ERROR, "CONCURRENTLY dentro de una transacción (PostgreSQL)",
         _concurrent_in_transaction, frozenset({"postgres"})),
]

RULES_BY_ID = {r.rule_id: r for r in RULES}
RULES_BY_NAME = {r.name: r for r in RULES}
