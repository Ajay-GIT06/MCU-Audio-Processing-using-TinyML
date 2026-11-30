#ifndef CRC16_H_
#define CRC16_H_

#include <stdint.h>
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

/**
 * @brief Computes CRC-16/CCITT-FALSE (poly = 0x1021, init = 0xFFFF).
 */
uint16_t crc16_ccitt(const uint8_t *data, size_t len);

#ifdef __cplusplus
}
#endif

#endif /* CRC16_H_ */

