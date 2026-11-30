/* Project IRQ allocation for the minimal RA6E2 build. Restore this pair
 * (vector_data.c and .h) after FSP generation in a fresh workspace. */
#include "bsp_api.h"

BSP_DONT_REMOVE const fsp_vector_t g_vector_table[BSP_ICU_VECTOR_NUM_ENTRIES]
    BSP_PLACE_IN_SECTION(BSP_SECTION_APPLICATION_VECTORS) =
{
    pipeline_rx_isr,
    pipeline_tx_isr,
    pipeline_error_isr
};

const bsp_interrupt_event_t g_interrupt_event_link_select[BSP_ICU_VECTOR_NUM_ENTRIES] =
{
    ELC_EVENT_SCI0_RXI,
    ELC_EVENT_SCI0_TXI,
    ELC_EVENT_SCI0_ERI
};
