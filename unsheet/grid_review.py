"""Bounded hypotheses for small, fully visible, top-left Excel grids.

OCR is untrusted. Only propose declarative engine steps, never execute cell text.
Results are for review: several operations can explain an identical output.
"""
import re
from difflib import SequenceMatcher
from statistics import median
from collections import Counter
from . import engine, local_vision, reuse


def compact(v):
    if v is None:
        return ''
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return ''.join(str(v).split())


def joined(row):
    return ''.join(map(compact, row))


def bands(boxes):
    lines = []
    for b in sorted(boxes, key=lambda b: b['y'] + b['h']/2):
        y = b['y'] + b['h']/2
        if not lines or y-lines[-1][0] > .012:
            lines.append((y, []))
        lines[-1][1].append(b)
    return [(y, sorted(bs, key=lambda b: b['x'])) for y, bs in lines]


def titled(cols, texts):
    """Compare the whole title line. Two titles can be read as one, or a filter arrow can cover a letter."""
    want = joined(cols).casefold()
    text = joined(texts).casefold()[:len(want)+len(cols)]
    return SequenceMatcher(None,want,text,autojunk=False).ratio()>=.8


def grid(boxes, cols, *, control=False):
    """Reconstruct tracks from multiple column centers, tolerating missed letters."""
    lines = bands(boxes)
    for i, (y, strip) in enumerate(lines[:-1]):
        letters = {b['text']: b['x']+b['w']/2 for b in strip}
        anchors = [(j,letters[c]) for j,c in enumerate("ABCDE")
                   if c in letters]
        if len(anchors)<3 or y>.5 or anchors[0][0]>1:
            continue
        pitch = median((x2-x1)/(j-i) for (i,x1),(j,x2) in zip(anchors,anchors[1:]))
        left = median(x-(j+.5)*pitch for j,x in anchors)
        if pitch<=.02 or left<-.01 or left>.1:
            continue
        if sum(abs(x-left-(j+.5)*pitch)<.22*pitch for j,x in anchors)<3:
            continue
        hy, head = lines[i+1]
        if not .012 < hy-y < .065:
            continue
        def at(b):
            return (b['x']+b['w']/2-left)/pitch
        # A filter dropdown can read as a second single glyph at the right edge.
        labels = {b['text'] for b in head if len(cols)<=at(b)<len(cols)+1
                  and b['confidence']>.55 and len(b['text'])>1
                  and not icon(b['text'],at(b))}
        hits = sum(any(compact(b['text']).casefold()==compact(c).casefold()
                       and j <= at(b) < j+1 for b in head) for j,c in enumerate(cols))
        if hits>=2 and hits < len(cols)*.6:
            # An isolated vertical stroke before a heading can be a cell border.
            for j,c in enumerate(cols):
                target=compact(c).casefold()
                values={compact(b['text']).casefold() for b in head if j<=at(b)<j+1}
                if len(target)>=4 and target not in values and any(
                        v[1:]==target and v[0] in 'il|' for v in values):
                    hits+=1
        if hits < max(2,len(cols)*.6) and not titled(cols,[b['text'] for b in head if 0<=at(b)<len(cols)]):
            continue
        extra = next(iter(labels)) if len(labels)==1 else ''
        if not re.fullmatch(r'[A-Za-z_][\w .-]{1,60}',extra) or extra in cols:
            extra = ''
        if control:
            icons = [at(b) for b in head if b.get('filterControl') is True]
            if len(icons)==1 and icons[0]>=0 and icons[0]%1>.78:
                return int(icons[0])
            return None
        rows = []
        for ry, cells in lines[i+2:]:
            if ry > .9:
                break
            values = [b['text'] for b in cells if at(b)>=0]
            if not values:
                # A joined gutter number can land between two true rows.
                if rows and ry-last_y < (hy-y)*.65:
                    continue
                break
            # A split OCR line has two groups much closer than the row pitch.
            if rows and ry-last_y < (hy-y)*.59 and cells[0]['x']>right:
                rows[-1].extend(values)
            else:
                rows.append(values)
                last_y=ry
            right=max(b['x']+b['w'] for b in cells)
        return extra, rows


