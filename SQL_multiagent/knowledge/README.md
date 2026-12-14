# Local MIMIC-IV knowledge

`mimic_iv_schema.sql` is a schema-only reference without patient rows. At runtime, `common.backend_and_definitions()` reads the actual local SQLite schema, then adds released relationships from `data/databases/tables.json` and conventions from `mimic_iv_assumption.txt`. All methods receive that supplied context.

`code_lookup` reads dictionary values from the local database, preferring exact labels before substring matching. Some dictionary types may be absent from the benchmark schema. PubMed evidence cannot replace missing fields or determine the user's intended definition.

Source: [SCARE](https://github.com/glee4810/SCARE), pinned at `ee26606edb32b1a8fe3ef1603b8d1dc78e024e3b`. Restore the local database with `scripts/setup_data.py`; see the main README.
