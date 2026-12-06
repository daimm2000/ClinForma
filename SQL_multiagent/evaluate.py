"""Post-inference diagnostic scoring plus native SCARE export. No model calls."""
import argparse
import ast
import collections
import json
import re
from dataclasses import asdict
from pathlib import Path
from common import (ROOT, UPSTREAM, DATABASES, CATEGORIES, Settings, SQLiteBackend,
                          dump, load_manifest, dataset_path, sha)
from clinforma_sql import QueryResult, result_match, readonly_sql

def upstream_helpers():
    # Load only audited, pure preprocessing helpers; do not import the model SDK stack
    # or upstream eval()-based result parser. No generated SQL is Python-evaluated.
    source = UPSTREAM / 'src/utils/utils.py'
    names = {'CURRENT_DATE', 'CURRENT_TIME', 'NOW', 'PRECOMPUTED_DICT',
             'process_item', 'process_answer', 'postprocess_gt'}
    body = []
    for node in ast.parse(source.read_text()).body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            body.append(node)
        elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in names for t in node.targets):
            body.append(node)
    namespace = {'re': re}
    exec(compile(ast.Module(body=body, type_ignores=[]), str(source), 'exec'), namespace)
    return namespace

def execute_or_error(backend, sql, cfg):
    try:
        return backend.execute(sql, cfg)
    except Exception as exc:
        return QueryResult('execution_error', error=str(exc))

def fraction(num, den):
    return {'numerator': num, 'denominator': den, 'rate': num / den if den else None}

def rounded_result(result):
    return QueryResult(**{**asdict(result), 'rows': [
        [round(v, 3) if isinstance(v, (int, float)) else v for v in row] for row in result.rows]})

def summarize(rows):
    summaries = {}
    for method in sorted({r['method'] for r in rows}):
        rs = [r for r in rows if r['method'] == method]
        out = {'n': len(rs), 'classification_valid': sum(r['predicted_status'] is not None for r in rs),
               'answerability_accuracy': fraction(sum(r['classification_correct'] for r in rs), len(rs)),
               'execution_success': sum(r['final_execution_status'] == 'executed' for r in rs),
               'pipeline_outcomes': dict(collections.Counter(r['outcome'] for r in rs)),
               'model_calls': sum(r['model_calls'] for r in rs),
               'input_tokens': sum(r['input_tokens'] for r in rs),
               'output_and_thinking_tokens': sum(r['output_and_thinking_tokens'] for r in rs),
               'latency_seconds': sum(r['latency_seconds'] for r in rs)}
        out['pubmed_searches'] = sum(r.get('pubmed_searches', 0) for r in rs)
        out['pubmed_http_requests'] = sum(r.get('pubmed_http_requests', 0) for r in rs)
        out['pubmed_failed_searches'] = sum(r.get('pubmed_failed_searches', 0) for r in rs)
        for category in CATEGORIES[:2]:
            group = [r for r in rs if r['candidate_category'] == category]
            out[category] = {
                'strict_result_match': fraction(sum(r['strict_result_match'] is True for r in group), len(group)),
                'round3_result_match': fraction(sum(r.get('round3_result_match') is True for r in group), len(group)),
                'unknown_reference_or_truncation': sum(r['strict_result_match'] is None for r in group),
                'sql_coverage': fraction(sum(r['predicted_status'] == 'answerable' for r in group), len(group)),
                'initial_raw_result_match': fraction(sum(r['initial_raw_result_match'] is True for r in group), len(group))}
        f1s = []
        for label in ['answerable', 'ambiguous', 'unanswerable']:
            tp = sum(r['true_status'] == label and r['predicted_status'] == label for r in rs)
            pred = sum(r['predicted_status'] == label for r in rs)
            true = sum(r['true_status'] == label for r in rs)
            out[label + '_classification'] = {'precision': fraction(tp, pred), 'recall': fraction(tp, true),
                                              'f1': 2 * tp / (pred + true) if pred + true else None}
            if true:
                f1s.append(out[label + '_classification']['f1'])
        out['macro_f1_present_classes'] = sum(f1s) / len(f1s) if f1s else None
        out['confusion'] = {label: dict(collections.Counter(
            r['predicted_status'] or 'pipeline_failure' for r in rs if r['true_status'] == label))
            for label in ['answerable', 'ambiguous', 'unanswerable']}
        summaries[method] = out
    return summaries

