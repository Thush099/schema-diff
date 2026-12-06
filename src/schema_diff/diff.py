"""Core diff logic: compare two JSON Schema objects and classify changes."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from urllib.parse import unquote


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
    """Resolve a chain of local `$ref`s, stopping at external or cyclic refs."""
    current = schema
    seen: set[str] = set()
    while isinstance(current, dict) and "$ref" in current:
        ref = current.get("$ref")
        if not isinstance(ref, str) or ref in seen:
            break
        target = _pointer_get(root, ref)
        if not isinstance(target, (dict, bool)):
            break
        seen.add(ref)
        current = target
    return current


def _maybe_resolve(schema, root: dict):
    """Resolve a property's $ref so referenced definitions are actually diffed."""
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


def _type_change_is_widening(old_schema: dict, new_schema: dict) -> bool:
    """True when the new type accepts every value the old type accepted.

    JSON Schema has no values outside "any", so removing `type` widens. A
    nullable type is a union, and "number" includes every "integer".
    """
    old_types = _declared_types(old_schema)
    new_types = _declared_types(new_schema)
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


def _is_object_schema(schema: dict) -> bool:
    """Object schemas may omit `type` and constrain via `properties`."""
    return _declares_type(schema, "object") or "properties" in schema


def _is_array_schema(schema: dict) -> bool:
    """Array schemas may omit `type` and constrain via `items`."""
    return _declares_type(schema, "array") or "items" in schema


def _diff_boolean_schemas(old, new, path: str, changes: list[FieldChange]) -> None:
    """`true` accepts every value; `false` accepts none. Both are valid schemas."""
    if old is new:
        return
    label = path or "root"
    if old is True:
        changes.append(FieldChange(
            path=label, kind="changed", severity="breaking",
            old="true", new="false" if new is False else "restricted schema",
            message=f"Schema for `{label}` changed from `true` (any value) to a restriction — breaks existing payloads.",
        ))
    elif old is False:
        changes.append(FieldChange(
            path=label, kind="changed", severity="non-breaking",
            old="false", new="true" if new is True else "schema",
            message=f"Schema for `{label}` changed from `false` (no values) — wider input now accepted.",
        ))
    elif new is True:
        changes.append(FieldChange(
            path=label, kind="changed", severity="non-breaking",
            new="true",
            message=f"Schema for `{label}` changed to `true` — any value is now accepted.",
        ))
    elif new is False:
        changes.append(FieldChange(
            path=label, kind="changed", severity="breaking",
            new="false",
            message=f"Schema for `{label}` changed to `false` — no value can validate.",
        ))


def _branch_sig(branch: dict, root: dict) -> str:
    """Stable identity for a union branch, so reordering is not a diff."""
    resolved = _maybe_resolve(branch, root) if isinstance(branch, dict) else branch
    return json.dumps(resolved, sort_keys=True, default=str)


def _union_branch_widened(old_branch, new_branch, root_old: dict, root_new: dict) -> bool:
    """True when a branch only widens its `type` and keeps all other constraints."""
    old_branch = _maybe_resolve(old_branch, root_old) if isinstance(old_branch, dict) else old_branch
    new_branch = _maybe_resolve(new_branch, root_new) if isinstance(new_branch, dict) else new_branch
    if not isinstance(old_branch, dict) or not isinstance(new_branch, dict):
        return False
    if _type_name(old_branch) == _type_name(new_branch):
        return False
    old_rest = {key: value for key, value in old_branch.items() if key != "type"}
    new_rest = {key: value for key, value in new_branch.items() if key != "type"}
    return old_rest == new_rest and _type_change_is_widening(old_branch, new_branch)


def _record_type_change(
    old_inner: dict,
    new_inner: dict,
    path: str,
    changes: list[FieldChange],
) -> None:
    """Record a type change, treating added nullability/number as widening."""
    old_t = _type_name(old_inner)
    new_t = _type_name(new_inner)
    if old_t == new_t:
        return
    widening = _type_change_is_widening(old_inner, new_inner)
    if path == "(root)":
        message = (
            f"Root type changed from `{old_t}` to `{new_t}` — "
            + ("wider values now accepted." if widening else "completely incompatible.")
        )
    else:
        message = (
            f"Type of `{path}` changed from `{old_t}` to `{new_t}` — "
            + ("wider values now accepted." if widening else "breaks existing payloads.")
        )
    changes.append(FieldChange(
        path=path,
        kind="type_changed",
        severity="non-breaking" if widening else "breaking",
        old=old_t,
        new=new_t,
        message=message,
    ))


