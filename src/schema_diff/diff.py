"""Core diff logic: compare two JSON Schema objects and classify changes."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class FieldChange:
    path: str          # e.g. "properties.email" or "required"
    kind: str          # "added" | "removed" | "changed" | "type_changed" | "required_added" | "required_removed"
    severity: str      # "breaking" | "non-breaking" | "warning"
    old: str = ""
    new: str = ""
    message: str = ""


@dataclass
class DiffResult:
    changes: list[FieldChange] = field(default_factory=list)

    @property
    def breaking(self) -> list[FieldChange]:
        return [c for c in self.changes if c.severity == "breaking"]

    @property
    def non_breaking(self) -> list[FieldChange]:
        return [c for c in self.changes if c.severity == "non-breaking"]

    @property
    def warnings(self) -> list[FieldChange]:
        return [c for c in self.changes if c.severity == "warning"]

    @property
    def has_breaking(self) -> bool:
        return len(self.breaking) > 0

    def summary(self) -> str:
        return (
            f"{len(self.breaking)} breaking, "
            f"{len(self.non_breaking)} non-breaking, "
            f"{len(self.warnings)} warning(s)"
        )


def _resolve_ref(schema: dict, root: dict) -> dict:
    """Resolve a $ref pointer within the root schema."""
    ref = schema.get("$ref", "")
    if not ref.startswith("#/"):
        return schema
    parts = ref.lstrip("#/").split("/")
    node = root
    for part in parts:
        if isinstance(node, dict):
            node = node.get(part, {})
        else:
            return schema
    return node if isinstance(node, dict) else schema


def _maybe_resolve(schema: dict, root: dict) -> dict:
    """Resolve a property's $ref so referenced definitions are actually diffed."""
    if isinstance(schema, dict) and "$ref" in schema:
        return _resolve_ref(schema, root)
    return schema


def _type_name(schema: dict) -> str:
    t = schema.get("type", "unknown")
    if isinstance(t, list):
        return "|".join(sorted(t))
    return str(t)


def _diff_object_props(
    old_schema: dict,
    new_schema: dict,
    prefix: str,
    root_old: dict,
    root_new: dict,
    changes: list[FieldChange],
) -> None:
    old_props = old_schema.get("properties", {})
    new_props = new_schema.get("properties", {})
    old_required = set(old_schema.get("required", []))
    new_required = set(new_schema.get("required", []))

    all_keys = set(old_props.keys()) | set(new_props.keys())

    for key in sorted(all_keys):
        path = f"{prefix}.{key}" if prefix else key
        in_old = key in old_props
        in_new = key in new_props

        if in_old and not in_new:
            changes.append(FieldChange(
                path=path, kind="removed", severity="breaking",
                old=_type_name(old_props[key]),
                message=f"Field `{path}` was removed.",
            ))
        elif not in_old and in_new:
            is_required = key in new_required
            changes.append(FieldChange(
                path=path,
                kind="required_added" if is_required else "added",
                severity="breaking" if is_required else "non-breaking",
                new=_type_name(new_props[key]),
                message=(
                    f"Field `{path}` added as required — breaks existing payloads."
                    if is_required
                    else f"Optional field `{path}` added — safe."
                ),
            ))
        else:
            # Both exist — resolve $refs (Pydantic/OpenAPI style) so referenced
            # definitions are compared instead of silently skipped.
            old_inner = _maybe_resolve(old_props[key], root_old)
            new_inner = _maybe_resolve(new_props[key], root_new)

            # Compare types and nested props
            old_t = _type_name(old_inner)
            new_t = _type_name(new_inner)
            if old_t != new_t:
                changes.append(FieldChange(
                    path=path, kind="type_changed", severity="breaking",
                    old=old_t, new=new_t,
                    message=f"Type of `{path}` changed from `{old_t}` to `{new_t}` — breaks existing payloads.",
                ))

            # Recurse into nested objects
            if old_inner.get("type") == "object" or new_inner.get("type") == "object":
                _diff_object_props(old_inner, new_inner, path, root_old, root_new, changes)

            # Compare constraints on this property
            _diff_constraints(old_inner, new_inner, path, changes)

    # Required set changes
    for key in sorted(new_required - old_required):
        if key not in all_keys or (key in old_props and key in new_props):
            path = f"{prefix}.{key}" if prefix else key
            changes.append(FieldChange(
                path=path, kind="required_added", severity="breaking",
                message=f"Field `{path}` is now required — breaks existing payloads missing it.",
            ))
    for key in sorted(old_required - new_required):
        path = f"{prefix}.{key}" if prefix else key
        changes.append(FieldChange(
            path=path, kind="required_removed", severity="non-breaking",
            message=f"Field `{path}` is no longer required — safe.",
        ))


