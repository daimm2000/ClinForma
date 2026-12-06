"""Post-inference draft/final diagnostics for all selected unified methods. No model calls."""
import argparse
import collections
import json
from pathlib import Path
from common import ROOT,Settings,SQLiteBackend,dataset_path,load_scare,sha,dump
from evaluate import upstream_helpers,execute_or_error,rounded_result,result_match

def report(run):
    run=Path(run);provenance=json.loads((run/'scare_provenance.json').read_text())
    dataset=provenance['manifest']['dataset'];_,refs=load_scare(dataset_path(dataset))
    backend=SQLiteBackend(ROOT/'data/databases'/dataset/f'{dataset}.sqlite')
    if sha(backend.path)!=provenance['database_sha256'] or sha(dataset_path(dataset))!=provenance['manifest']['source_sha256']:
        raise ValueError('Dataset/database changed since inference')
    cfg=Settings(**provenance['plan']['settings']);helpers=upstream_helpers()
    details={(d['task_id'],d['method']):d for d in json.loads((run/'evaluation_v2/details.json').read_text())}
    counts={};records=[];quality={}
    for method in provenance['plan']['methods']:
        count=collections.Counter();review_count=collections.Counter()
        for path in (run/method).glob('*.json'):
            result=json.loads(path.read_text());ref=refs[result['task_id']];draft=result.get('draft_answer');before=None
            review_count.update(r.get('review_status','available') for r in result['reviews'].values())
            if draft:
                if ref.answerability!='answerable':before=draft['status']==ref.answerability
                elif draft['status']!='answerable':before=False
                else:
                    gold=execute_or_error(backend,helpers['postprocess_gt'](ref.sql,dataset),cfg)
                    pred=execute_or_error(backend,draft['sql'],cfg)
                    if gold.status=='executed' and not gold.truncated:
                        before=False if pred.status!='executed' else result_match(rounded_result(pred),rounded_result(gold))
            d=details[result['task_id'],method]
            after=d['round3_result_match'] if ref.answerability=='answerable' else d['classification_correct']
            if result['outcome']!='completed':after=False
            transition='unknown' if before is None or after is None else ('unchanged_success' if before and after else 'unchanged_failure' if not before and not after else 'improved' if after else 'regressed')
            if result['outcome']!='completed':transition='pipeline_failure'
            count[transition]+=1
            records.append({'task_id':result['task_id'],'method':method,'outcome':result['outcome'],
                            'draft_to_final':transition,'draft_success':before,'final_success':after,
                            'reviewers':result['consulted_specialists'],'reviews':result['reviews'],
                            'change_summary':result['change_summary']})
        counts[method]=dict(count)
        quality[method]=dict(review_count)
    value={'scope':'Selected development diagnostics, not official SCARE score or held-out performance.',
           'note':'Post-inference classification plus rounded3 complete-result match. Execution is not semantic proof. Unchanged correct abstentions are not repair gains.',
           'draft_to_final':counts,'review_quality':quality,'records':records}
    dump(run/'lite_report.json',value);print(json.dumps(counts,indent=2));return value

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run',required=True);report(p.parse_args().run)