def _diff_inner(
    old_inner: dict,
    new_inner: dict,
    path: str,
    root_old: dict,
    root_new: dict,
    changes: list[FieldChange],
    seen: set,
) -> None:
    """Compare a schema pair, guarding only the active recursion path.

    `seen` is the current stack, not a set of every pair ever visited: the same
    `$ref` can legitimately be reached through several properties and each path
    needs its own findings. A pair already on the stack is a cycle, so stop.
    """
    key = (id(old_inner), id(new_inner))
    if key in seen:
        return
    seen.add(key)
    try:
        _diff_inner_body(
            old_inner, new_inner, path, root_old, root_new, changes, seen
        )
    finally:
        seen.discard(key)


def _diff_inner_body(
    old_inner: dict,
    new_inner: dict,
    path: str,
    root_old: dict,
    root_new: dict,
    changes: list[FieldChange],
    seen: set,
) -> None:
    """Compare two already-resolved schemas that sit at the same `path`."""
    if isinstance(old_inner, bool) or isinstance(new_inner, bool):
        _diff_boolean_schemas(old_inner, new_inner, path, changes)
        return

    _record_type_change(old_inner, new_inner, path, changes)

    if _is_object_schema(old_inner) or _is_object_schema(new_inner):
        _diff_object_props(old_inner, new_inner, path, root_old, root_new, changes, seen)
    elif _is_array_schema(old_inner) or _is_array_schema(new_inner):
        _diff_array_items(old_inner, new_inner, path, root_old, root_new, changes, seen)

    _diff_additional_properties(
        old_inner, new_inner, path, root_old, root_new, changes, seen
    )
    _diff_constraints(old_inner, new_inner, path, changes)
    _diff_unions(old_inner, new_inner, path, root_old, root_new, changes)


def _diff_array_items(
    old_schema: dict,
    new_schema: dict,
    path: str,
    root_old: dict,
    root_new: dict,
    changes: list[FieldChange],
    seen: set,
) -> None:
    """Diff the schemas of array elements; array payloads are where breaking
    changes hide, since `items` is never a property of the parent object."""
    old_items = old_schema.get("items")
    new_items = new_schema.get("items")
    if old_items is None and new_items is None:
        return

    # Tuple validation (`items` as a list) — compare per position.
    if isinstance(old_items, list) or isinstance(new_items, list):
        old_seq = old_items if isinstance(old_items, list) else ([] if old_items is None else [old_items])
        new_seq = new_items if isinstance(new_items, list) else ([] if new_items is None else [new_items])
        for i in range(min(len(old_seq), len(new_seq))):
            _diff_inner(
                _maybe_resolve(old_seq[i], root_old),
                _maybe_resolve(new_seq[i], root_new),
                f"{path}[{i}]", root_old, root_new, changes, seen,
            )
        for i in range(len(new_seq), len(old_seq)):
            changes.append(FieldChange(
                path=f"{path}[{i}]", kind="removed", severity="non-breaking",
                message=f"Item schema for position {i} of `{path}` removed — wider input now accepted.",
            ))
        for i in range(len(old_seq), len(new_seq)):
            changes.append(FieldChange(
                path=f"{path}[{i}]", kind="added", severity="breaking",
                message=f"New item schema for position {i} of `{path}` — existing arrays may no longer validate.",
            ))
        return

    item_path = f"{path}[]"
    if old_items is None or new_items is None:
        if new_items is not None:
            changes.append(FieldChange(
                path=item_path, kind="changed", severity="breaking",
                message=f"Element schema added to `{item_path}` — every existing element must now match it.",
            ))
        else:
            changes.append(FieldChange(
                path=item_path, kind="changed", severity="non-breaking",
                message=f"Element schema removed from `{item_path}` — elements are no longer validated.",
            ))
        return

    _diff_inner(
        _maybe_resolve(old_items, root_old),
        _maybe_resolve(new_items, root_new),
        item_path, root_old, root_new, changes, seen,
    )


