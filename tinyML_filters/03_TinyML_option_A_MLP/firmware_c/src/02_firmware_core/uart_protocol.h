#ifndef UART_PROTOCOL_H_
#define UART_PROTOCOL_H_

#include <stdint.h>
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

#define UART_PROTO_MAGIC          0xAA55U
#define UART_PROTO_MAGIC_LO       0x55U
#define UART_PROTO_MAGIC_HI       0xAAU
#define UART_PROTO_VERSION        0x01U

#define UART_HEADER_BYTES         16U
#define UART_CRC_BYTES            2U
#define UART_MAX_CHUNK_SAMPLES    256U
#define UART_MAX_PAYLOAD_BYTES    (UART_MAX_CHUNK_SAMPLES * 2U)
#define UART_MAX_PACKET_BYTES     (UART_HEADER_BYTES + UART_MAX_PAYLOAD_BYTES + UART_CRC_BYTES)

typedef enum
{
    CMD_PING          = 0x01U,
    CMD_RESET_STREAM  = 0x02U,
    CMD_PROCESS_CHUNK = 0x03U,
    CMD_FLUSH_TAIL    = 0x04U,
    CMD_RELEASE_INFO  = 0x05U
} uart_cmd_t;

typedef enum
{
    STATUS_OK                   = 0x00U,
    STATUS_ERR_CRC              = 0x01U,
    STATUS_ERR_LEN              = 0x02U,
    STATUS_ERR_UNKNOWN_CMD      = 0x03U,
    STATUS_ERR_UNSUPPORTED_MODE = 0x04U,
    STATUS_SEQUENCE             = 0x06U,
    STATUS_CONFLICT             = 0x07U
} uart_status_t;

typedef void (*uart_proto_tx_fn)(const uint8_t *data, size_t len);
typedef uint32_t (*uart_proto_cycles_fn)(void);

void uart_proto_init(uart_proto_tx_fn tx_cb, uart_proto_cycles_fn cycles_cb);
void uart_proto_set_core_clock(uint32_t hz);
void uart_proto_feed_byte(uint8_t byte);
void uart_proto_feed_bytes(const uint8_t *data, size_t len);

#ifdef __cplusplus
}
#endif

#endif /* UART_PROTOCOL_H_ */

