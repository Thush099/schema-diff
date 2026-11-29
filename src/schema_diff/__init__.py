"""Compare JSON Schemas and report breaking vs non-breaking changes."""
from .diff import diff_schemas, DiffResult, FieldChange

__all__ = ["diff_schemas", "DiffResult", "FieldChange"]
