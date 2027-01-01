"""Multi-source link hunt for Power Tools scraping.

The old hunt trusted one search route: when engines rate-limited it
found 31 links from 1 domain for a 500 target. This hunt keeps going
in rounds across independent sources until the target is reached or
honestly exhausted:

  1. search   - parallel queries, pagination, stops querying a source
                that has gone silent (rate-limited) instead of burning
                minutes on empty results
  2. wiki     - Wikipedia search API with offset pagination
  3. sitemap  - sitemap discovery on seed domains (robots.txt + /sitemap.xml)
  4. crawl    - follow relevant links from seed pages, bounded depth
  5. more queries with new angles, then repeat

Domain diversity is a HARD cap (about 8% of target per domain): a
single domain can never flood the hunt, and reserve links are never
used to relax the cap. State checkpoints to power-hunt-state.json so
Ctrl+C / auto-run resume continues hunting, not restarting.
All fetchers are injected (service substitution) so tests use fakes;
cli.py supplies the real SSRF/robots-safe implementations.
"""
import json
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

from .powertools import canonical_url, domain_of, _JUNK_HOSTS, _terms

HUNT_FILE = "power-hunt-state.json"
_BAD_EXT = (".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx",
            ".zip", ".rar", ".gz", ".tar", ".mp3", ".mp4", ".avi",
            ".mov", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg",
            ".css", ".js", ".json", ".xml", ".rss", ".atom")
_BAD_PATH = re.compile(
    r"(?i)/(login|log-in|signin|sign-in|signup|sign-up|register|cart|"
    r"checkout|account|admin|wp-admin|wp-login|tag|author|search|"
    r"privacy|terms|cookie|subscribe|newsletter)(/|$|\?)")
_STOP = {"the", "and", "for", "with", "from", "this", "that", "your",
         "you", "are", "how", "what", "guide", "tutorial", "complete",
         "best", "top", "free", "online", "learn", "learning"}


def domain_cap(target):
    """Hard per-domain cap: ~8% of target (15% for small hunts)."""
    target = max(1, int(target or 1))
    pct = 0.15 if target <= 100 else 0.08
    return max(8, math.ceil(target * pct))


def _topic_terms(topic_terms):
    out = []
    for t in _terms(" ".join(topic_terms or ())):
        if t not in _STOP and len(t) > 2 and t not in out:
            out.append(t)
    return out


def _term_hit(terms, text):
    hay = _terms(text)
    return any(h == t or (len(t) >= 5 and len(h) >= 5 and h[:5] == t[:5])
               for t in terms for h in hay)


