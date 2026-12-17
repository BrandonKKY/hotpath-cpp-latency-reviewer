> python verify.py --bench examples/map_orderbook.cpp examples/map_orderbook_fast.cpp   (2026-12-17 17:02)
original examples/map_orderbook.cpp: ran, best median 2.605 ms
rewrite  examples/map_orderbook_fast.cpp: ran, best median 0.042 ms
speed-up: 62.33x
PASS: same output on all 10 fixed and 100 generated inputs (seed 1489975831) and the timed inputs. ASan/UBSan: clean. (11.3 s)
> HOTPATH_SANITIZE=0 (same command)
original examples/map_orderbook.cpp: ran, best median 2.699 ms
rewrite  examples/map_orderbook_fast.cpp: ran, best median 0.048 ms
speed-up: 56.58x
PASS: same output on all 10 fixed and 100 generated inputs (seed 2284439849) and the timed inputs. Sanitizers not run: turned off (HOTPATH_SANITIZE=0). (3.7 s)
