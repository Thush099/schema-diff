"""Core diff logic: compare two JSON Schema objects and classify changes."""

from __future__ import annotations

import json
from typing import Any

from schema_diff.structural import (
    _diff_all_of,
    _diff_constraints,
    _diff_object_props,
    _diff_unions,
)
from schema_diff.types import (
    DiffResult,
    FieldChange,
    _declared_types,
    _effective_types,
    _is_array_schema,
    _is_object_schema,
    _maybe_resolve,
    _type_change_is_widening,
    _type_label,
    _type_name,
    _types_change_is_widening,
)


def _diff_boolean_schemas(old, new, path: str, changes: list[FieldChange]) -> None:
    """`true` accepts every value; `false` accepts none. Both are valid schemas."""
    if old is new:
        return
    label = path or "root"
    if old is True:
        changes.append(
            FieldChange(
                path=label,
                kind="changed",
                severity="breaking",
                old="true",
                new="false" if new is False else "restricted schema",
                message=f"Schema for `{label}` changed from `true` (any value) to a restriction — breaks existing payloads.",
            )
        )
    elif old is False:
        changes.append(
            FieldChange(
                path=label,
                kind="changed",
                severity="non-breaking",
                old="false",
                new="true" if new is True else "schema",
                message=f"Schema for `{label}` changed from `false` (no values) — wider input now accepted.",
            )
        )
    elif new is True:
        changes.append(
            FieldChange(
                path=label,
                kind="changed",
                severity="non-breaking",
                new="true",
                message=f"Schema for `{label}` changed to `true` — any value is now accepted.",
            )
        )
    elif new is False:
        changes.append(
            FieldChange(
                path=label,
                kind="changed",
                severity="breaking",
                new="false",
                message=f"Schema for `{label}` changed to `false` — no value can validate.",
            )
        )


def _branch_sig(branch: Any, root: Any) -> str:
    """Stable identity for a union branch, so reordering is not a diff."""
    resolved = _maybe_resolve(branch, root) if isinstance(branch, dict) else branch
    return json.dumps(resolved, sort_keys=True, default=str)


def _union_branch_widened(old_branch, new_branch, root_old: dict, root_new: dict) -> bool:
    """True when a branch only widens its `type` and keeps all other constraints."""
    old_branch = (
        _maybe_resolve(old_branch, root_old) if isinstance(old_branch, dict) else old_branch
    )
    new_branch = (
        _maybe_resolve(new_branch, root_new) if isinstance(new_branch, dict) else new_branch
    )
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
    root_old: dict | None = None,
    root_new: dict | None = None,
) -> None:
    """Record a type change, treating added nullability/number as widening."""
    if root_old is not None and root_new is not None:
        old_types = _effective_types(old_inner, root_old)
        new_types = _effective_types(new_inner, root_new)
    else:
        old_types = _declared_types(old_inner)
        new_types = _declared_types(new_inner)
    old_t = _type_label(old_types)
    new_t = _type_label(new_types)
    if old_t == new_t:
        return
    widening = _types_change_is_widening(old_types, new_types)
    if path == "(root)":
        message = f"Root type changed from `{old_t}` to `{new_t}` — " + (
            "wider values now accepted." if widening else "completely incompatible."
        )
    else:
        message = f"Type of `{path}` changed from `{old_t}` to `{new_t}` — " + (
            "wider values now accepted." if widening else "breaks existing payloads."
        )
    changes.append(
        FieldChange(
            path=path,
            kind="type_changed",
            severity="non-breaking" if widening else "breaking",
            old=old_t,
            new=new_t,
            message=message,
        )
    )


