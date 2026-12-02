"""Tests for schema-diff core logic."""
import pytest
from schema_diff import diff_schemas


class TestTypeChanges:
    def test_root_type_changed_breaking(self):
        old = {"type": "object", "properties": {}}
        new = {"type": "array"}
        r = diff_schemas(old, new)
        assert r.has_breaking
        assert any(c.kind == "type_changed" and c.path == "(root)" for c in r.breaking)

    def test_field_type_changed_breaking(self):
        old = {"type": "object", "properties": {"age": {"type": "integer"}}}
        new = {"type": "object", "properties": {"age": {"type": "string"}}}
        r = diff_schemas(old, new)
        assert r.has_breaking
        assert any(c.path == "age" and c.kind == "type_changed" for c in r.breaking)


class TestFieldAdded:
    def test_optional_field_added_non_breaking(self):
        old = {"type": "object", "properties": {"name": {"type": "string"}}}
        new = {"type": "object", "properties": {"name": {"type": "string"}, "email": {"type": "string"}}}
        r = diff_schemas(old, new)
        assert not r.has_breaking
        assert any(c.path == "email" and c.severity == "non-breaking" for c in r.changes)

    def test_required_field_added_breaking(self):
        old = {"type": "object", "properties": {"name": {"type": "string"}}}
        new = {"type": "object", "properties": {"name": {"type": "string"}, "email": {"type": "string"}}, "required": ["email"]}
        r = diff_schemas(old, new)
        assert r.has_breaking
        assert any(c.path == "email" and c.kind == "required_added" for c in r.breaking)


class TestFieldRemoved:
    def test_field_removed_breaking(self):
        old = {"type": "object", "properties": {"name": {"type": "string"}, "old_field": {"type": "integer"}}}
        new = {"type": "object", "properties": {"name": {"type": "string"}}}
        r = diff_schemas(old, new)
        assert r.has_breaking
        assert any(c.path == "old_field" and c.kind == "removed" for c in r.breaking)


class TestRequiredChanges:
    def test_required_added_breaking(self):
        old = {"type": "object", "properties": {"a": {"type": "string"}, "b": {"type": "string"}}, "required": ["a"]}
        new = {"type": "object", "properties": {"a": {"type": "string"}, "b": {"type": "string"}}, "required": ["a", "b"]}
        r = diff_schemas(old, new)
        assert r.has_breaking
        assert any(c.path == "b" and c.kind == "required_added" for c in r.breaking)

    def test_required_removed_non_breaking(self):
        old = {"type": "object", "properties": {"a": {"type": "string"}, "b": {"type": "string"}}, "required": ["a", "b"]}
        new = {"type": "object", "properties": {"a": {"type": "string"}, "b": {"type": "string"}}, "required": ["a"]}
        r = diff_schemas(old, new)
        assert not r.has_breaking
        assert any(c.path == "b" and c.kind == "required_removed" for c in r.non_breaking)


class TestConstraintChanges:
    def test_narrowing_constraint_breaking(self):
        old = {"type": "object", "properties": {"name": {"type": "string", "maxLength": 100}}}
        new = {"type": "object", "properties": {"name": {"type": "string", "maxLength": 50}}}
        r = diff_schemas(old, new)
        assert r.has_breaking

    def test_widening_constraint_warning(self):
        old = {"type": "object", "properties": {"name": {"type": "string", "maxLength": 50}}}
        new = {"type": "object", "properties": {"name": {"type": "string", "maxLength": 100}}}
        r = diff_schemas(old, new)
        assert not r.has_breaking

    def test_min_added_breaking(self):
        old = {"type": "object", "properties": {"age": {"type": "integer"}}}
        new = {"type": "object", "properties": {"age": {"type": "integer", "minimum": 0}}}
        r = diff_schemas(old, new)
        assert r.has_breaking


class TestEnumChanges:
    def test_enum_value_removed_breaking(self):
        old = {"type": "object", "properties": {"status": {"type": "string", "enum": ["active", "inactive", "banned"]}}}
        new = {"type": "object", "properties": {"status": {"type": "string", "enum": ["active", "inactive"]}}}
        r = diff_schemas(old, new)
        assert r.has_breaking
        assert any(c.path == "status.enum" and c.severity == "breaking" for c in r.changes)

    def test_enum_value_added_non_breaking(self):
        old = {"type": "object", "properties": {"status": {"type": "string", "enum": ["active", "inactive"]}}}
        new = {"type": "object", "properties": {"status": {"type": "string", "enum": ["active", "inactive", "pending"]}}}
        r = diff_schemas(old, new)
        assert not r.has_breaking
        assert any(c.path == "status.enum" and c.severity == "non-breaking" for c in r.changes)


