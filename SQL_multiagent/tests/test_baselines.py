"""Simple baselines: no paid requests, synthetic SQLite and model only."""
import contextlib
import io
import json
import unittest
import test_workflow as f
from common import Experiment,Settings

class Model(f.Model):
    def __init__(self,**kwargs):super().__init__(**kwargs);self.roles=[];self.schemas=[]
    def generate(self,prompt,cap,structured):
        role=prompt.split('ROLE: ')[1].split('\n')[0];self.roles.append(role);self.schemas.append(structured['schema'])
        props=structured['schema']['properties'];other='coordinator' if 'requirements' in props else 'sql' if 'issues' in props else 'sql_agent'
        if self.status!='answerable' and role in ('baseline','single_agent'):
            obj=f.answer();obj.update(status=self.status,sql=None,clarification_questions=['Which patient?'] if self.status=='ambiguous' else [])
            return json.dumps(obj),{'candidate_tokens':20}
        return super().generate(prompt.replace('ROLE: '+role+'\n','ROLE: '+other+'\n',1),cap,structured)

class BaselineTests(unittest.TestCase):
    setUp=f.WorkflowTests.setUp
    tearDown=f.WorkflowTests.tearDown
    run_model=f.WorkflowTests.run_model
    def test_b0_cannot_request_tools(self):
        model=Model();r=self.run_model(model,'b0')
        self.assertEqual(r['outcome'],'completed');self.assertEqual(model.roles,['baseline'])
        self.assertNotIn('tool_requests',model.schemas[0]['properties']);self.assertEqual(r['usage']['tools'],0)
        self.assertIsNone(r['task_spec']);self.assertEqual(r['reviews'],{})
    def test_b1_has_no_forced_plan_or_self_review(self):
        model=Model(issue=True);r=self.run_model(model,'b1')
        self.assertEqual(r['outcome'],'completed');self.assertEqual(model.roles,['single_agent'])
        self.assertIsNone(r['task_spec']);self.assertEqual(r['reviews'],{});self.assertEqual(r['consulted_specialists'],[])
        self.assertEqual(len(r['attempts']),1)
    def test_abstention_never_executes_sql(self):
        for method in ('b0','b1'):
            for status in ('ambiguous','unanswerable'):
                r=self.run_model(Model(status=status),method)
                self.assertEqual(r['answer']['status'],status);self.assertEqual(r['usage']['calls'],1)
                self.assertEqual(r['usage']['database_executions'],0)
    def test_no_automatic_repair_after_submission(self):
        class Broken(Model):
            def generate(self,*args):
                text,usage=super().generate(*args);obj=json.loads(text);obj['sql']='SELECT missing FROM admissions'
                return json.dumps(obj),usage
        for method in ('b0','b1'):
            r=self.run_model(Broken(),method)
            self.assertEqual(r['outcome'],'execution_error');self.assertEqual(r['usage']['calls'],1)
    def test_b1_can_learn_from_validation_tool_feedback(self):
        class Tools:
            def __init__(self):self.calls=0
            def generate(self,prompt,cap,structured):
                self.calls+=1;data=json.loads(prompt.split('TASK DATA:\n')[1])
                assert 'ROLE: single_agent\n' in prompt and data['state']=={}
                assert data['task']['candidate_sql']=='SELECT 999'
                if self.calls==1:obj={'tool_requests':[{'name':'validate_sql','sql':'SELECT missing FROM admissions'}]}
                else:
                    assert 'missing' in json.dumps(data['feedback']);obj=f.answer(f.GOOD)
                return json.dumps(obj),{'candidate_tokens':20}
        r=self.run_model(Tools(),'b1')
        self.assertEqual(r['execution']['rows'],[[2]]);self.assertEqual(r['usage']['calls'],2);self.assertEqual(r['usage']['tools'],1)
    def test_b1_can_use_shared_six_tool_budget(self):
        class Tools:
            def __init__(self):self.calls=0
            def generate(self,prompt,cap,structured):
                self.calls+=1;data=json.loads(prompt.split('TASK DATA:\n')[1])
                if self.calls<=6:
                    assert data['tools_available'];obj={'tool_requests':[{'name':'validate_sql','sql':f'SELECT {self.calls} AS unique_check'}]}
                else:
                    assert not data['tools_available'] and len(data['feedback'])==6;obj=f.answer(f.GOOD)
                return json.dumps(obj),{'candidate_tokens':20}
        r=self.run_model(Tools(),'b1')
        self.assertEqual(r['outcome'],'completed');self.assertEqual(r['usage']['tools'],6);self.assertEqual(r['usage']['calls'],7)
    def test_b0_rejects_unauthorized_tool_request(self):
        class Tools:
            def generate(self,*args):return json.dumps({'tool_requests':[{'name':'schema'}]}),{'candidate_tokens':20}
        r=self.run_model(Tools(),'b0')
        self.assertEqual(r['outcome'],'infrastructure_or_format_error');self.assertEqual(r['usage']['tools'],0)
    def test_unified_run_labels_do_not_reuse_old_baselines(self):
        with contextlib.redirect_stdout(io.StringIO()):rows,_=Experiment(Settings(),{'demo':self.backend},model=Model()).run([self.task],['b0','b1','b2','b3'],self.tmp.name)
        self.assertTrue(all(r['outcome']=='completed' for r in rows))
        self.assertEqual({r['workflow_variant'] for r in rows},{'b0_simple_baselines_v2','b1_simple_baselines_v2','b2_sql_multiagent_0.7.4','b3_sql_multiagent_0.7.4'})

    def test_repeated_cached_tool_with_valid_answer_finishes(self):
        class Repeated:
            def __init__(self):self.calls=0
            def generate(self,prompt,cap,structured):
                self.calls+=1
                obj=f.answer(f.GOOD if self.calls==2 else f.BAD)
                obj['tool_requests']=[{'name':'schema'}]
                return json.dumps(obj),{'candidate_tokens':20}
        r=self.run_model(Repeated(),'b1')
        self.assertEqual(r['outcome'],'completed');self.assertEqual(r['usage']['calls'],2)
        self.assertEqual(r['usage']['tools'],1);self.assertEqual(r['execution']['rows'],[[2]])
        self.assertTrue(any(t['kind']=='duplicate_tools_blocked' for t in r['trace']))
    def test_repeated_cached_tool_without_answer_forces_final_only(self):
        class Repeated:
            def __init__(self):self.calls=0
            def generate(self,prompt,cap,structured):
                self.calls+=1
                if self.calls<=2:obj={'tool_requests':[{'name':'schema'}]}
                else:
                    assert 'tool_requests' not in structured['schema']['properties']
                    assert structured['thinking']=='high'
                    obj=f.answer(f.GOOD)
                return json.dumps(obj),{'candidate_tokens':20}
        r=self.run_model(Repeated(),'b1')
        self.assertEqual(r['outcome'],'completed');self.assertEqual(r['usage']['calls'],3)
        self.assertEqual(r['usage']['tools'],1)
