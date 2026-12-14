"""Run clinical SQL correction with direct, tool-using, and multi-agent workflows."""
import argparse
import json
import socket
import os
from dataclasses import asdict
from common import ROOT,Settings,Experiment,load_manifest,backend_and_definitions,dump,sha
from workflow import schema,BASELINE_VARIANT

def preflight(cfg, output, phases=('plan','answer','review')):
    from clinforma_sql import GeminiModel,parse_object
    model=GeminiModel(cfg);report={'status':'running','synthetic_only':True,'records':[]}
    examples={
        'plan':{'status':'answerable','reason':'The literal is explicit.','requirements':{'population':'none','measure':'literal one','time_window':'none','aggregation':'none'},'blockers':[],'reviewers':[]},
        'answer':{'status':'answerable','sql':'SELECT 1','assumptions':[],'clarification_questions':[],'explanation':'Returns one.','change_summary':[]},
        'review':{'issues':[]}}
    for phase in phases:
        example=examples[phase]
        record={'phase':phase};report['records'].append(record)
        try:
            text,usage=model.generate('Synthetic schema compatibility check. Return a JSON response like this example. '
                'Do not request tools.\n'+json.dumps(example),cfg.max_output_tokens_per_call,
                {'schema':schema(phase,True),'thinking':cfg.review_thinking})
            record.update(response=text,usage=usage)
            if 'MAX_TOKENS' in str(getattr(model,'last_finish_reason','')):raise ValueError('Truncated response')
            parse_object(text);record['status']='passed'
        except Exception as exc:
            record.update(status='failed',error=str(exc));report['status']='failed';dump(output,report)
            raise RuntimeError('Provider/schema preflight failed; no tasks started. See '+str(output)) from exc
    report['status']='passed';dump(output,report);return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--manifest',default=str(ROOT/'manifests/mimic_iv_followup_seed20261206_n40.json'))
    p.add_argument('--limit',type=int,default=40)
    p.add_argument('--methods',nargs='+',choices=['b0','b1','b2','b3'],default=['b0','b1','b2','b3'])
    p.add_argument('--project',default=os.environ.get('GOOGLE_CLOUD_PROJECT','YOUR_GCP_PROJECT'));p.add_argument('--model',default='gemini-3-flash-preview')
    p.add_argument('--pubmed',choices=['off','live','cache-only'],default='live')
    p.add_argument('--execute',action='store_true');p.add_argument('--preflight-only',action='store_true')
    a=p.parse_args()
    if a.limit<1:p.error('limit must be positive')
    manifest,tasks,_=load_manifest(a.manifest)
    if a.limit>len(tasks):p.error(f'Requested {a.limit} tasks, but manifest contains only {len(tasks)}; choose a larger manifest.')
    tasks=tasks[:a.limit]
    phases=('answer',) if set(a.methods)<=set(('b0','b1')) else ('plan','answer','review')
    cfg=Settings(project=a.project,model=a.model,max_repairs=1,max_initial_specialists=2,max_extra_specialists=0,
                 timeout_seconds=60,b0_official_clinsql_prompt=False)
    backend,definitions=backend_and_definitions(manifest['dataset']);backend.validate('SELECT 1',cfg)
    from pubmed_search import PubMedSearch
    pubmed=None if a.pubmed=='off' else PubMedSearch(ROOT/'evidence_cache/pubmed',mode=a.pubmed)
    plan={'workflow_variant':BASELINE_VARIANT if set(a.methods)<=set(('b0','b1')) else 'sql_multiagent_mixed','dataset':manifest['dataset'],'methods':a.methods,
          'selected_tasks':[t.id for t in tasks],'settings':asdict(cfg),'maximum_model_calls':len(tasks)*len(a.methods)*cfg.max_calls,
          'provider_schema_preflight_calls':len(phases),'reference_feedback_to_agents':False,
          'pubmed':pubmed.documents if pubmed else None,
          'method_definitions':{'b0':'Direct answer, no tools or staged review','b1':'One agent with shared tools, no planner/reviewer stages','b2':'Coordinator, SQL agent, and both reviewers','b3':'Coordinator, SQL agent, and 0–2 selected reviewers'},
          'note':'Selected development cases; not a held-out evaluation.'}
    print(json.dumps(plan,indent=2),flush=True)
    if not a.execute and not a.preflight_only:print('Preview only. Add --execute for paid model calls.');return
    if cfg.project=='YOUR_GCP_PROJECT':p.error('Set --project or GOOGLE_CLOUD_PROJECT before execution')
    try:socket.getaddrinfo('aiplatform.googleapis.com',443)
    except OSError as exc:raise SystemExit('Google API DNS unavailable. No model request sent.') from exc
    preflight_report=preflight(cfg,ROOT/'diagnostics/provider_preflight.json',phases)
    if a.preflight_only:return
    experiment=Experiment(cfg,{'scare_'+manifest['dataset']:backend},codebooks=definitions,pubmed_search=pubmed)
    experiment.progress=lambda event: print(json.dumps(event,ensure_ascii=False),flush=True)
    results,run_dir=experiment.run(tasks,a.methods,ROOT/'runs')
    dump(run_dir/'scare_provenance.json',{'manifest':manifest,'manifest_path':a.manifest,
         'selected_task_ids':[t.id for t in tasks],'database_sha256':sha(backend.path),'plan':plan,
         'provider_preflight':preflight_report,'runner_sha256':sha(__file__),'adapter_sha256':sha(ROOT/'common.py')})
    print('Run saved:',run_dir,flush=True)

if __name__=='__main__':main()
