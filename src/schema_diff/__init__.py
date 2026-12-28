"""Compare JSON Schemas and report breaking vs non-breaking changes."""

from .diff import DiffResult, FieldChange, diff_schemas

__all__ = ["diff_schemas", "DiffResult", "FieldChange"]
