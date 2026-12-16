from http.server import BaseHTTPRequestHandler,HTTPServer
from datetime import datetime,timezone
import json,re
class Hook(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_POST(self):
        if not re.fullmatch('/VKR[0-9A-F]{8}',self.path): return self.send_error(404)
        n=int(self.headers.get('Content-Length','0'))
        if n<1 or n>200000: return self.send_error(400)
        payload=json.loads(self.rfile.read(n))
        subject=payload.get('subject','')
        content=payload.get('content','')
        print(json.dumps(dict(utc=datetime.now(timezone.utc).isoformat(),workspace=self.path[1:],
            fields=sorted(payload),mentionsPart='NA-100' in subject+content,
            event='tag' if 'tag' in subject.lower() else 'revision' if 'revision' in subject.lower() else 'other',
            subject=re.sub('vkr[a-f0-9]{8}','user',subject)[:140])),flush=True)
        self.send_response(200)
        self.send_header('Content-Type','application/json')
        self.end_headers()
        self.wfile.write(b'{}')
HTTPServer(('0.0.0.0',8090),Hook).serve_forever()
