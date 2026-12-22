// SPDX-License-Identifier: Apache-2.0
#include <stdbool.h>
#include <stdint.h>

// clang reads whole registers here, since the caller extends narrow arguments on Apple's ARM64.
int64_t narrow(int8_t a, uint8_t b, int16_t c, uint16_t d, bool e) {
  return (int64_t)a * 1000000 + (int64_t)b * 10000 + (int64_t)c * 100 + (int64_t)d + e;
}

// The last three go on the stack, where Apple packs them by their own sizes.
int64_t many(int64_t a, int64_t b, int64_t c, int64_t d, int64_t e, int64_t f, int64_t g, int64_t h,
             int8_t i, int16_t j, int32_t k) {
  return a + b + c + d + e + f + g + h + i * 100 + j * 10 + k;
}

double mix(float a, double b, int32_t c) { return a * b + c; }

int64_t call_back(int8_t (*f)(int64_t), int64_t x) { return f(x); }

int8_t tenth(int64_t x) { return x / 10; }
