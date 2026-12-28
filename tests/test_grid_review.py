import unittest
from unsheet import grid_review as g


class GridReview(unittest.TestCase):
    def test_merge_and_conflict(self):
        rows = [[18,'NY'],[32,'TX']]
        self.assertFalse(g.matches(rows,[['18','NY'],['3','2TX']]))
        self.assertTrue(g.matches(rows,[['18','NY'],['32','TX']]))
        self.assertFalse(g.matches(rows,[['18','NY'],['32','CA']]))

    def test_compare(self):
        def sheet(data):
            return [dict(x=.05+i*.1,y=.2+j*.04,h=.02,w=.04,text=text,confidence=.95)
                    for j,row in enumerate([['A','B','C'],['City','Cost'],*data])
                    for i,text in enumerate(row)]
        table=dict(columns=['City','Cost'],rows=[['LA',9],['Boston',2],['Miami',6]])
        before=sheet([['LA','9'],['Boston','2'],['Miami','6']])
        after=sheet([['Boston','2'],['Miami','6'],['LA','9']])
        self.assertIsNone(g.infer(table,[before,before]))
        self.assertIsNone(g.infer(table,[after,after]))
        self.assertEqual(g.infer(table,[before,after])[0][0]['operation'],'sort')
        after[-1]['text']='8'
        self.assertIsNone(g.infer(table,[before,after]))
