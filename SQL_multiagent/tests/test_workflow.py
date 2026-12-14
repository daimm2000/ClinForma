"""Offline control-flow checks; synthetic SQLite/model, no network or gold feedback."""
import copy
import io
import contextlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from common import Experiment,Settings,SQLiteBackend,Task,ROOT,load_manifest
from workflow import schema

BAD='SELECT COUNT(*) FROM admissions'
GOOD='SELECT COUNT(DISTINCT subject_id) FROM admissions'

def answer(sql=BAD):
    return {'status':'answerable','sql':sql,'assumptions':[],'clarification_questions':[],
            'explanation':'Count patients.','change_summary':[]}

class Model:
    def __init__(self,*,status='answerable',reviewers=None,issue=False,repair=GOOD,plan_tools=False):
        self.status=status;self.reviewers=['sql'] if reviewers is None else reviewers
        self.issue=issue;self.repair=repair;self.plan_tools=plan_tools;self.prompts=[];self.plan_turns=0
    def generate(self,prompt,cap,structured):
        self.prompts.append(prompt);data=json.loads(prompt.split('TASK DATA:\n')[1]);state=data['state']
        role=prompt.split('ROLE: ')[1].split('\n')[0]
        if role=='coordinator':
            self.plan_turns+=1
            assert 'candidate_sql' not in data['task'] and 'SELECT 999' not in prompt
            if self.plan_tools and self.plan_turns==1:obj={'tool_requests':[{'name':'schema'}]}
            else:obj={'status':self.status,'reason':'Question and schema support this decision.',
                'requirements':{'population':'patients','measure':'count','time_window':'all','aggregation':'distinct'},
                'blockers':['Which patient?'] if self.status!='answerable' else [],'reviewers':self.reviewers}
        elif role in ('semantic','sql'):
            assert 'candidate_sql' not in data['task']
            assert 'reviews' not in state and 'history' not in state
            assert 'rows' not in (state.get('execution') or {})
            obj={'issues':[{'issue':'Count admissions is not count patients.','requirement_quote':data['task']['question'],'evidence_refs':['question','schema'],
                            'proposed_action':'Count distinct subject_id.'}] if self.issue else []}
        elif state.get('issues') or (state.get('execution') or {}).get('status') not in (None,'executed'):
            obj=answer(self.repair);obj['change_summary']=['Adjusted patient count.']
        else:
            assert data['task']['candidate_sql']=='SELECT 999';obj=answer()
        return json.dumps(obj),{'input_tokens':10,'candidate_tokens':20,'thinking_tokens':0}

