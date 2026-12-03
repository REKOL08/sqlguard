"""Motor: aplica las reglas activas a uno o varios archivos."""

from __future__ import annotations

import fnmatch
import sys
from dataclasses import dataclass, field
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - Python 3.10
    import tomli as tomllib

from .rules import RULES, RULES_BY_ID, RULES_BY_NAME, Finding, Rule, Severity
from .splitter import split_statements

DIALECTS = ("generic", "postgres", "mysql", "sqlite")


@dataclass
class Config:
    dialect: str = "generic"
    disable: set[str] = field(default_factory=set)
    severity_overrides: dict[str, Severity] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, data: dict) -> Config:
        cfg = cls()
        if "dialect" in data:
            cfg.dialect = _check_dialect(str(data["dialect"]))
        for ref in data.get("disable", []):
            cfg.disable.add(resolve_rule(ref).rule_id)
        for ref, sev in data.get("severity", {}).items():
            cfg.severity_overrides[resolve_rule(ref).rule_id] = Severity(sev)
        return cfg

    @classmethod
    def load(cls, path: Path | None = None, start: Path | None = None) -> Config:
        """Carga ``.sqlguard.toml`` o ``[tool.sqlguard]`` de ``pyproject.toml``."""
        if path is not None:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
            return cls.from_mapping(data.get("tool", {}).get("sqlguard", data))
        here = (start or Path.cwd()).resolve()
        for folder in (here, *here.parents):
            own = folder / ".sqlguard.toml"
            if own.is_file():
                return cls.from_mapping(tomllib.loads(own.read_text(encoding="utf-8")))
            py = folder / "pyproject.toml"
            if py.is_file():
                data = tomllib.loads(py.read_text(encoding="utf-8"))
                if "sqlguard" in data.get("tool", {}):
                    return cls.from_mapping(data["tool"]["sqlguard"])
        return cls()

    def active_rules(self) -> list[Rule]:
        return [r for r in RULES if r.rule_id not in self.disable and self.dialect in r.dialects]


def _check_dialect(d: str) -> str:
    d = d.lower()
    if d not in DIALECTS:
        raise ValueError(f"Dialecto desconocido: {d!r}. Opciones: {', '.join(DIALECTS)}")
    return d


def resolve_rule(ref: str) -> Rule:
    rule = RULES_BY_ID.get(ref.upper()) or RULES_BY_NAME.get(ref.lower())
    if rule is None:
        raise ValueError(f"Regla desconocida: {ref!r}")
    return rule


def lint_sql(sql: str, config: Config | None = None, filename: str = "<stdin>") -> list[Finding]:
    config = config or Config()
    statements = split_statements(sql)
    findings: list[Finding] = []
    for rule in config.active_rules():
        severity = config.severity_overrides.get(rule.rule_id, rule.severity)
        for stmt, message, hint in rule.check(statements, config.dialect):
            if stmt.is_ignored(rule.rule_id) or stmt.is_ignored(rule.name.upper()):
                continue
            findings.append(Finding(rule.rule_id, rule.name, severity, message, stmt.line, filename, hint))
    findings.sort(key=lambda f: (f.file, f.line, f.rule_id))
    return findings


def is_excluded(path: Path, patterns: list[str]) -> bool:
    """True si la ruta coincide con algún patrón glob (por ruta completa o por nombre de archivo)."""
    posix = path.as_posix()
    return any(fnmatch.fnmatch(posix, pat) or fnmatch.fnmatch(path.name, pat)
               or fnmatch.fnmatch(posix, f"*/{pat}") for pat in patterns)


def lint_paths(paths: list[Path], config: Config | None = None, exclude: list[str] | None = None) -> list[Finding]:
    exclude = exclude or []
    files: list[Path] = []
    for p in paths:
        if p.is_dir():
            files.extend(f for f in sorted(p.rglob("*.sql")) if not is_excluded(f, exclude))
        elif not is_excluded(p, exclude):
            files.append(p)
    findings: list[Finding] = []
    for f in files:
        findings.extend(lint_sql(f.read_text(encoding="utf-8"), config, filename=f.as_posix()))
    return findings
