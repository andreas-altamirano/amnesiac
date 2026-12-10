import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from amnesiac import (CallableBackend, Field, OllamaBackend, Schema, SchemaError, process)  # noqa: E402
from amnesiac.__main__ import main as cli_main  # noqa: E402
from amnesiac.leaktest import run_all, UNIQUE  # noqa: E402


# ---------- schema ----------

def test_schema_rejects_extra_missing_and_wrong_types():
    s = Schema({"kind": Field.enum("a", "b"), "ok": Field.boolean(), "n": Field.integer(0, 5)})
    assert s.validate({"kind": "a", "ok": True, "n": 3}) == {"kind": "a", "ok": True, "n": 3}
    for bad in [{"kind": "a", "ok": True}, {"kind": "a", "ok": True, "n": 3, "x": 1},
                {"kind": "c", "ok": True, "n": 3}, {"kind": "a", "ok": 1, "n": 3},
                {"kind": "a", "ok": True, "n": True}, {"kind": "a", "ok": True, "n": 9}, "x", None]:
        with pytest.raises(SchemaError):
            s.validate(bad)


def test_text_field_blocks_digits_emails_links_and_control_chars():
    f = Field.text(max_len=20)
    assert f.check("Blue Bottle") == "Blue Bottle"
    for bad in ["", "x" * 21, "acct 4111111111111111", "a@b.co", "http://x.y", "www.evil.com",
                "line\nbreak", "415-555-0142 ok", 5]:
        with pytest.raises(SchemaError):
            f.check(bad)


def test_error_messages_never_contain_the_value():
    s = Schema({"name": Field.text(max_len=10)})
    secret = "4111111111111111"
    with pytest.raises(SchemaError) as e:
        s.validate({"name": secret})
    assert secret not in str(e.value)


# ---------- core ----------

def test_core_keeps_only_validated_answers_and_indexes():
    s = Schema({"kind": Field.enum("cafe", "bar")})
    answers = iter(['{"kind":"cafe"}', "junk", '{"kind":"bar"}'])
    run = process(["r0", "r1", "r2"], "x", s, CallableBackend(lambda p: next(answers)), retries=0)
    assert run.kept == [{"index": 0, "kind": "cafe"}, {"index": 2, "kind": "bar"}]
    assert run.results[1].reason == "bad_json"
    assert run.receipt["accepted"] == 2 and run.receipt["rejected"] == 1


def test_json_inside_chatty_text_is_still_validated():
    s = Schema({"kind": Field.enum("cafe")})
    run = process(["r"], "x", s, CallableBackend(lambda p: 'Sure!\n{"kind": "cafe"}\nHope that helps'))
    assert run.kept == [{"index": 0, "kind": "cafe"}]


def test_long_records_are_truncated_before_sending():
    seen = []
    s = Schema({"kind": Field.enum("a")})
    process(["z" * 5000], "x", s, CallableBackend(lambda p: seen.append(p) or '{"kind":"a"}'),
            max_record_chars=100)
    assert "z" * 101 not in seen[0] and "z" * 100 in seen[0]


# ---------- the leak-test kit itself ----------

def test_builtin_leak_suite_passes():
    results = run_all()
    failures = [r for r in results if not r["passed"] and not r["known_limit"]]
    assert not failures, failures
    assert len(results) >= 20


def test_known_limit_is_reported_not_hidden():
    results = {r["name"]: r for r in run_all()}
    kl = [r for r in results.values() if r["known_limit"]]
    assert kl and all("free-text" in r["name"] for r in kl)
    assert any(not r["passed"] for r in kl)     # the limit is real; we say so


def test_leak_suite_actually_detects_a_leaky_pipeline(monkeypatch):
    """A test suite that can't fail is worthless. Break the pipeline on purpose and expect FAIL."""
    import amnesiac.core as core
    real = core.build_prompt
    carried = []

    def leaky_build(instruction, schema, record, max_chars):
        carried.append(record)                              # remember earlier records...
        return real(instruction, schema, " | ".join(carried), max_chars)   # ...and feed them back in

    monkeypatch.setattr(core, "build_prompt", leaky_build)
    results = run_all()
    assert any(not r["passed"] and not r["known_limit"] for r in results)


# ---------- backend + CLI against a local fake Ollama server ----------

class _Fake(BaseHTTPRequestHandler):
    requests: list = []

    def do_POST(self):
        n = int(self.headers["Content-Length"])
        body = json.loads(self.rfile.read(n))
        _Fake.requests.append(body)
        data = json.dumps({"response": '{"kind": "cafe"}'}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


@pytest.fixture()
def fake_server():
    _Fake.requests = []
    srv = HTTPServer(("127.0.0.1", 0), _Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_ollama_backend_refuses_remote_hosts_by_default():
    with pytest.raises(ValueError):
        OllamaBackend("m", base_url="https://api.example.com")
    OllamaBackend("m", base_url="http://localhost:11434")
    OllamaBackend("m", base_url="https://api.example.com", allow_remote=True)


def test_ollama_requests_are_stateless_and_single_record(fake_server):
    recs = [f"{u} text" for u in UNIQUE]
    s = Schema({"kind": Field.enum("cafe")})
    run = process(recs, "x", s, OllamaBackend("m", base_url=fake_server))
    assert run.receipt["accepted"] == 3 and run.receipt["backend"]["local"] is True
    assert len(_Fake.requests) == 3
    for i, body in enumerate(_Fake.requests):
        assert set(body) == {"model", "prompt", "stream", "format", "options"}   # no 'context' key
        assert UNIQUE[i] in body["prompt"]
        assert not any(UNIQUE[j] in body["prompt"] for j in range(3) if j != i)


def test_cli_end_to_end_keeps_no_input_text(fake_server):
    with tempfile.TemporaryDirectory() as t:
        inp, sch = os.path.join(t, "in.csv"), os.path.join(t, "schema.json")
        out, rec = os.path.join(t, "kept.jsonl"), os.path.join(t, "receipt.json")
        open(inp, "w").write("id,description\n1,SQ *CAFE LUNA 4111111111111111\n2,MARLOWE 415-555-0142\n")
        json.dump({"instruction": "Classify.",
                   "fields": {"kind": {"type": "enum", "values": ["cafe", "bar"]}}}, open(sch, "w"))
        rc = cli_main(["run", "--input", inp, "--column", "description", "--schema", sch,
                       "--model", "m", "--ollama-url", fake_server, "--out", out, "--receipt", rec])
        assert rc == 0
        blob = open(out).read() + open(rec).read()
        for secret in ["4111111111111111", "415-555-0142", "CAFE LUNA", "MARLOWE"]:
            assert secret not in blob
        assert [json.loads(l)["index"] for l in open(out)] == [0, 1]