def _diff_additional_properties(
    old_schema: dict,
    new_schema: dict,
    path: str,
    root_old: dict,
    root_new: dict,
    changes: list[FieldChange],
    seen: set,
) -> None:
    """Compare the schema applied to keys not named in `properties`."""
    # Absent `additionalProperties` defaults to true (any extra value).
    old_value = old_schema.get("additionalProperties", True)
    new_value = new_schema.get("additionalProperties", True)
    # Equal booleans mean no change. Two equal dicts may still contain a
    # `$ref` whose target changed, so let `_diff_inner` resolve those.
    if (
        not isinstance(old_value, dict)
        and not isinstance(new_value, dict)
        and old_value == new_value
    ):
        return
    sub_path = f"{path}.additionalProperties" if path else "additionalProperties"
    _diff_inner(
        _maybe_resolve(old_value, root_old) if isinstance(old_value, dict) else old_value,
        _maybe_resolve(new_value, root_new) if isinstance(new_value, dict) else new_value,
        sub_path, root_old, root_new, changes, seen,
    )


def _diff_unions(
    old_schema: dict,
    new_schema: dict,
    path: str,
    root_old: dict,
    root_new: dict,
    changes: list[FieldChange],
) -> None:
    """Compare anyOf/oneOf alternatives; a removed branch rejects payloads that
    used to validate, which is breaking just like a narrowed enum."""
    for key in ("anyOf", "oneOf"):
        old_branches = old_schema.get(key)
        new_branches = new_schema.get(key)
        if old_branches is None and new_branches is None:
            continue
        sub_path = f"{path}.{key}" if path else key
        if old_branches is None:
            changes.append(FieldChange(
                path=sub_path, kind="changed", severity="breaking",
                message=f"`{key}` restriction added to `{path or 'root'}` — payloads not matching any branch are now rejected.",
            ))
            continue
        if new_branches is None:
            changes.append(FieldChange(
                path=sub_path, kind="changed", severity="non-breaking",
                message=f"`{key}` restriction removed from `{path or 'root'}` — broader input accepted.",
            ))
            continue
        old_by_sig = {_branch_sig(b, root_old): b for b in old_branches}
        new_by_sig = {_branch_sig(b, root_new): b for b in new_branches}
        old_sigs = set(old_by_sig)
        new_sigs = set(new_by_sig)
        if old_sigs == new_sigs:
            continue
        unmatched_new = set(new_sigs - old_sigs)
        for sig in sorted(old_sigs - new_sigs):
            widened_sig = None
            if key == "anyOf":
                for candidate in sorted(unmatched_new):
                    if _union_branch_widened(old_by_sig[sig], new_by_sig[candidate], root_old, root_new):
                        widened_sig = candidate
                        break
            if widened_sig is not None:
                unmatched_new.discard(widened_sig)
                changes.append(FieldChange(
                    path=sub_path, kind="changed", severity="non-breaking",
                    old=sig, new=widened_sig,
                    message=f"`{key}` alternative widened in `{path or 'root'}` — values from the old branch still validate.",
                ))
            else:
                changes.append(FieldChange(
                    path=sub_path, kind="removed", severity="breaking", old=sig,
                    message=f"`{key}` alternative removed from `{path or 'root'}` — payloads using it now fail validation.",
                ))
        for sig in sorted(unmatched_new):
            changes.append(FieldChange(
                path=sub_path, kind="added", severity="non-breaking", new=sig,
                message=f"`{key}` alternative added to `{path or 'root'}`.",
            ))


