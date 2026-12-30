#!/usr/bin/env python3
"""v0.62.0: opt-in Maglev precedence, 9-category non-memoized benchmark thresholds, Servo/Moli parity, #678 cookie SecurityError."""
import http.server, json, os, re, subprocess, tempfile, threading
B = "./bin/bloodx"
TH = {
    "loops": (120000, 180000, 3000, 15000), "arrays": (40000, 60000, 8000, 20000),
    "objects": (35000, 55000, 4000, 15000), "strings": (30000, 45000, 15000, 25000),
    "regex": (20000, 35000, 12000, 20000), "json": (10000, 20000, 8000, 18000),
    "pipelines": (10000, 20000, 5000, 12000), "dom": (35000, 75000, 20000, 45000),
    "react": (40000, 70000, 18000, 65000),
}
JS = r"""function runBench(){
const R=7;function b(f){const t=[];let s=0;for(let r=0;r<R;r++){const sd=(r*2654435761+1013904223)>>>0,t0=performance.now();s=(s+f(sd,r))|0;t.push((performance.now()-t0)*1e3);}const w=t.slice(1).sort((a,b)=>a-b);return{med:Math.round(w[w.length>>1]),p95:Math.round(w[w.length-1]),sink:s};}
const o={};
o.loops=b(sd=>{let x=sd|1,a=0;for(let i=0;i<50000;i++){x=(Math.imul(x,1664525)+1013904223)|0;a=(a+((x&1)?(x>>>3):-(x>>>5)))|0;}return a;});
o.arrays=b(sd=>{const a=new Array(4000);let x=sd,s=0;for(let i=0;i<4000;i++){x=(Math.imul(x,1103515245)+12345)&0x7fffffff;a[i]=x&1023;}const c=a.map((v,i)=>((v*3+(i&7))^(sd&31))).filter(v=>(v&3)!==0);for(let i=0;i<c.length;i++)s=(s+c[i])|0;return s;});
o.objects=b(sd=>{const a=new Array(3000);let x=sd,s=0;for(let i=0;i<3000;i++){x=(Math.imul(x,1664525)+1013904223)|0;a[i]=(i&1)?{a:x&255,b:(x>>>8)&255,c:i}:{a:x&127,b:(x>>>4)&255,c:i,d:1};}for(let i=0;i<3000;i++)s=(s+a[i].a*3+a[i].b-a[i].c)|0;return s;});
o.strings=b(sd=>{let s=0,p="item_"+(sd&63)+"_";for(let i=0;i<600;i++){const pts=(p+i+",val="+((sd^(i*97))&4095)+",tag=a-b-"+(i&15)).split(","),j=pts[0].toUpperCase()+":"+pts[2].slice(4).replace("-","_");s=(s+j.length+j.charCodeAt(j.length-1))|0;}return s;});
const re=/^([a-z]+):\/\/([a-z0-9.-]+)(?::(\d+))?(\/[^?#]*)(?:\?([^#]*))?$/i;
o.regex=b(sd=>{let s=0;for(let i=0;i<500;i++){const m=re.exec("https://s"+((sd+i)&255)+".ex.com:"+(8000+(i&63))+"/p/"+i+"?q="+(sd^i));if(m)s=(s+m[2].length+m[4].length+m[5].length)|0;}return s;});
o.json=b(sd=>{const it=[];for(let i=0;i<120;i++)it.push({id:(sd+i)&0xffff,n:"n"+i,ok:(i&1)===0,t:["t"+(i&7)]});const p=JSON.parse(JSON.stringify({sd,it}));let s=p.it.length;for(let i=0;i<p.it.length;i++)s=(s+p.it[i].id)|0;return s;});
o.pipelines=b(sd=>{const m=Object.create(null);for(let i=0;i<400;i++){const c="c"+((sd+i*7)&15),v=((sd^(i*31))&1023)+1;(m[c]||(m[c]={s:0})).s+=v;}const ks=Object.keys(m).sort((a,b)=>m[b].s-m[a].s);let s=0;for(let i=0;i<ks.length;i++)s=(s+m[ks[i]].s)|0;return s;});
o.dom=b(sd=>{const rt=document.getElementById("br");rt.textContent="";const cls="c-"+(sd&7);for(let i=0;i<60;i++){const e=document.createElement("div");e.setAttribute("class",cls+(i%3===0?" h":""));e.setAttribute("data-id",String((sd+i)&0xffff));e.textContent="R"+i;rt.appendChild(e);}const hs=rt.querySelectorAll("."+cls+".h");let s=hs.length;for(let i=0;i<hs.length;i++)s=(s+(hs[i].getBoundingClientRect().width|0))|0;return s;});
const h=(t,p,...c)=>({t,p:p||{},c});
function mnt(v){if(typeof v==="string")return document.createTextNode(v);const e=document.createElement(v.t);for(const k in v.p)if(k==="className")e.setAttribute("class",v.p[k]);else if(k!=="key")e.setAttribute(k,String(v.p[k]));for(let i=0;i<v.c.length;i++)e.appendChild(mnt(v.c[i]));return e;}
o.react=b(sd=>{const rt=document.getElementById("rr");rt.textContent="";const rs=[];for(let i=0;i<50;i++){const k=(sd+i*13)&255;rs.push(h("li",{key:k,className:"r"+(k&3)},h("span",{className:"l"},"I"+k),h("span",{className:"v"},String(k))));}rt.appendChild(mnt(h("ul",{className:"u"},...rs)));const ls=rt.querySelectorAll("li");let s=ls.length;for(let i=0;i<ls.length;i+=2){ls[i].setAttribute("class","r a");ls[i].firstChild.textContent="U"+((sd+i)&255);s=(s+ls[i].firstChild.textContent.length)|0;}return s;});
return o;}"""

