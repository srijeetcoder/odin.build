input: /home/hatch/workspace/projects/odin-experiments/bench/input.txt (9.5 MB, 20000 lines)
| workload | Python initial (median of 5) | Blood 0.0.30 (median of 5) | speedup | outputs match |
|---|---|---|---|---|
| chunk | 205 ms (peak RSS 32 MB) | 42 ms (peak RSS 32 MB) | 4.9x | yes |
| dedupe | 1409 ms (peak RSS 32 MB) | 40 ms (peak RSS 32 MB) | 35.5x | yes |
| check | 1410 ms (peak RSS 32 MB) | 43 ms (peak RSS 32 MB) | 32.8x | yes |
| rag | 141 ms (peak RSS 32 MB) | 38 ms (peak RSS 32 MB) | 3.8x | yes |
| parallel | 1712 ms (peak RSS 58 MB) | 29 ms (peak RSS 32 MB) | 60.0x | yes |
