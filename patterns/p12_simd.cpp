// Pattern 12: SIMD. SSE2 adds two 64-bit integers per instruction. The scalar version has
// auto-vectorisation switched off so it shows true one-at-a-time code (GCC -O2 may vectorise on its own).
#include "bench.hpp"
#include <emmintrin.h>

// Slow: plain scalar loop, one element per add.
__attribute__((noinline, optimize("no-tree-vectorize"))) static void add_scalar(const uint64_t* a, const uint64_t* b, uint64_t* out, size_t n) {
    for (size_t i = 0; i < n; ++i) out[i] = a[i] + b[i];
}

// Fast: SSE2 intrinsics, two elements per add.
__attribute__((noinline)) static void add_sse2(const uint64_t* a, const uint64_t* b, uint64_t* out, size_t n) {
    size_t i = 0;
    for (; i + 2 <= n; i += 2) {
        __m128i va = _mm_loadu_si128(reinterpret_cast<const __m128i*>(a + i));
        __m128i vb = _mm_loadu_si128(reinterpret_cast<const __m128i*>(b + i));
        _mm_storeu_si128(reinterpret_cast<__m128i*>(out + i), _mm_add_epi64(va, vb));
    }
    for (; i < n; ++i) out[i] = a[i] + b[i];
}

int main() {
    const size_t n = 1 << 14;  // fits in L1/L2 so the arithmetic, not memory, dominates
    auto a = random_input(n, 0, 1 << 30, 1), b = random_input(n, 0, 1 << 30, 2);
    std::vector<uint64_t> o1(n), o2(n);
    double slow = median_ns([&] { add_scalar(a.data(), b.data(), o1.data(), n); do_not_optimize(o1[0]); }, 201);
    double fast = median_ns([&] { add_sse2(a.data(), b.data(), o2.data(), n); do_not_optimize(o2[0]); }, 201);
    report("12_simd_sse2", slow, fast, o1 == o2);
}
