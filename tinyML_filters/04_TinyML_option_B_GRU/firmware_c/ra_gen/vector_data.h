/* Minimal project ICU vector allocation. Pair with vector_data.c. */
#ifndef VECTOR_DATA_H
#define VECTOR_DATA_H
#ifdef __cplusplus
        extern "C" {
        #endif
/* Number of interrupts allocated */
#ifndef VECTOR_DATA_IRQ_COUNT
#define VECTOR_DATA_IRQ_COUNT    (3)
#endif
/* Reserved ICU slots for this minimal project. Keep these three together. */
#define PIPE_RX_IRQ ((IRQn_Type)0)
#define PIPE_TX_IRQ ((IRQn_Type)1)
#define PIPE_ERR_IRQ ((IRQn_Type)2)
void pipeline_rx_isr(void);
void pipeline_tx_isr(void);
void pipeline_error_isr(void);

/* Vector table allocations */
/* The number of entries required for the ICU vector table. */
#define BSP_ICU_VECTOR_NUM_ENTRIES (3)

#ifdef __cplusplus
        }
        #endif
#endif /* VECTOR_DATA_H */
