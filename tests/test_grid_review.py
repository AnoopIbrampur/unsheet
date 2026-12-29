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

    def test_titles_read_as_one(self):
        def sheet(head, rows):
            line=lambda y,cells:[dict(x=x,y=y,h=.02,w=w,text=v,confidence=.95) for x,w,v in cells]
            boxes=line(.2,[(.05+i*.1,.02,c) for i,c in enumerate('ABCDE')])+line(.24,head)
            for j,row in enumerate(rows):
                boxes+=line(.28+j*.04,[(.05+i*.1,.04,v) for i,v in enumerate(row)])
            return boxes
        t=dict(columns=['Flight No','Seats','Checked Bags','Terminal'],
               rows=[['FL1',215,49,'North'],['FL2',279,170,'Gate'],['FL3',62,75,'Dock'],['FL4',55,20,'Gate']])
        plain=[(.05,.05,'Flight No'),(.15,.04,'Seats')]
        rows=[[str(v) for v in r] for r in t['rows']]
        kept=[r for r in rows if r[3]=='Gate']
        for title in ('Checked Bags Terminal','Checked BagsTerminal','-T Checked Bags Terminal','Checked Bag:-T Terminal'):
            head=plain+[(.23,.13,title)]
            self.assertEqual(g.grid(sheet(head,rows),t['columns']),('',rows))
            frames=[sheet(plain+[(.25,.05,'Checked Bags'),(.35,.05,'Terminal')],rows)]+[sheet(head,kept)]*3
            self.assertEqual([s for s,_ in g.alternatives(t,frames)],
                             [[dict(operation='filter',column='Terminal',operator='equals',value='Gate')]])
        for wrong in ('Fuel Cost Airline','Terminal'):
            self.assertIsNone(g.grid(sheet(plain+[(.23,.13,wrong)],rows),t['columns']))

    def test_text_repair_needs_the_rest_of_the_row(self):
        t=dict(columns=['Lease','Rent','Deposit','Property'],
               rows=[['LS230',2081,904,'Midtown'],['LS278',1149,1680,'Harbor'],['LS670',2008,1794,'Cedar']])
        fix=lambda *row:g.repair(t,('',[list(row)]))[1][0]
        self.assertEqual(fix('L230','2081','904 Midtown')[0],'LS230')
        self.assertEqual(fix('LS230','2081','904 Midtowm')[2],'904Midtown')
        self.assertEqual(fix('L230','2081','904 Midtowm')[0],'L230')  # Two damaged cells in one row prove nothing.
        self.assertEqual(fix('L230','2081','904Midtown','2985')[0],'LS230')
        self.assertEqual(fix('L230','2081','905Midtown')[0],'L230')
        self.assertEqual(fix('L230','2080','904Midtown')[0],'L230')
        self.assertEqual(fix('LS23','2081','904Midtown')[0],'LS23')  # A digit is never supplied.
        self.assertEqual(fix('LS230','2081','904 Midtowx')[2],'904 Midtowx')
        t['rows'].append(['LX230',2081,904,'Midtown'])
        self.assertEqual(fix('L230','2081','904Midtown')[0],'L230')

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
        icon=dict(text='T',x=.205,y=.24,h=.02,w=.01,confidence=.8,filterControl=True)
        marked=b+[icon]
        self.assertEqual(len(g.alternatives(t,[a,b,marked])),2)
        options=g.alternatives(t,[a,marked,marked])
        self.assertEqual([s[0]['column'] for s,_ in options],['Score'])

    def test_funnel_on_another_column_rejects_the_rule(self):
        # Two departments were kept. By coincidence so was every fee up to 8.
        t=dict(columns=['ID','Fee','Dept'],rows=[['P1',2,'Eye'],['P2',9,'Bone'],['P3',8,'Skin'],['P4',12,'Bone']])
        a=self.scene([t['columns'],*t['rows']])
        def ending(marks):
            boxes=self.scene([t['columns'],t['rows'][0],t['rows'][2]])
            boxes[0]['filters']=marks
            return boxes
        rule=[dict(operation='filter',column='Fee',operator='less_than_or_equal',value=8)]
        found=lambda *ends:[s for s,_ in g.alternatives(t,[a,*ends])]
        self.assertEqual(found(ending('010'),ending('010')),[rule])
        self.assertEqual(found(ending('001'),ending('001')),[])
        self.assertFalse(g.verified(t,[a,ending('001'),ending('001')],rule))
        self.assertTrue(g.verified(t,[a,ending('010'),ending('010')],rule))
        # Two funnels need two filters. Unclear buttons prove nothing.
        self.assertEqual(found(ending('011'),ending('011')),[])
        for marks in ('000','01','00100',''):
            self.assertEqual(found(ending(marks),ending(marks)),[rule])
        # The last two readings disagree, so neither is trusted.
        self.assertEqual(found(ending('010'),ending('001')),[rule])

    def test_funnel_on_a_new_column(self):
        t=dict(columns=['In','Out','ID'],rows=[[6,5,'a']])
        steps=[dict(operation='calculate',column='Net',expression='col("In") - col("Out")'),
               dict(operation='filter',column='Net',operator='greater_than',value=0)]
        mark=lambda text:[dict(text='A',filters=text)]
        self.assertFalse(g.contradicted(t,[mark('0001')],steps))
        self.assertTrue(g.contradicted(t,[mark('0010')],steps))
        self.assertTrue(g.contradicted(t,[mark('001')],steps[:1]))
        self.assertFalse(g.contradicted(t,[mark('0000'),mark('0001')],steps))

    def test_filter_icon_and_joined_gutter(self):
        t=dict(columns=['In','Out'],rows=[[6,5],[4,4],[2,1],[8,9]])
        a=self.scene([t['columns'],*t['rows']])
        c=self.scene([['In','Out','Net'],[6,5,1],[2,1,1]])
        c.extend([dict(text='T',x=.303,y=.24,h=.02,w=.01,confidence=.92),
                  dict(text='23',x=.001,y=.27,h=.08,w=.01,confidence=.9)])
        steps=[dict(operation='calculate',column='Net',expression='col("In") - col("Out")'),
               dict(operation='filter',column='Net',operator='greater_than',value=0)]
        self.assertTrue(g.verified(t,[a,c,c],steps))
        self.assertIn(steps,[s for s,_ in g.alternatives(t,[a,self.scene([["In","Out","Net"],[6,5,1],[4,4,0],[2,1,1],[8,9,-1]]),c,c],steps[:1])])
        c[-2]['text']='[82'
        self.assertTrue(g.verified(t,[a,c,c],steps))
        c[-2]['text']='Other'
        self.assertFalse(g.verified(t,[a,c,c],steps))

    def test_split_stroke_needs_same_row_support(self):
        t=dict(columns=['ID','Cost'],rows=[['Elm6',4],['Other',9]])
        parsed=('',[['ElIm6','4'],['ElIm6','9']])
        self.assertEqual(g.repair(t,parsed)[1],[['Elm6','4'],['ElIm6','9']])

    def test_id_letters_read_as_digits(self):
        t=dict(columns=['Work Order','Labor Hrs','Parts Cost','Craft'],rows=[['WO805',55,324,'Painting'],['WO237',41,433,'Field Kit'],['MI275',392,65,'Salad Bar']])
        fix=lambda *cells:g.repair(t,('',[list(cells)]))[1][0]
        for raw in ('wO805','w0805','W0805','wo805','wW0805'):
            self.assertEqual(fix(raw,'55','324 Painting'),['WO805','55','324 Painting'])
        self.assertEqual(fix('M1275','392','65','Salad Bar'),['MI275','392','65','Salad Bar'])
        self.assertEqual(fix('w0237','41','433 Fileld Kit'),['WO237','41','433FieldKit'])
        # The rest of the row has to agree, and a misread digit is never replaced.
        self.assertEqual(fix('w0805','56','324 Painting'),['w0805','56','324 Painting'])
        self.assertEqual(fix('w0806','55','324 Painting'),['w0806','55','324 Painting'])
        # Two IDs that look the same cannot be told apart.
        t['rows'].append(['W0805',55,324,'Painting'])
        self.assertEqual(fix('w0805','55','324 Painting'),['w0805','55','324 Painting'])

    def test_id_is_found_by_its_digits_and_its_row(self):
        t=dict(columns=['Case No','Exhibits','Filing Fee','Court'],rows=[['WJ360',40,120,'Family'],['WJ254',12,88,'Appeals'],['KP254',9,31,'Family']])
        fix=lambda *cells:g.repair(t,('',[list(cells)]))[1][0]
        for raw in ('W1360','WI360','wI360','W360','1360'):
            self.assertEqual(fix(raw,'40','120 Family'),['WJ360','40','120 Family'],raw)
        # A digit that was not read, a changed digit or another row's numbers are left alone.
        for cells in (('WJ36','40','120 Family'),('W1361','40','120 Family'),('360','40','120 Family'),('W1360','41','120 Family')):
            self.assertEqual(fix(*cells),list(cells))
        # Two IDs share these digits, so the letters decide and they were not read.
        self.assertEqual(fix('W1254','12','88 Appeals'),['W1254','12','88 Appeals'])

    def test_filter_icon_is_not_a_heading(self):
        for text in ('.Y','[-T','T','1?','[.1T'):
            self.assertTrue(g.icon(text,4.9),text)
        for text,at in (('Tax',4.9),('Fee',4.9),('.Y',4.3),('Balance',4.9)):
            self.assertFalse(g.icon(text,at),text)

    def test_misread_letter_in_a_category(self):
        t=dict(columns=['ID','Minutes','Replies','Level'],rows=[['TK1',41,8,'Low'],['TK2',30,5,'History'],['TK3',7,2,'Urgent']])
        fix=lambda *cells:g.repair(t,('',[list(cells)]))[1][0]
        self.assertEqual(fix('TK1','41','8LoW'),['TK1','41','8Low'])
        self.assertEqual(fix('TK1','41','8','LoW'),['TK1','41','8','Low'])
        self.assertEqual(fix('TK2','30','5Histony'),['TK2','30','5History'])
        # Another number in the row, or a different word, is not repaired.
        self.assertEqual(fix('TK1','41','9LoW'),['TK1','41','9LoW'])
        self.assertEqual(fix('TK1','40','8LoW'),['TK1','40','8LoW'])
        self.assertEqual(fix('TK1','41','8Lot'),['TK1','41','8Lot'])
        # Both spellings exist in the sheet, so the one that was read stands.
        t['rows'].append(['TK4',9,1,'LoW'])
        self.assertEqual(fix('TK1','41','8LoW'),['TK1','41','8LoW'])

    def test_case_repair_needs_unique_key_and_support(self):
        t=dict(columns=['ID','Units','Location'], rows=[['AB132',4,'Ridge'],['YZ333',8,'Plain']])
        def repaired(*tokens):
            return g.repair(t,('',[list(tokens)]))[1][0]
        self.assertEqual(repaired('ab132','4','Ridge')[0],'AB132')
        self.assertEqual(repaired('aAB132','4','Ridge')[0],'AB132')
        self.assertEqual(repaired('ab132','8','Ridge')[0],'ab132')
        self.assertEqual(repaired('AB132','4Rige'),['AB132','4Ridge'])
        self.assertEqual(repaired('AB132','4','Plain')[-1],'Plain')
        t['rows'].append(['Ab132',4,'Ridged'])
        self.assertEqual(repaired('ab132','4','Ridge')[0],'ab132')
        self.assertEqual(repaired('Ab132','4','Ridged')[0],'Ab132')

    def test_keep_numeric_conflict_and_unrelated_text(self):
        t=dict(columns=['ID','Units','Location'],rows=[['SKU9',23,'North'],['SKU8',24,'South']])
        seen=[['SKU9','22','North'],['SKU8','24','Mouth']]
        self.assertEqual(g.repair(t,('',seen))[1],seen)
        self.assertFalse(g.matches(t['rows'],seen))
