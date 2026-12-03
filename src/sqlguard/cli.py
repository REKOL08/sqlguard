"""Interfaz de línea de comandos de sqlguard."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .engine import DIALECTS, Config, lint_paths, lint_sql, resolve_rule
from .reporters import RENDERERS
from .rules import RULES, Severity

EXIT_OK, EXIT_FINDINGS, EXIT_USAGE = 0, 1, 2


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sqlguard",
        description="Audita migraciones SQL y detecta cambios peligrosos antes de aplicarlos.",
    )
    p.add_argument("paths", nargs="*", help="Archivos .sql o carpetas. Usa '-' para leer de stdin.")
    p.add_argument("-d", "--dialect", choices=DIALECTS, help="Dialecto SQL (por defecto: config o 'generic').")
    p.add_argument("-f", "--format", choices=sorted(RENDERERS), default="text", help="Formato de salida.")
    p.add_argument("-o", "--output", type=Path, help="Escribe el reporte en un archivo.")
    p.add_argument("--fail-on", choices=[s.value for s in Severity], default="warning",
                   help="Severidad mínima que hace fallar (exit 1). Por defecto: warning.")
    p.add_argument("--disable", action="append", default=[], metavar="REGLA",
                   help="Desactiva una regla por id o nombre (repetible).")
    p.add_argument("--exclude", action="append", default=[], metavar="PATRON",
                   help="Excluye archivos por patrón glob, p. ej. 'legacy/*' o 'V1__*.sql' (repetible).")
    p.add_argument("--config", type=Path, help="Ruta a un archivo de configuración TOML.")
    p.add_argument("--list-rules", action="store_true", help="Muestra las reglas disponibles y sale.")
    p.add_argument("-V", "--version", action="version", version=f"sqlguard {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.list_rules:
        for r in RULES:
            dialects = "todos" if len(r.dialects) == 4 else ", ".join(sorted(r.dialects))
            print(f"{r.rule_id}  {r.name:<26} {r.severity.value:<8} {r.description} ({dialects})")
        return EXIT_OK

    if not args.paths:
        print("sqlguard: indica al menos un archivo, carpeta o '-'.", file=sys.stderr)
        return EXIT_USAGE

    try:
        config = Config.load(args.config)
        if args.dialect:
            config.dialect = args.dialect
        for ref in args.disable:
            config.disable.add(resolve_rule(ref).rule_id)
    except (ValueError, OSError) as exc:
        print(f"sqlguard: {exc}", file=sys.stderr)
        return EXIT_USAGE

    findings = []
    paths = []
    for raw in args.paths:
        if raw == "-":
            findings.extend(lint_sql(sys.stdin.read(), config))
        else:
            path = Path(raw)
            if not path.exists():
                print(f"sqlguard: no existe {raw}", file=sys.stderr)
                return EXIT_USAGE
            paths.append(path)
    findings.extend(lint_paths(paths, config, args.exclude))

    report = RENDERERS[args.format](findings)
    if args.output:
        args.output.write_text(report + "\n", encoding="utf-8")
    elif report:
        print(report)

    threshold = Severity(args.fail_on).rank
    return EXIT_FINDINGS if any(f.severity.rank >= threshold for f in findings) else EXIT_OK


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
