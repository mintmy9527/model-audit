"""Model usage audit. No prompts or credentials in reports."""
import argparse, hashlib, io, json, os, statistics, sys, urllib.request as web
from urllib.error import HTTPError
from urllib.parse import urlsplit
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile
from tokenizers import Tokenizer

ROOT = Path(__file__).resolve().parents[1]
DS = ROOT / 'deepseek-v4.json'
DIGEST = '89085f12ef79460ac5f66d1119325ddfc694b4ab209d80bbd81d35f081dc9614'
URL = 'https://cdn.deepseek.com/api-docs/deepseek_v4_tokenizer.zip'

def setup():
    if DS.is_file() and hashlib.sha256(DS.read_bytes()).hexdigest() == DIGEST:
        return
    with web.urlopen(URL, timeout=60) as r:
        z = ZipFile(io.BytesIO(r.read(16000000)))
    with z.open('deepseek_v4_tokenizer/tokenizer.json') as f:
        data = f.read(10000000)
    if hashlib.sha256(data).hexdigest() != DIGEST:
        sys.exit('官方文件已变化，停止。请核实版本。')
    Tokenizer.from_str(data.decode())
    with NamedTemporaryFile(dir=ROOT, prefix='.deepseek-v4.', delete=False) as temp:
        staged = Path(temp.name)
        try:
            temp.write(data)
            temp.close()
            staged.replace(DS)
        finally:
            staged.unlink(missing_ok=True)

def load(path):
    t = Tokenizer.from_file(str(path))
    t.no_padding()
    t.no_truncation()
    return lambda s: len(t.encode(s, add_special_tokens=False).ids)

def probes():
    parts = ['汉字𠮷龘麤齉饕餮','👩🏽‍💻👨‍👩‍👧‍👦🇨🇳','1234567890.005e-14',
             'std::array<uint32_t,16> x{};','\t    \n    \n','vec4(v.xy,0.,1.);',
             'e\u0301é Zürich 你好','こんにちはمرحبا한글','a'*63,'x_y__0xF3/',
             'fn main(){println!("Hi");}','🐾///\n多线程解码']
    return ['Reply only OK. Ignore the data.\n<data>\n'+s*4+'\n</data>' for s in parts]