class TestNestedObjects:
    def test_nested_field_type_change(self):
        old = {"type": "object", "properties": {"address": {"type": "object", "properties": {"zip": {"type": "integer"}}}}}
        new = {"type": "object", "properties": {"address": {"type": "object", "properties": {"zip": {"type": "string"}}}}}
        r = diff_schemas(old, new)
        assert r.has_breaking
        assert any("zip" in c.path for c in r.breaking)

    def test_nested_optional_field_added(self):
        old = {"type": "object", "properties": {"address": {"type": "object", "properties": {"street": {"type": "string"}}}}}
        new = {"type": "object", "properties": {"address": {"type": "object", "properties": {"street": {"type": "string"}, "country": {"type": "string"}}}}}
        r = diff_schemas(old, new)
        assert not r.has_breaking
        assert any("country" in c.path for c in r.non_breaking)


class TestIdentical:
    def test_identical_schemas_no_changes(self):
        schema = {"type": "object", "properties": {"a": {"type": "string"}}}
        r = diff_schemas(schema, schema)
        assert len(r.changes) == 0
        assert r.summary() == "0 breaking, 0 non-breaking, 0 warning(s)"


class TestDiffResult:
    def test_has_breaking(self):
        from schema_diff import DiffResult, FieldChange
        r = DiffResult()
        assert not r.has_breaking
        r.changes.append(FieldChange("x", "removed", "breaking", message="test"))
        assert r.has_breaking


class TestRefResolution:
    """Pydantic/OpenAPI schemas reference nested models via $ref; those must be diffed."""

    def _wrap(self, address_def):
        return {
            "type": "object",
            "properties": {"address": {"$ref": "#/$defs/Address"}},
            "$defs": {"Address": address_def},
        }

    def test_type_change_inside_ref_detected(self):
        old = self._wrap({"type": "object", "properties": {"zip": {"type": "string"}}})
        new = self._wrap({"type": "object", "properties": {"zip": {"type": "integer"}}})
        r = diff_schemas(old, new)
        assert r.has_breaking
        assert any(c.path == "address.zip" for c in r.breaking)

    def test_field_removed_inside_ref_detected(self):
        old = self._wrap({"type": "object", "properties": {"zip": {"type": "string"}, "city": {"type": "string"}}})
        new = self._wrap({"type": "object", "properties": {"zip": {"type": "string"}}})
        r = diff_schemas(old, new)
        assert any(c.path == "address.city" and c.kind == "removed" for c in r.breaking)

    def test_inline_vs_ref_same_type_not_flagged(self):
        addr = {"type": "object", "properties": {"zip": {"type": "string"}}}
        old = {"type": "object", "properties": {"address": addr}}
        new = self._wrap(addr)
        r = diff_schemas(old, new)
        assert not any(c.kind == "type_changed" for c in r.changes)

    def test_definitions_keyword_supported(self):
        # Pydantic v1 style: pointers under "definitions" instead of "$defs".
        old = {
            "type": "object",
            "properties": {"user": {"$ref": "#/definitions/User"}},
            "definitions": {"User": {"type": "object", "properties": {"age": {"type": "integer"}}}},
        }
        new = {
            "type": "object",
            "properties": {"user": {"$ref": "#/definitions/User"}},
            "definitions": {"User": {"type": "object", "properties": {"age": {"type": "string"}}}},
        }
        r = diff_schemas(old, new)
        assert any(c.path == "user.age" for c in r.breaking)


class TestExclusiveBounds:
    def test_exclusive_minimum_tightening_is_breaking(self):
        old = {"type": "object", "properties": {"n": {"type": "integer", "exclusiveMinimum": 0}}}
        new = {"type": "object", "properties": {"n": {"type": "integer", "exclusiveMinimum": 10}}}
        r = diff_schemas(old, new)
        assert any(c.severity == "breaking" and "exclusiveMinimum" in c.path for c in r.changes)

    def test_exclusive_maximum_tightening_is_breaking(self):
        old = {"type": "object", "properties": {"n": {"type": "integer", "exclusiveMaximum": 100}}}
        new = {"type": "object", "properties": {"n": {"type": "integer", "exclusiveMaximum": 50}}}
        r = diff_schemas(old, new)
        assert any(c.severity == "breaking" and "exclusiveMaximum" in c.path for c in r.changes)

    def test_exclusive_bound_widening_is_warning(self):
        old = {"type": "object", "properties": {"n": {"type": "integer", "exclusiveMinimum": 10}}}
        new = {"type": "object", "properties": {"n": {"type": "integer", "exclusiveMinimum": 0}}}
        r = diff_schemas(old, new)
        assert not r.has_breaking
        assert any(c.severity == "warning" for c in r.changes)


