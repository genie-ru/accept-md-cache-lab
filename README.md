# accept-md-cache-lab

English | [日本語](./README.ja.md)

**Reproducible Docker Compose lab testing HTTP cache pitfalls when serving HTML and Markdown from the same URL via `Accept: text/markdown` (Nginx 1.31.11 + Varnish 8.0.0 + Go 1.27.5).**

Companion repository for the full write-up: [同じ URL で LLM に Markdown を返すとキャッシュがどう壊れるか](https://genieru.dev/articles/accept-markdown-cache-vary-pitfalls).

---

## What This Lab Reproduces (5 Experiments)

1. **Exp 1A / 1B — Cache Collision (Poisoning)**:
   - When `Vary: Accept` is omitted by the origin (1A) or ignored by the proxy (`proxy_ignore_headers Vary`, 1B), a single `Accept: text/markdown` request on an empty/expired cache causes subsequent browser-like `Accept: text/html,...` requests to receive `X-Cache-Status: HIT` with `Content-Type: text/markdown; charset=utf-8` for the remaining TTL.
2. **Exp 2 — Cache Fragmentation & Nginx Secondary `Vary` Check Trap**:
   - Sending 10 synthetic `Accept` header variants (8 HTML + 2 Markdown) splits naive `Vary: Accept` into `10/10 MISS` on both Nginx 1.31.11 and Varnish 8.0.0.
   - **Nginx trap (`:8084`)**: Adding `proxy_cache_key "...|$norm_fmt"` and `proxy_set_header Accept $norm_accept_hdr` STILL results in **`10/10 MISS`** when the origin returns `Vary: Accept`, because Nginx's secondary `Vary` check (`ngx_http_file_cache_vary`) compares against the raw incoming `$http_accept` (`r->headers_in`), not `proxy_set_header`.
   - **Fix (`:8087`)**: Adding `proxy_ignore_headers Vary;` collapses origin hits to **`2/10` (80.0% HIT)** while preserving `Vary: Accept` downstream (note: handle `Accept-Encoding` separately when ignoring `Vary`). Varnish 8.0.0 `vcl_recv` (`set req.http.Accept`) achieves **`2/10` (80.0% HIT)** directly.
3. **Exp 3 — Shared `ETag` False `304` & `REVALIDATED` Pollution Extension**:
   - Direct conditional request: reusing a shared `ETag` (`"article-v1"`) across Markdown and HTML triggers a false `304 Not Modified`.
   - Nginx `proxy_cache_revalidate on` (`:8085`, `max-age=1`, `vary=none`): after TTL expiry, a shared `ETag` causes Nginx to mark the poisoned Markdown entry `REVALIDATED` and keep serving Markdown; per-representation `ETag` (`"-md"` / `"-html"`) causes `EXPIRED` (`200 text/html`), stopping the extension.
4. **Exp 4 — URL Separation Control (`/articles/demo` + `/articles/demo.md`)**:
   - Even behind `proxy_ignore_headers Vary` (`:8086`), distinct URLs achieve **`2/10` origin fetches (80.0% HIT)** with zero leaks and zero proxy normalization logic.
5. **Exp 5 — RFC 9110 §12.5.1 `Accept` `q`-Value Parsing Pitfalls**:
   - Compares naive substring matching, Nginx regex `map`, and an RFC 9110 `q`-value parser (`text/html > text/* > */*` + `q=0` rejection) across 6 test cases.

---

## Verified Measurements (`go1.27.5` / `nginx/1.31.11` / `varnish-8.0.0`)

| Experiment / Proxy Mode | Origin Fetches | Cache Result | Notes |
| --- | ---: | --- | --- |
| Exp 1A: Nginx 1.31.11 (`vary=none`) | 1 / 2 | `HIT` (`text/markdown`) | Browser-like HTML request poisoned |
| Exp 1A: Varnish 8.0.0 (`vary=none`) | 1 / 2 | `HIT` (`text/markdown`) | Browser-like HTML request poisoned |
| Exp 1B: Nginx (`proxy_ignore_headers Vary`) | 1 / 2 | `HIT` (`text/markdown`, `Vary: Accept`) | Poisoned despite origin `Vary: Accept` |
| Exp 2: Nginx naive `Vary: Accept` | 10 / 10 | 0 HIT / 10 MISS | 10 distinct cache entries |
| Exp 2: Nginx norm trap (`:8084`) | 10 / 10 | 0 HIT / 10 MISS | Secondary `Vary` check undoes key norm |
| Exp 2: Nginx norm fixed (`:8087`) | **2 / 10** | **8 HIT / 2 MISS (80.0%)** | Downstream `Vary: Accept` preserved |
| Exp 2: Varnish 8.0.0 naive `Vary: Accept` | 10 / 10 | 0 HIT / 10 MISS | 10 distinct cache entries |
| Exp 2: Varnish 8.0.0 VCL norm | **2 / 10** | **8 HIT / 2 MISS (80.0%)** | Downstream `Vary: Accept` preserved |
| Exp 4: URL separation (`:8086`, `Vary` ignored) | **2 / 10** | **8 HIT / 2 MISS (80.0%)** | Zero proxy rules required |

---

## Quick Start

Only Docker + Docker Compose and Python 3 (stdlib only) are required:

```bash
docker compose up -d
# Wait ~2s for origin, nginx, and varnish to start
python3 run_experiments.py
docker compose down
```

## License

MIT
