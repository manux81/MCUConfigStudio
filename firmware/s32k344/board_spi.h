/*
 * FRDM-A-S32K344 SD-SPI polling port glue.
 */

#ifndef S32_BOARD_SPI_H
#define S32_BOARD_SPI_H

#include "board.h"

#if S32_HAS_FATFS
int board_spi_init(void);
#endif

#endif /* S32_BOARD_SPI_H */
