/* Foreground-only frame parser, ordered TinyML processing and two-credit replay cache. */
#include "uart_protocol.h"
#include "tinyml_enhancer.h"
#include "crc16.h"
#include <string.h>
#include <stdbool.h>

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

/* Keep one reply per outstanding credit. A retransmitted hop must never advance
 * the neural history twice. Store the complete request to reject conflicting reuse. */
typedef struct
{
    uint8_t request[UART_HEADER_BYTES + UART_MAX_PAYLOAD_BYTES];
    uint8_t reply[UART_MAX_PACKET_BYTES];
    size_t reply_len;
    uint16_t seq;
    bool valid;
} cached_hop_t;

static cached_hop_t s_cache[2];
static uint16_t s_expected_seq;
static bool s_stream_ready;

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
    size_t len = build_packet(tx_buf, cmd, 3U, status, seq, 0, cycles, NULL);
    s_tx_cb(tx_buf, len);
}

static uint32_t s_core_hz;

void uart_proto_set_core_clock(uint32_t hz)
{
    s_core_hz = hz;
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
        case CMD_RELEASE_INFO:
        {
            const int16_t release[2] = { 0x4553, 0x0301 };
            uint8_t reply[UART_HEADER_BYTES + 4U + UART_CRC_BYTES];
            size_t len = build_packet(reply, cmd, 3U, STATUS_OK,
                                      seq, 2U, s_core_hz, release);
            if (s_tx_cb) s_tx_cb(reply, len);
            break;
        }

        case CMD_PING:
            send_simple_reply(CMD_PING, STATUS_OK, seq, 0);
            break;

        case CMD_RESET_STREAM:
            if (mode != 3U || sample_count || payload_bytes)
            {
                send_simple_reply(cmd, STATUS_ERR_UNSUPPORTED_MODE, seq, 0);
                break;
            }
            tinyml_enhancer_reset();
            memset(s_cache, 0, sizeof(s_cache));
            s_expected_seq = 1U;
            s_stream_ready = true;
            send_simple_reply(cmd, STATUS_OK, seq, 0);
            break;

        case CMD_PROCESS_CHUNK:
        case CMD_FLUSH_TAIL:
        {
            if (mode != 3U || sample_count != UART_MAX_CHUNK_SAMPLES ||
                payload_bytes != UART_MAX_PAYLOAD_BYTES)
            {
                send_simple_reply(cmd, STATUS_ERR_LEN, seq, 0);
                break;
            }
            cached_hop_t *slot = &s_cache[seq % 2U];
            if (slot->valid && slot->seq == seq)
            {
                if (memcmp(slot->request, s_rx_buf, UART_HEADER_BYTES + payload_bytes) != 0)
                    send_simple_reply(cmd, STATUS_CONFLICT, seq, 0);
                else if (s_tx_cb)
                    s_tx_cb(slot->reply, slot->reply_len);
                break;
            }
            if (!s_stream_ready || seq != s_expected_seq)
            {
                send_simple_reply(cmd, STATUS_SEQUENCE, seq, 0);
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
            size_t processed = tinyml_enhancer_process_hop(in_pcm, out_pcm);
            uint32_t t1 = s_cycles_cb ? s_cycles_cb() : 0U;
            if (processed != sample_count)
            {
                send_simple_reply(cmd, STATUS_ERR_LEN, seq, 0);
                break;
            }
            uint32_t cycles = t1 - t0;

            slot->reply_len = build_packet(slot->reply,
                                            cmd,
                                            3U,
                                            STATUS_OK,
                                            seq,
                                            (uint16_t)processed,
                                            cycles,
                                            out_pcm);
            memcpy(slot->request, s_rx_buf, UART_HEADER_BYTES + payload_bytes);
            slot->valid = true;
            slot->seq = seq;
            s_expected_seq++;
            if (s_tx_cb)
            {
                s_tx_cb(slot->reply, slot->reply_len);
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
    s_stream_ready = false;
    memset(s_cache, 0, sizeof(s_cache));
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

