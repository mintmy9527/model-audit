import audit as a
import json, os, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch
fn=a.load(a.DS)
class Mock(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_POST(self):
        s=json.loads(self.rfile.read(int(self.headers['Content-Length'])))['messages'][0]['content']
        if self.path=='/v1/messages' and self.headers.get('x-api-key')=='test':
            data=dict(usage=dict(input_tokens=fn(s),cache_read_input_tokens=4,cache_creation_input_tokens=3,
                       output_tokens=fn('OK')),content=[dict(type='text',text='OK')],stop_reason='end_turn')
        elif self.path=='/v1/chat/completions' and self.headers.get('Authorization')=='Bearer test':
            data=dict(usage=dict(prompt_tokens=fn(s)+7,completion_tokens=fn('OK')),
                choices=[dict(message=dict(content='OK'),finish_reason='stop')])
        else:
            self.send_error(401)
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())
class Tests(unittest.TestCase):
    def test_mock(self):
        with HTTPServer(('127.0.0.1',0),Mock) as server:
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                for api in ('openai','anthropic'):
                    with patch.dict(os.environ,dict(AUDIT_API=api,AUDIT_KEY='test',AUDIT_MODEL='fake',
                        AUDIT_BASE_URL='http://127.0.0.1:%s/v1'%server.server_port),clear=True):
                        call=a.target()
                        rows=[call(s) for s in a.probes()]
                        best=a.report(rows,{'chars':len,'ds':fn})['candidates'][0]
                        self.assertEqual((best['name'],best['offset'],best['output_exact']),('ds',7,12))
                        rows.append(dict(rows[0],input_tokens=999))
                        self.assertEqual(a.report(rows,{'ds':fn})['unstable_inputs'],1)
                        os.environ['AUDIT_KEY']='bad'
                        with self.assertRaises(a.HTTPError): a.target()('test')
            finally:
                server.shutdown()
    def test_no_fallback(self):
        with patch.dict(os.environ,dict(AUDIT_BASE_URL='https://example.com',AUDIT_MODEL='fake',
                                       ANTHROPIC_API_KEY='test'),clear=True):
            with self.assertRaises(SystemExit): a.target()
if __name__=='__main__': unittest.main()
