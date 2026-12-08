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


class TestTypeWidening:
    def test_adding_null_to_a_field_is_non_breaking(self):
        old = {"type": "object", "properties": {"nickname": {"type": "string"}}}
        new = {"type": "object", "properties": {"nickname": {"type": ["string", "null"]}}}
        r = diff_schemas(old, new)
        assert not r.has_breaking
        assert any(c.path == "nickname" and c.kind == "type_changed" for c in r.non_breaking)

    def test_removing_null_from_a_field_is_breaking(self):
        old = {"type": "object", "properties": {"nickname": {"type": ["string", "null"]}}}
        new = {"type": "object", "properties": {"nickname": {"type": "string"}}}
        r = diff_schemas(old, new)
        assert r.has_breaking
        assert any(c.path == "nickname" and c.kind == "type_changed" for c in r.breaking)

    def test_integer_to_number_is_non_breaking(self):
        old = {"type": "object", "properties": {"count": {"type": "integer"}}}
        new = {"type": "object", "properties": {"count": {"type": "number"}}}
        r = diff_schemas(old, new)
        assert not r.has_breaking
        assert any(c.path == "count" and c.kind == "type_changed" for c in r.non_breaking)

    def test_removing_a_root_type_constraint_is_non_breaking(self):
        r = diff_schemas({"type": "string"}, {"description": "any value"})
        assert not r.has_breaking
        assert any(c.path == "(root)" and c.kind == "type_changed" for c in r.non_breaking)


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


class TestEnumEdgeCases:
    def test_enum_introduced_is_breaking(self):
        old = {"type": "object", "properties": {"status": {"type": "string"}}}
        new = {"type": "object", "properties": {"status": {"type": "string", "enum": ["active", "inactive"]}}}
        r = diff_schemas(old, new)
        assert any(c.path == "status.enum" and c.severity == "breaking" for c in r.changes)

    def test_enum_removed_is_non_breaking(self):
        old = {"type": "object", "properties": {"status": {"type": "string", "enum": ["active"]}}}
        new = {"type": "object", "properties": {"status": {"type": "string"}}}
        r = diff_schemas(old, new)
        assert not r.has_breaking
        assert any(c.path == "status.enum" and c.severity == "non-breaking" for c in r.changes)

    def test_root_enum_uses_clean_path(self):
        old = {"type": "string", "enum": ["a", "b"]}
        new = {"type": "string", "enum": ["a"]}
        r = diff_schemas(old, new)
        assert any(c.path == "enum" and c.severity == "breaking" for c in r.changes)
        assert not any(c.path == ".enum" for c in r.changes)

    def test_object_valued_enum_members_are_supported(self):
        old = {"type": "object", "properties": {"v": {"enum": [{"a": 1}, {"b": 2}]}}}
        new = {"type": "object", "properties": {"v": {"enum": [{"a": 1}]}}}
        r = diff_schemas(old, new)
        assert any(c.path == "v.enum" and c.severity == "breaking" for c in r.changes)


class TestConstChanges:
    def test_pydantic_literal_value_change_is_breaking(self):
        old = {
            "type": "object",
            "properties": {
                "status": {"const": "active", "title": "Status", "type": "string"},
            },
            "required": ["status"],
        }
        new = {
            "type": "object",
            "properties": {
                "status": {"const": "inactive", "title": "Status", "type": "string"},
            },
            "required": ["status"],
        }
        r = diff_schemas(old, new)
        assert r.has_breaking
        assert any(c.path == "status.const" and c.kind == "changed" for c in r.breaking)

    def test_const_added_is_breaking(self):
        old = {"type": "object", "properties": {"status": {"type": "string"}}}
        new = {"type": "object", "properties": {"status": {"type": "string", "const": "active"}}}
        r = diff_schemas(old, new)
        assert any(c.path == "status.const" and c.severity == "breaking" for c in r.changes)

    def test_const_removed_is_non_breaking(self):
        old = {"type": "object", "properties": {"status": {"type": "string", "const": "active"}}}
        new = {"type": "object", "properties": {"status": {"type": "string"}}}
        r = diff_schemas(old, new)
        assert not r.has_breaking
        assert any(c.path == "status.const" and c.severity == "non-breaking" for c in r.changes)

    def test_root_const_uses_clean_path(self):
        old = {"type": "string", "const": "a"}
        new = {"type": "string", "const": "b"}
        r = diff_schemas(old, new)
        assert any(c.path == "const" and c.severity == "breaking" for c in r.changes)
        assert not any(c.path == ".const" for c in r.changes)


