"""Mutation tests: break the pipeline on purpose and require the leak suite to notice.

If one of these ever starts passing quietly (suite stays green on a broken pipeline), the leak
suite has lost its teeth and must be fixed before anything else.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import amnesiac.core as core  # noqa: E402
import amnesiac.leaktest as leaktest  # noqa: E402
import amnesiac.schema as schema_mod  # noqa: E402


def failing():
    return [r["name"] for r in leaktest.run_all() if not r["passed"] and not r["known_limit"]]


def test_baseline_is_green():
    assert failing() == []


def test_catches_missing_validation(monkeypatch):
    monkeypatch.setattr(schema_mod.Schema, "validate",
                        lambda self, obj: dict(obj) if isinstance(obj, dict) else {})
    assert failing()


def test_catches_cross_record_context(monkeypatch):
    carried, real = [], core.build_prompt

    def leaky(instruction, schema, record, max_chars):
        carried.append(record)
        return real(instruction, schema, " | ".join(carried), max_chars)
    monkeypatch.setattr(core, "build_prompt", leaky)
    assert failing()


def test_catches_values_in_error_messages(monkeypatch):
    real = schema_mod.Schema.validate

    def leaky(self, obj):
        try:
            return real(self, obj)
        except schema_mod.SchemaError:
            raise schema_mod.SchemaError("field x: " + str(obj)) from None
    monkeypatch.setattr(schema_mod.Schema, "validate", leaky)
    assert failing()


def test_catches_weak_text_checks(monkeypatch):
    real = schema_mod.Field.check

    def lax(self, v):
        if self.kind == "text":
            if not isinstance(v, str):
                raise schema_mod.SchemaError("not text")
            return v
        return real(self, v)
    monkeypatch.setattr(schema_mod.Field, "check", lax)
    assert failing()


def test_catches_record_content_in_receipt(monkeypatch):
    real = core.process

    def leaky(records, *a, **k):
        run = real(records, *a, **k)
        run.receipt["debug_first_record"] = records[0]
        return run
    monkeypatch.setattr(leaktest, "process", leaky)
    assert failing()
