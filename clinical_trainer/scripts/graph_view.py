"""Interactive view of the knowledge graph: one HTML file that opens in any browser, offline.

    python -m scripts.graph_view                          # data/knowledge_graph_llm.json -> data/graph_view.html
    python -m scripts.graph_view --graph data/knowledge_graph.json --out case_graph.html

In the page: pick a lecture (or all), search a concept, filter by relation, show only expert-approved triples, and
click a concept to list its triples with lecture pages and how many chunks state them. Colours = concept type.
Uses vis-network (Apache-2.0 / MIT), copied into scripts/vendor so the page needs no internet.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.config import ROOT, settings

VENDOR = Path(__file__).parent / "vendor" / "vis-network.min.js"


def graph_data(path: Path) -> dict:
    raw = json.loads(path.read_text(encoding="utf-8"))
    nodes, keep = [], set()
    for n in raw["nodes"]:
        if n["type"] in ("chunk", "context"):
            continue
        p = n.get("props") or {}
        keep.add(n["id"])
        nodes.append({"id": n["id"], "n": n["name"], "t": n["type"], "s": n.get("synonyms") or [],
                      "l": p.get("lectures") or ([p["lecture"]] if p.get("lecture") else []),
                      "p": (p.get("pages") or [])[:6], "c": p.get("community")})
    edges = []
    for e in raw["edges"]:
        if e["type"] in ("MENTIONS", "HAS_CONTEXT") or e["source"] not in keep or e["target"] not in keep:
            continue
        p = e.get("props") or {}
        edges.append({"f": e["source"], "to": e["target"], "r": e["type"], "k": p.get("support", 1),
                      "l": p.get("lectures") or ([p["lecture"]] if p.get("lecture") else []),
                      "a": e.get("reviewed_by") or "", "w": p.get("weight") or ""})
    lectures = sorted({x for n in nodes for x in n["l"]})
    return {"nodes": nodes, "edges": edges, "lectures": lectures, "version": raw.get("version", "")}


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Knowledge graph · AI Clinical Exam Trainer</title>
<meta name="claude:search" content="Interactive network map of a medical knowledge graph extracted from cardiology lectures. Pick a lecture, search a concept, and click a node to see its subject-relation-object triples with lecture pages and review status. Coloured dots by concept type with arrows for relations, like a force-directed concept map.">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--ink:#1f2933;--muted:#616e7c;--line:#d9e2ec;--bg:#f7f9fb;--accent:#0b7285}
*{box-sizing:border-box}body{margin:0;font:14px/1.45 system-ui,Segoe UI,Arial,sans-serif;color:var(--ink);background:var(--bg);display:flex;height:100vh}
#side{width:340px;min-width:340px;border-right:1px solid var(--line);background:#fff;display:flex;flex-direction:column}
#controls{padding:14px 16px;border-bottom:1px solid var(--line)}
h1{font-size:16px;margin:0 0 2px}.sub{color:var(--muted);font-size:12px;margin:0 0 12px}
label{display:block;font-size:12px;font-weight:600;color:var(--muted);margin:10px 0 4px}
select,input[type=search]{width:100%;padding:7px 8px;border:1px solid var(--line);border-radius:6px;font:inherit}
.row{display:flex;gap:8px;align-items:center;margin-top:8px;font-size:13px}
#legend{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
.chip{display:inline-flex;align-items:center;gap:5px;font-size:12px;padding:2px 8px;border:1px solid var(--line);border-radius:999px;cursor:pointer;user-select:none}
.chip i{width:10px;height:10px;border-radius:50%;display:inline-block}.chip.off{opacity:.35}
#stats{font-size:12px;color:var(--muted);margin-top:10px}
#detail{padding:14px 16px;overflow:auto;flex:1}
#detail h2{font-size:15px;margin:0 0 4px}#detail .meta{font-size:12px;color:var(--muted);margin-bottom:10px}
table{width:100%;border-collapse:collapse;font-size:12.5px}td{padding:5px 4px;border-top:1px solid var(--line);vertical-align:top}
.rel{color:var(--accent);font-weight:600}a.go{color:inherit;cursor:pointer;text-decoration:underline dotted}
.ok{color:#2b8a3e;font-weight:600}.pend{color:var(--muted)}
#net{flex:1;position:relative}#busy{position:fixed;top:12px;left:356px;background:#fff;border:1px solid var(--line);padding:6px 10px;border-radius:6px;font-size:12px;display:none}
.empty{color:var(--muted)}
</style></head><body>
<div id="side">
 <div id="controls">
  <h1>Knowledge graph</h1>
  <p class="sub">Triples the LLM extracted from the lectures (option C). <span id="ver"></span></p>
  <label for="lec">Lecture</label><select id="lec"></select>
  <label for="q">Find a concept</label><input id="q" type="search" placeholder="e.g. tamponade, aspirin, ST elevation" list="names">
  <datalist id="names"></datalist>
  <label for="rel">Relation</label><select id="rel"><option value="">All relations</option></select>
  <div class="row"><input type="checkbox" id="appr"><label for="appr" style="margin:0;font-weight:400;color:inherit">Only expert-approved triples</label></div>
  <div class="row"><label for="sup" style="margin:0">Stated in at least</label><select id="sup"><option>1</option><option>2</option><option>3</option></select><span>chunk(s)</span></div>
  <div id="legend"></div>
  <div id="stats"></div>
 </div>
 <div id="detail"><p class="empty">Click a concept to see its triples, lecture pages and review status.</p></div>
</div>
<div id="net"></div><div id="busy">Laying out the graph…</div>
<script>__VIS__</script>
<script>
const G = __DATA__;
const COLORS = {disease:"#c92a2a", finding:"#1971c2", investigation:"#7048e8", action:"#2b8a3e", complication:"#e67700",
                result:"#0b7285", image:"#495057", lecture:"#868e96"};
const LABEL = {disease:"Disease", finding:"Finding", investigation:"Investigation", action:"Treatment", complication:"Complication",
               result:"Result", image:"Image", lecture:"Lecture"};
const byId = new Map(G.nodes.map(n => [n.id, n]));
const typesOn = new Set(Object.keys(COLORS));
const $ = s => document.querySelector(s);
$("#ver").textContent = G.nodes.length + " concepts, " + G.edges.length + " triples.";
const lec = $("#lec");
lec.innerHTML = G.lectures.map(l => `<option>${l}</option>`).join("") + `<option value="*">All lectures (slow)</option>`;
if (G.lectures.includes("IHD")) lec.value = "IHD";
const rels = [...new Set(G.edges.map(e => e.r))].sort();
$("#rel").innerHTML += rels.map(r => `<option>${r}</option>`).join("");
$("#legend").innerHTML = Object.keys(COLORS).filter(t => G.nodes.some(n => n.t === t))
  .map(t => `<span class="chip" data-t="${t}"><i style="background:${COLORS[t]}"></i>${LABEL[t]}</span>`).join("");
document.querySelectorAll(".chip").forEach(c => c.onclick = () => {
  const t = c.dataset.t; typesOn.has(t) ? typesOn.delete(t) : typesOn.add(t); c.classList.toggle("off"); draw(); });

let net = null, shown = new Set();
function visible() {
  const L = lec.value, R = $("#rel").value, A = $("#appr").checked, K = +$("#sup").value;
  const es = G.edges.filter(e => (L === "*" || e.l.includes(L)) && (!R || e.r === R) && (!A || e.a) && e.k >= K
                          && typesOn.has(byId.get(e.f).t) && typesOn.has(byId.get(e.to).t));
  const ids = new Set(); es.forEach(e => { ids.add(e.f); ids.add(e.to); });
  return {es, ns: [...ids].map(id => byId.get(id))};
}
function draw() {
  const {es, ns} = visible();
  shown = new Set(ns.map(n => n.id));
  const deg = new Map(); es.forEach(e => { deg.set(e.f, (deg.get(e.f) || 0) + 1); deg.set(e.to, (deg.get(e.to) || 0) + 1); });
  const nodes = ns.map(n => ({id: n.id, label: n.n, title: `${LABEL[n.t] || n.t}: ${n.n}\n${n.l.join(", ")}`,
    color: {background: COLORS[n.t] || "#868e96", border: "#fff", highlight: {background: "#ffd43b", border: "#333"}},
    value: 1 + (deg.get(n.id) || 0), font: {size: 13, color: "#1f2933", strokeWidth: 3, strokeColor: "#fff"}}));
  const edges = es.map((e, i) => ({id: i, from: e.f, to: e.to, arrows: "to", label: e.r.replace(/_/g, " ").toLowerCase(),
    title: `${byId.get(e.f).n} ${e.r} ${byId.get(e.to).n}\nstated in ${e.k} chunk(s)` + (e.a ? `\napproved by ${e.a}` : "\nnot reviewed"),
    width: Math.min(1 + e.k, 5), dashes: !e.a, color: {color: e.a ? "#2b8a3e" : "#adb5bd", highlight: "#0b7285"},
    font: {size: 9, color: "#868e96", strokeWidth: 0, align: "middle"}}));
  $("#stats").textContent = `${nodes.length} concepts and ${edges.length} triples shown. Dashed grey = not yet approved by the expert.`;
  $("#names").innerHTML = ns.map(n => `<option value="${n.n.replace(/"/g, "&quot;")}">`).join("");
  $("#busy").style.display = "block";
  const data = {nodes: new vis.DataSet(nodes), edges: new vis.DataSet(edges)};
  const opts = {nodes: {shape: "dot", scaling: {min: 6, max: 28}},
    edges: {smooth: {type: "continuous"}, selectionWidth: 2},
    physics: {solver: "forceAtlas2Based", forceAtlas2Based: {gravitationalConstant: -40, springLength: 90},
              stabilization: {iterations: nodes.length > 1200 ? 120 : 300}},
    interaction: {hover: true, tooltipDelay: 120, hideEdgesOnDrag: true}};
  if (net) net.destroy();
  net = new vis.Network($("#net"), data, opts);
  net.once("stabilizationIterationsDone", () => { $("#busy").style.display = "none"; net.setOptions({physics: false}); });
  net.on("click", p => { if (p.nodes.length) detail(p.nodes[0]); });
}
function detail(id) {
  const n = byId.get(id);
  const rows = G.edges.filter(e => e.f === id || e.to === id).sort((a, b) => b.k - a.k).map(e => {
    const out = e.f === id, other = byId.get(out ? e.to : e.f);
    const link = `<a class="go" data-id="${other.id}">${other.n}</a>`, me = `<b>${n.n}</b>`;
    return `<tr><td>${out ? me : link} <span class="rel">${e.r.replace(/_/g, " ").toLowerCase()}</span> ${out ? link : me}
      <div class="pend">${e.l.join(", ")} · ${e.k} chunk(s) · ${e.a ? `<span class="ok">approved (${e.a})</span>` : "not reviewed"}${e.w ? " · " + e.w : ""}</div></td></tr>`;
  }).join("");
  $("#detail").innerHTML = `<h2>${n.n}</h2><div class="meta">${LABEL[n.t] || n.t} · ${n.l.join(", ")}<br>${n.p.join(", ")}` +
    (n.s.length ? `<br>Also called: ${n.s.join(", ")}` : "") + `</div><table>${rows}</table>`;
  document.querySelectorAll("a.go").forEach(a => a.onclick = () => focus(a.dataset.id));
}
function focus(id) {
  if (!shown.has(id)) { lec.value = byId.get(id).l[0] || "*"; draw(); }
  setTimeout(() => { net.selectNodes([id]); net.focus(id, {scale: 1.3, animation: true}); detail(id); }, 50);
}
$("#q").addEventListener("change", e => {
  const v = e.target.value.trim().toLowerCase(); if (!v) return;
  const hit = G.nodes.find(n => n.n.toLowerCase() === v) || G.nodes.find(n => n.n.toLowerCase().includes(v) || n.s.some(s => s.toLowerCase().includes(v)));
  if (hit) focus(hit.id);
});
["#lec", "#rel", "#appr", "#sup"].forEach(s => $(s).addEventListener("change", draw));
draw();
</script></body></html>
"""


def build(graph: Path, out: Path) -> dict:
    data = graph_data(graph)
    html = PAGE.replace("__VIS__", VENDOR.read_text(encoding="utf-8")).replace(
        "__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return {"concepts": len(data["nodes"]), "triples": len(data["edges"]), "lectures": len(data["lectures"])}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--graph", default=str(settings.knowledge_graph_llm))
    ap.add_argument("--out", default=str(ROOT / "data" / "graph_view.html"))
    a = ap.parse_args()
    print(build(Path(a.graph), Path(a.out)), "->", a.out)


if __name__ == "__main__":
    main()
