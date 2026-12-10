# Threat model

What amnesiac protects, what it doesn't, and what you still have to decide. Read this before trusting it with anything real.

## The idea in one line

A model reads **one record at a time**, in a fresh call that contains nothing else. Only an answer that **exactly fits a declared schema** is kept. Everything else (the record text, the model's raw reply, any error detail) is dropped.

## What is enforced in code (and tested)

| Guarantee | How | Test |
|---|---|---|
| A model call never contains another record | The prompt is built from one record only; retries re-send the same prompt, with no model text fed back | `isolation:` tests, `test_catches_cross_record_context` |
| Only schema-valid answers survive | Exact keys, exact types, enum membership; extra or missing keys rejected | `test_schema_rejects_*`, hostile-model suite |
| Free text is bounded | Length cap, optional pattern, deny-list for long digit runs, emails, links, control characters | `test_text_field_blocks_*` |
| Rejections can't leak what they reject | Reasons are fixed codes (`bad_json`, `schema:<field>:<rule>`); error text never includes values | `test_error_messages_never_contain_the_value` |
| The receipt holds no record content | Counts, lengths, status, template fingerprint, host. Nothing else | `receipt contains no record content` |
| The local backend stays local | `OllamaBackend` refuses non-local hosts unless `allow_remote=True`; requests carry no `context` | `test_ollama_*` |
| The leak suite can actually fail | Six deliberate bugs are injected; each must turn the suite red | `tests/test_mutations.py` |

## What it does NOT protect against

1. **The free-text channel (known limit).** If your schema has a `text` field, a hostile or confused model can put a *permitted-looking* string there, such as a person's name, a street name or a business name. The pattern and deny-list stop digits, emails and links, not words. The test `KNOWN LIMIT: a name can pass through a free-text field` shows this on purpose. **Use `enum`, `bool` and `int` fields wherever you can.** Reserve `text` for things you'd be fine publishing.
2. **A cloud model host sees every record you send it.** Forgetting happens in your code. If the backend is remote, that company still receives each record. Use the local backend for anything sensitive. The receipt marks remote runs as `local: false`, and the CLI prints `REMOTE`.
3. **Model mistakes.** A model can classify wrongly or say `unsure`. Schema validation checks the *shape* of an answer, not its *truth*.
4. **What the answers reveal in aggregate.** A list of places someone eats at can still reveal habits and roughly where they live, even with no amounts, dates or account numbers.
5. **Your machine.** If your computer is compromised, or your input file and output sit in a synced or shared folder, none of this helps.
6. **Prompt injection beyond the schema.** A record can contain instructions. Isolation limits the damage: the model has no tools, sees only that one record, and can only produce a schema-valid answer. But it can still be *tricked into a wrong valid answer*, for example `cafe` instead of `bar`.
7. **Prompt-size cutoffs.** Records longer than `max_record_chars` (default 500) are truncated before sending. Information after the cut is not seen at all.

## Choices you make that change the risk

- **Schema design is the privacy control.** The narrower the schema, the less can escape. An enum with six values can leak at most about 2.6 bits per record.
- **Local vs remote model.** See above.
- **`retries`.** More retries mean more calls with the same record. They never carry model output forward.
- **Where you store `kept.jsonl`.** It has no input text, but it can still be sensitive in aggregate.

## Not claimed

This is not zero-knowledge cryptography, not a formal proof, not a compliance product, and not a replacement for PII detection when records contain free text you must keep partly intact. It is a small, tested harness that makes "forget by default" the easy path.

## Related work

Honest lineage: the per-record, constrained-output design is the **LLM map-reduce** pattern from *Design Patterns for Securing LLM Agents against Prompt Injections* (Beurer-Kellner et al., 2025), a special case of Simon Willison's **dual LLM** pattern, with the broader capability-based approach in Google DeepMind's **CaMeL**. Those works target prompt injection. This project reuses the structure for personal-data privacy and adds a leak-test kit, a no-content receipt, and a local-first default.
