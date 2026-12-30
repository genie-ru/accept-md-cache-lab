package main

import (
	"fmt"
	"log"
	"net/http"
	"strconv"
	"strings"
	"sync/atomic"
)

var (
	hitsDemo   atomic.Int64
	hitsDemoMD atomic.Int64
	hitsShort  atomic.Int64
	hitsTotal  atomic.Int64
)

const htmlBody = `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Demo Article</title><link rel="alternate" type="text/markdown" href="/articles/demo.md"></head><body><h1>Demo Article</h1><p>This is the HTML representation for browsers.</p></body></html>`
const mdBody = "# Demo Article\n\nThis is the Markdown representation for LLM agents.\n"

// parseRFC9110Accept returns true if text/markdown has higher or equal q-value
// than text/html (or wildcard */* / text/* when text/html is omitted), and q > 0.
// On an explicit equal-q tie (e.g. "text/html, text/markdown"), this server chooses Markdown.
func parseRFC9110Accept(accept string) bool {
	if accept == "" {
		return false
	}
	mdQ := -1.0
	htmlQ := -1.0
	textStarQ := -1.0
	anyStarQ := -1.0
	for _, raw := range strings.Split(accept, ",") {
		part := strings.TrimSpace(raw)
		if part == "" {
			continue
		}
		segs := strings.Split(part, ";")
		media := strings.ToLower(strings.TrimSpace(segs[0]))
		q := 1.0
		for _, p := range segs[1:] {
			kv := strings.SplitN(strings.TrimSpace(p), "=", 2)
			if len(kv) == 2 && strings.ToLower(strings.TrimSpace(kv[0])) == "q" {
				if parsed, err := strconv.ParseFloat(strings.TrimSpace(kv[1]), 64); err == nil {
					q = parsed
				}
			}
		}
		switch media {
		case "text/markdown":
			if q > mdQ {
				mdQ = q
			}
		case "text/html":
			if q > htmlQ {
				htmlQ = q
			}
		case "text/*":
			if q > textStarQ {
				textStarQ = q
			}
		case "*/*":
			if q > anyStarQ {
				anyStarQ = q
			}
		}
	}
	if mdQ <= 0 {
		return false
	}
	// Effective q-value for text/html follows RFC 9110 §12.5.1 specificity:
	// text/html > text/* > */*.
	effHTMLQ := htmlQ
	if effHTMLQ < 0 {
		effHTMLQ = textStarQ
	}
	if effHTMLQ < 0 {
		effHTMLQ = anyStarQ
	}
	if effHTMLQ < 0 {
		return true
	}
	return mdQ >= effHTMLQ
}

func wantsMarkdown(r *http.Request, parseMode string) bool {
	accept := r.Header.Get("Accept")
	if parseMode == "naive" {
		return strings.Contains(strings.ToLower(accept), "text/markdown")
	}
	return parseRFC9110Accept(accept)
}

func handleArticle(w http.ResponseWriter, r *http.Request) {
	hitsTotal.Add(1)
	q := r.URL.Query()
	varyMode := q.Get("vary")   // "none" | "accept" (default: accept)
	etagMode := q.Get("etag")   // "shared" | "per-rep" (default: per-rep)
	parseMode := q.Get("parse") // "naive" | "rfc" (default: rfc)
	maxAge := q.Get("max_age")  // default 60
	if maxAge == "" {
		maxAge = "60"
	}

	isMD := wantsMarkdown(r, parseMode)
	var hitNum int64
	if maxAge == "1" {
		hitNum = hitsShort.Add(1)
	} else {
		hitNum = hitsDemo.Add(1)
	}

	var ct, body, etag, contentLoc string
	if isMD {
		ct = "text/markdown; charset=utf-8"
		body = mdBody
		contentLoc = "/articles/demo.md"
		if etagMode == "shared" {
			etag = `"article-v1"`
		} else {
			etag = `"article-v1-md"`
		}
	} else {
		ct = "text/html; charset=utf-8"
		body = htmlBody
		contentLoc = "/articles/demo"
		if etagMode == "shared" {
			etag = `"article-v1"`
		} else {
			etag = `"article-v1-html"`
		}
	}

	if varyMode != "none" {
		w.Header().Set("Vary", "Accept")
	}
	w.Header().Set("Cache-Control", "public, max-age="+maxAge)
	w.Header().Set("ETag", etag)
	w.Header().Set("Content-Location", contentLoc)
	w.Header().Set("X-Origin-Hit-Count", strconv.FormatInt(hitNum, 10))
	w.Header().Set("X-Origin-Format", map[bool]string{true: "markdown", false: "html"}[isMD])
	w.Header().Set("X-Origin-Seen-Accept", r.Header.Get("Accept"))

	if inm := r.Header.Get("If-None-Match"); inm != "" && strings.Contains(inm, etag) {
		w.WriteHeader(http.StatusNotModified)
		return
	}

	w.Header().Set("Content-Type", ct)
	w.WriteHeader(http.StatusOK)
	_, _ = w.Write([]byte(body))
}

func handleArticleMD(w http.ResponseWriter, r *http.Request) {
	hitsTotal.Add(1)
	hitNum := hitsDemoMD.Add(1)
	etag := `"article-v1-md"`
	w.Header().Set("Cache-Control", "public, max-age=60")
	w.Header().Set("ETag", etag)
	w.Header().Set("X-Origin-Hit-Count", strconv.FormatInt(hitNum, 10))
	w.Header().Set("X-Origin-Format", "markdown")
	if inm := r.Header.Get("If-None-Match"); inm != "" && strings.Contains(inm, etag) {
		w.WriteHeader(http.StatusNotModified)
		return
	}
	w.Header().Set("Content-Type", "text/markdown; charset=utf-8")
	w.WriteHeader(http.StatusOK)
	_, _ = w.Write([]byte(mdBody))
}

func handleReset(w http.ResponseWriter, _ *http.Request) {
	hitsDemo.Store(0)
	hitsDemoMD.Store(0)
	hitsShort.Store(0)
	hitsTotal.Store(0)
	w.WriteHeader(http.StatusOK)
	_, _ = w.Write([]byte("reset ok\n"))
}

func handleStats(w http.ResponseWriter, _ *http.Request) {
	w.Header().Set("Content-Type", "application/json")
	fmt.Fprintf(w, `{"demo":%d,"demo_md":%d,"short":%d,"total":%d}`+"\n",
		hitsDemo.Load(), hitsDemoMD.Load(), hitsShort.Load(), hitsTotal.Load())
}

func main() {
	mux := http.NewServeMux()
	mux.HandleFunc("/articles/demo", handleArticle)
	mux.HandleFunc("/articles/demo.md", handleArticleMD)
	mux.HandleFunc("/_reset", handleReset)
	mux.HandleFunc("/_stats", handleStats)
	mux.HandleFunc("/healthz", func(w http.ResponseWriter, _ *http.Request) {
		_, _ = w.Write([]byte("ok\n"))
	})
	log.Println("origin listening on :8000")
	log.Fatal(http.ListenAndServe(":8000", mux))
}