def _diff_constraints(
    old_schema: dict,
    new_schema: dict,
    prefix: str,
    changes: list[FieldChange],
) -> None:
    """Compare validation constraints like maxLength, minimum, enum."""
    constraint_keys = [
        "minLength", "maxLength", "minimum", "maximum",
        "exclusiveMinimum", "exclusiveMaximum", "minItems", "maxItems",
    ]
    narrowing = {
        "minLength": lambda o, n: n > o if o is not None and n is not None else n is not None,
        "maxLength": lambda o, n: n < o if o is not None and n is not None else n is not None,
        "minItems": lambda o, n: n > o if o is not None and n is not None else n is not None,
        "maxItems": lambda o, n: n < o if o is not None and n is not None else n is not None,
        "minimum": lambda o, n: n > o if o is not None and n is not None else n is not None,
        "maximum": lambda o, n: n < o if o is not None and n is not None else n is not None,
        "exclusiveMinimum": lambda o, n: n > o if o is not None and n is not None else n is not None,
        "exclusiveMaximum": lambda o, n: n < o if o is not None and n is not None else n is not None,
    }
    for key in constraint_keys:
        old_val = old_schema.get(key)
        new_val = new_schema.get(key)
        if old_val != new_val:
            path = f"{prefix}.{key}" if prefix else key
            # Narrowing constraints (more restrictive) = breaking; widening = safe
            is_breaking = narrowing[key](old_val, new_val)
            changes.append(FieldChange(
                path=path, kind="changed",
                severity="breaking" if is_breaking else "warning",
                old=str(old_val), new=str(new_val),
                message=(
                    f"Constraint `{key}` on `{prefix}` changed from `{old_val}` to `{new_val}` — "
                    + ("more restrictive (breaking)." if is_breaking else "less restrictive or unspecified.")
                ),
            ))

    # Enum changes
    old_enum = old_schema.get("enum")
    new_enum = new_schema.get("enum")
    if old_enum is not None and new_enum is not None:
        old_set = set(old_enum)
        new_set = set(new_enum)
        removed = old_set - new_set
        added = new_set - old_set
        if removed:
            changes.append(FieldChange(
                path=f"{prefix}.enum", kind="changed", severity="breaking",
                old=str(sorted(removed)), message=f"Enum values removed from `{prefix}`: {sorted(removed)} — breaks existing payloads using them.",
            ))
        if added:
            changes.append(FieldChange(
                path=f"{prefix}.enum", kind="changed", severity="non-breaking",
                new=str(sorted(added)), message=f"Enum values added to `{prefix}`: {sorted(added)} — safe.",
            ))


def diff_schemas(old_schema: dict, new_schema: dict) -> DiffResult:
    """Compare two JSON Schema dicts and return a DiffResult."""
    result = DiffResult()
    changes = result.changes

    # Resolve top-level refs if present
    old_resolved = _resolve_ref(old_schema, old_schema) if "$ref" in old_schema else old_schema
    new_resolved = _resolve_ref(new_schema, new_schema) if "$ref" in new_schema else new_schema

    # Compare type at top level
    old_t = _type_name(old_resolved)
    new_t = _type_name(new_resolved)
    if old_t != new_t:
        changes.append(FieldChange(
            path="(root)", kind="type_changed", severity="breaking",
            old=old_t, new=new_t,
            message=f"Root type changed from `{old_t}` to `{new_t}` — completely incompatible.",
        ))

    # Diff object properties
    _diff_object_props(old_resolved, new_resolved, "", old_schema, new_schema, changes)

    # Diff constraints at root level
    _diff_constraints(old_resolved, new_resolved, "", changes)

    return result