class TestAdditionalProperties:
    def test_disallowing_extra_fields_is_breaking(self):
        old = {"type": "object", "properties": {"name": {"type": "string"}}}
        new = {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "additionalProperties": False,
        }
        r = diff_schemas(old, new)
        assert r.has_breaking
        assert any(c.path == "additionalProperties" for c in r.breaking)

    def test_allowing_extra_fields_again_is_non_breaking(self):
        old = {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "additionalProperties": False,
        }
        new = {"type": "object", "properties": {"name": {"type": "string"}}}
        r = diff_schemas(old, new)
        assert not r.has_breaking
        assert any(c.path == "additionalProperties" and c.severity == "non-breaking" for c in r.changes)

    def test_adding_extra_field_schema_is_breaking(self):
        old = {"type": "object"}
        new = {"type": "object", "additionalProperties": {"type": "string"}}
        r = diff_schemas(old, new)
        assert any(c.path == "additionalProperties" and c.severity == "breaking" for c in r.changes)

    def test_narrowing_extra_field_schema_is_breaking(self):
        old = {"type": "object", "additionalProperties": {"type": "string"}}
        new = {"type": "object", "additionalProperties": {"type": "integer"}}
        r = diff_schemas(old, new)
        assert any(c.path == "additionalProperties" and c.kind == "type_changed" for c in r.breaking)

    def test_extra_field_ref_target_change_is_breaking(self):
        old = {
            "$defs": {"Extra": {"type": "string"}},
            "type": "object",
            "additionalProperties": {"$ref": "#/$defs/Extra"},
        }
        new = {
            "$defs": {"Extra": {"type": "integer"}},
            "type": "object",
            "additionalProperties": {"$ref": "#/$defs/Extra"},
        }
        r = diff_schemas(old, new)
        assert any(c.path == "additionalProperties" and c.kind == "type_changed" for c in r.breaking)

    def test_nested_extra_field_policy_uses_property_path(self):
        old = {
            "type": "object",
            "properties": {"meta": {"type": "object", "additionalProperties": {"type": "string"}}},
        }
        new = {
            "type": "object",
            "properties": {"meta": {"type": "object", "additionalProperties": {"type": "integer"}}},
        }
        r = diff_schemas(old, new)
        assert any(c.path == "meta.additionalProperties" for c in r.breaking)

    def test_adding_unconstrained_extra_field_schema_is_not_a_change(self):
        for extra_schema in ({}, True, {"title": "anything"}):
            old = {"type": "object"}
            new = {"type": "object", "additionalProperties": extra_schema}
            assert diff_schemas(old, new).changes == []

    def test_replacing_extra_field_schema_with_unconstrained_is_non_breaking(self):
        old = {"type": "object", "additionalProperties": {"type": "string"}}
        new = {"type": "object", "additionalProperties": {}}
        r = diff_schemas(old, new)
        assert not r.has_breaking
        assert any(c.path == "additionalProperties" for c in r.non_breaking)


