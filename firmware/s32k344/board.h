/*
 * FRDM-A-S32K344 FIRC polling profile board interface.
 */

#ifndef S32_BOARD_H
#define S32_BOARD_H

#include <stdint.h>

#define S32_HAS_FATFS	@FATFS@

int board_init(void);
int board_clock_config(void);
int board_gpio_config(void);
#if S32_HAS_FATFS
int board_spi_config(void);
#endif
uint32_t board_millis(void);
void board_delay(uint32_t ms);

/* Application status observable through the onboard debugger. */
extern volatile int s32_demo_status;

#endif /* S32_BOARD_H */
