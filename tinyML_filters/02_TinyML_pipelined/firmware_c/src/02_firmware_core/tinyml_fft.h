#ifndef TINYML_FFT_H_
#define TINYML_FFT_H_

#include <stdint.h>
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

#define TINYML_FFT_SIZE 512
#define TINYML_NUM_BINS (TINYML_FFT_SIZE / 2 + 1) /* 257 unique bins */

void tinyml_fft_init(void);

/**
 * @brief Computes 512-point Real FFT of input real samples.
 * @param real_in Array of 512 windowed real input floats.
 * @param out_re  Array of 257 output real components.
 * @param out_im  Array of 257 output imaginary components.
 */
void tinyml_rfft_512(const float *real_in, float *out_re, float *out_im);

/**
 * @brief Computes 512-point Inverse Real FFT from 257 complex bins.
 * @param in_re    Array of 257 input real components.
 * @param in_im    Array of 257 input imaginary components.
 * @param real_out Array of 512 output real floats.
 */
void tinyml_irfft_512(const float *in_re, const float *in_im, float *real_out);

#ifdef __cplusplus
}
#endif

#endif /* TINYML_FFT_H_ */
