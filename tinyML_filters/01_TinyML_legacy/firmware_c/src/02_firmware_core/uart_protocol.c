#include "uart_protocol.h"
#include "audio_backend.h"
#include "crc16.h"
#include <string.h>

typedef enum
{
    RX_WAIT_MAGIC_LO = 0,
    RX_WAIT_MAGIC_HI,
    RX_READ_HEADER,
    RX_READ_PAYLOAD,
    RX_READ_CRC_LO,
    RX_READ_CRC_HI
} rx_state_t;

static uart_proto_tx_fn     s_tx_cb     = NULL;
static uart_proto_cycles_fn s_cycles_cb = NULL;

static rx_state_t s_rx_state = RX_WAIT_MAGIC_LO;
static uint8_t    s_rx_buf[UART_MAX_PACKET_BYTES];
static size_t     s_rx_idx = 0;
static uint16_t   s_expected_payload = 0;
static uint8_t    s_rx_crc_lo = 0;

static uint8_t    s_has_last_chunk = 0;
static uint16_t   s_last_seq = 0;
static uint8_t    s_last_reply_buf[UART_MAX_PACKET_BYTES];
static size_t     s_last_reply_len = 0;

static uint16_t read_u16_le(const uint8_t *p)
{
    return (uint16_t)p[0] | ((uint16_t)p[1] << 8);
}

static void write_u16_le(uint8_t *p, uint16_t v)
{
    p[0] = (uint8_t)(v & 0xFFU);
    p[1] = (uint8_t)((v >> 8) & 0xFFU);
}

static void write_u32_le(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v & 0xFFU);
    p[1] = (uint8_t)((v >> 8) & 0xFFU);
    p[2] = (uint8_t)((v >> 16) & 0xFFU);
    p[3] = (uint8_t)((v >> 24) & 0xFFU);
}

static size_t build_packet(uint8_t *dst,
                           uint8_t cmd,
                           uint8_t mode,
                           uint8_t status,
                           uint16_t seq,
                           uint16_t sample_count,
                           uint32_t cycles_taken,
                           const int16_t *pcm_payload)
{
    uint16_t payload_bytes = (uint16_t)(sample_count * 2U);

    write_u16_le(&dst[0], UART_PROTO_MAGIC);
    dst[2] = UART_PROTO_VERSION;
    dst[3] = (uint8_t)(cmd | 0x80U);
    dst[4] = mode;
    dst[5] = status;
    write_u16_le(&dst[6], seq);
    write_u16_le(&dst[8], sample_count);
    write_u16_le(&dst[10], payload_bytes);
    write_u32_le(&dst[12], cycles_taken);

    if (pcm_payload != NULL && sample_count > 0)
    {
        for (uint16_t i = 0; i < sample_count; i++)
        {
            write_u16_le(&dst[UART_HEADER_BYTES + (size_t)i * 2U], (uint16_t)pcm_payload[i]);
        }
    }

    size_t body_len = UART_HEADER_BYTES + payload_bytes;
    uint16_t crc = crc16_ccitt(dst, body_len);
    write_u16_le(&dst[body_len], crc);

    return body_len + UART_CRC_BYTES;
}

static void send_simple_reply(uint8_t cmd, uint8_t status, uint16_t seq, uint32_t cycles)
{
    if (!s_tx_cb) return;
    uint8_t tx_buf[UART_HEADER_BYTES + UART_CRC_BYTES];
    size_t len = build_packet(tx_buf, cmd, audio_backend_get_mode(), status, seq, 0, cycles, NULL);
    s_tx_cb(tx_buf, len);
}