class TestAllOf:
    def test_direct_allof_type_change_is_breaking(self):
        old = {"type": "object", "properties": {"value": {"allOf": [{"type": "string"}]}}}
        new = {"type": "object", "properties": {"value": {"allOf": [{"type": "integer"}]}}}
        r = diff_schemas(old, new)
        assert any(c.path == "value.allOf[0]" and c.severity == "breaking" for c in r.changes)

    def test_allof_ref_target_change_is_breaking(self):
        def wrap(inner_type):
            return {
                "$defs": {"Value": {"type": inner_type}},
                "type": "object",
                "properties": {"value": {"allOf": [{"$ref": "#/$defs/Value"}]}},
            }
        r = diff_schemas(wrap("string"), wrap("integer"))
        assert any(c.path == "value.allOf[0]" and c.kind == "type_changed" for c in r.breaking)

    def test_added_allof_branch_is_breaking(self):
        old = {"type": "object", "properties": {"value": {"type": "string"}}}
        new = {
            "type": "object",
            "properties": {
                "value": {"allOf": [{"type": "string"}, {"minLength": 3}]},
            },
        }
        r = diff_schemas(old, new)
        assert any(
            c.path.startswith("value.allOf[1]") and c.severity == "breaking"
            for c in r.changes
        )

    def test_removed_allof_branch_is_non_breaking(self):
        old = {
            "type": "object",
            "properties": {"value": {"allOf": [{"type": "string"}, {"minLength": 3}]}},
        }
        new = {"type": "object", "properties": {"value": {"allOf": [{"type": "string"}]}}}
        r = diff_schemas(old, new)
        assert not r.has_breaking
        assert any(c.path == "value.allOf[1]" and c.severity == "non-breaking" for c in r.changes)

    def test_allof_branch_reorder_is_not_a_change(self):
        branches = [{"type": "string"}, {"minLength": 3}]
        old = {"type": "object", "properties": {"value": {"allOf": branches}}}
        new = {"type": "object", "properties": {"value": {"allOf": list(reversed(branches))}}}
        assert len(diff_schemas(old, new).changes) == 0

    def test_plain_object_to_allof_wrapper_is_not_breaking(self):
        obj = {"type": "object", "properties": {"x": {"type": "string"}}, "required": ["x"]}
        old = {"type": "object", **{k: v for k, v in obj.items() if k != "type"}}
        new = {"allOf": [obj]}
        r = diff_schemas(old, new)
        assert not r.has_breaking

    def test_allof_removed_with_plain_type_change_is_breaking(self):
        old = {
            "type": "object",
            "properties": {"value": {"allOf": [{"type": "string"}]}},
        }
        new = {"type": "object", "properties": {"value": {"type": "integer"}}}
        r = diff_schemas(old, new)
        assert any(c.path == "value" and c.severity == "breaking" for c in r.changes)

    def test_allof_composition_removed_is_warning(self):
        old = {
            "type": "object",
            "properties": {"value": {"allOf": [{"type": "string"}]}},
        }
        new = {"type": "object", "properties": {"value": {"type": "string"}}}
        r = diff_schemas(old, new)
        assert not r.has_breaking
        assert any(c.path == "value.allOf" and c.severity == "warning" for c in r.changes)

    def test_equivalent_scalar_allof_to_plain_is_not_breaking(self):
        old = {
            "type": "object",
            "properties": {
                "value": {"allOf": [{"type": "string"}, {"minLength": 3}]},
            },
        }
        new = {
            "type": "object",
            "properties": {"value": {"type": "string", "minLength": 3}},
        }
        assert not diff_schemas(old, new).has_breaking

    def test_equivalent_scalar_plain_to_allof_is_not_breaking(self):
        old = {
            "type": "object",
            "properties": {"value": {"type": "string", "minLength": 3}},
        }
        new = {
            "type": "object",
            "properties": {
                "value": {"allOf": [{"type": "string"}, {"minLength": 3}]},
            },
        }
        assert not diff_schemas(old, new).has_breaking

    def test_allof_wrapper_to_plain_object_is_not_breaking(self):
        obj = {"type": "object", "properties": {"x": {"type": "string"}}, "required": ["x"]}
        old = {"allOf": [obj]}
        new = {"type": "object", **{k: v for k, v in obj.items() if k != "type"}}
        r = diff_schemas(old, new)
        assert not r.has_breaking

    def test_annotation_only_allof_branch_is_ignored(self):
        old = {
            "type": "object",
            "properties": {"value": {"allOf": [{"type": "string"}]}},
        }
        new = {
            "type": "object",
            "properties": {
                "value": {"allOf": [{"type": "string"}, {"title": "Value"}]},
            },
        }
        assert len(diff_schemas(old, new).changes) == 0

    def test_unconstrained_allof_branch_is_ignored(self):
        old = {
            "type": "object",
            "properties": {"value": {"allOf": [{"type": "string"}]}},
        }
        new = {
            "type": "object",
            "properties": {"value": {"allOf": [{"type": "string"}, {}]}},
        }
        assert len(diff_schemas(old, new).changes) == 0


