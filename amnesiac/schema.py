"""The allowlist: the only things that may survive each record.

A Schema is a fixed set of named fields. Anything the model returns that does not
fit EXACTLY is thrown away. Error messages never contain the rejected value, so a
failure can't leak the data it was rejecting.

Prefer `enum` and `boolean` fields. Free `text` is the one channel where a model can
still smuggle information out (see THREAT_MODEL.md), so it is bounded hard.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# Patterns that must never appear inside a free-text field. Defense in depth, not a promise.
DEFAULT_DENY = (
    r"\d{6,}",                        # long digit runs: account, card, phone numbers
    r"(?:\d[ \-.]?){9,}",             # digit runs broken up by spaces, dashes or dots
    r"[\w.+\-]+@[\w\-]+\.[\w.\-]+",   # email addresses
    r"https?://|www\.",               # links (a classic exfiltration channel)
)
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class SchemaError(ValueError):
    """Raised when a model answer doesn't fit. The message never includes the value."""


@dataclass(frozen=True)
class Field:
    kind: str                          # "enum" | "text" | "bool" | "int"
    values: tuple = ()                 # enum choices
    max_len: int = 40                  # text only
    pattern: str | None = None         # text only: value must fully match this regex
    minimum: int | None = None         # int only
    maximum: int | None = None         # int only
    deny: tuple = DEFAULT_DENY         # text only

    # ---- constructors (the friendly way to build a schema in code) ----
    @staticmethod
    def enum(*values: str) -> "Field":
        if not values:
            raise ValueError("enum needs at least one value")
        return Field("enum", values=tuple(values))

    @staticmethod
    def text(max_len: int = 40, pattern: str | None = None, deny: tuple = DEFAULT_DENY) -> "Field":
        return Field("text", max_len=max_len, pattern=pattern, deny=tuple(deny))

    @staticmethod
    def boolean() -> "Field":
        return Field("bool")

    @staticmethod
    def integer(minimum: int, maximum: int) -> "Field":
        return Field("int", minimum=minimum, maximum=maximum)

    # ---- checking ----
    def check(self, value) -> object:
        """Return the value if it is allowed, else raise SchemaError (no value in message)."""
        if self.kind == "enum":
            if not isinstance(value, str) or value not in self.values:
                raise SchemaError("not one of the allowed choices")
            return value
        if self.kind == "bool":
            if not isinstance(value, bool):
                raise SchemaError("not a boolean")
            return value
        if self.kind == "int":
            if isinstance(value, bool) or not isinstance(value, int):
                raise SchemaError("not an integer")
            if (self.minimum is not None and value < self.minimum) or (
                    self.maximum is not None and value > self.maximum):
                raise SchemaError("integer out of range")
            return value
        if self.kind == "text":
            if not isinstance(value, str):
                raise SchemaError("not text")
            if not (1 <= len(value) <= self.max_len):
                raise SchemaError("text length out of bounds")
            if _CONTROL.search(value):
                raise SchemaError("text has control characters")
            if self.pattern and not re.fullmatch(self.pattern, value):
                raise SchemaError("text does not match required pattern")
            for d in self.deny:
                if re.search(d, value, flags=re.I):
                    raise SchemaError("text matches a denied pattern")
            return value
        raise SchemaError("unknown field kind")

    def describe(self) -> dict:
        d: dict = {"kind": self.kind}
        if self.kind == "enum":
            d["values"] = list(self.values)
        elif self.kind == "text":
            d.update(max_len=self.max_len, pattern=self.pattern, deny_patterns=len(self.deny))
        elif self.kind == "int":
            d.update(minimum=self.minimum, maximum=self.maximum)
        return d


class Schema:
    """A fixed, named set of Fields. Exact keys only: extra or missing keys are rejected."""

    def __init__(self, fields: dict[str, Field]):
        if not fields:
            raise ValueError("schema needs at least one field")
        self.fields = dict(fields)

    def validate(self, obj) -> dict:
        if not isinstance(obj, dict):
            raise SchemaError("answer is not a JSON object")
        if set(obj.keys()) != set(self.fields.keys()):
            raise SchemaError("answer has missing or extra keys")
        out = {}
        for name, field in self.fields.items():
            try:
                out[name] = field.check(obj[name])
            except SchemaError as e:
                raise SchemaError(f"field '{name}': {e}") from None
        return out   # a NEW dict built only from validated values

    def describe(self) -> dict:
        return {name: f.describe() for name, f in self.fields.items()}

    @classmethod
    def from_dict(cls, spec: dict) -> "Schema":
        fields = {}
        for name, f in spec.items():
            kind = f.get("type")
            if kind == "enum":
                fields[name] = Field.enum(*f["values"])
            elif kind == "text":
                fields[name] = Field.text(f.get("max_len", 40), f.get("pattern"))
            elif kind == "bool":
                fields[name] = Field.boolean()
            elif kind == "int":
                fields[name] = Field.integer(f["minimum"], f["maximum"])
            else:
                raise ValueError(f"field '{name}': unknown type {kind!r}")
        return cls(fields)
