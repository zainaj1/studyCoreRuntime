"""Describe a Pydantic model to a writer in a fraction of its JSON schema's tokens."""


def type_text(schema):
    if "$ref" in schema:
        return schema["$ref"].rsplit("/", 1)[-1]
    if "const" in schema:
        return f'"{schema["const"]}"'
    if "enum" in schema:
        return "|".join(schema["enum"])
    options = schema.get("oneOf") or schema.get("anyOf")
    if options:
        return "|".join(type_text(o) for o in options if o.get("type") != "null")
    kind = schema.get("type")
    if kind == "array":
        low, high = schema.get("minItems", 0), schema.get("maxItems", "")
        return f"[{type_text(schema['items'])}]{{{low},{high}}}"
    if kind == "string":
        return f"str<{schema['maxLength']}" if "maxLength" in schema else "str"
    if kind == "integer" and "maximum" in schema:
        return f"{schema['minimum']}-{schema['maximum']}"
    return {"integer": "int", "number": "number"}.get(kind, "object")


def fields_text(schema):
    required = schema.get("required", [])
    return ", ".join(
        f"{name}{'' if name in required else '?'}: {type_text(field)}"
        + (f" ({field['description']})" if "description" in field else "")
        for name, field in schema["properties"].items()
    )


def describe(model):
    """One line per type. `?` marks optional fields; {1,3} is how many items a list takes."""
    schema = model.model_json_schema()
    lines = [f"{model.__name__} = {{{fields_text(schema)}}}"]
    for name, definition in schema.get("$defs", {}).items():
        note = f"  # {definition['description']}" if "description" in definition else ""
        lines.append(f"{name} = {{{fields_text(definition)}}}{note}")
    return "\n".join(lines)