def _diff_inner(
    old_inner: Any,
    new_inner: Any,
    path: str,
    root_old: Any,
    root_new: Any,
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
        _diff_inner_body(old_inner, new_inner, path, root_old, root_new, changes, seen)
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

    _record_type_change(old_inner, new_inner, path, changes, root_old=root_old, root_new=root_new)

    old_props_in_allof = _all_of_wrapper_without(old_inner, "properties", root_old)
    new_props_in_allof = _all_of_wrapper_without(new_inner, "properties", root_new)
    if (_is_object_schema(old_inner) or _is_object_schema(new_inner)) and not (
        old_props_in_allof or new_props_in_allof
    ):
        _diff_object_props(old_inner, new_inner, path, root_old, root_new, changes, seen)
    elif (_is_array_schema(old_inner) or _is_array_schema(new_inner)) and not _all_of_removed(
        old_inner, new_inner, root_old, root_new
    ):
        _diff_array_items(old_inner, new_inner, path, root_old, root_new, changes, seen)

    if not (
        _all_of_wrapper_without(old_inner, "additionalProperties", root_old)
        or _all_of_wrapper_without(new_inner, "additionalProperties", root_new)
    ):
        _diff_additional_properties(old_inner, new_inner, path, root_old, root_new, changes, seen)
    _diff_all_of(old_inner, new_inner, path, root_old, root_new, changes, seen)
    if not _all_of_removed(old_inner, new_inner, root_old, root_new):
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
    # `{}`, `true`, and annotation-only schemas constrain nothing. Normalize
    # them to "absent" so adding one is not reported as a breaking restriction.
    if old_items is not None and _is_unconstrained_schema(old_items, root_old):
        old_items = None
    if new_items is not None and _is_unconstrained_schema(new_items, root_new):
        new_items = None
    if old_items is None and new_items is None:
        return

    # Tuple validation (`items` as a list) — compare per position.
    if isinstance(old_items, list) or isinstance(new_items, list):
        old_seq = (
            old_items if isinstance(old_items, list) else ([] if old_items is None else [old_items])
        )
        new_seq = (
            new_items if isinstance(new_items, list) else ([] if new_items is None else [new_items])
        )
        for i in range(min(len(old_seq), len(new_seq))):
            _diff_inner(
                _maybe_resolve(old_seq[i], root_old),
                _maybe_resolve(new_seq[i], root_new),
                f"{path}[{i}]",
                root_old,
                root_new,
                changes,
                seen,
            )
        for i in range(len(new_seq), len(old_seq)):
            changes.append(
                FieldChange(
                    path=f"{path}[{i}]",
                    kind="removed",
                    severity="non-breaking",
                    message=f"Item schema for position {i} of `{path}` removed — wider input now accepted.",
                )
            )
        for i in range(len(old_seq), len(new_seq)):
            changes.append(
                FieldChange(
                    path=f"{path}[{i}]",
                    kind="added",
                    severity="breaking",
                    message=f"New item schema for position {i} of `{path}` — existing arrays may no longer validate.",
                )
            )
        return

    item_path = f"{path}[]"
    if old_items is None or new_items is None:
        if new_items is not None:
            changes.append(
                FieldChange(
                    path=item_path,
                    kind="changed",
                    severity="breaking",
                    message=f"Element schema added to `{item_path}` — every existing element must now match it.",
                )
            )
        else:
            changes.append(
                FieldChange(
                    path=item_path,
                    kind="changed",
                    severity="non-breaking",
                    message=f"Element schema removed from `{item_path}` — elements are no longer validated.",
                )
            )
        return

    _diff_inner(
        _maybe_resolve(old_items, root_old),
        _maybe_resolve(new_items, root_new),
        item_path,
        root_old,
        root_new,
        changes,
        seen,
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
    # `{}` and annotation-only schemas accept every value just like `true`.
    # Normalize them before comparing so an explicit no-op is not flagged as
    # a restriction.
    if _is_unconstrained_schema(old_value, root_old):
        old_value = True
    if _is_unconstrained_schema(new_value, root_new):
        new_value = True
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
        sub_path,
        root_old,
        root_new,
        changes,
        seen,
    )


_ANNOTATION_ONLY_KEYS = frozenset(
    {
        "$anchor",
        "$comment",
        "$defs",
        "$dynamicAnchor",
        "$id",
        "$schema",
        "default",
        "definitions",
        "deprecated",
        "description",
        "example",
        "examples",
        "readOnly",
        "title",
        "writeOnly",
    }
)


def _is_unconstrained_schema(schema, root: dict) -> bool:
    """True for `true` or annotation-only branches, which validate nothing."""
    resolved = _maybe_resolve(schema, root) if isinstance(schema, dict) else schema
    if resolved is True:
        return True
    if not isinstance(resolved, dict):
        return False
    return not (set(resolved) - _ANNOTATION_ONLY_KEYS)


def _all_of_wrapper_without(schema: dict, key: str, root: dict) -> bool:
    """True when `allOf` carries the shape but the wrapper has no direct `key`."""
    return key not in schema and bool(_all_of_entries(schema, root))


def _all_of_removed(old_schema: dict, new_schema: dict, root_old: dict, root_new: dict) -> bool:
    """True when a non-trivial allOf conjunction disappeared entirely."""
    return bool(_all_of_entries(old_schema, root_old)) and not _all_of_entries(new_schema, root_new)


def _all_of_entries(schema: dict, root: dict) -> list[tuple[int, object]]:
    """Return non-trivial `allOf` branches with their original indexes."""
    branches = schema.get("allOf")
    if not isinstance(branches, list):
        return []
    return [
        (index, branch)
        for index, branch in enumerate(branches)
        if not _is_unconstrained_schema(branch, root)
    ]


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
    old_resolved = (
        _maybe_resolve(old_schema, old_schema) if isinstance(old_schema, dict) else old_schema
    )
    new_resolved = (
        _maybe_resolve(new_schema, new_schema) if isinstance(new_schema, dict) else new_schema
    )
    if isinstance(old_resolved, bool) or isinstance(new_resolved, bool):
        _diff_boolean_schemas(old_resolved, new_resolved, "root", changes)
        return result

    # Compare type at top level. allOf wrappers carry the type in branches.
    _record_type_change(
        old_resolved,
        new_resolved,
        "(root)",
        changes,
        root_old=old_schema,
        root_new=new_schema,
    )

    # Diff object properties
    old_props_in_allof = _all_of_wrapper_without(old_resolved, "properties", old_schema)
    new_props_in_allof = _all_of_wrapper_without(new_resolved, "properties", new_schema)
    if not (old_props_in_allof or new_props_in_allof):
        _diff_object_props(old_resolved, new_resolved, "", old_schema, new_schema, changes, seen)
    if not (
        _all_of_wrapper_without(old_resolved, "additionalProperties", old_schema)
        or _all_of_wrapper_without(new_resolved, "additionalProperties", new_schema)
    ):
        _diff_additional_properties(
            old_resolved, new_resolved, "", old_schema, new_schema, changes, seen
        )
    _diff_all_of(old_resolved, new_resolved, "", old_schema, new_schema, changes, seen)

    # Removed allOf composition is reported separately; its branches may
    # contain constraints the replacement no longer lists.
    allof_removed = _all_of_removed(old_resolved, new_resolved, old_schema, new_schema)
    if not allof_removed:
        _diff_constraints(old_resolved, new_resolved, "", changes)
        _diff_unions(old_resolved, new_resolved, "", old_schema, new_schema, changes)

    # Diff array items at root level
    if (
        old_resolved.get("items") is not None or new_resolved.get("items") is not None
    ) and not allof_removed:
        _diff_array_items(old_resolved, new_resolved, "", old_schema, new_schema, changes, seen)

    return result
