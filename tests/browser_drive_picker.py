"""Real Chromium responsive rendering, synthetic Google Picker/Space endpoints only."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
import os
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
PAGE=(ROOT/"web/drive-picker.html").read_text().replace("__WORKSPACE_CONTEXT__","fixture-context")
JS=(ROOT/"web/js/drive-picker.js").read_bytes()
GOOGLE_JS="""
window.gapi={load:(_,config)=>config.callback()};
class View{setMode(){return this}setIncludeFolders(){return this}setSelectFolderEnabled(){return this}}
class Builder{
setOAuthToken(){return this}setDeveloperKey(){return this}setAppId(){return this}setOrigin(){return this}addView(){return this}
setCallback(cb){this.cb=cb;return this}
build(){return {setVisible:(v)=>{if(v)this.cb({action:'picked',docs:[{id:'fixture-file',name:'sample.ipynb'}]})}}}
}
window.google={picker:{DocsView:View,DocsViewMode:{LIST:'list'},ViewId:{DOCS:'docs',PDFS:'pdfs'},PickerBuilder:Builder,Action:{PICKED:'picked',CANCEL:'cancel',ERROR:'error'}}};
"""
DATA=b'{"cells":[],"metadata":{},"nbformat":4,"nbformat_minor":5}'

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def respond(self,status,data,mime):
        self.send_response(status);self.send_header("Content-Type",mime);self.send_header("Content-Length",str(len(data)));self.end_headers();self.wfile.write(data)
    def do_GET(self):
        if self.path=="/provider-auth/drive/picker": self.respond(200,PAGE.encode(),"text/html; charset=utf-8")
        elif self.path=="/drive-picker.js": self.respond(200,JS,"text/javascript; charset=utf-8")
        else: self.respond(404,b"not found","text/plain")
    def do_POST(self):
        data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.headers["X-Oxygen-Workspace-Context"]=="fixture-context"
        if self.path=="/provider-auth/drive/token": result={"accessToken":"fixture-only-token","pickerKey":"fixture-public","appId":"42","maxBytes":self.server.max_bytes}
        elif self.path=="/provider-auth/drive/disconnect": result={"disconnected":True}
        elif self.path=="/api/workspace":
            import base64
            assert data["action"]=="upload" and data["name"]=="sample.ipynb"
            assert base64.b64decode(data["data"],validate=True)==DATA
            self.server.uploads+=1;result={"id":"fixture-uploaded"}
        else: self.respond(404,b"not found","text/plain");return
        self.respond(200,json.dumps(result).encode(),"application/json")


def main():
    s=ThreadingHTTPServer(("127.0.0.1",0),Handler);s.uploads=0
    Thread(target=s.serve_forever,daemon=True).start()
    origin=f"http://127.0.0.1:{s.server_port}"
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--no-sandbox"])
            for width,height in [(1363,800),(500,844),(390,844),(320,740)]:
                s.max_bytes=(1 if width==320 else 20)*1024*1024
                context=browser.new_context(viewport={"width":width,"height":height},service_workers="block")
                downloads=[]
                def route(r):
                    url=r.request.url
                    if url.startswith(origin+"/"):return r.continue_()
                    if url=="https://apis.google.com/js/api.js":return r.fulfill(status=200,content_type="text/javascript",body=GOOGLE_JS)
                    if url.startswith("https://www.googleapis.com/drive/v3/files/fixture-file?"):
                        cors={"access-control-allow-origin":origin,"access-control-allow-headers":"authorization","access-control-allow-methods":"GET, OPTIONS"}
                        if r.request.method=="OPTIONS":return r.fulfill(status=204,headers=cors)
                        assert r.request.headers.get("authorization")=="Bearer fixture-only-token"
                        if "fields=" in url:return r.fulfill(status=200,headers=cors,content_type="application/json",body=json.dumps({"id":"fixture-file","name":"sample.ipynb","mimeType":"application/x-ipynb+json","size":str(len(DATA))}))
                        downloads.append(url);return r.fulfill(status=200,headers=cors,content_type="application/octet-stream",body=DATA)
                    return r.abort()
                context.route("**/*",route)
                page=context.new_page();consent={"accepted":False};page.on("dialog",lambda d:d.accept() if consent["accepted"] else d.dismiss())
                page.goto(origin+"/provider-auth/drive/picker")
                expect(page.get_by_role("heading",name="Google Drive")).to_be_visible()
                expect(page.get_by_role("button",name="Choose a file")).to_be_enabled(timeout=20000)
                expect(page.get_by_role("button",name="Import to private Space")).to_be_disabled()
                expect(page.locator("#upload-limit")).to_contain_text(("1 MiB (current storage limit)" if width==320 else "20 MiB"))
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                capture=os.getenv("OXYGEN_DRIVE_CAPTURE")
                if capture:page.screenshot(path=str(Path(capture)/f"drive-picker-{width}.png"),full_page=True)
                page.get_by_role("button",name="Choose a file").click()
                expect(page.locator("#selection")).to_have_text("sample.ipynb")
                page.get_by_role("button",name="Clear selection").click()
                expect(page.get_by_role("button",name="Import to private Space")).to_be_disabled();assert not downloads
                page.get_by_role("button",name="Choose a file").click()
                if capture:page.screenshot(path=str(Path(capture)/f"drive-picker-selected-{width}.png"),full_page=True)
                page.get_by_role("button",name="Import to private Space").click()
                expect(page.get_by_role("status")).to_contain_text("was not downloaded")
                expect(page.get_by_role("button",name="Import to private Space")).to_be_enabled();assert not downloads
                consent["accepted"]=True
                page.get_by_role("button",name="Import to private Space").click()
                expect(page.get_by_role("status")).to_contain_text("Imported into private Space.",timeout=20000)
                assert len(downloads)==1
                page.get_by_role("button",name="Disconnect Google Drive").click()
                expect(page.get_by_role("button",name="Choose a file")).to_be_disabled()
                expect(page.get_by_role("status")).to_contain_text("Disconnected")
                context.close();print(f"{width}px responsive Drive UI, import and disconnect PASS (synthetic provider)")
            browser.close()
        assert s.uploads==4
    finally:s.shutdown();s.server_close()

if __name__=="__main__":main()
