#ifndef S32_SD_SPI_H
#define S32_SD_SPI_H
#include <stdint.h>
#include <stddef.h>
/* Dedicated SPI bus. Mode 0, MSB first, software CS held across calls.
 * All callbacks are required. transfer is full-duplex and bounded in time.
 * millis must advance without interrupts; delay_ms must work before disk init. */
typedef struct {
    int (*transfer)(uint8_t tx, uint8_t *rx);
    void (*select)(int selected);
    int (*set_hz)(uint32_t hz);
    uint32_t (*millis)(void);
    void (*delay_ms)(uint32_t ms);
} SdSpiPort;
int sd_spi_bind(const SdSpiPort *port, uint32_t run_hz);
void sd_spi_removed(void);
#endif
