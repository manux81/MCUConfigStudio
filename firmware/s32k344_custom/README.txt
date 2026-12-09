# Custom S32K344 FIRC polling application

This profile generates executable initialization and polling APIs for the selected
GPIO, Classical CAN0/1, LPSPI0/1, LPUART0..3, LPI2C0/1, precision ADC0/1 and eMIOS0
PWM routes. It uses the user's NXP startup/linker and device headers. Peripheral APIs are
local polling drivers; GPIO levels are set before output enable.
It is not a complete RTD driver stack or a port of the BMS application.

Build: cmake --preset Debug && cmake --build --preset Debug
Outputs: ELF, HEX, BIN and link map in build/Debug.
No automatic flashing occurs. Use a debugger/probe configured for the custom PCB.

studio_init() initializes FIRC (48 MHz core, 24 MHz platform, 12 MHz slow), pins,
a 1-ms SysTick, bus controllers, ADC calibration and PWM counters. main.c invokes
it and exposes studio_init_status/studio_init_stage for debugging. Init failures
stop application polling. Override studio_application_poll() to run application
logic; all polling APIs are foreground-only and require serialization.

include/studio_hal.h exposes GPIO read/write, blocking SPI/UART/I2C with timeouts,
CAN transmit/receive mailboxes, single-channel ADC conversions, and PWM duty.
include/studio_signals.h provides named pad indices. SPI software CS remains under
application control; keep it asserted across the complete external-device command.
I2C takes unshifted 7-bit addresses and supports repeated START with <=256 read bytes.
CAN uses TX MB0, standard RX MB1 and extended RX MB2, accepting all identifiers;
application code must poll receive often enough to avoid overrun. No interrupts
or DMA are generated except SysTick. CAN transmit acceptance does not mean bus ACK.
ADC API indices are physical precision P0..P7; use the saved project for net names
and acquisition order. No DMA/continuous-acquisition behavior is implied.
PWM uses eMIOS0 OPWMB with explicit shared counter period/bus settings; startup
0% leaves channels inactive, and studio_pwm_duty accepts 0..999 per mille.

FatFs User-defined intentionally generates unimplemented USER_* disk primitives in
src/user_diskio.c. Complete them with the SD card protocol driver and the provided
SPI/GPIO APIs; controller initialization alone does not implement an SD block device.
main does not mount or format media. ffconf.h is generated in include.

Defaults inferred where the IOC is silent are recorded in project notes. Review
GPIO initial levels, UART baud rates, I2C speeds, PWM periods, SPI modes, voltages
and external clock requirements before running on a PCB. FIRC limits SPI0 to 12 MHz
and SPI1 to 6 MHz in this profile. No PLL, external watchdog/SBC, RTC, flash service,
BMS protection/control logic, or DMA is generated. Unsupported configurations are
rejected instead of being silently retained as metadata-only peripherals.

Compilation is a software verification step. Physical operation, oscillator
accuracy, analog acquisition quality, transceiver enable and board electrical
behavior have not been established by these checks. Vendor files are copied from
the local RTD installation with notices and provenance; do not commit them to Git.
