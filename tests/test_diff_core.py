"""Tests for schema-diff core logic."""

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
        new = {
            "type": "object",
            "properties": {"name": {"type": "string"}, "email": {"type": "string"}},
        }
        r = diff_schemas(old, new)
        assert not r.has_breaking
        assert any(c.path == "email" and c.severity == "non-breaking" for c in r.changes)

    def test_required_field_added_breaking(self):
        old = {"type": "object", "properties": {"name": {"type": "string"}}}
        new = {
            "type": "object",
            "properties": {"name": {"type": "string"}, "email": {"type": "string"}},
            "required": ["email"],
        }
        r = diff_schemas(old, new)
        assert r.has_breaking
        assert any(c.path == "email" and c.kind == "required_added" for c in r.breaking)


class TestFieldRemoved:
    def test_field_removed_breaking(self):
        old = {
            "type": "object",
            "properties": {"name": {"type": "string"}, "old_field": {"type": "integer"}},
        }
        new = {"type": "object", "properties": {"name": {"type": "string"}}}
        r = diff_schemas(old, new)
        assert r.has_breaking
        assert any(c.path == "old_field" and c.kind == "removed" for c in r.breaking)


class TestRequiredChanges:
    def test_required_added_breaking(self):
        old = {
            "type": "object",
            "properties": {"a": {"type": "string"}, "b": {"type": "string"}},
            "required": ["a"],
        }
        new = {
            "type": "object",
            "properties": {"a": {"type": "string"}, "b": {"type": "string"}},
            "required": ["a", "b"],
        }
        r = diff_schemas(old, new)
        assert r.has_breaking
        assert any(c.path == "b" and c.kind == "required_added" for c in r.breaking)

    def test_required_removed_non_breaking(self):
        old = {
            "type": "object",
            "properties": {"a": {"type": "string"}, "b": {"type": "string"}},
            "required": ["a", "b"],
        }
        new = {
            "type": "object",
            "properties": {"a": {"type": "string"}, "b": {"type": "string"}},
            "required": ["a"],
        }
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
        old = {
            "type": "object",
            "properties": {"status": {"type": "string", "enum": ["active", "inactive", "banned"]}},
        }
        new = {
            "type": "object",
            "properties": {"status": {"type": "string", "enum": ["active", "inactive"]}},
        }
        r = diff_schemas(old, new)
        assert r.has_breaking
        assert any(c.path == "status.enum" and c.severity == "breaking" for c in r.changes)

    def test_enum_value_added_non_breaking(self):
        old = {
            "type": "object",
            "properties": {"status": {"type": "string", "enum": ["active", "inactive"]}},
        }
        new = {
            "type": "object",
            "properties": {"status": {"type": "string", "enum": ["active", "inactive", "pending"]}},
        }
        r = diff_schemas(old, new)
        assert not r.has_breaking
        assert any(c.path == "status.enum" and c.severity == "non-breaking" for c in r.changes)


class TestEnumEdgeCases:
    def test_enum_introduced_is_breaking(self):
        old = {"type": "object", "properties": {"status": {"type": "string"}}}
        new = {
            "type": "object",
            "properties": {"status": {"type": "string", "enum": ["active", "inactive"]}},
        }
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
        assert any(
            c.path == "additionalProperties" and c.severity == "non-breaking" for c in r.changes
        )

    def test_adding_extra_field_schema_is_breaking(self):
        old = {"type": "object"}
        new = {"type": "object", "additionalProperties": {"type": "string"}}
        r = diff_schemas(old, new)
        assert any(c.path == "additionalProperties" and c.severity == "breaking" for c in r.changes)

    def test_narrowing_extra_field_schema_is_breaking(self):
        old = {"type": "object", "additionalProperties": {"type": "string"}}
        new = {"type": "object", "additionalProperties": {"type": "integer"}}
        r = diff_schemas(old, new)
        assert any(
            c.path == "additionalProperties" and c.kind == "type_changed" for c in r.breaking
        )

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
        assert any(
            c.path == "additionalProperties" and c.kind == "type_changed" for c in r.breaking
        )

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
            c.path.startswith("value.allOf[1]") and c.severity == "breaking" for c in r.changes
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
