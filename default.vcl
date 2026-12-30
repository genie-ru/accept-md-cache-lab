vcl 4.1;

backend default {
    .host = "origin";
    .port = "8000";
}

sub vcl_recv {
    # When X-Edge-Normalize: 1 is set, normalize req.http.Accept BEFORE Varnish Vary lookup
    if (req.http.X-Edge-Normalize == "1") {
        if (req.http.Accept ~ "(?i)text/markdown" && req.http.Accept !~ "(?i)text/markdown\s*;\s*q=0(\.0+)?(\s*,|\s*$)") {
            set req.http.Accept = "text/markdown";
        } else {
            set req.http.Accept = "text/html";
        }
    }
}

sub vcl_deliver {
    if (obj.hits > 0) {
        set resp.http.X-Cache-Status = "HIT";
    } else {
        set resp.http.X-Cache-Status = "MISS";
    }
    set resp.http.X-Varnish-Hits = obj.hits;
}