static void handle_valid_packet(void)
{
    uint8_t  version       = s_rx_buf[2];
    uint8_t  cmd           = s_rx_buf[3];
    uint8_t  mode          = s_rx_buf[4];
    uint16_t seq           = read_u16_le(&s_rx_buf[6]);
    uint16_t sample_count  = read_u16_le(&s_rx_buf[8]);
    uint16_t payload_bytes = read_u16_le(&s_rx_buf[10]);

    if (version != UART_PROTO_VERSION)
    {
        send_simple_reply(cmd, STATUS_ERR_UNKNOWN_CMD, seq, 0);
        return;
    }

    switch (cmd)
    {
        case CMD_PING:
            send_simple_reply(CMD_PING, STATUS_OK, seq, 0);
            break;

        case CMD_RESET_STREAM:
            if (audio_backend_reset(mode) == 0)
            {
                s_has_last_chunk = 0;
                send_simple_reply(CMD_RESET_STREAM, STATUS_OK, seq, 0);
            }
            else
            {
                send_simple_reply(CMD_RESET_STREAM, STATUS_ERR_UNSUPPORTED_MODE, seq, 0);
            }
            break;

        case CMD_PROCESS_CHUNK:
        case CMD_FLUSH_TAIL:
        {
            if (sample_count > UART_MAX_CHUNK_SAMPLES || payload_bytes != (uint16_t)(sample_count * 2U))
            {
                send_simple_reply(cmd, STATUS_ERR_LEN, seq, 0);
                break;
            }

            /* Idempotency: if stop-and-wait retried same sequence, resend cached output */
            if (cmd == CMD_PROCESS_CHUNK && s_has_last_chunk && seq == s_last_seq)
            {
                if (s_tx_cb)
                {
                    s_last_reply_buf[5] = STATUS_DUP_CACHED;
                    size_t body_len = s_last_reply_len - UART_CRC_BYTES;
                    uint16_t crc = crc16_ccitt(s_last_reply_buf, body_len);
                    write_u16_le(&s_last_reply_buf[body_len], crc);
                    s_tx_cb(s_last_reply_buf, s_last_reply_len);
                }
                break;
            }

            int16_t in_pcm[UART_MAX_CHUNK_SAMPLES];
            int16_t out_pcm[UART_MAX_CHUNK_SAMPLES];

            if (cmd == CMD_FLUSH_TAIL)
            {
                memset(in_pcm, 0, sample_count * sizeof(int16_t));
            }
            else
            {
                for (uint16_t i = 0; i < sample_count; i++)
                {
                    in_pcm[i] = (int16_t)read_u16_le(&s_rx_buf[UART_HEADER_BYTES + (size_t)i * 2U]);
                }
            }

            uint32_t t0 = s_cycles_cb ? s_cycles_cb() : 0U;
            size_t processed = audio_backend_process(in_pcm, out_pcm, sample_count);
            uint32_t t1 = s_cycles_cb ? s_cycles_cb() : 0U;
            uint32_t cycles = t1 - t0;

            s_last_reply_len = build_packet(s_last_reply_buf,
                                            cmd,
                                            audio_backend_get_mode(),
                                            STATUS_OK,
                                            seq,
                                            (uint16_t)processed,
                                            cycles,
                                            out_pcm);
            if (cmd == CMD_PROCESS_CHUNK)
            {
                s_has_last_chunk = 1;
                s_last_seq = seq;
            }

            if (s_tx_cb)
            {
                s_tx_cb(s_last_reply_buf, s_last_reply_len);
            }
            break;
        }

        default:
            send_simple_reply(cmd, STATUS_ERR_UNKNOWN_CMD, seq, 0);
            break;
    }
}

void uart_proto_init(uart_proto_tx_fn tx_cb, uart_proto_cycles_fn cycles_cb)
{
    s_tx_cb = tx_cb;
    s_cycles_cb = cycles_cb;
    s_rx_state = RX_WAIT_MAGIC_LO;
    s_rx_idx = 0;
    s_expected_payload = 0;
    s_has_last_chunk = 0;
    audio_backend_reset(BACKEND_MODE_FIR);
}

void uart_proto_feed_byte(uint8_t byte)
{
    switch (s_rx_state)
    {
        case RX_WAIT_MAGIC_LO:
            if (byte == UART_PROTO_MAGIC_LO)
            {
                s_rx_buf[0] = byte;
                s_rx_state = RX_WAIT_MAGIC_HI;
            }
            break;

        case RX_WAIT_MAGIC_HI:
            if (byte == UART_PROTO_MAGIC_HI)
            {
                s_rx_buf[1] = byte;
                s_rx_idx = 2;
                s_rx_state = RX_READ_HEADER;
            }
            else if (byte != UART_PROTO_MAGIC_LO)
            {
                s_rx_state = RX_WAIT_MAGIC_LO;
            }
            break;

        case RX_READ_HEADER:
            s_rx_buf[s_rx_idx++] = byte;
            if (s_rx_idx == UART_HEADER_BYTES)
            {
                s_expected_payload = read_u16_le(&s_rx_buf[10]);
                if (s_expected_payload > UART_MAX_PAYLOAD_BYTES)
                {
                    uint16_t seq = read_u16_le(&s_rx_buf[6]);
                    send_simple_reply(s_rx_buf[3], STATUS_ERR_LEN, seq, 0);
                    s_rx_state = RX_WAIT_MAGIC_LO;
                }
                else if (s_expected_payload == 0)
                {
                    s_rx_state = RX_READ_CRC_LO;
                }
                else
                {
                    s_rx_state = RX_READ_PAYLOAD;
                }
            }
            break;

        case RX_READ_PAYLOAD:
            s_rx_buf[s_rx_idx++] = byte;
            if (s_rx_idx == (size_t)(UART_HEADER_BYTES + s_expected_payload))
            {
                s_rx_state = RX_READ_CRC_LO;
            }
            break;

        case RX_READ_CRC_LO:
            s_rx_crc_lo = byte;
            s_rx_state = RX_READ_CRC_HI;
            break;

        case RX_READ_CRC_HI:
        {
            uint16_t rx_crc = (uint16_t)s_rx_crc_lo | ((uint16_t)byte << 8);
            size_t body_len = UART_HEADER_BYTES + s_expected_payload;
            uint16_t calc_crc = crc16_ccitt(s_rx_buf, body_len);

            if (rx_crc == calc_crc)
            {
                handle_valid_packet();
            }
            else
            {
                uint16_t seq = read_u16_le(&s_rx_buf[6]);
                send_simple_reply(s_rx_buf[3], STATUS_ERR_CRC, seq, 0);
            }
            s_rx_state = RX_WAIT_MAGIC_LO;
            break;
        }

        default:
            s_rx_state = RX_WAIT_MAGIC_LO;
            break;
    }
}

void uart_proto_feed_bytes(const uint8_t *data, size_t len)
{
    for (size_t i = 0; i < len; i++)
    {
        uart_proto_feed_byte(data[i]);
    }
}

