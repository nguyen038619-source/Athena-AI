"""Regression tests for the arithmetic and the saved paired evaluations."""
import unittest,json
from .feedback import resolve,ROOT
from .policy import SKILLS

class TestPolicy(unittest.TestCase):
    def test_selection(self):
        counts=dict(zip(SKILLS,[[1,3],[2,9],[4,5],[1,2]]))
        plan=dict(focus='statistics',rank=16,steps=160,rate=.001)
        self.assertEqual(resolve(plan,counts,.8),dict(plan,focus='errors'))
        self.assertEqual(resolve(plan,counts,-.1),plan)
        self.assertEqual(resolve({'focus':'unsupported'},counts,1)['focus'],'unsupported')
        self.assertEqual(resolve(plan,{k:[0,2] for k in SKILLS},1)['focus'],'balanced')
        with self.assertRaises(ValueError): resolve(plan,{},1)
        with self.assertRaises(ValueError): resolve(plan,counts,float('nan'))
    def test_reports(self):
        paired=None
        for name,n in [('policy',24),('policy_v2',24),('adaptive',24),('audit',12)]:
            data=json.loads((ROOT/(name+'_evaluation.json')).read_text())
            rows=data['rows']
            self.assertEqual(len(rows),n)
            if n==24:
                prompts=[(r['goal'],r['counts'],r['expected']) for r in rows]
                if paired is None: paired=prompts
                self.assertEqual(paired,prompts)
            for category,total in data['scores'].items():
                self.assertEqual(sum(r['answer']['focus']==r['expected'] for r in rows if r['category']==category),total)
            for r in rows:
                if r.get('trace'):
                    self.assertEqual(resolve(r['trace']['raw_choice'],r['counts'],r['trace']['feedback_score']),r['answer'])

