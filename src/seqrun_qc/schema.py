"""JSON Schema for offline snapshot producers and readers."""

from .snapshots import DEFINITION_FIELDS, SNAPSHOT_KIND, SNAPSHOT_VERSION, STATUSES


def required_object(properties):
    return {"type": "object", "required": list(properties), "properties": properties}


def snapshot_schema(version):
    text = {"type": "string"}
    nonempty_text = {"type": "string", "minLength": 1}
    filenames = {"type": "array", "items": text}
    count = {"type": "integer", "minimum": 0}

    step = required_object({
        **dict.fromkeys(DEFINITION_FIELDS[:-1], nonempty_text),
        "outputs": {"type": "array", "minItems": 1, "items": nonempty_text},
    })
    evidence = required_object({"directory": text, "present": filenames, "absent": filenames})
    result = required_object({"status": {"enum": list(STATUSES)}, "evidence": evidence})
    row = required_object({
        "row": {"type": "integer", "minimum": 2},
        "sample_id": text,
        "read1": text,
        "read2": text,
        "issues": {"type": "array", "items": text},
        "steps": {"type": "object", "additionalProperties": result},
    })
    run = {
        "steps": {"type": "array", "minItems": 1, "items": step},
        "status_totals": {
            **required_object(dict.fromkeys(STATUSES, count)),
            "additionalProperties": False,
        },
        "rows": {"type": "array", "items": row},
    }

    version_field = {"type": "integer", "const": version}
    if version == 1:
        document = required_object({"schema_version": version_field, **run})
    elif version == SNAPSHOT_VERSION:
        document = required_object({
            "schema_version": version_field,
            "kind": {"const": SNAPSHOT_KIND},
            "run": {**required_object(run), "not": {"required": ["schema_version"]}},
        })
        document["properties"]["label"] = {"type": "string", "pattern": r"\S"}
    else:
        raise ValueError(f"unsupported snapshot schema version {version!r}")

    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": f"seqrun-qc snapshot schema {version}",
        **document,
    }
