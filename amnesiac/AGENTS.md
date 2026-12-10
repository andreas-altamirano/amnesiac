# amnesiac: instructions for agents

Use this tool when the user wants a model to process sensitive records (card statements, bills, receipts) without the model accumulating them.

1. Put each record in its own row of a CSV. Write a schema JSON (`{"instruction": ..., "fields": {...}}`). Prefer `enum`, `bool` and `int` fields over `text`.
2. Run: `python3 -m amnesiac run --input rows.csv --column <col> --schema schema.json --model <local ollama model>`
3. Read only `kept.jsonl` and `receipt.json`. Never read the original input back into the conversation.
4. Never pass `--allow-remote` unless the user explicitly agrees that the host will see every record.
5. Run `python3 -m amnesiac leaktest` after any change to the code; it must report 0 failures.

Never print, log or quote record text. Report counts and the receipt only.
