"""What a feedback report must be before it leaves: conformant to the bundled contract, and free of secrets.

The contract check walks feedback-contract-v1.json itself (the file the endpoint serves at /v1/contract),
so the client and the Worker enforce one schema. An unknown schema keyword raises instead of passing.
Reports go to a private repository and may carry everything that helps the maintainers: the repository's names,
remotes, organisation, people, emails, home and absolute paths, hostnames, code, diffs and full output. Only
secrets are refused, anywhere in a report, attachments included: private keys, tokens, API keys and JWTs, the
same shapes the Worker refuses.
"""
import json
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
CONTRACT_FILE = HERE / "feedback-contract-v1.json"
ANNOTATIONS = {"$schema", "$id", "title", "description", "examples", "default"}
KEYWORDS = {"type", "const", "enum", "pattern", "minLength", "maxLength", "required", "properties",
            "additionalProperties", "maxProperties", "propertyNames", "allOf", "if", "then", "items", "maxItems"}

SHAPES = [
    ("secret", "private-key", r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"),
    ("secret", "github-token", r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{20,})"),
    ("secret", "aws-access-key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("secret", "slack-token", r"\bxox[abposr]-[A-Za-z0-9-]{10,}"),
    ("secret", "api-key", r"\b(?:sk|rk|pk)[-_](?:live|test|ant|proj)?[-_]?[A-Za-z0-9_-]{20,}"),
    ("secret", "google-api-key", r"\bAIza[0-9A-Za-z_-]{35}\b"),
    # Read from the start of a run of its characters to the first `eyJ`: from each one, a long run took minutes (G1118).
    ("secret", "jwt", r"(?<![A-Za-z0-9_-])(?:(?!\beyJ)[A-Za-z0-9_-])*\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
]


class SchemaError(Exception):
    pass


def contract():
    return json.loads(CONTRACT_FILE.read_text())


def _type(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "integer" if value.is_integer() else "number"
    return {str: "string", list: "array", dict: "object"}.get(type(value), "unknown")


def _same(a, b):
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True) and _type(a) == _type(b)


def validate(schema, value, path=""):
    """The first violation as 'path: message', or None. Mirrors the Worker's src/schema.ts."""
    unknown = set(schema) - KEYWORDS - ANNOTATIONS
    if unknown:
        raise SchemaError("unsupported schema keyword: " + ", ".join(sorted(unknown)))
    at = path or "/"
    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        actual = _type(value)
        if not any(actual == t or (t == "number" and actual == "integer") for t in types):
            return f"{at}: must be {' or '.join(types)}"
    if "const" in schema and not _same(schema["const"], value):
        return f"{at}: must be {json.dumps(schema['const'])}"
    if "enum" in schema and not any(_same(e, value) for e in schema["enum"]):
        return f"{at}: must be one of {', '.join(map(str, schema['enum']))}"
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            return f"{at}: shorter than {schema['minLength']} characters"
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            return f"{at}: longer than {schema['maxLength']} characters"
        if "pattern" in schema and not re.search(schema["pattern"], value):
            return f"{at}: does not match {schema['pattern']}"
    if isinstance(value, dict):
        problem = _validate_object(schema, value, path)
        if problem:
            return problem
    if isinstance(value, list):
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            return f"{at}: more than {schema['maxItems']} items"
        for i, item in enumerate(value if "items" in schema else []):
            problem = validate(schema["items"], item, f"{path}/{i}")
            if problem:
                return problem
    for sub in schema.get("allOf", []):
        problem = validate(sub, value, path)
        if problem:
            return problem
    if "if" in schema and "then" in schema and validate(schema["if"], value, path) is None:
        return validate(schema["then"], value, path)
    return None


def _validate_object(schema, value, path):
    for name in schema.get("required", []):
        if name not in value:
            return f"{path or '/'}: missing required field {name}"
    if "maxProperties" in schema and len(value) > schema["maxProperties"]:
        return f"{path or '/'}: more than {schema['maxProperties']} fields"
    props = schema.get("properties", {})
    extra = schema.get("additionalProperties")
    for key, item in value.items():
        child = f"{path}/{key}"
        if "propertyNames" in schema:
            problem = validate(schema["propertyNames"], key, child)
            if problem:
                return f"{child}: field name {problem[len(child) + 2:]}"
        if key in props:
            problem = validate(props[key], item, child)
        elif extra is False:
            problem = f"{child}: unknown field"
        elif isinstance(extra, dict):
            problem = validate(extra, item, child)
        else:
            problem = None
        if problem:
            return problem
    return None


def remote_parts(url):
    """owner and name from a remote URL in any of git's forms."""
    m = re.search(r"[:/]([^/:]+)/([^/]+?)(?:\.git)?/?$", url)
    return [m.group(1), m.group(2)] if m else []


def strings(value, path=""):
    if isinstance(value, str):
        yield path or "/", value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from strings(item, f"{path}/{key}")
    elif isinstance(value, list):
        for i, item in enumerate(value):
            yield from strings(item, f"{path}/{i}")


def leak(report, root=None):
    """The first secret the report holds, as (rule, field), or None. Never returns the text. ROOT is unused: an
    older caller passes the repository, whose own identity is no longer refused."""
    for field, text in strings(report):
        for _, rule, pattern in SHAPES:
            if re.search(pattern, text):
                return rule, field
    return None
