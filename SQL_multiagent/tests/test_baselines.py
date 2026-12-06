"""Baseline behavior under the unified interface, without model/network calls."""
import contextlib
import io
import json
import unittest
import test_workflow as fixtures
Model = fixtures.Model

class BaselineModel(Model):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.roles=[]
    def generate(self,prompt,cap,structured):
        role=prompt.split('ROLE: ')[1].split('\n')[0]
        self.roles.append(role)
        props=structured['schema']['properties']
        replacement='coordinator' if 'requirements' in props else 'sql' if 'issues' in props else 'sql_agent'
        return super().generate(prompt.replace('ROLE: '+role+'\n','ROLE: '+replacement+'\n',1),cap,structured)

class BaselineTests(unittest.TestCase):
    setUp = fixtures.WorkflowTests.setUp
    tearDown = fixtures.WorkflowTests.tearDown
    run_model = fixtures.WorkflowTests.run_model
    def test_b0_direct_answer_and_one_execution(self):
        model=BaselineModel();result=self.run_model(model,'b0')
        self.assertEqual(result['outcome'],'completed')
        self.assertEqual(model.roles,['baseline'])
        self.assertIsNone(result['task_spec'])
        self.assertEqual(result['reviews'],{})
        self.assertEqual(len(result['attempts']),1)
    def test_b0_execution_error_does_not_start_repair(self):
        class Broken(BaselineModel):
            def generate(self,*args):
                text,usage=super().generate(*args)
                obj=json.loads(text);obj['sql']='SELECT missing FROM admissions'
                return json.dumps(obj),usage
        model=Broken();result=self.run_model(model,'b0')
        self.assertEqual(result['outcome'],'execution_error')
        self.assertEqual(model.roles,['baseline'])
    def test_b1_self_review_then_one_revision(self):
        model=BaselineModel(issue=True);result=self.run_model(model,'b1')
        self.assertEqual(result['outcome'],'completed')
        self.assertEqual(result['execution']['rows'],[[2]])
        self.assertEqual(model.roles,['single_agent']*4)
        self.assertEqual(result['consulted_specialists'],[])
        self.assertEqual(list(result['reviews']),['self'])
        self.assertEqual(len(result['attempts']),2)
    def test_b1_without_issues_keeps_draft(self):
        model=BaselineModel();result=self.run_model(model,'b1')
        self.assertEqual(result['outcome'],'completed')
        self.assertEqual(model.roles,['single_agent']*3)
        self.assertEqual(len(result['attempts']),1)
    def test_b1_blocked_question_stops_before_sql(self):
        for status in ('ambiguous','unanswerable'):
            model=BaselineModel(status=status);result=self.run_model(model,'b1')
            self.assertEqual(result['answer']['status'],status)
            self.assertIsNone(result['answer']['sql'])
            self.assertEqual(model.roles,['single_agent'])
            self.assertEqual(result['usage']['database_executions'],0)
    def test_all_four_methods_share_portable_run_interface(self):
        from common import Experiment,Settings
        from pathlib import Path
        model=BaselineModel()
        exp=Experiment(Settings(),{'demo':self.backend},model=model)
        with contextlib.redirect_stdout(io.StringIO()):
            results,directory=exp.run([self.task],['b0','b1','b2','b3'],Path(self.tmp.name)/'runs')
        self.assertEqual({r['method'] for r in results},{'b0','b1','b2','b3'})
        self.assertTrue(all(r['outcome']=='completed' for r in results))
        self.assertEqual({r['workflow_variant'] for r in results},{m+'_sql_multiagent_0.7.4' for m in ('b0','b1','b2','b3')})
