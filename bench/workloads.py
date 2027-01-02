"""Odin crucial-runtime workloads, Python (initial) implementation.

Same input file, same outputs as bench/blood/src/app.blood so the two
can be benchmarked head to head:
  chunk    - split documents into 180-word chunks (RAG ingest)
  dedupe   - FNV-1a hash every line, count unique (scrape cache)
  check    - property checks: empty / secret-pattern / duplicate rows
  rag      - score every chunk for query terms, top hits (RAG search)
  parallel - hash all lines across worker threads (parallel scrape
             processing; network itself is not benchmarked)
Usage: python3 workloads.py <input.txt> [workload|all]
"""
import sys
from concurrent.futures import ThreadPoolExecutor

QUERY = ("gravity", "energy", "cell")


def fnv1a(text):
    h = 14695981039346656037
    for b in text.encode("utf-8"):
        h ^= b
        h = (h * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return h


def chunk(lines):
    total_words = 0
    checksum = 0
    for line in lines:
        words = line.split(" ")
        total_words += len(words)
        for w in words:
            checksum += len(w)
    chunks = (total_words + 179) // 180
    return f"chunk chunks={chunks} words={total_words} checksum={checksum}"


def dedupe(lines):
    seen = set()
    for line in lines:
        seen.add(fnv1a(line))
    return f"dedupe unique={len(seen)} total={len(lines)}"


def check(lines):
    seen = set()
    empty = secret = dup = 0
    for line in lines:
        if not line.strip():
            empty += 1
        if "sk-" in line or "gsk_" in line:
            secret += 1
        h = fnv1a(line)
        if h in seen:
            dup += 1
        seen.add(h)
    return f"check empty={empty} secret={secret} duplicate={dup}"


def rag(lines):
    hits = 0
    score_sum = 0
    best = 0
    for line in lines:
        score = sum(line.count(q) for q in QUERY)
        if score:
            hits += 1
            score_sum += score
            best = max(best, score)
    return f"rag hits={hits} score_sum={score_sum} best={best}"


def parallel(lines):
    with ThreadPoolExecutor(max_workers=8) as pool:
        hashes = list(pool.map(fnv1a, lines))
    return f"parallel hashed={len(hashes)} checksum={sum(hashes) % 1000000007}"


WORKLOADS = {"chunk": chunk, "dedupe": dedupe, "check": check,
             "rag": rag, "parallel": parallel}


def main():
    path = sys.argv[1]
    which = sys.argv[2] if len(sys.argv) > 2 else "all"
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    for name, fn in WORKLOADS.items():
        if which in ("all", name):
            print(fn(lines))


if __name__ == "__main__":
    main()
