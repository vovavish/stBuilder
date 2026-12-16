"""In-memory arithmetic checks. The synthetic numbers here are never exported as observations."""
from unittest import TestCase,main
from e2 import MODES,analyse,make_plan,quantile


class E2Tests(TestCase):
    def setUp(self):
        self.plan = make_plan(7,'plan')
        self.rows = [dict(mode=m,session=s['session'],item=v['item'],planId=self.plan['id'],
                          sourceMs=v['offsetMs'],readyMs=v['offsetMs']+120000,
                          fixtureSha256='a'*64,correct=True,observedUntilMs=300000)
                     for m in MODES for s in self.plan['sessions'] for v in s['changes']]

    def report(self):
        return analyse(self.plan,self.rows,draws=50)['methods']['A1']

    def test_quantile_and_boundary(self):
        self.assertEqual(quantile(list(range(1,201)),.95),190)
        v=self.report()
        self.assertEqual(v['p95Ms'],120000)
        self.assertTrue(v['meetsP1'])
        self.assertEqual(len(v['sessions']),10)

    def test_incomplete(self):
        self.rows[0]['readyMs']=None
        self.rows[1]['correct']=False
        self.rows[2].update(readyMs=300010,observedUntilMs=300030)
        self.assertEqual(self.report()['unfinished'],3)
        self.assertFalse(self.report()['meetsP1'])

    def test_missing_or_duplicate(self):
        self.rows.append(self.rows[0])
        self.assertRaises(ValueError,self.report)
        self.rows = self.rows[:-2]
        self.assertRaises(ValueError,self.report)

    def test_mixed_plans_and_inputs(self):
        self.rows[0]['fixtureSha256']='f'*64
        self.assertRaises(ValueError,self.report)
        self.rows[0].update(fixtureSha256='a'*64,planId=make_plan(7,'thesis')['id'])
        self.assertRaises(ValueError,self.report)

    def test_no_successes(self):
        for row in self.rows:row['readyMs']=None
        self.assertIsNone(self.report()['p95Ms'])
        self.assertFalse(self.report()['meetsP1'])


if __name__=='__main__':
    main()