def flow(cols, steps):
    return dict(name='Review visible changes', inputs=[dict(id='input',required_columns=cols)],steps=steps)


def simulate(table, steps):
    try:
        return engine.execute(reuse.excel(flow(table['columns'], steps)), {'input': table})['output']
    except (ValueError, ArithmeticError, TypeError):
        return None


def matches(rows, seen):
    # Preserve cell boundaries except where OCR merged adjacent cells.
    if len(rows)!=len(seen) or len(rows)<2:
        return False
    for row, tokens in zip(rows,seen):
        cells = [compact(v) for v in row if compact(v)]
        if joined(cells)!=joined(tokens) or len(tokens)<2:
            return False
        edges = {len(joined(cells[:i])) for i in range(1,len(cells))}
        if any(len(joined(tokens[:i])) not in edges for i in range(1,len(tokens))):
            return False
    return True


def formulas(table, frames, name):
    cols = table['columns']
    seen = set()
    for boxes in frames:
        for b in boxes:
            text = b['text']
            if '=' not in text or len(text)>200 or b['confidence']<.6:
                continue
            expr = '='+text.split('=',1)[1].strip()
            if expr in seen or not re.search(r'[A-Z]2\b',expr):
                continue
            seen.add(expr)
            if len(seen)>12:
                return
            try:
                steps = local_vision._actions(('Calculated column','',
                    f'New column: {name}\nFormula: {expr}'),cols,table,{'input':table})
            except ValueError:
                continue
            if len(steps)==1 and steps[0]['operation'] in ('calculate','lookup'):
                yield steps, expr


def filters(table, seen):
    n = len(seen)
    for i,c in enumerate(table['columns']):
        vals = [r[i] for r in table['rows']]
        for v in dict.fromkeys(vals):
            if v is not None and vals.count(v)==n:
                yield dict(operation='filter',column=c,operator='equals',value=v)
        if all(type(v) in (int,float) for v in vals):
            ordered = sorted(vals)
            for op,v in [('greater_than_or_equal',ordered[-n]),('less_than_or_equal',ordered[n-1])]:
                if op.startswith('greater') and v>0 and ordered[-n-1]==0:
                    op,v='greater_than',0
                yield dict(operation='filter',column=c,operator=op,value=v)


def candidates(table, grids, frames, name, seen):
    cols, rows = table['columns'],table['rows']
    if name:
        for steps,expr in formulas(table,frames,name):
            yield steps, expr
            result = simulate(table,steps)
            if result and len(seen)<len(rows):
                for filt in filters(result,seen):
                    yield steps+[filt],expr
            elif result:
                for desc in (True,False):
                    yield steps+[dict(operation='sort',columns=[name],descending=desc)],expr
        return
    if len(seen)<len(rows):
        for i,c in enumerate(cols):
            step = dict(operation='drop_duplicates',columns=[c])
            smaller = simulate(table,[step])
            if not smaller or len(smaller['rows'])==len(rows):
                continue
            yield [step],'First occurrence per key'
            if len(seen)<len(smaller['rows']) and any(matches(smaller['rows'],s) for _,s in grids):
                for filt in filters(smaller,seen):
                    yield [step,filt],'Intermediate distinct rows and final subset'
        for filt in filters(table,seen):
            yield [filt],'Visible subset'
    elif len(seen)==len(rows):
        for i,c in enumerate(cols):
            blanks = [k for k,r in enumerate(rows) if r[i] is None]
            if blanks:
                k = blanks[0]
                line = joined(seen[k])
                prefix,suffix = joined(rows[k][:i]),joined(rows[k][i+1:])
                value = line[len(prefix):len(line)-len(suffix)]
                if value and len(value)<=60:
                    if re.fullmatch(r'-?\d+',value):
                        value = int(value)
                    yield [dict(operation='fill_missing',column=c,value=value)],'Previously empty cells'
        sorts = [dict(operation='sort',columns=[c],descending=d) for c in cols for d in (False,True)]
        for step in sorts:
            yield [step],'Row order'
        for primary in sorts:
            for secondary in sorts:
                if primary['columns']!=secondary['columns']:
                    yield [secondary,primary],'Two-level row order'