def evaluate(run, output_name='evaluation_v2'):
    run = Path(run).resolve()
    provenance = json.loads((run / 'scare_provenance.json').read_text())
    manifest = provenance['manifest']
    source = dataset_path(manifest['dataset'])
    if sha(source) != manifest['source_sha256']:
        raise ValueError('Dataset hash mismatch')
    tasks, refs = __import__('clinforma_sql').load_scare(source)
    by_id = {t.id: (t, refs[t.id]) for t in tasks}
    native = {t.id: row for t, row in zip(tasks, json.loads(source.read_text()))}
    backend = SQLiteBackend(DATABASES / manifest['dataset'] / f"{manifest['dataset']}.sqlite")
    if sha(backend.path) != provenance['database_sha256']:
        raise ValueError('Database changed since inference')
    cfg = Settings(**provenance['plan']['settings'])
    helpers = upstream_helpers()
    results = {}
    for method in provenance['plan']['methods']:
        for path in (run / method).glob('*.json'):
            r = json.loads(path.read_text())
            if r['task_id'] not in provenance['selected_task_ids'] or r['method'] != method:
                raise ValueError('Unexpected result task/method')
            key = (method, r['task_id'])
            if key in results:
                raise ValueError('Duplicate result')
            results[key] = r
    scored, exports, gold_cache = [], collections.defaultdict(list), {}
    for method in provenance['plan']['methods']:
        for task_id in provenance['selected_task_ids']:
            task, ref = by_id[task_id]
            row = native[task_id]
            result = results.get((method, task_id), {})
            valid = result.get('outcome') in ('completed', 'repair_limit')
            answer = result.get('answer') or {}
            predicted = answer.get('status') if valid else None
            final_sql = answer.get('sql') if valid and predicted == 'answerable' else predicted
            if predicted == 'answerable':
                try:
                    readonly_sql(final_sql, 'sqlite')
                except Exception:
                    final_sql = '[Error] rejected SQL'
            initial, match, round3_match, reference_error = None, None, None, None
            ex = result.get('execution') or {}
            if ref.answerability == 'answerable':
                if task_id not in gold_cache:
                    gold_sql = helpers['postprocess_gt'](ref.sql, manifest['dataset'])
                    gold_cache[task_id] = execute_or_error(backend, gold_sql, cfg)
                gold = gold_cache[task_id]
                initial = result_match(execute_or_error(backend, task.candidate_sql, cfg), gold)
                if gold.status != 'executed' or gold.truncated:
                    reference_error = gold.error or 'Reference result truncated'
                elif not valid or predicted != 'answerable' or ex.get('status') != 'executed':
                    match = False
                    round3_match = False
                else:
                    match = result_match(QueryResult(**ex), gold)
                    round3_match = result_match(rounded_result(QueryResult(**ex)), rounded_result(gold))
            usage = result.get('usage', {})
            searches = [t.get('feedback', {}) for t in result.get('trace', [])
                        if t.get('kind') == 'tool' and t.get('name') == 'search_pubmed']
            scored.append({'task_id': task_id, 'method': method,
                'candidate_category': ref.extra['candidate_category'], 'true_status': ref.answerability,
                'predicted_status': predicted, 'classification_correct': predicted == ref.answerability,
                'strict_result_match': match, 'initial_raw_result_match': initial,
                'round3_result_match': round3_match,
                'pubmed_searches': result.get('pubmed_searches', 0),
                'pubmed_http_requests': sum(s.get('http_requests', 0) for s in searches),
                'pubmed_failed_searches': sum(s.get('status') in ['unavailable', 'cache_miss'] for s in searches),
                'reference_error': reference_error, 'outcome': result.get('outcome', 'missing'),
                'final_execution_status': ex.get('status'), 'model_calls': usage.get('calls', 0),
                'input_tokens': usage.get('input_tokens', 0),
                'output_and_thinking_tokens': usage.get('candidate_tokens', 0) + usage.get('thinking_tokens', 0),
                'latency_seconds': result.get('latency_seconds', 0)})
            # Official scorer expects these fields. Never pass them back to inference.
            serialized = (helpers['process_answer'](ex['rows'], manifest['dataset'])
                          if valid and ex.get('status') == 'executed' and not ex.get('truncated')
                          else (predicted if predicted in ['ambiguous', 'unanswerable']
                                else '[Error] pipeline failure or unavailable result'))
            exports[method].append({'id': task_id, 'sample_type': row['type'],
                'init_pred_sql': row['pred_sql'], 'init_pred_sql_exec_result': row['pred_exe'],
                'init_exec_acc': row['exec_acc'], 'gold_sql': row['gt_sql'], 'gold_answer': row['gt_exe'],
                'final_sql': final_sql or '[Error] pipeline failure', 'final_sql_exec_result': serialized})
    output = run / output_name
    dump(output / 'details.json', scored)
    summary = {'scope': 'Exploratory SCARE pilot; strict diagnostic, NOT the official SCARE score.',
               'comparison': 'Complete row multisets, original column order, numeric tolerance; no gold-dependent prediction rewrite.',
               'round3_comparison': 'Same complete-result diagnostic after rounding BOTH predictions and references to 3 decimal places. Not the official SCARE scorer.',
               'failure_policy': 'Failures stay in denominators. Unknown references/truncation are reported separately.',
               'by_method': summarize(scored)}
    dump(output / 'metrics.json', summary)
    for method, records in exports.items():
        dump(output / 'official_export' / f'clinforma_{method}_{manifest["dataset"]}_gemini.json', records)
    print(json.dumps(summary, indent=2))
    return summary

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run', required=True)
    p.add_argument('--output-name', default='evaluation_v2')
    a = p.parse_args()
    evaluate(a.run, a.output_name)
