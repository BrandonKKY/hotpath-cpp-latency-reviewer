# Pattern benchmark results

Machine: Linux-6.18.44-fc-v2641-x86_64-with-glibc2.39 | x86_64 | g++ -O2 -std=c++20 -pthread

| Pattern | Slow (ns) | Fast (ns) | Speed-up | Same output |
|---|---:|---:|---:|---|
| 01_cache_warming | 27,289 | 8,575 | 3.18x | PASS |
| 02_compile_time_dispatch | 9,304,150 | 479,396 | 19.41x | PASS |
| 03_constexpr | 13,069,436 | 628,568 | 20.79x | PASS |
| 04_inlining | 5,002 | 3,330 | 1.50x | PASS |
| 05_loop_unrolling | 79,362 | 10,593 | 7.49x | PASS |
| 06_short_circuit | 9,959,740 | 3,048,967 | 3.27x | PASS |
| 07_slowpath_removal | 9,496 | 9,495 | 1.00x | PASS |
| 08_branch_reduction | 8,570,447 | 3,005,453 | 2.85x | PASS |
| 09_prefetching | 89,225,014 | 38,398,059 | 2.32x | PASS |
| 10_signed_vs_unsigned | 1,353 | 1,500 | 0.90x | PASS |
| 11_float_double_mixing | 1,256,736 | 747,021 | 1.68x | PASS |
| 12_simd_sse2 | 5,381 | 2,968 | 1.81x | PASS |
| 13_lock_free_vs_mutex | 25,361,935 | 7,138,182 | 3.55x | PASS |
| 14_spsc_ring_vs_mutex_queue | 200,266,219 | 7,968,778 | 25.13x | PASS |
