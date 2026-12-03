"""sqlguard: auditor de migraciones SQL."""

__version__ = "0.1.0"

from .engine import Config, lint_paths, lint_sql
from .rules import RULES, Finding, Severity

__all__ = ["RULES", "Config", "Finding", "Severity", "__version__", "lint_paths", "lint_sql"]
