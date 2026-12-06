"""SCARE adapter: versioned engine, exact local dictionary values and PubMed tools."""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent / 'engine'))
from clinforma_sql import Settings, SQLiteBackend, Task, dump, digest, load_scare
from workflow import Experiment

UPSTREAM = ROOT / 'vendor' / 'SCARE'
DATABASES = ROOT / 'data' / 'databases'
COMMIT = 'ee26606edb32b1a8fe3ef1603b8d1dc78e024e3b'
CATEGORIES = ('answerable_correct', 'answerable_incorrect', 'ambiguous', 'unanswerable')

class SCAREBackend(SQLiteBackend):
    def dictionary_batch_query(self, terms, dictionary='procedures'):
        config = {'procedures': ('d_icd_procedures', 'long_title', 'icd_code'),
                  'diagnoses': ('d_icd_diagnoses', 'long_title', 'icd_code'),
                  'labs': ('d_labitems', 'label', 'itemid'),
                  'chart_items': ('d_items', 'label', 'itemid'),
                  'medications': ('prescriptions', 'drug', 'drug')}
        if dictionary not in config:
            raise ValueError('Choose procedures, diagnoses, labs, chart_items or medications')
        table, label, key = config[dictionary]
        with self._connect() as con:
            columns = {r[1] for r in con.execute(f'PRAGMA table_info("{table}")')}
        if not {label, key} <= columns:
            return None
        # All identifiers are from the static allowlist; literals are SQL escaped.
        escaped = [t.lower().replace("'", "''").replace('%', '').replace('_', ' ') for t in terms]
        # Preserve literal matches before offering broad lexical neighbors.
        # Resolve each term independently so deliberate multi-term lookup still works.
        where = ' OR '.join(
            f'(LOWER("{label}") = \'{term}\' OR '
            f'(NOT EXISTS (SELECT 1 FROM "{table}" WHERE LOWER("{label}") = \'{term}\') '
            f'AND LOWER("{label}") LIKE \'%{term}%\'))' for term in escaped)
        fields = list(dict.fromkeys([key, label] + [c for c in ['fluid', 'category', 'unitname', 'icd_version'] if c in columns]))
        projection = ','.join('"' + c + '"' for c in fields)
        return f'SELECT DISTINCT {projection} FROM "{table}" WHERE {where} ORDER BY "{label}","{key}" LIMIT 30'

def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()

def dataset_path(dataset):
    return UPSTREAM / 'correction-data' / f'{dataset}_test_set_correction_data.json'

def load_manifest(path):
    manifest = json.loads(Path(path).read_text())
    source = dataset_path(manifest['dataset'])
    if sha(source) != manifest['source_sha256']:
        raise ValueError('Upstream data changed; do not silently reuse this selection.')
    tasks, refs = load_scare(source)
    by_id = {t.id: t for t in tasks}
    ids = manifest['task_ids']
    if not ids or len(ids) != len(set(ids)) or set(ids) - by_id.keys():
        raise ValueError('Invalid or duplicate manifest task IDs')
    return manifest, [by_id[i] for i in ids], {i: refs[i] for i in ids}

def backend_and_definitions(dataset):
    backend = SCAREBackend(DATABASES / dataset / f'{dataset}.sqlite')
    # Supply released relationships without copying answer SQL or patient examples.
    catalogs = json.loads((DATABASES / 'tables.json').read_text())
    catalog = next(r for r in catalogs if r['db_id'] == dataset)
    columns, tables = catalog['column_names_original'], catalog['table_names_original']
    def col(i):
        table, name = columns[i]
        return tables[table] + '.' + name
    relationships = [' = '.join((col(a), col(b))) for a, b in catalog['foreign_keys']]
    backend.schema += '\nReleased benchmark relationships:\n' + '\n'.join(relationships)
    definitions = {'benchmark_assumptions': (DATABASES / f'{dataset}_assumption.txt').read_text(),
                   'source': 'SCARE released database assumptions; same evidence for every method.'}
    backend.identity += ':' + digest({'schema': backend.schema, 'definitions': definitions,
                                      'adapter_sha256': sha(__file__)})
    return backend, {'scare_' + dataset: definitions}
