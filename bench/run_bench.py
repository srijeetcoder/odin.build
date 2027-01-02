"""Benchmark Python (initial) vs Blood on identical input/outputs.

Each workload runs 5 times per implementation; median wall time and
peak RSS (resource.getrusage of children) are reported. Correctness:
outputs must match exactly or the run fails.
Usage: python3 bench/run_bench.py [blood-binary]
"""
import resource
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
INPUT = HERE / "input.txt"
WORKLOADS = ["chunk", "dedupe", "check", "rag", "parallel"]


def run(cmd):
    import os
    r_fd, w_fd = os.pipe()
    start = time.perf_counter()
    pid = os.posix_spawn(cmd[0], cmd, os.environ,
                         file_actions=[(os.POSIX_SPAWN_DUP2, w_fd, 1)])
    os.close(w_fd)
    chunks = []
    while True:
        data = os.read(r_fd, 65536)
        if not data:
            break
        chunks.append(data)
    os.close(r_fd)
    _, status, ru = os.wait4(pid, 0)
    elapsed = time.perf_counter() - start
    if status != 0:
        raise SystemExit(f"command failed: {cmd} status={status}")
    return elapsed, ru.ru_maxrss / 1024, b"".join(chunks).decode().strip()


def main():
    blood = sys.argv[1] if len(sys.argv) > 1 else str(HERE / "blood-bench")
    print(f"input: {INPUT} ({INPUT.stat().st_size / 1e6:.1f} MB, "
          f"{len(INPUT.read_text().splitlines())} lines)")
    print("| workload | Python initial (median of 5) | Blood 0.0.30 "
          "(median of 5) | speedup | outputs match |")
    print("|---|---|---|---|---|")
    for w in WORKLOADS:
        py_times, bl_times, py_out, bl_out = [], [], "", ""
        py_rss = bl_rss = 0
        for _ in range(5):
            t, rss, py_out = run([sys.executable,
                                  str(HERE / "workloads.py"),
                                  str(INPUT), w])
            py_times.append(t)
            py_rss = max(py_rss, rss)
            t, rss, bl_out = run([blood, str(INPUT), w])
            bl_times.append(t)
            bl_rss = max(bl_rss, rss)
        py_med, bl_med = statistics.median(py_times), \
            statistics.median(bl_times)
        match = "yes" if py_out == bl_out else f"NO: {py_out} vs {bl_out}"
        print(f"| {w} | {py_med * 1000:.0f} ms (peak RSS "
              f"{py_rss:.0f} MB) | {bl_med * 1000:.0f} ms (peak RSS "
              f"{bl_rss:.0f} MB) | {py_med / bl_med:.1f}x | {match} |")
        if py_out != bl_out:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