class TestBooleanSchemas:
    """`true` and `false` are valid schemas at every position."""

    def test_false_items_does_not_crash(self):
        schema = {"type": "object", "properties": {"xs": {"type": "array", "items": False}}}
        assert len(diff_schemas(schema, schema).changes) == 0

    def test_true_item_schema_became_restrictive(self):
        old = {"type": "object", "properties": {"xs": {"type": "array", "items": True}}}
        new = {"type": "object", "properties": {"xs": {"type": "array", "items": {"type": "string"}}}}
        r = diff_schemas(old, new)
        assert any(c.path == "xs[]" and c.severity == "breaking" for c in r.changes)

    def test_boolean_property_schema_change(self):
        old = {"type": "object", "properties": {"x": True}}
        new = {"type": "object", "properties": {"x": False}}
        r = diff_schemas(old, new)
        assert any(c.path == "x" and c.severity == "breaking" for c in r.changes)

    def test_root_boolean_schema(self):
        r = diff_schemas(True, False)
        assert r.has_breaking
        assert any(c.path == "root" for c in r.breaking)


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


class TestImplicitAndNullableTypes:
    """`type` may be omitted or include "null"; children still need diffing."""

    def test_nested_object_without_type_is_diffed(self):
        old = {"type": "object", "properties": {"address": {"properties": {"zip": {"type": "integer"}}}}}
        new = {"type": "object", "properties": {"address": {"properties": {"zip": {"type": "string"}}}}}
        r = diff_schemas(old, new)
        assert any(c.path == "address.zip" and c.kind == "type_changed" for c in r.breaking)

    def test_nullable_object_is_diffed(self):
        old = {"type": "object", "properties": {"address": {"type": ["object", "null"], "properties": {"zip": {"type": "integer"}}}}}
        new = {"type": "object", "properties": {"address": {"type": ["object", "null"], "properties": {"zip": {"type": "string"}}}}}
        r = diff_schemas(old, new)
        assert any(c.path == "address.zip" and c.kind == "type_changed" for c in r.breaking)

    def test_nested_array_without_type_is_diffed(self):
        old = {"type": "object", "properties": {"tags": {"items": {"type": "string"}}}}
        new = {"type": "object", "properties": {"tags": {"items": {"type": "integer"}}}}
        r = diff_schemas(old, new)
        assert any(c.path == "tags[]" and c.kind == "type_changed" for c in r.breaking)

    def test_nullable_array_is_diffed(self):
        old = {"type": "object", "properties": {"tags": {"type": ["array", "null"], "items": {"type": "string"}}}}
        new = {"type": "object", "properties": {"tags": {"type": ["array", "null"], "items": {"type": "integer"}}}}
        r = diff_schemas(old, new)
        assert any(c.path == "tags[]" and c.kind == "type_changed" for c in r.breaking)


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

    def test_same_ref_used_by_two_fields_reports_both_paths(self):
        def wrap(zip_type):
            return {
                "type": "object",
                "properties": {
                    "billing": {"$ref": "#/$defs/Address"},
                    "shipping": {"$ref": "#/$defs/Address"},
                },
                "$defs": {
                    "Address": {
                        "type": "object",
                        "properties": {"zip": {"type": zip_type}},
                    }
                },
            }

        r = diff_schemas(wrap("string"), wrap("integer"))
        paths = {c.path for c in r.breaking}
        assert {"billing.zip", "shipping.zip"} <= paths

    def test_chained_ref_type_change_detected(self):
        old = {
            "$defs": {
                "Alias": {"$ref": "#/$defs/User"},
                "User": {"type": "object", "properties": {"age": {"type": "integer"}}},
            },
            "type": "object",
            "properties": {"user": {"$ref": "#/$defs/Alias"}},
        }
        new = {
            "$defs": {
                "Alias": {"$ref": "#/$defs/User"},
                "User": {"type": "object", "properties": {"age": {"type": "string"}}},
            },
            "type": "object",
            "properties": {"user": {"$ref": "#/$defs/Alias"}},
        }
        r = diff_schemas(old, new)
        assert any(c.path == "user.age" and c.severity == "breaking" for c in r.changes)

    def test_ref_sibling_constraint_added_is_breaking(self):
        old = {
            "$defs": {"Count": {"type": "integer"}},
            "type": "object",
            "properties": {"count": {"$ref": "#/$defs/Count"}},
        }
        new = {
            "$defs": {"Count": {"type": "integer"}},
            "type": "object",
            "properties": {"count": {"$ref": "#/$defs/Count", "minimum": 5}},
        }
        r = diff_schemas(old, new)
        assert any(c.path.endswith("minimum") and c.severity == "breaking" for c in r.changes)

    def test_ref_sibling_constraint_tightened_is_breaking(self):
        def wrap(minimum):
            return {
                "$defs": {"Count": {"type": "integer"}},
                "type": "object",
                "properties": {
                    "count": {"$ref": "#/$defs/Count", "minimum": minimum},
                },
            }
        r = diff_schemas(wrap(0), wrap(5))
        assert any(c.path.endswith("minimum") and c.severity == "breaking" for c in r.changes)

    def test_ref_sibling_constraint_in_chained_alias_is_breaking(self):
        def wrap(minimum):
            return {
                "$defs": {
                    "CountAlias": {
                        "$ref": "#/$defs/Count",
                        "minimum": minimum,
                    },
                    "Count": {"type": "integer"},
                },
                "type": "object",
                "properties": {"count": {"$ref": "#/$defs/CountAlias"}},
            }
        r = diff_schemas(wrap(0), wrap(5))
        assert any(c.path.endswith("minimum") and c.severity == "breaking" for c in r.changes)

    def test_draft_07_ignores_ref_sibling_constraints(self):
        def wrap(minimum=None):
            schema = {
                "$schema": "http://json-schema.org/draft-07/schema#",
                "definitions": {"Count": {"type": "integer"}},
                "type": "object",
                "properties": {"count": {"$ref": "#/definitions/Count"}},
            }
            if minimum is not None:
                schema["properties"]["count"]["minimum"] = minimum
            return schema
        assert diff_schemas(wrap(), wrap(5)).changes == []

    def test_escaped_json_pointer_ref_detected(self):
        old = {
            "$defs": {"a/b": {"type": "object", "properties": {"age": {"type": "integer"}}}},
            "type": "object",
            "properties": {"user": {"$ref": "#/$defs/a~1b"}},
        }
        new = {
            "$defs": {"a/b": {"type": "object", "properties": {"age": {"type": "string"}}}},
            "type": "object",
            "properties": {"user": {"$ref": "#/$defs/a~1b"}},
        }
        r = diff_schemas(old, new)
        assert any(c.path == "user.age" and c.severity == "breaking" for c in r.changes)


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

    def test_adding_unconstrained_item_schema_is_not_a_change(self):
        for item_schema in ({}, True, {"description": "anything"}):
            old = {"type": "object", "properties": {"xs": {"type": "array"}}}
            new = {
                "type": "object",
                "properties": {"xs": {"type": "array", "items": item_schema}},
            }
            assert diff_schemas(old, new).changes == []

    def test_unconstrained_old_item_schema_does_not_hide_new_restriction(self):
        old = {"type": "object", "properties": {"xs": {"type": "array", "items": {}}}}
        new = {
            "type": "object",
            "properties": {"xs": {"type": "array", "items": {"type": "string"}}},
        }
        r = diff_schemas(old, new)
        assert any(c.path == "xs[]" and c.severity == "breaking" for c in r.changes)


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

    def test_anyof_branch_type_widened_is_non_breaking(self):
        old = {"type": "object", "properties": {"v": {"anyOf": [{"type": "integer"}, {"type": "string"}]}}}
        new = {"type": "object", "properties": {"v": {"anyOf": [{"type": "number"}, {"type": "string"}]}}}
        r = diff_schemas(old, new)
        assert not r.has_breaking
        assert any(c.path == "v.anyOf" and c.kind == "changed" and c.severity == "non-breaking" for c in r.changes)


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

class TestInvalidInput:
    def test_non_schema_rejected(self):
        with pytest.raises(TypeError):
            diff_schemas([], {})
