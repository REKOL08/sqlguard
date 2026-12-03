"""Divide un script SQL en sentencias sin romper cadenas, comentarios ni bloques $$.

No es un parser completo de SQL: es un tokenizador ligero pensado para
migraciones. Conserva el número de línea donde empieza cada sentencia y las
directivas de supresión ``-- sqlguard: ignore SG001,SG002`` que la acompañan.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_IGNORE_RE = re.compile(r"sqlguard:\s*ignore(?:\s+([A-Za-z0-9_,\s-]+))?", re.IGNORECASE)
_DOLLAR_TAG_RE = re.compile(r"\$[A-Za-z_][A-Za-z0-9_]*\$|\$\$")


@dataclass
class Statement:
    """Una sentencia SQL con su posición en el archivo."""

    text: str
    line: int
    ignored: set[str] = field(default_factory=set)
    ignore_all: bool = False

    @property
    def normalized(self) -> str:
        """Texto en mayúsculas, sin comentarios y con espacios colapsados."""
        return " ".join(strip_comments(self.text).upper().split())

    def is_ignored(self, rule_id: str) -> bool:
        return self.ignore_all or rule_id.upper() in self.ignored


def strip_comments(sql: str) -> str:
    """Quita comentarios ``--`` y ``/* */`` respetando literales de texto."""
    out: list[str] = []
    i, n = 0, len(sql)
    while i < n:
        ch = sql[i]
        if ch in ("'", '"'):
            j = _skip_quoted(sql, i, ch)
            out.append(sql[i:j])
            i = j
        elif sql.startswith("--", i):
            j = sql.find("\n", i)
            i = n if j == -1 else j
        elif sql.startswith("/*", i):
            j = sql.find("*/", i + 2)
            i = n if j == -1 else j + 2
            out.append(" ")
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _skip_quoted(sql: str, start: int, quote: str) -> int:
    i = start + 1
    n = len(sql)
    while i < n:
        if sql[i] == quote:
            if i + 1 < n and sql[i + 1] == quote:  # comilla escapada ''
                i += 2
                continue
            return i + 1
        i += 1
    return n


def _parse_ignore(comment: str, stmt_ignored: set[str]) -> bool:
    """Devuelve True si la directiva ignora todas las reglas."""
    m = _IGNORE_RE.search(comment)
    if not m:
        return False
    ids = m.group(1)
    if not ids or not ids.strip():
        return True
    for part in re.split(r"[\s,]+", ids.strip()):
        if part:
            stmt_ignored.add(part.upper())
    return False


def split_statements(sql: str) -> list[Statement]:
    """Divide ``sql`` en sentencias terminadas en ``;``."""
    statements: list[Statement] = []
    buf: list[str] = []
    line = 1
    start_line: int | None = None
    pending_ignored: set[str] = set()
    pending_all = False
    last_end_line = 0
    i, n = 0, len(sql)

    def flush() -> None:
        nonlocal start_line, pending_ignored, pending_all, last_end_line
        last_end_line = line
        text = "".join(buf).strip()
        if strip_comments(text).strip():
            statements.append(
                Statement(text=text, line=start_line or line,
                          ignored=set(pending_ignored), ignore_all=pending_all)
            )
            pending_ignored = set()
            pending_all = False
        buf.clear()
        start_line = None

    while i < n:
        ch = sql[i]
        if ch in ("'", '"'):
            j = _skip_quoted(sql, i, ch)
            if start_line is None:
                start_line = line
            chunk = sql[i:j]
        elif sql.startswith("--", i):
            j = sql.find("\n", i)
            j = n if j == -1 else j
            chunk = sql[i:j]
            if start_line is None and statements and last_end_line == line:
                # comentario al final de la línea de la sentencia anterior
                prev = statements[-1]
                if _parse_ignore(chunk, prev.ignored):
                    prev.ignore_all = True
            elif _parse_ignore(chunk, pending_ignored):
                pending_all = True
        elif sql.startswith("/*", i):
            j = sql.find("*/", i + 2)
            j = n if j == -1 else j + 2
            chunk = sql[i:j]
            if _parse_ignore(chunk, pending_ignored):
                pending_all = True
        elif ch == "$" and (m := _DOLLAR_TAG_RE.match(sql, i)):
            tag = m.group(0)
            end = sql.find(tag, m.end())
            j = n if end == -1 else end + len(tag)
            if start_line is None:
                start_line = line
            chunk = sql[i:j]
        elif ch == ";":
            buf.append(ch)
            i += 1
            flush()
            continue
        else:
            if start_line is None and not ch.isspace():
                start_line = line
            chunk = ch
            j = i + 1
        buf.append(chunk)
        line += chunk.count("\n")
        i = j

    flush()
    return statements