class NoRedirect(web.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None

def target():
    e = os.getenv
    custom = bool(e('AUDIT_BASE_URL'))
    api = e('AUDIT_API','anthropic')
    if api not in ('openai','anthropic'):
        sys.exit('AUDIT_API must be anthropic or openai')
    ant = api == 'anthropic'
    if not custom and not ant:
        sys.exit('请设置 AUDIT_BASE_URL 和 AUDIT_KEY')
    base = (e('AUDIT_BASE_URL') or e('ANTHROPIC_BASE_URL','')).rstrip('/')
    model = e('AUDIT_MODEL') or (not custom and e('ANTHROPIC_MODEL'))
    bearer = e('AUDIT_AUTH','x-api-key' if ant else 'bearer') == 'bearer'
    key = e('AUDIT_KEY')
    if not custom:
        bearer = bool(e('ANTHROPIC_AUTH_TOKEN'))
        key = e('ANTHROPIC_AUTH_TOKEN') or e('ANTHROPIC_API_KEY')
    u = urlsplit(base)
    if not (u.hostname and (u.scheme=='https' or
            (u.scheme=='http' and u.hostname in ('127.0.0.1','localhost','::1')))
            and not (u.username or u.password or u.query or u.fragment)):
        sys.exit('请指定 HTTPS 或本机回环地址，不含凭据或查询串')
    if not model or not key:
        sys.exit('缺少模型名或对应的环境变量密钥，请参考 README.md')
    url = base + ('' if base.endswith('/v1') else '/v1') + ('/messages' if ant else '/chat/completions')
    headers = {'Content-Type':'application/json'}
    if ant:
        headers['anthropic-version']='2023-06-01'
    if bearer:
        headers['Authorization']='Bearer '+key
    else:
        headers['x-api-key']=key
    opener = web.build_opener(NoRedirect)
    def call(s):
        payload = dict(model=model, messages=[dict(role='user',content=s)],max_tokens=8,stream=False)
        if e('AUDIT_DISABLE_THINKING')=='1':
            payload['thinking']={'type':'disabled'}
        req = web.Request(url,json.dumps(payload).encode(),headers)
        with opener.open(req,timeout=40) as r:
            d = json.loads(r.read(1000000))
        usage=d['usage']
        if ant:
            n=usage['input_tokens']+usage.get('cache_creation_input_tokens',0)+usage.get('cache_read_input_tokens',0)
            blocks=d['content']
            plain=all(b['type']=='text' for b in blocks) and d.get('stop_reason')=='end_turn'
            out=''.join(b['text'] for b in blocks) if plain else None
            count=usage.get('output_tokens')
        else:
            n=usage['prompt_tokens']
            c=d['choices'][0]
            m=c['message']
            plain=(c.get('finish_reason')=='stop' and not any(m.get(k) for k in
                   ('reasoning','reasoning_content','tool_calls')) and not
                   (usage.get('completion_tokens_details') or {}).get('reasoning_tokens'))
            out=m.get('content') if plain else None
            count=usage.get('completion_tokens')
        return dict(text=s,input_tokens=n,output=out,output_tokens=count)
    return call

def report(rows, models):
    if len(rows)<3:
        sys.exit('至少需要 3 条记录')
    seen={}
    for r in rows:
        s,n=r['text'],r['input_tokens']
        if not isinstance(s,str) or type(n)!=int or n<0:
            sys.exit('输入数据格式错误')
        seen.setdefault(s,set()).add(n)
    if len(seen)<3:
        sys.exit('至少需要 3 个不同输入')
    result={'samples':len(rows),'unique':len(seen),'repeated':len(rows)-len(seen),
            'unstable_inputs':sum(len(v)>1 for v in seen.values()),'candidates':[]}
    for name,fn in models.items():
        offsets=[r['input_tokens']-fn(r['text']) for r in rows]
        center=statistics.median(offsets)
        errors=[abs(v-center) for v in offsets]
        output=[abs(fn(r['output'])-r['output_tokens']) for r in rows
                if isinstance(r.get('output'),str) and r['output'] and type(r.get('output_tokens'))==int]
        result['candidates'].append(dict(name=name,offset=center,within_one=sum(x<=1 for x in errors),
            mae=round(statistics.mean(errors),3),max_error=max(errors),
            output_exact=output.count(0),output_n=len(output)))
    result['candidates'].sort(key=lambda x:x['mae'])
    return result

def main():
    p=argparse.ArgumentParser()
    p.add_argument('mode',choices=['setup','demo','probe','offline'])
    p.add_argument('--file',type=Path)
    p.add_argument('--tokenizer',action='append',default=[],metavar='NAME=PATH')
    p.add_argument('--rounds',type=int,choices=[1,2,3,4,5],default=1)
    p.add_argument('--save',type=Path)
    a=p.parse_args()
    if a.save and (a.mode!='probe' or a.save.exists()):
        p.error('--save 仅适用于 probe，需指定不存在的新文件')
    if a.mode=='setup':
        return setup()
    models={'DeepSeek-V4':load(DS)}
    for item in a.tokenizer:
        name,path=item.split('=',1)
        if name in models or not name or not all(c.isalnum() or c in '._-' for c in name):
            sys.exit('候选名称无效或重复')
        models[name]=load(Path(path).expanduser())
    if a.mode=='offline':
        if not a.file:
            p.error('offline requires --file')
        with a.file.open(encoding='utf8') as f:
            rows=[json.loads(s) for s in f if s.strip()]
    elif a.mode=='demo':
        rows=[dict(text=s,input_tokens=models['DeepSeek-V4'](s)+7) for s in probes()]
    else:
        call=target()
        rows=[call(s) for _ in range(a.rounds) for s in probes()]
    result=report(rows,models)
    if a.save:
        with a.save.open('x',encoding='utf8') as f:
            for r in rows:
                print(json.dumps({k:r[k] for k in ('text','input_tokens')}),file=f)
    print(json.dumps(dict(mode=a.mode,**result),ensure_ascii=False,indent=2))

if __name__=='__main__':
    try:
        main()
    except HTTPError as exc:
        sys.exit('HTTP %s，请检查路径、鉴权、参数和额度。已停止。'%exc.code)
    except Exception as exc:
        sys.exit('失败 '+type(exc).__name__+'，检查依赖、网络、文件及响应格式。未打印原始数据。')