class LinkHunt:
    def __init__(self, folder, topic, target, topic_terms, sources,
                 progress=None, workers=6, more_queries=None,
                 max_rounds=3, time_budget=None):
        self.folder = Path(folder) if folder else None
        self.topic = topic
        self.target = max(1, int(target or 1))
        self.terms = _topic_terms(topic_terms)
        self.sources = sources or {}
        self.progress = progress
        self.workers = max(1, min(int(workers or 6), 12))
        self.more_queries = more_queries
        self.max_rounds = max(1, int(max_rounds or 3))
        self.time_budget = time_budget
        self.started = time.time()
        self.cap = domain_cap(self.target)
        self.accepted = []          # [{url, source}]
        self.seen = set()
        self.per_domain = {}
        self.counts = {"search": 0, "wiki": 0, "sitemap": 0, "crawl": 0,
                       "raw": 0, "unique": 0, "domain_capped": 0,
                       "irrelevant": 0, "queries_used": 0}
        self.queries_done = set()
        self.crawled = set()
        self.sitemapped = set()
        self.search_dead = False
        self.stopped_reason = ""
        self._load_state()

    # -- state ---------------------------------------------------------
    def _state_path(self):
        return self.folder / HUNT_FILE if self.folder else None

    def _load_state(self):
        path = self._state_path()
        if not path or not path.is_file():
            return
        try:
            st = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return
        if (st.get("topic") != self.topic
                or int(st.get("target") or 0) != self.target
                or st.get("status") == "done"):
            return
        self.accepted = [a for a in st.get("accepted") or []
                         if isinstance(a, dict) and a.get("url")]
        self.seen = set(st.get("seen") or [])
        self.seen.update(a["url"] for a in self.accepted)
        for a in self.accepted:
            d = domain_of(a["url"])
            self.per_domain[d] = self.per_domain.get(d, 0) + 1
        self.counts.update(st.get("counts") or {})
        self.queries_done = set(st.get("queries_done") or [])
        self.crawled = set(st.get("crawled") or [])
        self.sitemapped = set(st.get("sitemapped") or [])

    def save_state(self, status="hunting"):
        path = self._state_path()
        if not path:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {"topic": self.topic, "target": self.target,
                "status": status, "accepted": self.accepted,
                "seen": sorted(self.seen)[-30000:],
                "counts": self.counts,
                "queries_done": sorted(self.queries_done),
                "crawled": sorted(self.crawled),
                "sitemapped": sorted(self.sitemapped),
                "updated_at": time.time()}
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(path)

    # -- acceptance ------------------------------------------------------
    def _emit(self, label):
        if self.progress:
            self.progress(len(self.accepted), self.target,
                          len(self.per_domain), label)

    def accept(self, url, source, title="", snippet="",
               trusted_domain=False):
        if len(self.accepted) >= self.target:
            return False
        canon = canonical_url(url)
        host = domain_of(canon)
        self.counts["raw"] += 1
        if not host or canon in self.seen:
            return False
        path = urlparse(canon).path.lower()
        if (any(j in host for j in _JUNK_HOSTS)
                or path.endswith(_BAD_EXT) or _BAD_PATH.search(path)
                or (host.endswith("wikipedia.org")
                    and not host.startswith(("en.", "hi.")))):
            self.seen.add(canon)
            self.counts["irrelevant"] += 1
            return False
        if self.terms and not trusted_domain:
            if not _term_hit(self.terms,
                             f"{title} {snippet} {canon}"):
                self.seen.add(canon)
                self.counts["irrelevant"] += 1
                return False
        self.seen.add(canon)
        self.counts["unique"] += 1
        if self.per_domain.get(host, 0) >= self.cap:
            self.counts["domain_capped"] += 1
            return False
        self.per_domain[host] = self.per_domain.get(host, 0) + 1
        self.accepted.append({"url": canon, "source": source})
        self.counts[source] = self.counts.get(source, 0) + 1
        return True

    def _time_left(self):
        return (self.time_budget is None
                or time.time() - self.started < self.time_budget)

    def _parallel(self, fn, items):
        items = list(items)
        if not items:
            return []
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            return list(pool.map(fn, items))

    # -- sources ---------------------------------------------------------
    def hunt_search(self, queries, pages=1):
        fn = self.sources.get("search")
        if not fn or self.search_dead:
            return 0
        before = len(self.accepted)
        todo = [q for q in queries or ()
                if q.lower() not in self.queries_done]
        empty_streak = 0
        for page in range(max(1, pages)):
            if len(self.accepted) >= self.target or not self._time_left():
                break
            batch_size = self.workers * 2
            for i in range(0, len(todo), batch_size):
                if (len(self.accepted) >= self.target
                        or not self._time_left()):
                    break
                batch = todo[i:i + batch_size]

                def run(q):
                    try:
                        return q, fn(q, 10, page) or []
                    except Exception:
                        return q, []
                for query, results in self._parallel(run, batch):
                    if page == 0:
                        self.queries_done.add(query.lower())
                        self.counts["queries_used"] += 1
                    if not results:
                        empty_streak += 1
                        continue
                    empty_streak = 0
                    for item in results:
                        title, url, snippet = _unpack(item)
                        self.accept(url, "search", title, snippet)
                self._emit("search")
                self.save_state()
                if empty_streak >= 18:
                    # Engines have gone silent (rate-limited). Stop
                    # burning queries; other sources take over.
                    self.search_dead = True
                    return len(self.accepted) - before
            if page == 0 and len(self.accepted) >= self.target * 0.6:
                break  # enough from search; diversity rounds follow
        return len(self.accepted) - before

    def hunt_wiki(self, queries, per_query=200):
        fn = self.sources.get("wiki")
        if not fn or len(self.accepted) >= self.target:
            return 0
        before = len(self.accepted)
        todo = [q for q in (queries or ())[:24]]

        def run(q):
            out = []
            for offset in range(0, per_query, 50):
                try:
                    hits = fn(q, 50, offset) or []
                except Exception:
                    break
                out.extend(hits)
                if len(hits) < 50:
                    break
            return out
        for results in self._parallel(run, todo):
            for item in results:
                title, url, snippet = _unpack(item)
                self.accept(url, "wiki", title, snippet)
            self._emit("wikipedia")
            if len(self.accepted) >= self.target:
                break
        self.save_state()
        return len(self.accepted) - before

    def hunt_sitemaps(self, max_domains=30):
        fn = self.sources.get("sitemap")
        if not fn or len(self.accepted) >= self.target:
            return 0
        before = len(self.accepted)
        domains = [d for d, _ in sorted(
            self.per_domain.items(), key=lambda kv: -kv[1])
            if d not in self.sitemapped
            and not d.endswith("wikipedia.org")][:max_domains]

        def run(domain):
            try:
                return domain, fn(domain) or []
            except Exception:
                return domain, []
        for domain, urls in self._parallel(run, domains):
            self.sitemapped.add(domain)
            seed_strength = self.per_domain.get(domain, 0)
            for url in urls:
                # A domain that already gave several relevant pages is
                # trusted: its sitemap pages need no topic word in the
                # slug (e.g. textbook chapter URLs). Cap still applies.
                self.accept(url, "sitemap", trusted_domain=(
                    seed_strength >= 3
                    or _term_hit(self.terms, domain)))
            self._emit("sitemaps")
            if len(self.accepted) >= self.target:
                break
        self.save_state()
        return len(self.accepted) - before

    def hunt_crawl(self, depth=2, max_pages=400):
        fn = self.sources.get("page_links")
        if not fn or len(self.accepted) >= self.target:
            return 0
        before = len(self.accepted)
        frontier = _diverse([a["url"] for a in self.accepted
                             if a["url"] not in self.crawled])
        for _level in range(max(1, depth)):
            if (len(self.accepted) >= self.target or not frontier
                    or not self._time_left()):
                break
            batch_all = frontier[:max_pages]
            frontier = []
            for i in range(0, len(batch_all), self.workers * 4):
                if len(self.accepted) >= self.target:
                    break
                batch = batch_all[i:i + self.workers * 4]

                def run(url):
                    try:
                        return url, fn(url) or []
                    except Exception:
                        return url, []
                for page_url, links in self._parallel(run, batch):
                    self.crawled.add(page_url)
                    page_domain = domain_of(page_url)
                    for item in links:
                        anchor, url = _unpack_link(item)
                        canon = canonical_url(url)
                        internal = domain_of(canon) == page_domain
                        slug_words = len(_terms(
                            urlparse(canon).path.replace("-", " ")))
                        trusted = internal and slug_words >= 2
                        if self.accept(url, "crawl", anchor, "",
                                       trusted_domain=trusted):
                            frontier.append(canon)
                self._emit("crawl")
                self.save_state()
            frontier = _diverse(frontier)
        return len(self.accepted) - before

    # -- orchestration ---------------------------------------------------
    def hunt(self, queries):
        queries = list(queries or ())
        try:
            for round_no in range(1, self.max_rounds + 1):
                if len(self.accepted) >= self.target:
                    break
                gained = 0
                gained += self.hunt_search(queries, pages=2)
                if len(self.accepted) < self.target:
                    gained += self.hunt_wiki(queries)
                if len(self.accepted) < self.target:
                    gained += self.hunt_sitemaps()
                if len(self.accepted) < self.target:
                    gained += self.hunt_crawl()
                if len(self.accepted) >= self.target:
                    break
                if not self._time_left():
                    self.stopped_reason = "time budget reached"
                    break
                if self.more_queries and round_no < self.max_rounds:
                    extra = [q for q in self.more_queries(round_no) or ()
                             if q.lower() not in self.queries_done]
                    if extra:
                        queries = extra
                        continue
                if gained == 0:
                    self.stopped_reason = (
                        "all sources exhausted (search rate-limited, "
                        "no new wiki/sitemap/crawl links)"
                        if self.search_dead else
                        "all sources exhausted - no new relevant links")
                    break
        except KeyboardInterrupt:
            self.save_state("hunting")
            raise
        if len(self.accepted) >= self.target:
            self.stopped_reason = "target reached"
        elif not self.stopped_reason:
            self.stopped_reason = "sources exhausted below target"
        self.save_state("done" if len(self.accepted) >= self.target
                        else "hunting")
        return self.report()

    def report(self):
        return {"target": self.target,
                "links": len(self.accepted),
                "urls": [a["url"] for a in self.accepted],
                "domains": len(self.per_domain),
                "domain_cap": self.cap,
                "max_per_domain": max(self.per_domain.values(),
                                      default=0),
                "per_source": {k: self.counts.get(k, 0) for k in
                               ("search", "wiki", "sitemap", "crawl")},
                "raw": self.counts.get("raw", 0),
                "unique": self.counts.get("unique", 0),
                "domain_capped": self.counts.get("domain_capped", 0),
                "irrelevant": self.counts.get("irrelevant", 0),
                "queries_used": self.counts.get("queries_used", 0),
                "search_rate_limited": self.search_dead,
                "stopped_reason": self.stopped_reason,
                "seconds": round(time.time() - self.started, 1)}


def _unpack(item):
    if isinstance(item, dict):
        return (item.get("title") or "", item.get("url") or "",
                item.get("snippet") or "")
    parts = list(item) + ["", "", ""]
    return parts[0], parts[1], parts[2]


def _unpack_link(item):
    if isinstance(item, dict):
        return item.get("anchor") or "", item.get("url") or ""
    parts = list(item) + ["", ""]
    return parts[0], parts[1]


def _diverse(urls):
    buckets, order = {}, []
    for u in urls:
        d = domain_of(u)
        if d not in buckets:
            buckets[d] = []
            order.append(d)
        buckets[d].append(u)
    out = []
    while len(out) < len(urls):
        for d in order:
            if buckets[d]:
                out.append(buckets[d].pop(0))
    return out


def hunt_status(folder):
    path = Path(folder) / HUNT_FILE
    try:
        st = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return {"status": st.get("status"), "target": st.get("target"),
            "found": len(st.get("accepted") or []),
            "counts": st.get("counts") or {}}
