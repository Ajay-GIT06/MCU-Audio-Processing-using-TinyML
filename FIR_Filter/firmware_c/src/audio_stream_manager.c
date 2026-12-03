/**
 * @file audio_stream_manager.c
 * @brief Coordinates data movement between UART packet protocol and FIR filter
 * engine.
 */

#include "audio_stream_manager.h"
#include "bsp_timer.h"
#include "coefficients.h"
#include <string.h>


static uint8_t s_active_channels = 2U;
static audio_stream_stats_t s_stats;
static uint16_t s_last_sequence = 0xFFFFU;
static bool s_stream_active = false;
static fir_filter_t s_fir_filter;

bool audio_stream_manager_init(uint8_t channels) {
  if ((channels != 1U) && (channels != 2U)) {
    return false;
  }

  s_active_channels = channels;
  memset(&s_stats, 0, sizeof(s_stats));
  s_last_sequence = 0xFFFFU;
  s_stream_active = false;

  return fir_filter_init(&s_fir_filter, FILTER_TAPS, FILTER_NUM_TAPS,
                         s_active_channels);
}

void audio_stream_manager_reset(void) {
  s_stats.stream_resets++;
  s_last_sequence = 0xFFFFU;
  s_stream_active = true;

  fir_filter_reset(&s_fir_filter);
}

size_t audio_stream_manager_process_packet(const protocol_packet_t *rx_pkt,
                                           protocol_packet_t *tx_pkt) {
  if ((rx_pkt == NULL) || (tx_pkt == NULL)) {
    return 0U;
  }

  /* 1. Handle Reset Command */
  if (rx_pkt->header.msg_type == MSG_TYPE_RESET) {
    audio_stream_manager_reset();

    return protocol_build_packet(tx_pkt, MSG_TYPE_ACK, rx_pkt->header.stream_id,
                                 rx_pkt->header.seq_num, 0U, NULL, 0U);
  }

  /* 2. Handle Audio Data Block */
  if (rx_pkt->header.msg_type == MSG_TYPE_DATA) {
    uint16_t frame_count = rx_pkt->header.frame_count;
    uint16_t payload_len = rx_pkt->header.payload_len;

    /* Verify sequence ordering */
    if (s_stream_active && (s_last_sequence != 0xFFFFU)) {
      uint16_t expected_seq = (uint16_t)(s_last_sequence + 1U);
      if (rx_pkt->header.seq_num != expected_seq) {
        s_stats.sequence_errors++;
      }
    }
    s_last_sequence = rx_pkt->header.seq_num;
    s_stream_active = true;

    const int16_t *src = (const int16_t *)rx_pkt->payload;
    int16_t *dst = (int16_t *)tx_pkt->payload;

    /* Profile filter kernel execution time */
    uint32_t t_start = bsp_timer_get_us();

    fir_filter_process(&s_fir_filter, src, dst, frame_count);

    uint32_t elapsed_us = bsp_timer_get_us() - t_start;

    /* Update performance telemetry */
    s_stats.blocks_processed++;
    s_stats.frames_processed += frame_count;
    s_stats.last_process_time_us = elapsed_us;
    if (elapsed_us > s_stats.max_process_time_us) {
      s_stats.max_process_time_us = elapsed_us;
    }

    /* Build ACK reply with filtered PCM samples */
    return protocol_build_packet(tx_pkt, MSG_TYPE_ACK, rx_pkt->header.stream_id,
                                 rx_pkt->header.seq_num, frame_count,
                                 (const uint8_t *)dst, payload_len);
  }

  /* 3. Unknown message type: Return Error Packet */
  return protocol_build_packet(tx_pkt, MSG_TYPE_ERROR, rx_pkt->header.stream_id,
                               rx_pkt->header.seq_num, 0U, NULL, 0U);
}

const audio_stream_stats_t *audio_stream_manager_get_stats(void) {
  return &s_stats;
}