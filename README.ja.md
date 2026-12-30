# accept-md-cache-lab

[English](./README.md) | 日本語

**同じ URL でブラウザに HTML、LLM に `Accept: text/markdown` で Markdown を返す構成の HTTP キャッシュ事故を Nginx 1.31.11 ＋ Varnish 8.0.0 ＋ Go 1.27.5 で再現・検証する Docker Compose 環境** です。

解説記事：[同じ URL で LLM に Markdown を返すとキャッシュがどう壊れるか](https://genieru.dev/articles/accept-markdown-cache-vary-pitfalls)

---

## 再現できる 5 つの実験

1. **実験 1A / 1B — キャッシュ衝突（汚染）**：
   - オリジンの `Vary: Accept` 漏れ（1A）、またはプロキシ側での `Vary` 無視（`proxy_ignore_headers Vary`、1B）があると、キャッシュが空・期限切れの瞬間に届いた `Accept: text/markdown` 1 リクエストにより、TTL 期間中の後続ブラウザ相当リクエスト（`Accept: text/html,...`）へ `X-Cache-Status: HIT` で `Content-Type: text/markdown` が返る。
2. **実験 2 — キャッシュ分裂 ＆ Nginx 二次 `Vary` 照合の罠**：
   - 合成した 10 種の `Accept`（HTML 8 種＋Markdown 2 種）を送ると、素朴な `Vary: Accept` では Nginx 1.31.11・Varnish 8.0.0 とも `10/10 MISS`（10 個へ分裂）する。
   - **Nginx の罠（`:8084`）**：`proxy_cache_key "...|$norm_fmt"` と `proxy_set_header Accept $norm_accept_hdr` を入れても、オリジンが `Vary: Accept` を返す限り Nginx 内部の二次 `Vary` 照合が生の `$http_accept`（`r->headers_in`）と照合するため **`10/10 MISS` のまま効かない**。
   - **修正版（`:8087`）**：`proxy_ignore_headers Vary;` を足すと下流向け `Vary: Accept` を残したまま **`2/10` 到達（HIT 率 80.0%）** へ収束する（※ オリジン圧縮時は `Accept-Encoding` の扱いに注意）。Varnish 8.0.0 は `vcl_recv` で `set req.http.Accept` するだけで **`2/10`（80.0% HIT）** になる。
3. **実験 3 — 共通 `ETag` の誤 `304` ＆ `REVALIDATED` 汚染延命**：
   - 直接条件付き要求で HTML / Markdown 共通 `ETag` を使うと誤 `304 Not Modified` が返る。
   - Nginx `proxy_cache_revalidate on`（`:8085`、`max-age=1`、`vary=none`）では、TTL 切れ後に共通 `ETag` が `REVALIDATED` で Markdown 汚染を延命し、表現別 `ETag`（`"-md"` / `"-html"`）なら `EXPIRED`（`200 text/html`）で延命が止まる。
4. **実験 4 — URL 分離の対照（`/articles/demo` ＋ `/articles/demo.md`）**：
   - `proxy_ignore_headers Vary`（`:8086`）越しでも、正規化設定ゼロで **`2/10` 到達（80.0% HIT）・形式漏れ 0**。
5. **実験 5 — RFC 9110 §12.5.1 `Accept` `q` 値パースの落とし穴**：
   - 単純部分一致、Nginx `map` 正規表現、RFC 9110 `q` 値パーサ（`text/html > text/* > */*`・`q=0` 拒否）を 6 ケースで比較。

---

## 実測サマリ（`go1.27.5` / `nginx/1.31.11` / `varnish-8.0.0`）

| 実験 / 方式 | オリジン到達 | キャッシュ結果 | 要点 |
| --- | ---: | --- | --- |
| 実験 1A：Nginx 1.31.11（`vary=none`） | 1 / 2 | `HIT`（`text/markdown`） | ブラウザ相当リクエストが汚染 |
| 実験 1A：Varnish 8.0.0（`vary=none`） | 1 / 2 | `HIT`（`text/markdown`） | ブラウザ相当リクエストが汚染 |
| 実験 1B：Nginx（`proxy_ignore_headers Vary`） | 1 / 2 | `HIT`（`text/markdown`, `Vary: Accept`） | `Vary` 送信済みでも汚染 |
| 実験 2：Nginx 素朴な `Vary: Accept` | 10 / 10 | 0 HIT / 10 MISS | 10 個の別キャッシュへ分裂 |
| 実験 2：Nginx 正規化の罠（`:8084`） | 10 / 10 | 0 HIT / 10 MISS | 二次 `Vary` 照合で正規化が打ち消される |
| 実験 2：Nginx 正規化修正版（`:8087`） | **2 / 10** | **8 HIT / 2 MISS（80.0%）** | 下流向け `Vary: Accept` 維持 |
| 実験 2：Varnish 8.0.0 素朴な `Vary: Accept` | 10 / 10 | 0 HIT / 10 MISS | 10 個の別キャッシュへ分裂 |
| 実験 2：Varnish 8.0.0 VCL 正規化 | **2 / 10** | **8 HIT / 2 MISS（80.0%）** | 下流向け `Vary: Accept` 維持 |
| 実験 4：URL 分離（`:8086`・`Vary` 無視） | **2 / 10** | **8 HIT / 2 MISS（80.0%）** | プロキシ側の正規化設定不要 |

---

## 再現手順

必要なのは Docker（Docker Compose）と Python 3（標準ライブラリのみ）だけです：

```bash
docker compose up -d
# 数秒待ってから全 5 実験を実行
python3 run_experiments.py
docker compose down
```

## ライセンス

MIT
