"""A short-lived loopback UI host. The launch agent uses no local HTTP server."""
import json, os, re, secrets, signal, sys, threading
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
# Standalone Python packages need the native TLS root store on macOS.
try:
    import truststore
    truststore.inject_into_ssl()
except (ImportError,RuntimeError):pass
from service import Problem, Service, HOME, HERE, store

def panel_html():
    raw=(HERE/"panel.html").read_text(encoding="utf-8")
    extra=(HERE/"extras.html")
    if extra.exists():raw=raw.replace("</body>",extra.read_text(encoding="utf-8")+"</body>")
    return raw.encode()

def make_server(app):
    prefix="/"+secrets.token_urlsafe(32)+"/"
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def write(self,obj,status=200):
            html=isinstance(obj,bytes)
            data=obj if html else json.dumps(obj,ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type",("text/html" if html else "application/json")+"; charset=utf-8")
            self.send_header("Content-Length",str(len(data)))
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Cache-Control","no-store")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Content-Security-Policy",
                  "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data: 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(data)
        def do_GET(self):
            if self.headers.get("Host")==host:
                if self.path==prefix:return self.write(panel_html())
                if self.path==prefix+"state":
                    try:return self.write(app.state())
                    except Exception:return self.write({"ok":False},500)
            self.write({"ok":False},404)
        def do_POST(self):
            if (self.path!=prefix+"action" or self.headers.get("Host")!=host or
                self.headers.get("Origin")!=origin or self.headers.get("X-Panel")!="1" or
                self.headers.get_content_type()!="application/json"):
                return self.write({"ok":False},403)
            try:
                n=int(self.headers.get("Content-Length",0))
                if not 0<n<65536:raise ValueError()
                req=json.loads(self.rfile.read(n))
                if not isinstance(req,dict):raise ValueError()
                if str(req.get("action","")).startswith("extra."):
                    import extras_tw
                    with app.mutex:
                        app.check_campus(req)
                        result=extras_tw.execute(app,req)
                    return self.write({"ok":True,**result})
                app.execute(req)
                self.write({"ok":True})
            except Problem as e:self.write({"ok":False,"error":str(e)},400)
            except Exception:self.write({"ok":False,"error":"儲存或開啟失敗，請重試。"},400)
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    host="127.0.0.1:"+str(server.server_port)
    origin="http://"+host
    return server,origin+prefix

def main():
    os.umask(0o077)
    app=Service()
    if sys.argv[1:]==["scheduled"]:
        app.run("scheduled")
        return
    if len(sys.argv)!=3 or sys.argv[1]!="panel" or not re.fullmatch(r"[a-zA-Z0-9-]{30,64}",sys.argv[2]):
        raise SystemExit(2)
    file=HOME/("ui-"+sys.argv[2])
    parent=os.getppid()
    stop=threading.Event()
    signal.signal(signal.SIGTERM,lambda *args:stop.set())
    with panel_context(app) as (server,url):
        server.timeout=.5
        store(file,url.encode())
        try:
            while os.getppid()==parent and not stop.is_set():
                server.handle_request()
        finally:
            app.cancel.set()
            file.unlink(missing_ok=True)

from contextlib import contextmanager
@contextmanager
def panel_context(app):
    server,url=make_server(app)
    with server:yield server,url
if __name__=="__main__":main()
