"""The fleet page's full-size diagram viewer (#1338), run under Node against a small DOM stub.

``openViewer`` (``lib/fleet/fleet_page_assets.py``) clones an inlined diagram into a dialog over
the page. The stub below is just enough DOM for it: elements with attributes, children, listeners
and a selector matcher for the compound selectors the viewer uses. A browser run checks the same
behaviour by hand; this keeps it from regressing in CI.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from typing import Any

import pytest

import fleet_page_fixture as fx
from test_fleet_page import _parts

NODE = shutil.which("node")

STUB = r"""
function El(tag, doc) {
  this.localName = tag; this.doc = doc; this.attrs = {}; this.children = []; this.parentNode = null;
  this.listeners = {}; this.style = {}; this.dataset = {}; this._text = "";
}
El.prototype.setAttribute = function (k, v) { this.attrs[k] = String(v); if (k.indexOf("data-") === 0) { this.dataset[k.slice(5)] = String(v); } };
El.prototype.getAttribute = function (k) { return k in this.attrs ? this.attrs[k] : null; };
El.prototype.hasAttribute = function (k) { return k in this.attrs; };
El.prototype.removeAttribute = function (k) { delete this.attrs[k]; };
Object.defineProperty(El.prototype, "className", {get: function () { return this.attrs["class"] || ""; },
  set: function (v) { this.attrs["class"] = v; }});
Object.defineProperty(El.prototype, "tabIndex", {get: function () { return Number(this.attrs.tabindex); },
  set: function (v) { this.attrs.tabindex = String(v); }});
Object.defineProperty(El.prototype, "type", {get: function () { return this.attrs.type; },
  set: function (v) { this.attrs.type = v; }});
Object.defineProperty(El.prototype, "textContent", {
  get: function () { return this._text + this.children.map(function (c) { return c.textContent; }).join(""); },
  set: function (v) { this._text = v; this.children = []; }});