def _diff_object_props(
    old_schema: dict,
    new_schema: dict,
    prefix: str,
    root_old: dict,
    root_new: dict,
    changes: list[FieldChange],
    seen: set,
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
            _diff_inner(
                _maybe_resolve(old_props[key], root_old),
                _maybe_resolve(new_props[key], root_new),
                path, root_old, root_new, changes, seen,
            )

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

    # Const changes. Pydantic v2 emits `const` for Literal fields; a changed
    # literal rejects payloads that were previously valid.
    const_path = f"{prefix}.const" if prefix else "const"
    has_old_const = "const" in old_schema
    has_new_const = "const" in new_schema
    old_const = old_schema.get("const")
    new_const = new_schema.get("const")
    old_const_label = json.dumps(old_const, sort_keys=True, default=str)
    new_const_label = json.dumps(new_const, sort_keys=True, default=str)
    if not has_old_const and has_new_const:
        changes.append(FieldChange(
            path=const_path, kind="changed", severity="breaking",
            new=new_const_label,
            message=f"Const constraint added to `{prefix or 'root'}` — only `{new_const_label}` is now accepted.",
        ))
    elif has_old_const and not has_new_const:
        changes.append(FieldChange(
            path=const_path, kind="changed", severity="non-breaking",
            old=old_const_label,
            message=f"Const constraint removed from `{prefix or 'root'}` — the value is no longer fixed.",
        ))
    elif has_old_const and has_new_const and old_const != new_const:
        changes.append(FieldChange(
            path=const_path, kind="changed", severity="breaking",
            old=old_const_label, new=new_const_label,
            message=(
                f"Const value of `{prefix or 'root'}` changed from `{old_const_label}` "
                f"to `{new_const_label}` — breaks payloads using the old value."
            ),
        ))

    # Enum changes
    enum_path = f"{prefix}.enum" if prefix else "enum"
    old_enum = old_schema.get("enum")
    new_enum = new_schema.get("enum")
    if old_enum is None and new_enum is not None:
        changes.append(FieldChange(
            path=enum_path, kind="changed", severity="breaking",
            new=str(list(new_enum)),
            message=f"Enum constraint added to `{prefix or 'root'}` — only listed values are now accepted.",
        ))
    elif old_enum is not None and new_enum is None:
        changes.append(FieldChange(
            path=enum_path, kind="changed", severity="non-breaking",
            old=str(list(old_enum)),
            message=f"Enum constraint removed from `{prefix or 'root'}` — any value is now accepted.",
        ))
    elif old_enum is not None and new_enum is not None:
        # Enum members may be objects or arrays, so canonical JSON is the key.
        old_by_key = {json.dumps(v, sort_keys=True, default=str): v for v in old_enum}
        new_by_key = {json.dumps(v, sort_keys=True, default=str): v for v in new_enum}
        removed = sorted(old_by_key.keys() - new_by_key.keys())
        added = sorted(new_by_key.keys() - old_by_key.keys())
        if removed:
            changes.append(FieldChange(
                path=enum_path, kind="changed", severity="breaking",
                old=str(removed), message=f"Enum values removed from `{prefix or 'root'}`: {removed} — breaks existing payloads using them.",
            ))
        if added:
            changes.append(FieldChange(
                path=enum_path, kind="changed", severity="non-breaking",
                new=str(added), message=f"Enum values added to `{prefix or 'root'}`: {added} — safe.",
            ))


def diff_schemas(old_schema: dict | bool, new_schema: dict | bool) -> DiffResult:
    """Compare two JSON Schemas and return a DiffResult."""
    if not isinstance(old_schema, (dict, bool)) or not isinstance(new_schema, (dict, bool)):
        raise TypeError("JSON Schemas must be objects or booleans")
    result = DiffResult()
    changes = result.changes
    seen: set = set()

    # Boolean schemas are valid at the root too.
    if isinstance(old_schema, bool) or isinstance(new_schema, bool):
        _diff_inner(old_schema, new_schema, "root", old_schema, new_schema, changes, seen)
        return result

    # Resolve top-level refs, including refs that point to other refs.
    old_resolved = _maybe_resolve(old_schema, old_schema) if isinstance(old_schema, dict) else old_schema
    new_resolved = _maybe_resolve(new_schema, new_schema) if isinstance(new_schema, dict) else new_schema
    if isinstance(old_resolved, bool) or isinstance(new_resolved, bool):
        _diff_boolean_schemas(old_resolved, new_resolved, "root", changes)
        return result

    # Compare type at top level
    _record_type_change(old_resolved, new_resolved, "(root)", changes)

    # Diff object properties
    _diff_object_props(old_resolved, new_resolved, "", old_schema, new_schema, changes, seen)
    _diff_additional_properties(
        old_resolved, new_resolved, "", old_schema, new_schema, changes, seen
    )

    # Diff constraints at root level
    _diff_constraints(old_resolved, new_resolved, "", changes)

    # Diff unions at root level (anyOf / oneOf)
    _diff_unions(old_resolved, new_resolved, "", old_schema, new_schema, changes)

    # Diff array items at root level
    if old_resolved.get("items") is not None or new_resolved.get("items") is not None:
        _diff_array_items(old_resolved, new_resolved, "", old_schema, new_schema, changes, seen)

    return result
