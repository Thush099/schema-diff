# schema-diff

Compare two JSON Schemas and report **breaking vs non-breaking changes** — for API versioning, Pydantic model evolution, and backward compatibility checking.

When you evolve a model or API schema, you need to know: *will this break existing consumers?* `schema-diff` answers that in CI.

## What it detects

| Category | Change | Severity |
|---|---|---|
| Field removed | Field deleted from schema | **Breaking** |
| Type changed | e.g. `integer` → `string` | **Breaking** |
| Type widened | nullable added, or `integer` → `number` | Non-breaking |
| Required added | Field newly required | **Breaking** |
| Enum value removed | Enum member deleted | **Breaking** |
| Const changed | `const` value changed or newly added | **Breaking** |
| Const removed | `const` restriction removed | Non-breaking |
| Extra fields disallowed | `additionalProperties` narrowed or set to `false` | **Breaking** |
| Extra fields allowed | `additionalProperties` widened or removed | Non-breaking |
| Constraint narrowed | e.g. `maxLength` 100 → 50 | **Breaking** |
| Optional field added | New non-required field | Non-breaking |
| Required removed | Field no longer required | Non-breaking |
| Enum value added | New enum member | Non-breaking |
| Constraint widened | e.g. `maxLength` 50 → 100 | Warning |
| Nested object fields | Recursively compared; local `$ref`s (including chains) resolved; modern-draft sibling constraints are preserved while Draft 4/6/7 siblings are ignored | — |
| Array element changed | Type/required/constraint inside `items`, incl. `$ref` items | **Breaking** |
| AllOf branch added | Additional `allOf` constraint, including `$ref` targets | **Breaking** |
| AllOf branch removed | Fewer `allOf` constraints within the same composition | Non-breaking |
| AllOf composition removed | `allOf` replaced by a plain schema; replacement may not preserve constraints | Warning |
| Union alternative removed | A branch deleted from `anyOf`/`oneOf` | **Breaking** |
| Union alternative added | A new `anyOf`/`oneOf` branch | Non-breaking |

When several fields share one local `$ref`, a change to the referenced schema is reported under every affected field path, not just the first one.

## Install

`schema-diff` is not published on PyPI yet, so `pip install schema-diff` will not work.
Install it from the repository instead:

```bash
pip install "schema-diff @ git+https://github.com/Thush099/schema-diff.git"
```

Or work from a clone (this is also the development setup):

```bash
git clone https://github.com/Thush099/schema-diff.git
cd schema-diff
pip install -e ".[dev]"
```

## Usage

```bash
schema-diff old_schema.json new_schema.json
```

JSON output for CI:

```bash
schema-diff old_schema.json new_schema.json --json
```

Fail CI on breaking changes:

```bash
schema-diff old_schema.json new_schema.json --fail-on-breaking
```

### Example output

```
schema-diff: 1 breaking, 2 non-breaking, 0 warning(s)
  [BREAKING] email: Type of `email` changed from `integer` to `string` — breaks existing payloads.
  [OK] phone: Optional field `phone` added — safe.
  [OK] nickname: Field `nickname` is no longer required — safe.
```

### CI integration

```yaml
# .github/workflows/schema-check.yml
- name: Check schema compatibility
  run: |
    pip install "schema-diff @ git+https://github.com/Thush099/schema-diff.git"
    schema-diff old_schema.json new_schema.json --fail-on-breaking
```

### Exit codes

| Code | Meaning |
|---|---|
| `0` | Comparison completed; no breaking changes, or `--fail-on-breaking` was not set |
| `1` | `--fail-on-breaking` was set and breaking changes were found |
| `2` | Input error: missing/unreadable file, invalid UTF-8 or JSON, or a non-object schema |

### Python API

```python
from schema_diff import diff_schemas

old = {"type": "object", "properties": {"id": {"type": "integer"}}}
new = {"type": "object", "properties": {"id": {"type": "string"}}}

result = diff_schemas(old, new)
print(result.summary())  # "1 breaking, 0 non-breaking, 0 warning(s)"
print(result.has_breaking)  # True
for change in result.breaking:
    print(change.message)
```

## Works with

- **Pydantic** — export `model_json_schema()` and diff versions ($ref'd models are resolved and compared)
- **FastAPI** — diff OpenAPI schemas between releases
- **JSON Schema** — any JSON Schema draft, including `allOf` composition
- **OpenAPI** — extract component schemas and diff

## Development

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -q
```

## License

MIT
