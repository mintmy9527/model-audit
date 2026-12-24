"""Compare local request bodies or normalized usage logs. No network access."""
import argparse
import json
import statistics
from difflib import SequenceMatcher
from pathlib import Path


def blocks(value):
    if isinstance(value, str):
        return [value]
    if not isinstance(value, list):
        raise ValueError
    parts = []
    for part in value:
        if part.get('type') not in ('text','input_text') or not isinstance(part['text'],str):
            raise ValueError
        parts.append(part['text'])
    return parts


def fields(body):
    if not isinstance(body,dict) or not any(k in body for k in ('messages','input','instructions','system')):
        raise ValueError
    result = {'system':[], 'developer':[]}
    for key in ('system','instructions'):
        if body.get(key) is not None:
            result['system'].extend(blocks(body[key]))
    for key in ('messages','input'):
        items = body.get(key,[])
        if key == 'input' and isinstance(items,str):
            continue
        if not isinstance(items,list):
            raise ValueError
        for msg in items:
            if msg.get('role') in result:
                result[msg['role']].extend(blocks(msg['content']))
    return result


def edits(old,new):
    if old == new:
        return []
    if not old:
        return [{'kind':'insert','text':new}]
    if old in new:
        i = new.index(old)
        return [dict(kind='insert',position=pos,text=s) for pos,s in
                [('prefix',new[:i]),('suffix',new[i+len(old):])] if s]
    if not new:
        return [dict(kind='delete',removed_chars=len(old))]
    # A single contiguous insertion can be located even in a very long prompt.
    i = 0
    while i < min(len(old),len(new)) and old[i] == new[i]:
        i += 1
    delta = len(new)-len(old)
    if delta > 0 and old[i:] == new[i+delta:]:
        return [dict(kind='insert',at=i,text=new[i:i+delta])]
    matcher = SequenceMatcher(None,old,new,autojunk=max(len(old),len(new))>4096)
    if matcher.ratio() < .45:
        return [dict(kind='replace',removed_chars=len(old),text=new)]
    return [dict(kind=tag,at=a,removed_chars=b-a,text=new[c:d])
            for tag,a,b,c,d in matcher.get_opcodes() if tag!='equal']


def diff(before,after):
    left,right = fields(before),fields(after)
    changes = []
    for role,items in left.items():
        other = right[role]
        if ''.join(items)==''.join(other):
            if items != other:
                changes.append(dict(role=role,kind='resegmented'))
            continue
        for tag,a,b,c,d in SequenceMatcher(None,items,other,autojunk=False).get_opcodes():
            if tag=='equal':
                continue
            for event in edits(''.join(items[a:b]),''.join(other[c:d])):
                changes.append(dict(role=role,block=c,**event))
    return dict(mode='diff',changes=changes)


def counts(data):
    result = {}
    for line in data.splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        s,n = row['text'],row['input_tokens']
        if not isinstance(s,str) or type(n)!=int or n<0:
            raise ValueError
        result.setdefault(s,set()).add(n)
    return result


def compare(before,after):
    a,b = counts(before),counts(after)
    if a.keys()!=b.keys() or len(a)<3:
        raise ValueError
    stable = [s for s in a if len(a[s])==len(b[s])==1]
    ds = [next(iter(b[s]))-next(iter(a[s])) for s in stable]
    return dict(mode='compare',unique=len(a),unstable=len(a)-len(ds),
                median_delta=statistics.median(ds) if ds else None,
                fixed_delta=ds[0] if len(ds)==len(a) and len(set(ds))==1 else None)


if __name__=='__main__':
    p = argparse.ArgumentParser()
    p.add_argument('mode',choices=['diff','compare'])
    p.add_argument('paths',type=Path,nargs=2)
    args = p.parse_args()
    try:
        if not all(f.is_file() for f in args.paths):
            raise ValueError
        x,y = (f.read_text(encoding='utf-8-sig') for f in args.paths)
        report = diff(json.loads(x),json.loads(y)) if args.mode=='diff' else compare(x,y)
        print(json.dumps(report,ensure_ascii=False,indent=2))
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        p.error('请检查两个请求体 JSON 或同组至少三个不同输入的归一化 JSONL。')
