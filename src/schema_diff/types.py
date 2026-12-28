"""Core diff logic: compare two JSON Schema objects and classify changes."""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import unquote


@dataclass
class FieldChange:
    path: str  # e.g. "properties.email" or "required"
    kind: str  # "added" | "removed" | "changed" | "type_changed" | "required_added" | "required_removed"
    severity: str  # "breaking" | "non-breaking" | "warning"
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


def _pointer_get(root, ref: str):
    """Look up a JSON Pointer fragment, decoding `~0`, `~1`, and percent escapes."""
    if ref == "#":
        return root
    if not ref.startswith("#/"):
        return None
    node = root
    for raw_part in ref[2:].split("/"):
        part = unquote(raw_part).replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict):
            if part not in node:
                return None
            node = node[part]
        elif isinstance(node, list):
            try:
                index = int(part)
            except (TypeError, ValueError):
                return None
            if index < 0 or index >= len(node):
                return None
            node = node[index]
        else:
            return None
    return node


def _resolve_ref(schema, root: dict):
    """Resolve local `$ref` chains and retain each target's sibling constraints."""
    dialect = root.get("$schema", "") if isinstance(root, dict) else ""
    supports_ref_siblings = not any(f"draft-{draft}" in dialect for draft in ("04", "06", "07"))
    current = schema
    seen: set[str] = set()
    siblings = []
    while isinstance(current, dict) and "$ref" in current:
        ref = current.get("$ref")
        if not isinstance(ref, str) or ref in seen:
            return current
        target = _pointer_get(root, ref)
        if not isinstance(target, (dict, bool)):
            return current
        seen.add(ref)
        if supports_ref_siblings:
            sibling = {key: value for key, value in current.items() if key != "$ref"}
            if sibling:
                siblings.append(sibling)
        current = target
    return {"allOf": [current, *siblings]} if siblings else current


def _maybe_resolve(schema, root: dict):
    """Resolve a property's `$ref` so referenced definitions are actually diffed."""
    if isinstance(schema, dict) and "$ref" in schema:
        return _resolve_ref(schema, root)
    return schema


def _type_name(schema: dict) -> str:
    t = schema.get("type", "unknown")
    if isinstance(t, list):
        return "|".join(sorted(t))
    return str(t)


def _declared_types(schema: dict) -> set | None:
    """The declared type names, or None when `type` is omitted (any value)."""
    t = schema.get("type")
    if isinstance(t, str):
        return {t}
    if isinstance(t, list):
        return {name for name in t if isinstance(name, str)}
    return None


def _declares_type(schema: dict, name: str) -> bool:
    """True when `schema` declares `name`, including inside a type union."""
    t = schema.get("type")
    return t == name or (isinstance(t, list) and name in t)


def _effective_types(schema, root: dict, seen: set | None = None) -> set | None:
    """The types a schema accepts after intersecting its `allOf` branches.

    Returns None when no branch names a type (so any JSON value is allowed),
    and an empty set when the conjunction is impossible.
    """
    if schema is False:
        return set()
    if not isinstance(schema, dict):
        return None
    seen = set() if seen is None else seen
    identity = id(schema)
    if identity in seen:
        return None
    seen.add(identity)
    try:
        constraints = []
        declared = _declared_types(schema)
        if declared is not None:
            constraints.append(declared)
        branches = schema.get("allOf")
        if isinstance(branches, list):
            for branch in branches:
                resolved = _maybe_resolve(branch, root) if isinstance(branch, dict) else branch
                if resolved is False:
                    return set()
                if resolved is True or not isinstance(resolved, dict):
                    continue
                branch_types = _effective_types(resolved, root, seen)
                if branch_types is not None:
                    constraints.append(branch_types)
        if not constraints:
            return None
        effective = set(constraints[0])
        for constraint in constraints[1:]:
            effective &= constraint
        return effective
    finally:
        seen.discard(identity)


def _type_label(types: set | None) -> str:
    """Human-readable type name for a set returned by `_effective_types`."""
    if types is None:
        return "unknown"
    if not types:
        return "never"
    return "|".join(sorted(types))


def _types_change_is_widening(old_types: set | None, new_types: set | None) -> bool:
    """True when every old type is accepted by the new type set."""
    if old_types is None:
        return new_types is None
    if new_types is None:
        return True
    if old_types <= new_types:
        return True
    if "integer" in old_types and "number" in new_types:
        # "integer" values are a subset of "number" values.
        return (old_types - {"integer"}) | {"number"} <= new_types
    return False


def _type_change_is_widening(old_schema: dict, new_schema: dict) -> bool:
    """True when the new type accepts every value the old type accepted.

    JSON Schema has no values outside "any", so removing `type` widens. A
    nullable type is a union, and "number" includes every "integer".
    """
    return _types_change_is_widening(_declared_types(old_schema), _declared_types(new_schema))


def _is_object_schema(schema: dict) -> bool:
    """Object schemas may omit `type` and constrain via `properties`."""
    return _declares_type(schema, "object") or "properties" in schema


def _is_array_schema(schema: dict) -> bool:
    """Array schemas may omit `type` and constrain via `items`."""
    return _declares_type(schema, "array") or "items" in schema