def serve(routes):
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            ct, body = routes.get(self.path, ("text/html", b""))
            self.send_response(200); self.send_header("Content-Type", ct); self.end_headers(); self.wfile.write(body)
        def log_message(self, *a): pass
    s = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, s.server_address[1]

def main():
    d0 = json.loads(subprocess.check_output([B, "doctor"], text=True))
    assert d0["version"] == "0.62.0" and d0["js_jit"] == "off" and d0["js_jit_wx"] is True and d0["mcp_tools"] == 83
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
        json.dump({"js_jit": "maglev"}, tf); cfg = tf.name
    try:
        assert json.loads(subprocess.check_output([B, "doctor", "--config", cfg], text=True))["js_jit"] == "maglev"
        env = dict(os.environ, BLOODX_JS_JIT="off")
        assert json.loads(subprocess.check_output([B, "doctor", "--config", cfg], text=True, env=env))["js_jit"] == "off"
        assert json.loads(subprocess.check_output([B, "doctor", "--config", cfg, "--js-jit=maglev"], text=True, env=env))["js_jit"] == "maglev"
    finally: os.unlink(cfg)
    ms = [
        {"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"t","version":"1"}}},
        {"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"switch_engine","arguments":{"mode":"native","js_jit":"maglev"}}},
        {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"switch_engine","arguments":{"js_jit":"off"}}},
    ]
    r = subprocess.run([B, "mcp"], input="\n".join(json.dumps(m) for m in ms)+"\n", capture_output=True, text=True, timeout=15)
    assert 'js_jit\\":\\"maglev' in r.stdout and 'js_jit\\":\\"off' in r.stdout

    html = (r'<!doctype html><html><head><title>v059</title><script>window.__L=[];function rec(s){__L.push(s+":"+document.readyState);}'
        r'rec("hi");document.addEventListener("readystatechange",()=>rec("rsc"));document.addEventListener("DOMContentLoaded",()=>rec("dcl"));'
        r'window.addEventListener("load",()=>rec("load"));window.addEventListener("pageshow",e=>rec("ps:"+!!(e&&e.persisted)));</script>'
        r'<script defer src="/d.js"></script></head><body><div id="o"></div><script>setTimeout(()=>{'
        r'const fr=document.createElement("iframe");fr.setAttribute("sandbox","allow-scripts");document.body.appendChild(fr);'
        r'let sb="NONE";try{fr.contentWindow.document.cookie="a=1";}catch(e){sb=e.name;}'
        r'const n0=performance.getEntriesByType("navigation")[0],sc=structuredClone({x:1,y:[2,3]});'
        r'document.getElementById("o").textContent="P="+JSON.stringify({L:__L,tag:Object.prototype.toString.call(document),'
        r'inst:document instanceof Document&&document instanceof HTMLDocument,le:Object.keys(document).indexOf("__listeners")>=0,'
        r'ct:document.contentType,tl:typeof document.timeline.currentTime,ua:navigator.userActivation,cb:typeof navigator.clipboard.readText,'
        r'sc:sc.x===1&&sc.y[1]===3,re:typeof reportError,proto:n0.nextHopProtocol,sec:n0.secureConnectionStart,sb});},10);</script></body></html>').encode()
    srv, pt = serve({"/": ("text/html", html), "/d.js": ("application/javascript", b'rec("def");')})
    try: out = subprocess.check_output([B, "fetch", f"http://127.0.0.1:{pt}/", "--dump", "text"], text=True, timeout=15)
    finally: srv.shutdown()
    p = json.loads(out[out.index("P=")+2:])
    assert p["L"] == ["hi:loading","rsc:interactive","def:interactive","dcl:interactive","rsc:complete","load:complete","ps:false:complete"], p
    assert p["tag"] == "[object HTMLDocument]" and p["inst"] and not p["le"] and p["ct"] == "text/html" and p["tl"] == "number"
    assert p["cb"] == "function" and p["sc"] and p["re"] == "function" and p["ua"] == {"hasBeenActive":False,"isActive":False}
    assert p["proto"] == "http/1.1" and p["sec"] == 0 and p["sb"] == "SecurityError", p

    bh = f"<!doctype html><html><body><div id=br></div><div id=rr></div><div id=o></div><script>{JS}\ndocument.getElementById('o').textContent='B='+JSON.stringify(runBench());</script></body></html>".encode()
    srv, pt = serve({"/": ("text/html", bh)})
    try:
        oj = subprocess.check_output([B, "fetch", f"http://127.0.0.1:{pt}/", "--dump", "text"], text=True, timeout=30)
        om = subprocess.check_output([B, "fetch", f"http://127.0.0.1:{pt}/", "--dump", "text", "--js-jit=maglev"], text=True, timeout=30)
    finally: srv.shutdown()
    bj, bm = json.loads(re.search(r"B=(\{.*\})", oj).group(1)), json.loads(re.search(r"B=(\{.*\})", om).group(1))
    for k, (jm, jp, mm, mp) in TH.items():
        assert bj[k]["sink"] == bm[k]["sink"] and bj[k]["med"] <= jm and bj[k]["p95"] <= jp and bm[k]["med"] <= mm and bm[k]["p95"] <= mp, (k, bj[k], bm[k])
    assert bm["loops"]["med"] * 5 <= bj["loops"]["med"]
    print("ALL v0.62.0 REGRESSIONS PASSED")

if __name__ == "__main__": main()
