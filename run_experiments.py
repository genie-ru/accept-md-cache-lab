#!/usr/bin/env python3
import http.client
import json
import time

CLIENTS = [
    ("Browser (standard HTML+AVIF/WebP)", "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8"),
    ("Browser (+extra image token)", "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,image/jxl,*/*;q=0.8"),
    ("Browser (spaces after comma)", "text/html, application/xhtml+xml, application/xml;q=0.9, image/avif, image/webp, image/apng, */*;q=0.8"),
    ("Browser (minimal HTML+XML)", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"),
    ("Browser (+PNG/SVG image list)", "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/png,image/svg+xml,*/*;q=0.8"),
    ("Browser (+signed-exchange)", "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7"),
    ("CLI (wildcard */*)", "*/*"),
    ("HTTP client (no Accept)", ""),
    ("AI Agent A", "text/markdown, text/html;q=0.9, */*;q=0.8"),
    ("AI Agent B", "text/markdown;q=1.0, text/plain;q=0.8, */*;q=0.5"),
]

def req(port, path, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request("GET", path, headers=headers or {})
    resp = conn.getresponse()
    body = resp.read().decode("utf-8", errors="replace")
    hdrs = {k.lower(): v for k, v in resp.getheaders()}
    conn.close()
    return {
        "status": resp.status,
        "content_type": hdrs.get("content-type", ""),
        "cache": hdrs.get("x-cache-status", ""),
        "vary": hdrs.get("vary", ""),
        "etag": hdrs.get("etag", ""),
        "origin_fmt": hdrs.get("x-origin-format", ""),
        "body_len": len(body),
    }

def http_get_body(port, path):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request("GET", path)
    resp = conn.getresponse()
    b = resp.read().decode("utf-8")
    conn.close()
    return b

def reset_origin():
    req(18000, "/_reset")

# Exp 1A: Vary omitted
for name, port in [("nginx", 18081), ("varnish", 18091)]:
    reset_origin()
    p = f"/articles/demo?vary=none&case=1a_{name}"
    r1 = req(port, p, {"Accept": "text/markdown, text/html;q=0.9"})
    r2 = req(port, p, {"Accept": CLIENTS[0][1]})
    print(f"[1A {name:7s}] agent={r1['cache']}({r1['content_type']}) -> browser={r2['cache']}({r2['content_type']})")

# Exp 1B: Origin sends Vary: Accept, proxy ignores Vary
reset_origin()
p = "/articles/demo?vary=accept&case=1b"
r1 = req(18082, p, {"Accept": "text/markdown, text/html;q=0.9"})
r2 = req(18082, p, {"Accept": CLIENTS[0][1]})
print(f"[1B nginx-ign] agent={r1['cache']}({r1['content_type']}, vary={r1['vary']}) -> browser={r2['cache']}({r2['content_type']}, vary={r2['vary']})")

# Exp 2: Fragmentation vs Edge Normalization
configs = [
    ("nginx_naive_vary",   18083, "/articles/demo?vary=accept&case=2a_ng", {}),
    ("nginx_norm_trap",    18084, "/articles/demo?vary=accept&case=2b_ng_trap", {}),
    ("nginx_norm_fixed",   18087, "/articles/demo?vary=accept&case=2c_ng_fix", {}),
    ("varnish_naive_vary", 18091, "/articles/demo?vary=accept&case=2a_vn", {}),
    ("varnish_vcl_norm",   18091, "/articles/demo?vary=accept&case=2b_vn", {"X-Edge-Normalize": "1"}),
]
for label, port, path, extra in configs:
    reset_origin()
    hits = misses = leaks = 0
    vary_out = ""
    for _, accept in CLIENTS:
        h = dict(extra)
        if accept:
            h["Accept"] = accept
        r = req(port, path, h)
        vary_out = r["vary"]
        if ("text/markdown" in accept) != ("text/markdown" in r["content_type"]):
            leaks += 1
        hits += (r["cache"] == "HIT")
        misses += (r["cache"] != "HIT")
    st = json.loads(http_get_body(18000, "/_stats"))
    print(f"[2 {label:18s}] origin={st['demo']:2d}/10 hits={hits} misses={misses} ({hits*10:.1f}%) leaks={leaks} vary={vary_out!r}")

# Exp 3: Shared vs Per-Rep ETag
for mode in ["shared", "per-rep"]:
    p = f"/articles/demo?vary=accept&etag={mode}&case=3_{mode}"
    r_md = req(18000, p, {"Accept": "text/markdown"})
    r_html = req(18000, p, {"Accept": "text/html", "If-None-Match": r_md["etag"]})
    print(f"[3A direct {mode:7s}] md_etag={r_md['etag']} -> html+INM status={r_html['status']} ct={r_html['content_type']!r}")

for vary_q in ["none", "accept"]:
    for mode in ["shared", "per-rep"]:
        p = f"/articles/demo?vary={vary_q}&etag={mode}&max_age=1&case=3ng_{vary_q}_{mode}"
        r1 = req(18085, p, {"Accept": "text/markdown"})
        time.sleep(2.2)
        r2 = req(18085, p, {"Accept": "text/html"})
        print(f"[3B reval vary={vary_q:6s} etag={mode:7s}] r1={r1['cache']}({r1['content_type']}) -> r2={r2['cache']}({r2['content_type']})")

# Exp 4: URL Separation control
reset_origin()
hits = misses = leaks = 0
for _, accept in CLIENTS:
    want_md = "text/markdown" in accept
    path = "/articles/demo.md" if want_md else "/articles/demo?vary=accept&case=4_sep"
    r = req(18086, path, {"Accept": accept} if accept else {})
    leaks += (want_md != ("text/markdown" in r["content_type"]))
    hits += (r["cache"] == "HIT")
    misses += (r["cache"] != "HIT")
st = json.loads(http_get_body(18000, "/_stats"))
print(f"[4 url-sep Vary-ign] origin={st['total']}/10 hits={hits} misses={misses} ({hits*10:.1f}%) leaks={leaks}")

# Exp 5: Accept q-value parsing
for desc, hdr, exp in [
    ("q=0 reject", "text/html, text/markdown;q=0", "html"),
    ("HTML > MD", "text/html;q=1.0, text/markdown;q=0.5", "html"),
    ("*/* > MD", "text/markdown;q=0.5, */*;q=1.0", "html"),
    ("MD > HTML", "text/markdown;q=0.9, text/html;q=0.8", "markdown"),
    ("Implicit q=1 MD", "text/markdown, text/html;q=0.9", "markdown"),
    ("Wildcard", "*/*", "html"),
]:
    rn = req(18000, "/articles/demo?parse=naive", {"Accept": hdr})
    rr = req(18000, "/articles/demo?parse=rfc", {"Accept": hdr})
    rm = req(18084, f"/articles/demo?parse=rfc&case=5_{abs(hash(desc))%10000}", {"Accept": hdr})
    print(f"[5 {desc:16s}] exp={exp:8s} naive={rn['origin_fmt']:8s} map={rm['origin_fmt']:8s} rfc={rr['origin_fmt']:8s}")
