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

    def test_destination_and_result_required(self):
        def sheet(extra, formula):
            rows = [['A','B','C'],['Cost','Tax'],['8','2'],['5','1']]
            if extra:
                for row, value in zip(rows[1:],extra):
                    row.append(value)
            boxes = [dict(x=.05+i*.1,y=.2+j*.04,h=.02,w=.04,text=text,confidence=.95)
                     for j,row in enumerate(rows) for i,text in enumerate(row)]
            return boxes+[dict(x=.2,y=.1,h=.02,w=.1,text=formula,confidence=.95)]
        t=dict(columns=['Cost','Tax'],rows=[[8,2],[5,1]])
        before=sheet([], '')
        end=sheet(['Gross','10','6'],'=A2+B2')
        step=g.infer(t,[before,end])[0][0]
        self.assertEqual(step['column'],'Gross')
        self.assertEqual(step['operation'],'calculate')
        self.assertIsNone(g.infer(t,[before,sheet(['Gross','10','7'],'=A2+B2')]))
        self.assertIsNone(g.infer(t,[before,sheet(['Gross','10','6'],'=WEBSERVICE(A2)')]))

    def test_correction_needs_unambiguous_context(self):
        t=dict(columns=['Part','Qty'],rows=[['AX0',3],['BX1',5]])
        fix=lambda text,n:g.repair(t,('',[[text,n]]))[1][0][0]
        self.assertEqual(fix('AXo','3'),'AX0')
        self.assertEqual(fix('AXo','7'),'AXo')
        t['rows'].append(['AXO',3])
        self.assertEqual(fix('AXo','3'),'AXo')
        self.assertEqual(fix('AXO','3'),'AXO')

    def test_endpoint_must_agree(self):
        def sheet(rows):
            return [dict(x=.05+i*.1,y=.2+j*.04,h=.02,w=.04,text=v,confidence=.95)
                    for j,row in enumerate([['A','B','C'],['City','Cost'],*rows])
                    for i,v in enumerate(row)]
        t=dict(columns=['City','Cost'],rows=[['A',7],['B',3]])
        a=sheet([['A','7'],['B','3']])
        b=sheet([['B','3'],['A','7']])
        steps=[dict(operation='sort',columns=['Cost'])]
        self.assertTrue(g.verified(t,[a,b,b],steps))
        for seq in ([a,b,a],[a,b,[]],[a,a,b],[b,b,b],[a,b]):
            self.assertFalse(g.verified(t,seq,steps))

    @staticmethod
    def scene(rows):
        return [dict(x=.05+i*.1,y=.2+j*.04,h=.02,w=.04,text=str(v),confidence=.95)
                for j,row in enumerate([['A','B','C'],*rows]) for i,v in enumerate(row)]

    def test_follow_calculation_with_sort(self):
        table={'columns':['Units','Cost'],'rows':[[2,4],[5,6],[3,5]]}
        a=self.scene([table['columns'],*table['rows']])
        b=self.scene([['Units','Cost','Total'],[2,4,8],[5,6,30],[3,5,15]])
        c=self.scene([['Units','Cost','Total'],[5,6,30],[3,5,15],[2,4,8]])
        prefix=[dict(operation='calculate',column='Total',expression='col("Units") * col("Cost")')]
        options=g.alternatives(table,[a,b,c,c],prefix)
        self.assertTrue(options)
        self.assertTrue(all(s[0]==prefix[0] and s[1]['operation']=='sort' for s,_ in options))
        self.assertFalse(g.verified(table,[a,b,c,c],prefix))

    def test_do_not_choose_first_filter(self):
        t=dict(columns=['Team','Score'],rows=[['East',2],['West',8],['East',3],['North',10]])
        a=self.scene([t['columns'],*t['rows']])
        b=self.scene([t['columns'],t['rows'][0],t['rows'][2]])
        self.assertEqual({s[0]['column'] for s,_ in g.alternatives(t,[a,b,b])},{'Team','Score'})
