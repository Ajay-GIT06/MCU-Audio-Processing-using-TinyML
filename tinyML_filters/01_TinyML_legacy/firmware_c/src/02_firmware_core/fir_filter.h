/**
 * @file fir_filter.h
 * @brief Standalone, portable C99 Q1.15 FIR Low-Pass Filter.
 * 
 * Target: Any 32-bit MCU (ARM Cortex-M33, Renesas RA6E2, STM32, or Host PC).
 * Arithmetic: Q1.15 fixed-point with 64-bit wide accumulation,
 *             round-to-nearest with ties away from zero, and saturation.
 */

#ifndef FIR_FILTER_H_
#define FIR_FILTER_H_

#include <stdint.h>
#include <stddef.h>
#include "coefficients_q15.h"

#ifdef __cplusplus
extern "C" {
#endif

/**
 * @brief Initializes or clears the FIR filter history buffer.
 */
void fir_filter_init(void);

/**
 * @brief Resets the filter state (clears circular history buffer to zero).
 */
void fir_filter_reset(void);

/**
 * @brief Processes a single signed 16-bit PCM sample.
 * @param x Input sample in Q1.15 format [-32768, 32767].
 * @return Filtered output sample in Q1.15 format.
 */
int16_t fir_filter_process_sample(int16_t x);

/**
 * @brief Processes a block of signed 16-bit PCM samples.
 *        History is continuously preserved across block calls.
 * 
 * @param in Pointer to input array of 16-bit PCM samples.
 * @param out Pointer to output buffer (can be identical to 'in' for in-place).
 * @param num_samples Number of samples in the block (e.g. 256).
 * @return Number of samples processed.
 */
size_t fir_filter_process_block(const int16_t *in, int16_t *out, size_t num_samples);

/**
 * @brief Returns the group delay of the current filter in samples.
 */
uint16_t fir_filter_get_delay_samples(void);

#ifdef __cplusplus
}
#endif

#endif /* FIR_FILTER_H_ */

