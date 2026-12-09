"""Live demo: send one patient safety event to every configured decision model and compare the answers.

  python app.py                  then open http://127.0.0.1:8765
  python app.py --show-missing   also list models that have no endpoint yet (greyed out)

Only configured models are shown, so with just Microsoft-Decision-1.1 in .env the page is a single-model demo;
add an OpenJev or Jev endpoint and it becomes a side-by-side. Local only (binds to 127.0.0.1). Keys stay on the
server side; the page never sees them.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import socket
import sys
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from dataset import build_state, load_events, load_questions, score_labels, shuffled_choice_questions
from decision_client import POC_DIR, build_providers, load_dotenv
from metrics import parse_answer

MAX_BODY = 100_000
MAX_NARRATIVE = 16_000


class Demo:
    def __init__(self, show_missing: bool = False):
        load_dotenv()
        self.show_missing = show_missing
        doc = load_questions(POC_DIR / "questions.json")
        self.questions = doc["questions"]
        self.providers = build_providers()
        self.samples = load_events(POC_DIR / "data" / "synthetic_patient_safety_events.jsonl", self.questions)

    def _listed(self, provider) -> bool:
        return provider.configured or self.show_missing

    def meta(self) -> dict:
        questions = {}
        for qid, q in self.questions.items():
            item = {"type": q["type"], "instructions": q.get("instructions", "")}
            if q["type"] == "choice":
                item["options"] = list(q["criteria"].keys())
            elif q["type"] == "score":
                item["options"] = score_labels(q)
            else:
                item["options"] = ["true", "false"]
            questions[qid] = item
        return {
            "providers": [p.public_info() for p in self.providers.values() if self._listed(p)],
            "questions": questions,
            "samples": [{k: e[k] for k in ("id", "unit", "reporter", "narrative", "gold", "tags")} for e in self.samples],
        }

    def decide(self, body: dict) -> dict:
        if body.get("state"):
            state = str(body["state"])
        else:
            narrative = str(body.get("narrative") or "").strip()
            if not narrative:
                raise ValueError("Enter an event narrative.")
            state = build_state({"unit": str(body.get("unit") or "").strip(), "reporter": str(body.get("reporter") or "").strip(),
                                 "narrative": narrative})
        if len(state) > MAX_NARRATIVE:
            raise ValueError(f"Event text is longer than {MAX_NARRATIVE:,} characters.")
        questions = dict(self.questions)
        orders = {}
        if body.get("shuffle"):
            shuffled, orders = shuffled_choice_questions(self.questions, secrets.token_hex(8))
            questions.update(shuffled)
        wanted = [k for k in (body.get("providers") or list(self.providers))
                  if k in self.providers and self._listed(self.providers[k])]
        chosen = [self.providers[k] for k in wanted if self.providers[k].configured]
        results = {}
        with ThreadPoolExecutor(max_workers=max(1, len(chosen))) as pool:
            futures = {p.key: pool.submit(p.decide, state, questions, 60.0) for p in chosen}
            for key, future in futures.items():
                results[key] = self._result(self.providers[key], future.result())
        for key in wanted:
            if key not in results:
                results[key] = {"ok": False, "configured": False, "error": f"not configured: {self.providers[key].missing}"}
        return {"request": {"model": "<deployment or model name>", "state": state, "questions": questions},
                "option_order": orders, "results": results}

    def _result(self, provider, decision) -> dict:
        info = provider.public_info()
        out = {"ok": decision.ok, "configured": True, "label": info["label"], "endpoint": info["url"], "model_sent": info["model"],
               "auth": info["auth"], "latency_ms": decision.latency_ms, "error": decision.error, "model": decision.model,
               "usage": decision.usage, "cost_usd": None, "answers": {}, "raw": decision.answers}
        if decision.ok:
            usage = decision.usage or {}
            tokens = (usage.get("input_tokens") or 0) + ((usage.get("output_tokens") or 0) if provider.bills_output_tokens else 0)
            if provider.price_per_mtok is not None:
                out["cost_usd"] = tokens * provider.price_per_mtok / 1_000_000
            for qid, q in self.questions.items():
                parsed = parse_answer(q, (decision.answers or {}).get(qid))
                if parsed is not None:
                    out["answers"][qid] = parsed
        return out


def make_handler(demo: Demo, port: int):
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    allowed_origins = {f"http://{h}" for h in allowed_hosts}

    class Handler(BaseHTTPRequestHandler):
        server_version = "DecisionDemo"
        sys_version = ""

        def log_message(self, fmt, *args):
            pass

        def _send(self, status: int, payload, content_type="application/json; charset=utf-8"):
            data = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            if content_type.startswith("text/html"):
                self.send_header("Content-Security-Policy",
                                 "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src data:")
            self.end_headers()
            self.wfile.write(data)

        def _host_ok(self) -> bool:
            if self.headers.get("Host") not in allowed_hosts:
                self._send(403, {"error": "forbidden host"})
                return False
            return True

        def do_GET(self):
            if not self._host_ok():
                return
            if self.path in ("/", "/index.html"):
                self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
            elif self.path == "/api/meta":
                self._send(200, demo.meta())
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            if not self._host_ok():
                return
            origin = self.headers.get("Origin")
            if origin and origin not in allowed_origins:
                return self._send(403, {"error": "forbidden origin"})
            if self.path != "/api/decide":
                return self._send(404, {"error": "not found"})
            if "application/json" not in (self.headers.get("Content-Type") or ""):
                return self._send(415, {"error": "send application/json"})
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if length <= 0 or length > MAX_BODY:
                return self._send(413, {"error": f"body must be 1 to {MAX_BODY:,} bytes"})
            try:
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("expected a JSON object")
                self._send(200, demo.decide(body))
            except (ValueError, json.JSONDecodeError) as exc:
                self._send(400, {"error": str(exc)})
            except Exception as exc:  # keep the demo alive and show the problem in the page
                self._send(500, {"error": f"{type(exc).__name__}: {exc}"})

    return Handler


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Decision models side by side</title>
<style>
:root{--ms:#0078D4;--openjev:#D83B01;--jev:#8764B8;--ink:#201F1E;--muted:#605E5C;--line:#EDEBE9;--bg:#FAF9F8;--ok:#107C10;--warn:#8A5300}
*{box-sizing:border-box}body{margin:0;font:14px/1.45 "Segoe UI",system-ui,sans-serif;color:var(--ink);background:var(--bg)}
header{background:linear-gradient(90deg,#003A6C,#0078D4);color:#fff;padding:16px 28px}header h1{margin:0;font-size:20px;font-weight:600}
header p{margin:2px 0 0;opacity:.9;font-size:13px}
main{display:grid;grid-template-columns:380px minmax(0,1fr);gap:20px;padding:20px 28px;align-items:start}
@media (max-width:1000px){main{grid-template-columns:minmax(0,1fr)}}
.card{background:#fff;border:1px solid var(--line);border-radius:8px;padding:16px}
label{display:block;font-weight:600;margin:10px 0 4px}select,input[type=text],textarea{width:100%;font:inherit;padding:7px 9px;border:1px solid #C8C6C4;border-radius:4px;background:#fff}
textarea{min-height:190px;resize:vertical}.row{display:flex;gap:10px}.row>div{flex:1}
.check{display:flex;align-items:center;gap:8px;margin:6px 0;font-weight:400}.check small{color:var(--muted)}
button{margin-top:14px;width:100%;padding:10px;font:600 14px "Segoe UI",sans-serif;color:#fff;background:var(--ms);border:0;border-radius:4px;cursor:pointer}
button:disabled{opacity:.55;cursor:wait}
.muted{color:var(--muted)}.small{font-size:12px}.err{color:#A4262C}
.slider{margin-top:14px;padding-top:12px;border-top:1px solid var(--line)}input[type=range]{width:100%}
table{width:100%;border-collapse:collapse}table.fixed{table-layout:fixed}th,td{text-align:left;vertical-align:top;padding:9px 10px;border-bottom:1px solid var(--line);overflow-wrap:anywhere}
th{font-size:12px;color:var(--muted);font-weight:600;background:#F3F2F1}
.qname{font-weight:600}.gold{font-size:12px;color:var(--muted);margin-top:4px}
.ans{font-weight:600}.conf{color:var(--muted);font-size:12px;margin-left:4px;white-space:nowrap}
.bar{display:flex;align-items:center;gap:6px;font-size:12px;margin:2px 0}.bar .lbl{width:128px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--muted)}
.bar .track{flex:1;height:8px;background:#F3F2F1;border-radius:4px;overflow:hidden}.bar .fill{height:100%}.bar .pct{width:42px;text-align:right;color:var(--muted)}
.badge{display:inline-block;font-size:11px;font-weight:600;padding:1px 7px;border-radius:10px;margin-left:6px}
.auto{background:#DFF6DD;color:var(--ok)}.review{background:#FFF4CE;color:var(--warn)}
.tick{color:var(--ok);font-weight:700}.cross{color:#A4262C;font-weight:700}
.ph{color:var(--muted);font-size:13px}.stats{font-size:12px;color:var(--muted);margin-top:3px;font-weight:400}.stats.err{color:#A4262C}
pre{background:#F3F2F1;border-radius:6px;padding:10px;overflow:auto;max-height:340px;font-size:12px;margin:8px 0 0;white-space:pre-wrap;overflow-wrap:anywhere}
.endpoints td{font-size:12px}.endpoints code{font-size:12px;word-break:break-all}
h2{font-size:16px;margin:0 0 8px}.section{margin-top:18px}
.summary{display:flex;gap:16px;flex-wrap:wrap;margin-bottom:10px}.pill{border-radius:6px;padding:8px 12px;background:#F3F2F1;font-size:13px}
</style></head>
<body>
<header><h1 id="title">Patient safety event classification: decision models side by side</h1>
<p id="subtitle">Same event, same questions, same request shape. Microsoft-Decision-1.1 vs OpenJev (Qwen-based) vs Jev.</p></header>
<main>
<section class="card">
  <label for="sample">Sample event (synthetic, no patient data)</label>
  <select id="sample"></select>
  <div class="row"><div><label for="unit">Unit</label><input id="unit" type="text"></div>
  <div><label for="reporter">Reporter role</label><input id="reporter" type="text"></div></div>
  <label for="narrative">Event narrative</label>
  <textarea id="narrative" placeholder="Type or paste a de-identified event report"></textarea>
  <div id="models"><label>Models</label><div id="providers"></div></div>
  <label class="check"><input id="shuffle" type="checkbox"><span>Shuffle option order <small>(a stable model gives the same answer)</small></span></label>
  <button id="run">Classify with every model</button>
  <div id="status" class="small muted" style="margin-top:8px"></div>
  <div class="slider"><label for="thr">Auto-route when confidence is at least <span id="thrv"></span></label>
  <input id="thr" type="range" min="0.50" max="0.99" step="0.01" value="0.80">
  <div class="small muted">Below the threshold the decision goes to a human reviewer. Calibrated probabilities make this threshold trustworthy.</div></div>
</section>
<section>
  <div class="card"><div id="summary" class="summary"></div><div id="results"><p class="ph">Pick a sample and select <b id="runname">Classify with every model</b>.</p></div></div>
  <div class="card section"><h2>Same request, different endpoint</h2>
  <p id="reqnote" class="small muted">Every model receives the identical body below. Moving off a Qwen-based model is a change of URL, model name and authentication; the questions and answer shape stay the same, so recheck confidence thresholds after the switch.</p>
  <div id="endpoints"></div><pre id="body" class="small">Run a classification to see the request body.</pre></div>
</section>
</main>
<script>
const COLORS={msdecision:"#0078D4",openjev:"#D83B01",jev:"#8764B8"};
const SHORT={msdecision:"Microsoft-Decision-1.1",openjev:"OpenJev",jev:"Jev"};
let META=null,LAST=null,LOADED=null;
const $=id=>document.getElementById(id);
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const pct=v=>v==null?"–":(v*100).toFixed(1)+"%";
function label(qid,key){const q=META.questions[qid];if(q.type==="score")return key+" "+q.options[+key];if(q.type==="noul")return key==="true"?"Yes":"No";return key;}
const lab=(qid,key)=>esc(label(qid,key)).replace(/_/g,"_<wbr>");
async function init(){
  const r=await fetch("/api/meta");META=await r.json();
  const solo=META.providers.length===1?META.providers[0]:null;
  const names=META.providers.map(p=>(SHORT[p.key]||p.label)+(p.key==="openjev"?" (Qwen-based)":""));
  $("subtitle").textContent="Same event, same questions, same request shape. "+names.join(" vs ")+".";
  if(solo){const name=SHORT[solo.key]||solo.label;
    document.title=name+": patient safety event classification";
    $("title").textContent="Patient safety event classification with "+name;
    if(solo.key==="msdecision"){
      $("subtitle").textContent="Generally available in Microsoft Foundry. Same request OpenJev uses today; one answer per question, each with a calibrated confidence.";
      $("reqnote").textContent="This is the exact request body. OpenJev uses the same System One request shape, so moving off a Qwen-based model is a change of URL, model name and authentication; the questions and answer shape stay the same, so recheck confidence thresholds after the switch.";}
    $("models").style.display="none";$("run").textContent="Classify";$("runname").textContent="Classify";}
  $("sample").innerHTML='<option value="">Custom event</option>'+META.samples.map(s=>`<option value="${esc(s.id)}">${esc(s.id)} · ${esc(s.unit)} · ${esc((s.tags||[]).slice(0,2).join(", "))}</option>`).join("");
  $("providers").innerHTML=META.providers.map(p=>`<label class="check"><input type="checkbox" value="${esc(p.key)}" ${p.configured?"checked":"disabled"}>
    <span style="color:${COLORS[p.key]||"#000"};font-weight:600">${esc(SHORT[p.key]||p.label)}</span>${p.configured?"":` <small>not configured: ${esc(p.missing)}</small>`}</label>`).join("");
  $("sample").onchange=pick;$("thr").oninput=()=>{$("thrv").textContent=(+$("thr").value).toFixed(2);if(LAST)render();};
  $("thrv").textContent=(+$("thr").value).toFixed(2);$("run").onclick=run;
  $("sample").value=META.samples.length?META.samples[0].id:"";pick();
  const h=decodeURIComponent(location.hash.slice(1));
  if(h&&META.samples.some(s=>s.id===h)){$("sample").value=h;pick();run();}
}
function pick(){const s=META.samples.find(x=>x.id===$("sample").value);LOADED=s||null;
  $("unit").value=s?s.unit||"":"";$("reporter").value=s?s.reporter||"":"";$("narrative").value=s?s.narrative:"";}
function goldFor(){const s=LOADED;if(!s)return null;
  if(s.narrative!==$("narrative").value||(s.unit||"")!==$("unit").value||(s.reporter||"")!==$("reporter").value)return null;return s.gold;}
async function run(){
  const checked=[...document.querySelectorAll("#providers input:checked")].map(i=>i.value);
  if(!checked.length){$("status").textContent="Select at least one configured model.";return;}
  const providers=META.providers.filter(p=>checked.includes(p.key)||!p.configured).map(p=>p.key);
  $("run").disabled=true;
  $("status").textContent=checked.length===1?"Calling "+(SHORT[checked[0]]||checked[0])+"…":"Calling "+checked.length+" models in parallel…";
  try{const r=await fetch("/api/decide",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({unit:$("unit").value,reporter:$("reporter").value,narrative:$("narrative").value,shuffle:$("shuffle").checked,providers})});
    const data=await r.json();if(!r.ok)throw new Error(data.error||r.statusText);
    LAST={data,gold:goldFor(),providers};render();$("status").textContent="Done.";
  }catch(e){$("status").innerHTML='<span class="err">'+esc(e.message)+'</span>';}
  finally{$("run").disabled=false;}
}
function bars(qid,ans,color){
  const q=META.questions[qid];if(!ans.probs)return"";
  let items=Object.entries(ans.probs);
  if(q.type==="choice")items=items.sort((a,b)=>b[1]-a[1]).slice(0,4);
  return items.map(([k,v])=>`<div class="bar"><span class="lbl" title="${esc(label(qid,k))}">${esc(label(qid,k))}</span><span class="track"><span class="fill" style="display:block;width:${(v*100).toFixed(1)}%;background:${color}"></span></span><span class="pct">${(v*100).toFixed(0)}%</span></div>`).join("");
}
function render(){
  const {data,gold,providers}=LAST;const thr=+$("thr").value;const res=data.results;
  const keys=providers.filter(k=>res[k]);
  const head=keys.map(k=>{const r=res[k];const stats=r.ok?`${Math.round(r.latency_ms)} ms · ${r.usage.input_tokens??"?"} in / ${r.usage.output_tokens??"?"} out tokens${r.cost_usd!=null?" · $"+r.cost_usd.toFixed(6):""}`:(r.error||"request failed");
    return `<th style="color:${COLORS[k]||"#000"}">${esc(SHORT[k]||k)}<div class="stats${r.ok||!r.configured?"":" err"}">${esc(stats)}</div></th>`;}).join("");
  const tally={};keys.forEach(k=>tally[k]={auto:0,review:0,right:0,graded:0});
  const rows=Object.keys(META.questions).map(qid=>{
    const g=gold?gold[qid]:null;const q=META.questions[qid];
    const cells=keys.map(k=>{const r=res[k];
      if(!r.ok)return `<td class="ph">—</td>`;
      const a=r.answers[qid];if(!a)return `<td class="ph">no answer</td>`;
      const auto=a.conf!=null&&a.conf>=thr;tally[k][auto?"auto":"review"]++;
      let mark="";if(g!=null){const right=String(a.pred)===String(g);tally[k].graded++;if(right)tally[k].right++;mark=right?' <span class="tick">✓</span>':' <span class="cross">✗</span>';}
      const extra=q.type==="score"&&a.expected!=null?`<div class="small muted">expected level ${a.expected.toFixed(2)}</div>`:"";
      return `<td><span class="ans">${lab(qid,String(a.pred))}</span><span class="conf">${pct(a.conf)}</span><span class="badge ${auto?"auto":"review"}">${auto?"Auto-route":"Human review"}</span>${mark}${extra}${bars(qid,a,COLORS[k]||"#444")}</td>`;}).join("");
    const gl=g!=null?`<div class="gold">Reference label: <b>${lab(qid,String(g))}</b></div>`:"";
    return `<tr><td><div class="qname">${esc(qid)}</div><div class="small muted">${esc(q.type)}</div>${gl}</td>${cells}</tr>`;}).join("");
  $("results").innerHTML=`<table class="fixed"><tr><th style="width:190px">Question</th>${head}</tr>${rows}</table>`+
    (data.option_order&&Object.keys(data.option_order).length?`<p class="small muted">Option order was shuffled for this request: ${esc(Object.entries(data.option_order).map(([q,o])=>q+": "+o.join(", ")).join(" | "))}</p>`:"");
  $("summary").innerHTML=keys.filter(k=>res[k].ok).map(k=>{const t=tally[k];
    return `<div class="pill"><b style="color:${COLORS[k]}">${esc(SHORT[k]||k)}</b> · auto-routed ${t.auto}/${t.auto+t.review} at ≥ ${thr.toFixed(2)}${t.graded?` · ${t.right}/${t.graded} match the reference`:""}</div>`;}).join("");
  $("endpoints").innerHTML=`<table class="endpoints"><tr><th>Model</th><th>POST to</th><th>model field</th><th>Auth</th></tr>`+
    keys.filter(k=>res[k].configured).map(k=>{const r=res[k];return `<tr><td style="color:${COLORS[k]};font-weight:600">${esc(SHORT[k]||k)}</td><td><code>${esc(r.endpoint)}</code></td><td><code>${esc(r.model_sent)}</code></td><td>${esc(r.auth)}</td></tr>`;}).join("")+`</table>`;
  $("body").textContent=JSON.stringify(data.request,null,2);
}
init().catch(e=>{$("results").innerHTML='<p class="err">'+esc(e.message)+'</p>';});
</script></body></html>
"""


class LocalServer(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR lets a second process bind the same port, so a stale copy could answer requests.
    allow_reuse_address = os.name != "nt"
    allow_reuse_port = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Live decision model demo, one model or side by side (local only).")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--show-missing", action="store_true",
                        help="also list models that have no endpoint yet (greyed out); hidden by default")
    args = parser.parse_args(argv)
    demo = Demo(show_missing=args.show_missing)
    configured = [p.label for p in demo.providers.values() if p.configured]
    hidden = [p.label for p in demo.providers.values() if not p.configured and not args.show_missing]
    if not configured:
        print("No provider is configured. Copy .env.example to .env and fill in at least one provider.", file=sys.stderr)
        return 2
    try:
        server = LocalServer(("127.0.0.1", args.port), make_handler(demo, args.port))
    except OSError as exc:
        print(f"Cannot listen on 127.0.0.1:{args.port} ({exc.strerror or exc}). "
              "Close the other copy of the app or pass --port.", file=sys.stderr)
        return 1
    print(f"Configured: {', '.join(configured)}", flush=True)
    if hidden:
        print(f"Hidden until configured: {', '.join(hidden)} (pass --show-missing to list them)", flush=True)
    print(f"Open http://127.0.0.1:{args.port}  (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