def pivot(table, boxes):
    pane = [b for b in boxes if b['x']>.55]
    labels = {b['text']:b for b in pane}
    if not {'PivotTable Fields','Rows','Columns','Values','Filters'} <= labels.keys():
        return
    def below(key):
        anchor=labels[key]
        return [b['text'].strip(': ') for b in pane if .015<b['y']-anchor['y']<.13
                and -.035<b['x']-anchor['x']<.065]
    cols=table['columns']
    if set(below('Filters')) & set(cols):
        return
    keys=[set(below(k)) & set(cols) for k in ('Rows','Columns')]
    if any(len(k)!=1 for k in keys):
        return
    for c in cols:
        for fn in ('sum','count'):
            label=fn.title()+' of '+c
            if not any(v==label or v.startswith(label+' ') for v in below('Values')):
                continue
            step=dict(operation='pivot',columns=list(keys[0]),names_from=next(iter(keys[1])),
                      values_from=c,function=fn)
            out=simulate(table,[step])
            if not out:
                continue
            body=[b for b in boxes if b['x']<.55]
            header=next((b for b in body if b['text']=='Row Labels'),None)
            if not header or not any(b['text']==label for b in body):
                continue
            headings=[b['text'] for b in body if abs(b['y']-header['y'])<.012 and b['x']>header['x']]
            if not all(str(v) in headings for v in out['columns'][1:]):
                continue
            observed=[r for y,r in bands(body) if y>header['y']+.02][:len(out['rows'])]
            if len(observed)!=len(out['rows']):
                continue
            for row,line in zip(out['rows'],observed):
                if compact(row[0]) not in [compact(b['text']) for b in line if b['x']<.09]:
                    break
                numbers=[v for b in line if b['x']>.09 for v in b['text'].split()]
                if numbers!=[compact(v) for v in row[1:] if v is not None]:
                    break
            else:
                return [step],label+' · field pane and visible aggregates'


_LOOKALIKE = str.maketrans({'O':'0','o':'0','I':'1','l':'1','S':'5','B':'8','Z':'2'})


def same_id(raw, value):
    """An ID read in the wrong case, with a letter taken for a similar digit, or with its first glyph doubled."""
    if not value.isascii() or not (any(c.isalpha() for c in value) and any(c.isdigit() for c in value)):
        return False
    a,b=(v.upper().translate(_LOOKALIKE) for v in (raw,value))
    return a==b or (a[:1]==b[:1] and a[1:]==b)


def same_digits(raw, value):
    """An ID whose digits were read in full and whose letters were not. Every other cell of the row has to agree."""
    m=re.fullmatch(r'([A-Za-z]{1,4}-?)([0-9]{3,})',value)
    if not m or not raw.endswith(m[2]):
        return False
    head=raw[:-len(m[2])]
    return bool(head) and abs(len(head)-len(m[1]))<=1 and ('-' in head)==('-' in m[1])


def icon(text, across):
    """A filter icon at the right edge of a heading can be read as a few stray glyphs."""
    return across%1>.78 and len(text)<=4 and (sum(c.isalpha() for c in text)<2
           or re.fullmatch(r'(?=.*[0-9])[][.|0-9?T]{2,4}',text) is not None)


def _letter_variant(raw, value):
    """Allow case drift, doubled leading glyphs and lost strokes in text."""
    if len(raw)<2 or not value.isascii() or not raw.isascii():
        return False
    a,b=raw.casefold(),value.casefold()
    if not any(c.isalpha() for c in b):
        return False
    if a==b:
        return True  # No step changes the case of a cell.
    if len(value)<4:
        return False
    if (a[0]==b[0] and a[1:]==b and b[0].isalpha()):
        return True
    if not a.isalpha() or not b.isalpha():
        return False
    a,b=(s.replace('i','l') for s in (a,b))
    if b.endswith('lll') and a==b[:-2]:
        return True
    if (len(a)==len(b) and len(b)>=5 and sum(c!=d for c,d in zip(a,b))==1
            and all(c==d or {c,d} in ({'l','t'},{'m','n'},{'n','r'}) for c,d in zip(a,b))):
        return True
    # A vertical stroke can be read twice inside a longer word.
    if len(b)>=5 and len(a)==len(b)+1 and any(c=='l' and a[:i]+a[i+1:]==b for i,c in enumerate(a)):
        return True
    # Three vertical strokes can be compressed into a pair of glyphs.
    if len(a)>=3 and a[-2:] in ('rl','rt') and b.endswith('lll') and a[:-2]==b[:-3]:
        return True
    return a==b or (len(b)==len(a)+1 and any(b[:i]+b[i+1:]==a for i in range(len(b))))