class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();path=Path(self.tmp.name)/'demo.sqlite'
        with sqlite3.connect(path) as con:con.executescript('CREATE TABLE admissions(subject_id INT);INSERT INTO admissions VALUES(1),(1),(2);')
        self.backend=SQLiteBackend(path)
        self.task=Task('opaque','Count distinct patients','scare','test','demo','sqlite','correction','SELECT 999')
    def tearDown(self):self.tmp.cleanup()
    def run_model(self,model,method='b3',cfg=None):
        return Experiment(cfg or Settings(),{'demo':self.backend},model=model).run_one(self.task,method)
    def test_fixed_b2_has_exactly_two_functional_reviewers(self):
        result=self.run_model(Model(reviewers=[]),'b2')
        self.assertEqual(result['outcome'],'completed',result)
        self.assertEqual(result['consulted_specialists'],['semantic','sql'])
        self.assertEqual(result['usage']['calls'],4)
    def test_dynamic_b3_can_skip_review_and_finish_in_two_calls(self):
        result=self.run_model(Model(reviewers=[]))
        self.assertEqual(result['outcome'],'completed',result)
        self.assertEqual(result['consulted_specialists'],[])
        self.assertEqual(result['usage']['calls'],2)
    def test_one_review_and_one_revision_and_no_terminal_model_audit(self):
        model=Model(issue=True);result=self.run_model(model)
        self.assertEqual(result['outcome'],'completed',result)
        self.assertEqual(result['execution']['rows'],[[2]])
        self.assertEqual(result['draft_answer']['sql'],BAD)
        self.assertEqual(result['usage']['calls'],4)
        roles=[p.split('ROLE: ')[1].split('\n')[0] for p in model.prompts]
        self.assertEqual(roles,['coordinator','sql_agent','sql','sql_agent'])
    def test_b2_with_revision_has_five_main_calls(self):
        result=self.run_model(Model(issue=True),'b2')
        self.assertEqual(result['usage']['calls'],5)
        self.assertEqual(len(result['attempts']),2)
    def test_unchanged_revision_cannot_trigger_more_rounds(self):
        result=self.run_model(Model(issue=True,repair=BAD))
        self.assertEqual(result['usage']['calls'],4)
        self.assertEqual(len(result['attempts']),2)
        self.assertEqual(result['answer']['sql'],BAD)  # No claim that model resolved the issue.
        self.assertIn('not semantic proof',result['semantic_verification'])
    def test_wrong_revised_sql_is_execution_failure_not_a_pass(self):
        result=self.run_model(Model(issue=True,repair='SELECT absent_column FROM admissions'))
        self.assertEqual(result['outcome'],'execution_error')
        self.assertEqual(len(result['attempts']),2)
    def test_ambiguous_and_unanswerable_stop_before_sql_for_both_methods(self):
        for method in ['b2','b3']:
            for status in ['ambiguous','unanswerable']:
                result=self.run_model(Model(status=status),method)
                self.assertEqual(result['outcome'],'completed',result)
                self.assertEqual(result['answer']['status'],status)
                self.assertEqual(result['usage']['calls'],1)
                self.assertEqual(result['usage']['database_executions'],0)
                self.assertIsNone(result['answer']['sql'])
    def test_plan_tools_do_not_reveal_candidate_or_gold(self):
        model=Model(plan_tools=True);result=self.run_model(model)
        self.assertEqual(result['outcome'],'completed',result)
        self.assertEqual(model.plan_turns,2)
        for prompt in model.prompts:
            public=json.loads(prompt.split('TASK DATA:\n')[1])['task']
            self.assertNotIn('id',public);self.assertNotIn('reference',public)
    def test_blockers_and_answerable_cannot_coexist(self):
        class Inconsistent(Model):
            def generate(self,prompt,cap,structured):
                text,usage=super().generate(prompt,cap,structured)
                if 'ROLE: coordinator\n' in prompt:
                    obj=json.loads(text);obj['blockers']=['Unknown key field.'];text=json.dumps(obj)
                return text,usage
        result=self.run_model(Inconsistent())
        self.assertEqual(result['outcome'],'infrastructure_or_format_error')
        self.assertIsNone(result['answer'])
        self.assertEqual(result['usage']['calls'],2)
    def test_unknown_reviewer_rejected_not_silently_added(self):
        result=self.run_model(Model(reviewers=['cardiology']))
        self.assertEqual(result['outcome'],'infrastructure_or_format_error')
    def test_unknown_evidence_is_not_accepted(self):
        class BadEvidence(Model):
            def generate(self,prompt,cap,structured):
                text,usage=super().generate(prompt,cap,structured)
                if 'ROLE: sql\n' in prompt:
                    obj=json.loads(text);obj['issues'][0]['evidence_refs']=['fake'];text=json.dumps(obj)
                return text,usage
        result=self.run_model(BadEvidence(issue=True))
        self.assertEqual(result['outcome'],'completed')
        self.assertEqual(result['answer']['sql'],BAD)
        self.assertEqual(result['reviews']['sql']['review_status'],'unavailable')
    def test_call_budget_is_shared_across_roles(self):
        result=self.run_model(Model(issue=True),cfg=Settings(max_calls=2))
        self.assertEqual(result['outcome'],'budget_exhausted')
        self.assertEqual(result['usage']['calls'],2)
    def test_run_persists_separate_methods_and_resumes(self):
        exp=Experiment(Settings(),{'demo':self.backend},model=Model())
        with contextlib.redirect_stdout(io.StringIO()):
            rows,root=exp.run([self.task],['b2','b3'],self.tmp.name)
            rows2,root2=exp.run([self.task],['b2','b3'],self.tmp.name)
        self.assertEqual(root,root2);self.assertEqual(len(rows2),2)
        self.assertEqual({r['workflow_variant'] for r in rows},{'b2_sql_multiagent_0.7.4','b3_sql_multiagent_0.7.4'})
    def test_readonly_guard_rejects_mutation_without_changing_data(self):
        result=self.run_model(Model(issue=True,repair='DELETE FROM admissions'))
        self.assertEqual(result['outcome'],'execution_error')
        with self.backend._connect() as con:
            self.assertEqual(con.execute('SELECT COUNT(*) FROM admissions').fetchone()[0],3)

    def test_posthoc_report_measures_both_methods_without_model_feedback(self):
        from dataclasses import asdict
        from unittest.mock import patch
        from clinforma_sql import Reference
        import report
        exp=Experiment(Settings(),{'demo':self.backend},model=Model(issue=True))
        with contextlib.redirect_stdout(io.StringIO()):
            rows,root=exp.run([self.task],['b2','b3'],self.tmp.name)
        (root/'evaluation_v2').mkdir()
        (root/'scare_provenance.json').write_text(json.dumps({
            'manifest':{'dataset':'mimic_iv','source_sha256':'fixture'},'database_sha256':'fixture',
            'plan':{'settings':asdict(Settings()),'methods':['b2','b3']}}))
        (root/'evaluation_v2/details.json').write_text(json.dumps([
            {'task_id':self.task.id,'method':m,'round3_result_match':True,'classification_correct':True} for m in ['b2','b3']]))
        with patch.object(report,'load_scare',return_value=([],{self.task.id:Reference(sql=GOOD,answerability='answerable')})), \
             patch.object(report,'SQLiteBackend',return_value=self.backend), \
             patch.object(report,'sha',return_value='fixture'), \
             patch.object(report,'upstream_helpers',return_value={'postprocess_gt':lambda sql,dataset:sql}), \
             contextlib.redirect_stdout(io.StringIO()):
            value=report.report(root)
            path=next((root/'b3').glob('*.json'))
            failed=json.loads(path.read_text());failed['outcome']='budget_exhausted';path.write_text(json.dumps(failed))
            failure_report=report.report(root)
        self.assertEqual(failure_report['draft_to_final']['b3'],{'pipeline_failure':1})
        self.assertEqual(value['draft_to_final'],{'b2':{'improved':1},'b3':{'improved':1}})
        self.assertEqual(len(value['records']),2)

    def test_truncated_sql_response_retries_with_low_thinking(self):
        class TruncatedOnce(Model):
            def __init__(self):super().__init__();self.answer_thinking=[]
            def generate(self,prompt,cap,structured):
                text,usage=super().generate(prompt,cap,structured)
                if 'ROLE: sql_agent\n' in prompt:
                    self.answer_thinking.append(structured['thinking'])
                    self.last_finish_reason='MAX_TOKENS' if len(self.answer_thinking)==1 else 'STOP'
                return text,usage
        model=TruncatedOnce();result=self.run_model(model)
        self.assertEqual(result['outcome'],'completed',result)
        self.assertEqual(model.answer_thinking,['high','low'])
        self.assertEqual(len(result['attempts']),1)  # Truncated output never executed.
        self.assertEqual(result['usage']['calls'],4)

    def test_short_clinical_abbreviation_reaches_actual_dictionary(self):
        from common import SCAREBackend
        with sqlite3.connect(self.backend.path) as con:
            con.executescript("CREATE TABLE d_labitems(itemid INT,label TEXT);INSERT INTO d_labitems VALUES(1,'pt');")
        backend=SCAREBackend(self.backend.path)
        class LookupPT(Model):
            def __init__(self):super().__init__();self.looked=False
            def generate(self,prompt,cap,structured):
                if 'ROLE: coordinator\n' in prompt and not self.looked:
                    self.looked=True;self.prompts.append(prompt)
                    return json.dumps({'tool_requests':[{'name':'code_lookup','dictionary':'labs','terms':['pt']}]}),{'candidate_tokens':20}
                return super().generate(prompt,cap,structured)
        result=Experiment(Settings(),{'demo':backend},model=LookupPT()).run_one(self.task,'b3')
        self.assertEqual(result['outcome'],'completed',result)
        lookup=next(t for t in result['trace'] if t['kind']=='tool' and t['request']['name']=='code_lookup')
        self.assertEqual(lookup['result']['dictionary_result']['rows'],[[1,'pt']])

    def test_exact_dictionary_matches_do_not_mix_lexical_neighbors(self):
        from common import SCAREBackend
        with sqlite3.connect(self.backend.path) as con:
            con.executescript("CREATE TABLE d_labitems(itemid INT,label TEXT);INSERT INTO d_labitems VALUES(1,'pt'),(2,'pt control'),(3,'inr(pt)'),(4,'cryptococ'),(5,'prothrombin time');")
        backend=SCAREBackend(self.backend.path)
        def labels(terms):return [r[1] for r in backend.execute(backend.dictionary_batch_query(terms,'labs'),Settings()).rows]
        self.assertEqual(labels(['pt']),['pt'])
        self.assertEqual(labels(['pt','pt control']),['pt','pt control'])
        self.assertEqual(labels(['prothrombin']),['prothrombin time'])
        self.assertEqual(labels(["pt' OR 1=1 --"]),[])

    def test_tool_budget_exhausted_mid_batch_finalizes_instead_of_dropping_answer(self):
        class TwoRequests(Model):
            def __init__(self):super().__init__(reviewers=[]);self.requested=False
            def generate(self,prompt,cap,structured):
                data=json.loads(prompt.split('TASK DATA:\n')[1])
                if 'ROLE: coordinator\n' in prompt and not self.requested:
                    self.requested=True;self.prompts.append(prompt)
                    return json.dumps({'tool_requests':[{'name':'schema'}, {'name':'search_pubmed','query':'general laboratory concepts'}]}),{'candidate_tokens':20}
                if 'ROLE: coordinator\n' in prompt:
                    assert data['tools_available'] is False
                    assert any(x.get('result',{}).get('status')=='budget_exhausted' for x in data['feedback'])
                return super().generate(prompt,cap,structured)
        result=self.run_model(TwoRequests(),cfg=Settings(max_tools=1))
        self.assertEqual(result['outcome'],'completed',result)
        self.assertEqual(result['usage']['tools'],1)
        self.assertEqual(result['pubmed_searches'],0)
        self.assertEqual(len([x for x in result['trace'] if x['kind']=='tool_budget_skipped']),1)

    def test_bad_requirement_quote_does_not_erase_draft(self):
        class InventedQuote(Model):
            def generate(self,prompt,cap,structured):
                text,usage=super().generate(prompt,cap,structured)
                if 'ROLE: sql\n' in prompt:
                    value=json.loads(text);value['issues'][0]['requirement_quote']='Invented mandatory requirement.';text=json.dumps(value)
                return text,usage
        result=self.run_model(InventedQuote(issue=True))
        self.assertEqual(result['outcome'],'completed')
        self.assertEqual(result['answer']['sql'],BAD)
        self.assertEqual(result['reviews']['sql']['review_status'],'unavailable')

    def test_tool_aliases_have_identical_cache_keys(self):
        from workflow import normalize_request
        self.assertEqual(normalize_request({'name':'code_lookup','query':' PT ','dictionary':'labs'}),
                         normalize_request({'name':'code_lookup','terms':['pt','PT'],'dictionary':'labs'}))
        self.assertEqual(normalize_request({'name':'search_pubmed','terms':['laboratory','cost']}),
                         {'name':'search_pubmed','query':'laboratory cost'})

    def test_dynamic_source_enum_and_catalog_use_same_ids_after_retrieval(self):
        class InspectCatalog(Model):
            def generate(self,prompt,cap,structured):
                data=json.loads(prompt.split('TASK DATA:\n')[1])
                self.assertions(data,structured)
                return super().generate(prompt,cap,structured)
            def assertions(self,data,structured):
                assert data['sources']['question']['content']=='Count distinct patients'
                assert data['sources']['question']['kind']=='user_requirement'
                assert 'source' not in data['sources']
                assert 'policy' not in data['sources']
                if 'issues' in structured['schema']['properties']:
                    allowed=structured['schema']['properties']['issues']['items']['properties']['evidence_refs']['items']['enum']
                    assert allowed==data['available_source_ids']==list(data['sources'])
                    assert 'e1' in allowed
        result=self.run_model(InspectCatalog(plan_tools=True))
        self.assertEqual(result['outcome'],'completed',result)

    def test_invalid_ref_feedback_lists_actual_ids(self):
        class RepairReference(Model):
            def __init__(self):super().__init__(issue=True);self.review_turns=0
            def generate(self,prompt,cap,structured):
                text,usage=super().generate(prompt,cap,structured)
                if 'ROLE: sql\n' in prompt:
                    self.review_turns+=1
                    if self.review_turns==1:
                        obj=json.loads(text);obj['issues'][0]['evidence_refs']=['SCARE'];text=json.dumps(obj)
                    else:
                        data=json.loads(prompt.split('TASK DATA:\n')[1])
                        assert data['feedback'][-1]['available_source_ids']==['question','schema','definitions']
                        assert 'Available source IDs:' in data['feedback'][-1]['output_error']
                return text,usage
        model=RepairReference();result=self.run_model(model)
        self.assertEqual(result['outcome'],'completed',result)
        self.assertEqual(result['reviews']['sql'].get('review_status','available'),'available')
        self.assertEqual(result['answer']['sql'],GOOD)

    def test_review_retry_cannot_take_final_revision_and_fallback_calls(self):
        class BusyReviewer(Model):
            def __init__(self):super().__init__(issue=True);self.answer_turns=0
            def generate(self,prompt,cap,structured):
                text,usage=super().generate(prompt,cap,structured)
                if 'ROLE: semantic\n' in prompt:
                    obj=json.loads(text);obj['issues'][0]['evidence_refs']=['invalid'];text=json.dumps(obj)
                if 'ROLE: sql_agent\n' in prompt:
                    self.answer_turns+=1
                    if self.answer_turns==2:self.last_finish_reason='MAX_TOKENS'
                return text,usage
        result=self.run_model(BusyReviewer(),'b2',Settings(max_calls=6))
        self.assertEqual(result['outcome'],'completed',result)
        self.assertEqual(result['usage']['calls'],6)
        self.assertEqual(result['answer']['sql'],GOOD)
        self.assertEqual(result['reviews']['semantic']['review_status'],'skipped_budget')
        final=[x for x in result['trace'] if x['kind']=='model' and x['role']=='sql_agent'][-1]
        self.assertEqual(final['thinking'],'low')
        self.assertEqual(result['review_quality']['skipped_budget'],1)

    def test_review_preserves_generated_token_allocation_for_revision(self):
        class TokenUse(Model):
            def generate(self,prompt,cap,structured):
                text,usage=super().generate(prompt,cap,structured)
                assert cap>=600
                return text,{'candidate_tokens':600}
        result=self.run_model(TokenUse(issue=True),'b2',Settings(max_generated_tokens=4096,max_output_tokens_per_call=1024))
        self.assertEqual(result['outcome'],'completed',result)
        self.assertEqual(result['reviews']['semantic']['review_status'],'skipped_budget')
        self.assertEqual(result['answer']['sql'],GOOD)
        self.assertLessEqual(result['usage']['generated_charged'],4096)

    def test_forty_case_manifest_has_balanced_categories(self):
        manifest,tasks,_=load_manifest(ROOT/'manifests/mimic_iv_followup_seed20261206_n40.json')
        self.assertEqual(len(tasks),40)
        self.assertEqual(manifest['categories'],{'answerable_correct':10,'answerable_incorrect':10,'ambiguous':10,'unanswerable':10})
    def test_report_imports_and_keeps_both_methods(self):
        import report
        self.assertTrue(callable(report.report))

if __name__=='__main__':unittest.main()
