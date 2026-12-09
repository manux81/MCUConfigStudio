/* S32K344 polling application interface. No concurrent RTD/IP driver ownership. */
#ifndef STUDIO_HAL_H
#define STUDIO_HAL_H
#include <stdint.h>
#include <stddef.h>
#include "board.h"
enum { STUDIO_OK=0, STUDIO_ERROR=-1, STUDIO_TIMEOUT=-2, STUDIO_ARGUMENT=-3, STUDIO_BUSY=-4 };
typedef struct {uint32_t id; uint8_t length,extended,rtr,data[8];} StudioCanFrame;
int studio_init(void);
int studio_gpio_write(unsigned pad_index,int high);
int studio_gpio_read(unsigned pad_index);
int studio_spi_speed(unsigned instance,uint32_t hz);
int studio_spi_transfer(unsigned instance,const uint8_t *tx,uint8_t *rx,size_t count,uint32_t timeout_ms);
int studio_uart_write(unsigned instance,const uint8_t *data,size_t count,uint32_t timeout_ms);
int studio_uart_read(unsigned instance,uint8_t *data,size_t count,uint32_t timeout_ms);
/* 7-bit address, repeated START between optional write and read. Foreground only. */
int studio_i2c_transfer(unsigned instance,uint8_t address,const uint8_t *tx,size_t tx_count,uint8_t *rx,size_t rx_count,uint32_t timeout_ms);
int studio_can_send(unsigned instance,const StudioCanFrame *frame);
int studio_can_receive(unsigned instance,StudioCanFrame *frame);
int studio_adc_read(unsigned instance,unsigned channel,uint16_t *value,uint32_t timeout_ms);
/* eMIOS0 output channels use counter A (23) or local bus B (8). */
int studio_pwm_duty(unsigned channel,unsigned per_mille);
extern volatile int studio_init_status;
extern volatile unsigned studio_init_stage;
void studio_application_poll(void);
#endif
