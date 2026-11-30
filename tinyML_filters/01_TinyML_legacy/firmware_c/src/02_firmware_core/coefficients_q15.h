/*
 * coefficients_q15.h
 * Auto-generated 129-tap Low-Pass FIR Filter Coefficients
 * Sampling Rate: 16000 Hz | Cutoff: 4000.0 Hz | Window: Hamming
 * Format: Q1.15 signed 16-bit integer (scale factor: 32768)
 */

#ifndef COEFFICIENTS_Q15_H_
#define COEFFICIENTS_Q15_H_

#include <stdint.h>

#define FIR_NUM_TAPS        129
#define FIR_GROUP_DELAY     64
#define FIR_SAMPLE_RATE_HZ  16000
#define FIR_CUTOFF_HZ       4000

static const int16_t fir_coeffs_q15[FIR_NUM_TAPS] = {
         0,    -13,      0,     15,      0,    -17,      0,     20,
         0,    -24,      0,     29,      0,    -35,      0,     42,
         0,    -51,      0,     62,      0,    -74,      0,     87,
         0,   -103,      0,    121,      0,   -141,      0,    164,
         0,   -189,      0,    219,      0,   -252,      0,    290,
         0,   -334,      0,    386,      0,   -447,      0,    521,
         0,   -613,      0,    730,      0,   -887,      0,   1108,
         0,  -1451,      0,   2058,      0,  -3461,      0,  10429,
     16390,  10429,      0,  -3461,      0,   2058,      0,  -1451,
         0,   1108,      0,   -887,      0,    730,      0,   -613,
         0,    521,      0,   -447,      0,    386,      0,   -334,
         0,    290,      0,   -252,      0,    219,      0,   -189,
         0,    164,      0,   -141,      0,    121,      0,   -103,
         0,     87,      0,    -74,      0,     62,      0,    -51,
         0,     42,      0,    -35,      0,     29,      0,    -24,
         0,     20,      0,    -17,      0,     15,      0,    -13,
         0
};

#endif /* COEFFICIENTS_Q15_H_ */
