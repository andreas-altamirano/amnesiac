# amnesiac

**Let a model read your sensitive records one at a time, and forget everything except an approved answer.**

Bank statements, medical bills, receipts, emails: an AI can help sort them, but it shouldn't pile your whole life into one conversation. amnesiac processes each record in a fresh, isolated model call and keeps only an answer that fits a strict schema you declare. The record text, the model's raw reply and the error details are all dropped.

> Status: v0.1, a small reference implementation. Python standard library only. **Read [THREAT_MODEL.md](THREAT_MODEL.md) before trusting it with anything real.**

## How it works

```
record 1 ─► [fresh model call] ─► schema check ─► keep {"kind": "cafe"} ─► forget the rest
record 2 ─► [fresh model call] ─► schema check ─► reject (wrong shape)   ─► forget the rest
record 3 ─► [fresh model call] ─► schema check ─► keep {"kind": "bar"}  ─► forget the rest
                                                        │
                                                        ▼
                                   answers.jsonl (indexes + approved fields only)
                                   receipt.json  (counts and statuses, no record content)
```

The forgetting is **enforced by plain code**, not by asking the model to forget. Each call is built from exactly one record. A model that tries to remember everything it's ever shown still never sees record 1 while reading record 2.

## Try it (no model needed)

```bash
python3 -m amnesiac leaktest      # attacks the pipeline with hostile fake models
python3 -m pytest -q tests        # unit tests + mutation tests
```

The leak test plants fake secrets (a card number, an email, an address, a name) and checks that none of them appear in the output. It reports one **known limit** openly: free-text fields can carry a name through. Use enum fields.

## Use it on a real file (local model)

Install [Ollama](https://ollama.com), pull a small model, then:

```bash
ollama pull llama3.2
python3 -m amnesiac run \
  --input examples/food_scout/unclear_merchants.csv --column description \
  --schema examples/food_scout/schema.json --model llama3.2 \
  --out kept.jsonl --receipt receipt.json
```

`kept.jsonl` has the record's row number and the approved fields. Nothing else. `receipt.json` lists counts, statuses and the model host. The CLI prints `local` or `REMOTE` so you can see where records went.

## Use it in Python

```python
from amnesiac import Schema, Field, OllamaBackend, process

schema = Schema({"kind": Field.enum("restaurant", "cafe", "bar", "not_food", "unsure")})
run = process(records, "Classify this card transaction.", schema, OllamaBackend("llama3.2"))
print(run.kept)       # [{"index": 0, "kind": "cafe"}, ...]
print(run.receipt)    # no record content
```

## What the tests check

| Attack | Expected |
|---|---|
| Model echoes the whole record, or the first 40 characters | rejected |
| Model adds an extra key carrying the record | rejected |
| Model puts digits (an account number) in a text field | rejected |
| Model tries to leak through a link | rejected |
| Model ignores the format and writes prose | rejected |
| Model obeys instructions hidden in the record | rejected or confined to the schema |
| A model that remembers every prompt it sees | still never sees another record |
| Someone breaks the pipeline on purpose (6 mutations) | the leak suite goes red |
| **A name passed through a free-text field** | **leaks. Known limit. Use enums.** |

## Honest limits

- A **remote** model host still sees every record you send it. Use a local model for anything sensitive.
- A model can be wrong. The schema checks an answer's shape, not its truth.
- Even approved answers can reveal things in aggregate, such as where someone eats.
- This isn't zero-knowledge cryptography, a compliance product, or a formal proof.

Full list in [THREAT_MODEL.md](THREAT_MODEL.md).

## Prior art (this is not a new invention)

The per-record, constrained-output design is the **LLM map-reduce** pattern. amnesiac reuses it for personal-data privacy and adds a leak-test kit, a no-content receipt and a local-first default.

- [Design Patterns for Securing LLM Agents against Prompt Injections](https://arxiv.org/abs/2506.08837) (the map-reduce pattern)
- [The Dual LLM pattern](https://simonwillison.net/2023/Apr/25/dual-llm-pattern/) (Simon Willison)
- [Defeating Prompt Injections by Design (CaMeL)](https://arxiv.org/abs/2503.18813) (Google DeepMind)
- [Design Patterns to Secure LLM Agents In Action](https://labs.reversec.com/posts/2025/08/design-patterns-to-secure-llm-agents-in-action) (Reversec Labs, a worked example)

For redact-then-send privacy, see tools like Microsoft Presidio and PII-masking LLM proxies. They solve a different problem: they try to detect sensitive text, which is never 100% reliable. amnesiac instead lets only a declared answer out.

## Roadmap

- MCP server so Claude, ChatGPT and local agents can call it as a tool
- Batch mode for PDFs and emails, with a stricter free-text policy
- More leak-test attacks, and community attack contributions (please try to break it)
- A [Food Scout](https://github.com/andreas-altamirano/food-scout) integration for classifying unclear merchants

## License

MIT