def _lost_letter(raw, value):
    """One letter of an ID was not read. A missing digit is never assumed."""
    return len(raw)>=3 and len(value)==len(raw)+1 and any(
        c.isalpha() and value[:i]+value[i+1:]==raw for i,c in enumerate(value))


def _supported_text(source, domains, tokens):
    """Use independent cell matches on the same input row, never target outputs."""
    fresh=list(tokens)
    if len(tokens)<2 or len(source[0])<3:
        return fresh
    first=compact(tokens[0])
    if (first not in domains[0] and any(c.isdigit() for c in first)
            and len({v for v in domains[0] if _letter_variant(first,v) or same_id(first,v)})==1):
        options={compact(row[0]) for row in source
                 if (_letter_variant(first,compact(row[0])) or same_id(first,compact(row[0]))) and compact(row[1])
                 and compact(tokens[1])==compact(row[1])}
        if len(options)==1:
            fresh[0]=options.pop()
    elif first not in domains[0] and any(c.isdigit() for c in first):
        # An ID can lose one letter or have its letters misread. Every other cell of the row must agree, and only one row may fit.
        rest=joined(tokens[1:])
        alike={v for v in domains[0] if same_digits(first,v)}
        found=[compact(row[0]) for row in source if (_lost_letter(first,compact(row[0])) or alike=={compact(row[0])})
               and compact(row[1]) and compact(tokens[1])==compact(row[1])
               and sum(v is not None for v in row[1:])>=2 and rest.startswith(joined(row[1:]))]
        if len(found)==1:
            fresh[0]=found[0]
    for k in range(1,len(tokens)):
        raw=compact(tokens[k])
        if not raw or not raw[-1].isalpha():
            continue
        before=joined(fresh[:k])
        options=set()
        for row in source:
            if compact(row[0])!=compact(fresh[0]):
                continue
            for j in range(2,len(row)):
                prefix=joined(row[:j])
                if j==len(row)-1 and k>=2 and k<=j and len(raw)>=3 and any(v is None for v in row[:k]):
                    # A filled blank is not an ID. Require both the original key
                    # and another unchanged field, with no other mismatches.
                    if (all(compact(r)==compact(v) or (r is None and compact(v)=="0") for r,v in zip(row[:k],fresh[:k]))
                        and sum(v is not None for v in row[:j])>=2):
                        prefix=before+joined(row[k:j])
                if not prefix.startswith(before) or not compact(row[j-1]):
                    continue
                lead=prefix[len(before):]
                if not raw.startswith(lead) or raw[len(lead):] in domains[j]:
                    continue
                value=compact(row[j])
                if _letter_variant(raw[len(lead):],value):
                    options.add((j,lead+value))
        if len(options)==1:
            fresh[k]=options.pop()[1]
    return fresh


