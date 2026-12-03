"""Formatos de salida: texto, JSON, SARIF 2.1.0 y anotaciones de GitHub Actions."""

from __future__ import annotations

import json

from . import __version__
from .rules import RULES, Finding, Severity

_SARIF_LEVEL = {Severity.ERROR: "error", Severity.WARNING: "warning", Severity.INFO: "note"}


def render_text(findings: list[Finding]) -> str:
    if not findings:
        return "sqlguard: sin hallazgos."
    lines = []
    for f in findings:
        lines.append(f"{f.file}:{f.line}: {f.severity.value.upper()} {f.rule_id} [{f.name}] {f.message}")
        if f.hint:
            lines.append(f"    sugerencia: {f.hint}")
    counts = {s: sum(1 for f in findings if f.severity is s) for s in Severity}
    lines.append(
        f"\n{len(findings)} hallazgo(s): {counts[Severity.ERROR]} error(es), "
        f"{counts[Severity.WARNING]} advertencia(s), {counts[Severity.INFO]} info."
    )
    return "\n".join(lines)


def render_json(findings: list[Finding]) -> str:
    return json.dumps({"version": __version__, "findings": [f.to_dict() for f in findings]},
                      ensure_ascii=False, indent=2)


def render_github(findings: list[Finding]) -> str:
    out = []
    for f in findings:
        kind = {"error": "error", "warning": "warning", "info": "notice"}[f.severity.value]
        msg = f"{f.message} {f.hint}".replace("%", "%25").replace("\n", "%0A")
        out.append(f"::{kind} file={f.file},line={f.line},title=sqlguard {f.rule_id}::{msg}")
    return "\n".join(out)


def render_sarif(findings: list[Finding]) -> str:
    rules = [
        {
            "id": r.rule_id,
            "name": r.name,
            "shortDescription": {"text": r.description},
            "defaultConfiguration": {"level": _SARIF_LEVEL[r.severity]},
        }
        for r in RULES
    ]
    results = [
        {
            "ruleId": f.rule_id,
            "level": _SARIF_LEVEL[f.severity],
            "message": {"text": f"{f.message} {f.hint}".strip()},
            "locations": [{
                "physicalLocation": {
                    "artifactLocation": {"uri": f.file},
                    "region": {"startLine": f.line},
                }
            }],
        }
        for f in findings
    ]
    doc = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {"name": "sqlguard", "version": __version__,
                                "informationUri": "https://github.com/REKOL08/sqlguard",
                                "rules": rules}},
            "results": results,
        }],
    }
    return json.dumps(doc, ensure_ascii=False, indent=2)


RENDERERS = {"text": render_text, "json": render_json, "sarif": render_sarif, "github": render_github}