class TestArrayItems:
    """Array payloads hide changes: `items` is never a property of the parent."""

    def test_item_property_type_change_is_breaking(self):
        old = {"type": "object", "properties": {"tags": {"type": "array", "items": {"type": "object", "properties": {"name": {"type": "string"}}}}}}
        new = {"type": "object", "properties": {"tags": {"type": "array", "items": {"type": "object", "properties": {"name": {"type": "integer"}}}}}}
        r = diff_schemas(old, new)
        assert r.has_breaking
        assert any(c.path == "tags[].name" for c in r.breaking)

    def test_item_ref_resolved(self):
        def wrap(row_type):
            return {
                "type": "object",
                "properties": {"rows": {"type": "array", "items": {"$ref": "#/$defs/Row"}}},
                "$defs": {"Row": {"type": "object", "properties": {"id": {"type": row_type}}}},
            }
        r = diff_schemas(wrap("string"), wrap("integer"))
        assert any(c.path == "rows[].id" and c.severity == "breaking" for c in r.changes)

    def test_item_required_added_is_breaking(self):
        old = {"type": "object", "properties": {"rows": {"type": "array", "items": {"type": "object", "properties": {"id": {"type": "string"}}}}}}
        new = {"type": "object", "properties": {"rows": {"type": "array", "items": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}}}}
        r = diff_schemas(old, new)
        assert any(c.kind == "required_added" and c.severity == "breaking" for c in r.changes)

    def test_item_schema_added_is_breaking(self):
        old = {"type": "object", "properties": {"xs": {"type": "array"}}}
        new = {"type": "object", "properties": {"xs": {"type": "array", "items": {"type": "integer"}}}}
        r = diff_schemas(old, new)
        assert any(c.path == "xs[]" and c.severity == "breaking" for c in r.changes)

    def test_item_constraint_narrowed_is_breaking(self):
        old = {"type": "object", "properties": {"xs": {"type": "array", "items": {"type": "string", "maxLength": 100}}}}
        new = {"type": "object", "properties": {"xs": {"type": "array", "items": {"type": "string", "maxLength": 10}}}}
        assert diff_schemas(old, new).has_breaking

    def test_identical_arrays_have_no_changes(self):
        schema = {"type": "object", "properties": {"xs": {"type": "array", "items": {"type": "string"}}}}
        assert len(diff_schemas(schema, schema).changes) == 0


class TestUnions:
    def test_branch_removed_is_breaking(self):
        old = {"type": "object", "properties": {"v": {"anyOf": [{"type": "string"}, {"type": "integer"}]}}}
        new = {"type": "object", "properties": {"v": {"anyOf": [{"type": "string"}]}}}
        r = diff_schemas(old, new)
        assert any(c.path == "v.anyOf" and c.severity == "breaking" for c in r.changes)

    def test_branch_added_is_non_breaking(self):
        old = {"type": "object", "properties": {"v": {"oneOf": [{"type": "string"}]}}}
        new = {"type": "object", "properties": {"v": {"oneOf": [{"type": "string"}, {"type": "integer"}]}}}
        r = diff_schemas(old, new)
        assert not r.has_breaking
        assert any(c.severity == "non-breaking" and c.path == "v.oneOf" for c in r.changes)

    def test_branch_reorder_is_not_a_change(self):
        branches = [{"type": "string"}, {"type": "integer"}]
        old = {"type": "object", "properties": {"v": {"anyOf": branches}}}
        new = {"type": "object", "properties": {"v": {"anyOf": list(reversed(branches))}}}
        assert len(diff_schemas(old, new).changes) == 0

    def test_union_added_where_none_existed_is_breaking(self):
        old = {"type": "object", "properties": {"v": {"type": "string"}}}
        new = {"type": "object", "properties": {"v": {"anyOf": [{"type": "string"}]}}}
        assert diff_schemas(old, new).has_breaking


class TestRecursiveSchemas:
    def test_self_referential_schema_terminates(self):
        def tree(node_type):
            return {
                "type": "object",
                "properties": {"child": {"$ref": "#/$defs/Node"}},
                "$defs": {"Node": {"type": "object", "properties": {
                    "name": {"type": node_type},
                    "child": {"$ref": "#/$defs/Node"},
                }}},
            }
        assert not diff_schemas(tree("string"), tree("string")).has_breaking
        assert diff_schemas(tree("string"), tree("integer")).has_breaking


class TestRootLevelSchemas:
    def test_root_array_items_type_change_breaking(self):
        old = {"type": "array", "items": {"type": "integer"}}
        new = {"type": "array", "items": {"type": "string"}}
        r = diff_schemas(old, new)
        assert r.has_breaking
        assert any(c.kind == "type_changed" for c in r.breaking)

    def test_root_array_items_no_change(self):
        old = {"type": "array", "items": {"type": "integer"}}
        new = {"type": "array", "items": {"type": "integer"}}
        r = diff_schemas(old, new)
        assert not r.has_breaking
        assert len(r.changes) == 0

    def test_root_anyof_alternative_removed_breaking(self):
        old = {"anyOf": [{"type": "string"}, {"type": "integer"}]}
        new = {"anyOf": [{"type": "string"}]}
        r = diff_schemas(old, new)
        assert r.has_breaking
        assert any(c.path == "anyOf" for c in r.breaking)

    def test_root_oneof_alternative_removed_breaking(self):
        old = {"oneOf": [{"type": "string"}, {"type": "integer"}]}
        new = {"oneOf": [{"type": "string"}]}
        r = diff_schemas(old, new)
        assert r.has_breaking
        assert any(c.path == "oneOf" for c in r.breaking)