def repair(table, parsed):
    """Correct only unique same-column identifiers with independent row support."""
    if not parsed:
        return None
    name, rows = parsed
    source=table['rows']
    cols=table['columns']
    domains=[{compact(r[j]) for r in source} for j in range(len(cols))]
    fixed=[]
    for tokens in rows:
        tokens=_supported_text(source,domains,tokens)
        fresh=list(tokens)
        for k,text in enumerate(tokens):
            raw=compact(text)
            if len(raw)<3 or not any(c.isalpha() for c in raw):
                continue
            alike=[v for v in domains[0] if same_id(raw,v)] if k==0 else []
            # A cell may follow a merged token. Require a unique column and value.
            if any(raw in d for d in domains):
                continue
            options=set()
            for j,domain in enumerate(domains):
                for v in domain:
                    # An extra vertical stroke often splits one lowercase l.
                    split_stroke = (len(v)>=4 and len(raw)==len(v)+1
                                    and re.sub(r'l[I|]', 'l', raw)==v)
                    if not split_stroke and not (j==0 and alike==[v]) and (not any(c.isalpha() for c in v) or len(v)!=len(raw)
                            or sum(a!=b for a,b in zip(raw,v))!=1
                            or v.translate(_LOOKALIKE)!=raw.translate(_LOOKALIKE)):
                        continue
                    for ref in source:
                        if compact(ref[j])!=v:
                            continue
                        before,after=joined(tokens[:k]),joined(tokens[k+1:])
                        prefix,suffix=joined(ref[:j]),joined(ref[j+1:])
                        if ((prefix and before==prefix) or (suffix and after.startswith(suffix))):
                            options.add((j,v))
            if len(options)==1:
                fresh[k]=options.pop()[1]
        fixed.append(fresh)
    return name,fixed


def states(table, frames):
    return [repair(table,grid(f,table['columns'])) for f in frames]


def consensus(grids):
    """Vote across equivalent tokenizations, never override a conflicting endpoint."""
    if not grids or not grids[-1]:
        return None
    name,rows=grids[-1]
    compatible=[r for item in grids[-3:] if item for h,r in [item]
                if h==name and len(r)==len(rows)]
    if len(compatible)<2:
        return None
    agreed=[]
    for i,row in enumerate(rows):
        votes=Counter(joined(r[i]) for r in compatible)
        if votes[joined(row)]<2:
            return None
        # Keep the final OCR boundaries. Adjacent cells may have been joined.
        agreed.append(row)
    return name,agreed


def filtered_columns(columns, boxes, added=0):
    """Columns whose filter button shows a funnel, or None when the buttons are unclear.

    The reader marks each button from left to right, 1 for a funnel. A mark only
    counts when there is one button per column. An extra mark is a misread unless
    the steps added a column, and then no position can be trusted."""
    marks = [b['filters'] for b in boxes if isinstance(b.get('filters'),str)]
    if len(marks)!=1 or len(marks[0]) not in (len(columns),len(columns)+added) or not re.fullmatch('[01]+',marks[0]):
        return None
    return {j for j,m in enumerate(marks[0]) if m=='1'}


def contradicted(table, frames, steps):
    """True when Excel shows a filter on a different column than these steps do.

    Another column can keep the same rows by coincidence. A scrolled window hides
    the buttons, so use the last frames that show them."""
    added = [s['column'] for s in steps if s['operation'] in ('calculate','lookup')]
    seen = [f for f in (filtered_columns(table['columns'],b,len(added)) for b in frames) if f is not None][-2:]
    if not seen or not seen[-1] or (len(seen)==2 and seen[0] and seen[0]!=seen[1]):
        return False
    columns = table['columns']+added
    shown = {columns[j] if j<len(columns) else None for j in seen[-1]}
    return shown!={s['column'] for s in steps if s['operation']=='filter'}


def verified(table, frames, steps):
    """Every runnable recording must have a corroborated terminal worksheet."""
    if (not steps or len(frames)<3 or len(table['rows'])>60
            or len(table['columns'])>12):
        return False
    out=simulate(table,steps)
    if not out or contradicted(table,frames,steps):
        return False
    if any(s['operation']=='pivot' for s in steps):
        return len(steps)==1 and all(pivot(table,f) and pivot(table,f)[0]==steps
                                      for f in frames[-2:])
    parsed=states(table,frames)
    if not any(g and matches(table['rows'],g[1]) for g in parsed[:-1]):
        return False
    final=consensus(parsed[-3:])
    if not final:
        return False
    name,rows=final
    if out['columns']!=table['columns']+([name] if name else []):
        return False
    return matches(out['rows'],rows)


