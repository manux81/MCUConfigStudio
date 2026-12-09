"""Host register-memory checks for a generated custom project; never accesses hardware.
Usage: python tools/verify_custom_runtime.py GENERATED_PROJECT
Requires a POSIX host compiler and the real NXP headers already in that project.
"""
import re,subprocess,sys,tempfile
from pathlib import Path
HARNESS=r'''
#include <assert.h>
#include <sys/mman.h>
#include <stdint.h>
#include "studio_hal.c"
uint32_t board_millis(void){static uint32_t n=0xFFFFFF00u;return n++;}
int board_init(void){return 0;}
void board_delay(uint32_t ms){(void)ms;}
int main(void){
 void *region=mmap((void *)0x40000000u,0x500000u,PROT_READ|PROT_WRITE,MAP_ANON|MAP_PRIVATE|MAP_FIXED,-1,0);
 assert(region==(void *)0x40000000u);
 enabled_can=3;enabled_spi=3;enabled_uart=15;enabled_adc=3;
 /* Byte order and ID encoding of standard and extended transmit frames. */
 StudioCanFrame f={.id=0x123,.length=8,.data={0,1,2,3,4,5,6,7}};
 mailbox(0,0)[0]=8u<<24;
 assert(studio_can_send(0,&f)==0);
 assert(mailbox(0,0)[1]==0x123u<<18);
 assert(mailbox(0,0)[2]==0x00010203u && mailbox(0,0)[3]==0x04050607u);
 assert(studio_can_send(0,&f)==STUDIO_BUSY);
 f.id=0x1ABCDEFF;f.extended=1;f.rtr=1;f.length=0;mailbox(1,0)[0]=8u<<24;
 assert(studio_can_send(1,&f)==0);assert(mailbox(1,0)[1]==f.id);
 assert((mailbox(1,0)[0]&((1u<<21)|(1u<<20)))==((1u<<21)|(1u<<20)));
 f.length=9;assert(studio_can_send(1,&f)==STUDIO_ARGUMENT);
 /* Decode a received frame using the same original driver against memory. */
 can[0]->IFLAG1=2;mailbox(0,1)[0]=(2u<<24)|(8u<<16);mailbox(0,1)[1]=0x456u<<18;
 mailbox(0,1)[2]=0x11223344u;mailbox(0,1)[3]=0x55667788u;
 assert(studio_can_receive(0,&f)==0);assert(f.id==0x456 && f.length==8 && !f.extended);
 assert(f.data[0]==0x11 && f.data[7]==0x88);
 /* GPIO APIs reject unselected pads and preserve byte addressing. */
 gpio_outputs[0]=1u<<2;assert(studio_gpio_write(2,1)==0);
 assert(R8(0x40291301u)==1 && studio_gpio_read(2)==1);
 assert(studio_gpio_write(3,1)==STUDIO_ARGUMENT);
 /* SPI frequency uses CCR1 on this IP; round down to the requested limit. */
 assert(studio_spi_speed(0,400000)==0);
 unsigned pre=(spi[0]->TCR&LPSPI_TCR_PRESCALE_MASK)>>LPSPI_TCR_PRESCALE_SHIFT;
 unsigned set=(spi[0]->CCR1&LPSPI_CCR1_SCKSET_MASK)>>LPSPI_CCR1_SCKSET_SHIFT;
 unsigned hold=(spi[0]->CCR1&LPSPI_CCR1_SCKHLD_MASK)>>LPSPI_CCR1_SCKHLD_SHIFT;
 assert((24000000u>>pre)/(set+hold+2)<=400000u);
 /* Timeouts terminate across the uint32 tick wrap; no MMIO model fakes a transfer. */
 spi[0]->SR=0;uint8_t byte=0;
 assert(studio_spi_transfer(0,&byte,0,1,1000)==STUDIO_TIMEOUT);
 assert(studio_uart_read(0,&byte,1,10)==STUDIO_TIMEOUT);
 assert(studio_i2c_transfer(2,0x20,0,0,0,0,10)==STUDIO_ARGUMENT);
 assert(studio_adc_read(0,8,0,10)==STUDIO_ARGUMENT);
 *(volatile uint32_t *)&adc[0]->PCDR[2]=ADC_PCDR_VALID_MASK|(1234u<<3);
 uint16_t sample=0;assert(studio_adc_read(0,2,&sample,10)==0 && sample==1234u);
 /* PWM has defined inactive behavior and checks duty bounds. */
 pwm_period[12]=960;assert(studio_pwm_duty(12,500)==0);
 assert(IP_EMIOS_0->CH.UC[12].B==481);
 assert(studio_pwm_duty(12,0)==0 && IP_EMIOS_0->CH.UC[12].C==0);
 assert(studio_pwm_duty(12,1000)==STUDIO_ARGUMENT);
 return 0;
}
'''

def verify(directory):
    directory=Path(directory).resolve()
    with tempfile.TemporaryDirectory(prefix='studio-runtime-check-') as temporary:
        root=Path(temporary)
        # Rebase peripheral addresses above 4 GiB for 64-bit hosts; keep all
        # register offsets, masks and driver operations unchanged.
        def rebase(text):
            return re.sub(r'0x40[0-4][0-9A-Fa-f]{5}[uU]?',lambda m:hex(int(m[0].rstrip('uU'),16)+0x100000000)+'ULL',text)
        for header in (directory/'Drivers/RTD/BaseNXP/header').glob('*.h'):
            text=header.read_text()
            text=re.sub(r'(#define\s+IP_\w+_BASE\s+)([^\n]+)',lambda m:m[1]+rebase(m[2]),text)
            (root/header.name).write_text(text)
        (root/'studio_hal.c').write_text(rebase((directory/'src/studio_hal.c').read_text()))
        (root/'check.c').write_text(rebase(HARNESS))
        command=['cc','-std=c11','-Wall','-Wextra','-Werror','-D_GCC_C_S32K3XX_',
            '-I'+str(root),'-I'+str(directory/'include'),'-I'+str(directory/'generated/RTD'),
            '-I'+str(directory/'Drivers/RTD/BaseNXP/include'),'-I'+str(directory/'Drivers/RTD/BaseNXP/header'),
            str(root/'check.c'),'-o',str(root/'check')]
        subprocess.run(command,check=True)
        subprocess.run([str(root/'check')],check=True,timeout=15)
    print('Host register-memory checks passed: CAN encode/decode, GPIO, SPI divider, ADC result scaling, timeout wrap and PWM bounds. No hardware accessed.')

if __name__=='__main__':verify(sys.argv[1])
