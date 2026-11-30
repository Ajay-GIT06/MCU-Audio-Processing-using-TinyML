#include "hal_data.h"

extern void ra6e2_baremetal_app(void);

void hal_entry(void)
{
    ra6e2_baremetal_app();
}