def infer(table, frames):
    cols,rows=table['columns'],table['rows']
    if not (2<=len(cols)<=12 and 2<=len(rows)<=60 and 2<=len(frames)<=24):
        return
    result=pivot(table,frames[-1])
    if result:
        return result
    parsed=states(table,frames)
    grids=[g for g in parsed if g]
    final=parsed[-1]
    if not final or not any(matches(rows,s) for _,s in grids[:-1]):
        return
    name,seen=final
    if not 2<=len(seen)<=len(rows) or matches(rows,seen):
        return
    for steps,detail in candidates(table,grids,frames,name,seen):
        output=simulate(table,steps)
        if output and matches(output['rows'],seen):
            return steps,detail+' · '+str(len(seen))+' visible rows matched'


def alternatives(table, frames, prefix=None):
    """Rank complete explanations by observed intermediate states, then length.

    A verified explicit prefix constrains the search. Never resolve a remaining
    tie by the order of columns or by the order of candidate generation.
    """
    if not (3 <= len(frames) <= 24 and 2 <= len(table['rows']) <= 60
            and 2 <= len(table['columns']) <= 12):
        return []
    parsed = states(table, frames)
    final = consensus(parsed[-3:])
    if not final:
        return []
    starts = [i for i,g in enumerate(parsed[:-1]) if g and not g[0] and matches(table['rows'],g[1])]
    if not starts:
        return []
    start = starts[0]
    middle = [g for g in parsed[start+1:-1] if g]
    name, seen = final
    if len(seen)<2 or len(seen)>len(table['rows']) or matches(table['rows'],seen):
        return []
    columns = table['columns'] + ([name] if name else [])
    def observed(out, state):
        return (out and out['columns']==table['columns']+([state[0]] if state[0] else [])
                and matches(out['rows'],state[1]))

    # Include the original single-step and two-level explanations even if the
    # intermediate display was too brief to sample.
    def proposals():
        if not prefix:
            yield from candidates(table,middle,frames,name,seen)
        else:
            yield prefix,'Explicit controls'
        # Search one further transition from each distinct observed worksheet.
        visited=set()
        for index,g in enumerate(middle):
            key=(g[0],tuple(map(joined,g[1])))
            if key in visited or observed(table,g) or key==(name,tuple(map(joined,seen))):
                continue
            visited.add(key)
            if len(visited)>12 or len(g[1])<2 or len(g[1])>len(table['rows']):
                continue
            bases=[(prefix,'Explicit controls')] if prefix else candidates(table,[],frames,g[0],g[1])
            for first,reason in bases:
                if len(first)>1 and not prefix:
                    continue
                mid=simulate(table,first)
                if not observed(mid,g) or len(seen)>len(mid['rows']):
                    continue
                if name and name not in mid['columns']:
                    continue
                for nxt,_ in candidates(mid,[],[], '',seen):
                    if len(nxt)!=1:
                        continue
                    yield first+nxt,reason+' · intermediate grid confirmed'

    best=None
    choices=[]
    for steps,reason in proposals():
        if any(s==steps for s,_ in choices):
            continue
        output=simulate(table,steps)
        if not output or output['columns']!=columns or not matches(output['rows'],seen):
            continue
        if contradicted(table,frames,steps):
            continue
        supported=0
        if len(steps)>1:
            mid=simulate(table,steps[:-1])
            if mid and mid!=table and mid!=output and any(observed(mid,g) for g in middle):
                supported=1
        rank=(supported,-len(steps))
        if best is None or rank>best:
            choices=[]
            best=rank
        if rank==best:
            choices.append((steps,reason+' · '+str(len(seen))+' final rows verified'))
    if len(choices)>1 and all(s[-1]['operation']=='filter' for s,_ in choices):
        # The final subset alone may support filters on several columns.
        controls=[grid(f,table['columns'],control=True) for f in frames[-2:]]
        j=controls[0]
        if j is not None and j==controls[1] and j<len(columns):
            supported=[(s,r+' · active filter on '+columns[j]) for s,r in choices
                       if s[-1]['column']==columns[j]]
            if supported:
                return supported
    return choices