El.prototype.appendChild = function (c) { if (c.parentNode) { c.remove(); } c.parentNode = this; this.children.push(c); return c; };
El.prototype.remove = function () {
  var p = this.parentNode; if (p) { p.children.splice(p.children.indexOf(this), 1); this.parentNode = null; }
};
El.prototype.addEventListener = function (t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); };
El.prototype.removeEventListener = function (t, f) { var l = this.listeners[t] || []; if (l.indexOf(f) >= 0) { l.splice(l.indexOf(f), 1); } };
El.prototype.dispatch = function (t, ev) {
  ev.target = ev.target || this; ev.preventDefault = function () { ev.prevented = true; };
  (this.listeners[t] || []).slice().forEach(function (f) { f(ev); });
  return ev;
};
El.prototype.focus = function () { this.doc.activeElement = this; };
El.prototype.cloneNode = function (deep) {
  var c = new El(this.localName, this.doc), self = this;
  Object.keys(this.attrs).forEach(function (k) { c.setAttribute(k, self.attrs[k]); });
  c._text = this._text;
  if (deep) { this.children.forEach(function (k) { c.appendChild(k.cloneNode(true)); }); }
  return c;
};
El.prototype.all = function () {
  var out = []; this.children.forEach(function (c) { out.push(c); out.push.apply(out, c.all()); }); return out;
};
function simple(el, part) {
  var m = part.match(/^([a-z]*)((?:\.[\w-]+)*)((?:\[[^\]]+\])*)$/);
  if (m[1] && el.localName !== m[1]) { return false; }
  var classes = m[2].split(".").filter(Boolean), own = el.className.split(" ");
  if (classes.some(function (c) { return own.indexOf(c) < 0; })) { return false; }
  return (m[3].match(/\[[^\]]+\]/g) || []).every(function (a) {
    var kv = a.slice(1, -1).split("="); return kv.length === 1 ? el.hasAttribute(kv[0]) : el.getAttribute(kv[0]) === kv[1].replace(/"/g, "");
  });
}
function matches(el, sel, root) {
  var parts = sel.trim().split(/\s+/);
  if (!simple(el, parts.pop())) { return false; }
  for (var p = el.parentNode; parts.length && p && p !== root.parentNode; p = p.parentNode) {
    if (simple(p, parts[parts.length - 1])) { parts.pop(); }
  }
  return parts.length === 0;
}
El.prototype.querySelectorAll = function (sel) {
  var root = this;
  return this.all().filter(function (el) { return sel.split(",").some(function (s) { return matches(el, s, root); }); });
};
El.prototype.querySelector = function (sel) { return this.querySelectorAll(sel)[0] || null; };
El.prototype.closest = function (sel) {
  for (var el = this; el; el = el.parentNode) { if (el.localName && simple(el, sel)) { return el; } }
  return null;
};
function make(doc, tag, attrs, kids) {
  var el = new El(tag, doc);
  Object.keys(attrs || {}).forEach(function (k) { el.setAttribute(k, attrs[k]); });
  (kids || []).forEach(function (k) { typeof k === "string" ? (el._text += k) : el.appendChild(k); });
  return el;
}
"""

RUN = r"""
const vm = require("node:vm"); const fs = require("node:fs");
const input = JSON.parse(fs.readFileSync(0, "utf8")); const ctx = {}; vm.createContext(ctx);
vm.runInContext(input.script, ctx);
vm.runInContext(STUB, ctx);
const out = vm.runInContext(`(function () {
  var doc = new El("#document", null); doc.doc = doc; doc.activeElement = null;
  doc.body = make(doc, "body"); doc.appendChild(doc.body);
  doc.createElement = function (t) { return new El(t, doc); };
  var hides = 0;
  window = {document: doc, DiagramTooltip: {hide: function () { hides++; }}};
  var svg = make(doc, "svg", {"class": "fleet-x", ${input.width}viewBox: "0 0 900 400"}, [
    make(doc, "defs", {}, [make(doc, "pattern", {id: "fleet-x-hatch"})]),
    make(doc, "a", {href: "https://example.com/doc"}, [make(doc, "rect", {id: "fleet-x-cell", fill: "url(#fleet-x-hatch)"})])]);
  var view = make(doc, "button", {type: "button", "class": "link", "data-act": "view", "data-pic": "0"}, ["View full size"]);
  var app = make(doc, "div", {id: "app"}, [make(doc, "figure", {}, [
    make(doc, "figcaption", {}, [make(doc, "strong", {}, ["Heatmap"])]), make(doc, "div", {"class": "diagram"}, [svg]),
    make(doc, "div", {"class": "actions"}, [view])])]);
  doc.body.appendChild(app);
  doc.body.style.overflow = "auto";
  FleetView.openViewer(app, view);
  var shade = doc.body.querySelector(".viewer"), box = shade.querySelector(".box");
  var copy = box.querySelector(".diagram svg");
  var r = {open: !!shade, role: box.getAttribute("role"), modal: box.getAttribute("aria-modal"),
    label: box.getAttribute("aria-label"), focus: doc.activeElement.textContent, overflow: doc.body.style.overflow,
    cloneIds: copy.querySelectorAll("[id]").length, pageIds: doc.body.querySelectorAll("[id]").length,
    origIds: svg.querySelectorAll("[id]").length, width: copy.getAttribute("width"), height: copy.getAttribute("height"),
    hides: hides};
  var link = box.querySelector("a[href]"), body = box.querySelector(".diagram");
  var order = [];
  for (var i = 0; i < 4; i++) {
    var before = doc.activeElement, ev = doc.dispatch("keydown", {key: "Tab", shiftKey: false});
    if (!ev.prevented) { var f = box.querySelectorAll("button, [tabindex], a[href]"); f[f.indexOf(before) + 1].focus(); }
    order.push(doc.activeElement === link ? "link" : doc.activeElement === body ? "box" : doc.activeElement.textContent);
  }
  r.tab = order;
  doc.activeElement.textContent === "Close" || box.querySelector("button").focus();
  var back = doc.dispatch("keydown", {key: "Tab", shiftKey: true});
  r.shiftFromFirst = doc.activeElement === link && back.prevented;
  shade.dispatch("click", {target: box});
  r.insideKeepsOpen = !!doc.body.querySelector(".viewer");
  doc.dispatch("keydown", {key: "Escape"});
  r.closed = !doc.body.querySelector(".viewer");
  r.restored = doc.body.style.overflow;
  r.refocused = doc.activeElement === view;
  r.listeners = (doc.listeners.keydown || []).length;
  FleetView.openViewer(app, view);
  doc.body.querySelector(".viewer").dispatch("click", {});
  r.outsideCloses = !doc.body.querySelector(".viewer");
  FleetView.openViewer(app, view);
  doc.body.querySelector(".viewer .head button").dispatch("click", {});
  r.closeCloses = !doc.body.querySelector(".viewer");
  return JSON.stringify(r);
})()`.replace("${input.width}", input.width), ctx);
process.stdout.write(out);
"""


def _viewer(width: str) -> dict[str, Any]:
    if NODE is None:
        pytest.skip("node is not on PATH")
    script, _ = _parts(fx.goldens()["expected-full.html"])
    runner = RUN.replace("vm.runInContext(STUB, ctx);", f"vm.runInContext({json.dumps(STUB)}, ctx);")
    done = subprocess.run([NODE, "-e", runner], input=json.dumps({"script": script, "width": width}),
                          capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
    out: dict[str, Any] = json.loads(done.stdout)
    return out


def test_the_viewer_opens_a_modal_dialog_with_a_clone_that_keeps_the_page_ids_unique() -> None:
    r = _viewer('width: "900", height: "400", ')
    assert r["open"] and r["role"] == "dialog" and r["modal"] == "true" and r["label"] == "Heatmap, full size"
    assert r["focus"] == "Close" and r["overflow"] == "hidden" and r["hides"] >= 1
    assert r["cloneIds"] == 0 and r["origIds"] == 2 and r["pageIds"] == 3  # the originals and #app
    assert (r["width"], r["height"]) == ("900", "400")


def test_tab_reaches_a_link_in_the_diagram_and_wraps_inside_the_dialog() -> None:
    r = _viewer('width: "900", height: "400", ')
    assert r["tab"] == ["box", "link", "Close", "box"] and r["shiftFromFirst"]


def test_escape_close_and_a_click_outside_close_it_and_restore_the_page() -> None:
    r = _viewer('width: "900", height: "400", ')
    assert r["insideKeepsOpen"] and r["closed"] and r["outsideCloses"] and r["closeCloses"]
    assert r["restored"] == "auto" and r["refocused"] and r["listeners"] == 0


def test_a_diagram_with_only_a_viewbox_opens_at_the_viewbox_size() -> None:
    r = _viewer("")
    assert (r["width"], r["height"]) == ("900", "400")
