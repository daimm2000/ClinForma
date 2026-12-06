# Local knowledge

`*_schema.sql` contains table definitions and released relationship comments, without patient rows. `../data/databases/tables.json` retains the released catalog; `*_assumption.txt` retains dataset-specific benchmark conventions. These files are available to every method through the same adapter.

At runtime, `common.backend_and_definitions()` reads the actual local SQLite schema and attaches the released relationships and assumptions. These snapshots are for inspection; they do not override the database. `code_lookup` reads literal dictionary values from that local database, preferring exact labels before substring fallback per term. Returned mappings do not prove the user's intent or a complete clinical code set.

Source: [SCARE](https://github.com/glee4810/SCARE), pinned at `ee26606edb32b1a8fe3ef1603b8d1dc78e024e3b`. SQLite files remain local and are restored with `scripts/setup_data.py`.
