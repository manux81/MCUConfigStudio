/* S32K344 polling drivers using the user's NXP RTD 7.0.1 device headers.
 * Register definitions: NXP S32K344_*.h; sequences cross-checked with RTD IP
 * implementations. This is a bounded polling backend, not a generated RTD stack.
 * Only studio_init owns clocks/pins; all APIs run serialized in foreground.
 */
#include "studio_hal.h"
#include "studio_config.h"
#include "S32K344_LPSPI.h"
#include "S32K344_LPUART.h"
#include "S32K344_LPI2C.h"
#include "S32K344_FLEXCAN.h"
#include "S32K344_ADC.h"
#include "S32K344_EMIOS.h"
#include <string.h>
#define R32(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define R8(a) (*(volatile uint8_t *)(uintptr_t)(a))
static LPSPI_Type *const spi[]=IP_LPSPI_BASE_PTRS;
static LPUART_Type *const uart[]=IP_LPUART_BASE_PTRS;
static LPI2C_Type *const i2c[]=IP_LPI2C_BASE_PTRS;
static FLEXCAN_Type *const can[]=IP_FLEXCAN_BASE_PTRS;
static ADC_Type *const adc[]=IP_ADC_BASE_PTRS;
static uint32_t enabled_spi,enabled_uart,enabled_i2c,enabled_can,enabled_adc;
static uint32_t gpio_outputs[8],gpio_inputs[8];
volatile int studio_init_status=STUDIO_BUSY;
volatile unsigned studio_init_stage;
static int expired(uint32_t start,uint32_t timeout){return (uint32_t)(board_millis()-start)>=timeout;}
static int wait_bits(volatile const uint32_t *reg,uint32_t mask,uint32_t value,uint32_t timeout)
{
 uint32_t start=board_millis(),budget=2000000u;
 do {if((*reg&mask)==value)return STUDIO_OK;}while(--budget && !expired(start,timeout));
 return STUDIO_TIMEOUT;
}
static int __attribute__((unused)) gate(unsigned partition,unsigned collection,uint32_t bits)
{
 uintptr_t base=0x402DC000u+partition*0x200u;
 R32(base+0x130u+collection*4u)|=bits;
 R32(base+4u)|=1u;R32(0x402DC000u)=0x5AF0u;R32(0x402DC000u)=0xA50Fu;
 if(wait_bits((volatile uint32_t *)(base+4u),1u,0u,100u))return STUDIO_TIMEOUT;
 return wait_bits((volatile uint32_t *)(base+0x110u+collection*4u),bits,bits,100u);
}
static int __attribute__((unused)) rmw(uintptr_t address,uint32_t mask,uint32_t value)
{
 R32(address)=(R32(address)&~mask)|(value&mask);
 return (R32(address)&mask)==(value&mask)?0:STUDIO_ERROR;
}
int studio_gpio_write(unsigned index,int high)
{
 if(index>=256u || !(gpio_outputs[index/32]&(1u<<(index%32))))return STUDIO_ARGUMENT;
 R8(0x40291300u+(index^3u))=(uint8_t)!!high;return 0;
}
int studio_gpio_read(unsigned index)
{
 if(index>=256u || !((gpio_inputs[index/32]|gpio_outputs[index/32])&(1u<<(index%32))))return STUDIO_ARGUMENT;
 return R8((gpio_outputs[index/32]&(1u<<(index%32))?0x40291300u:0x40291500u)+(index^3u))&1u;
}
int studio_spi_speed(unsigned n,uint32_t hz)
{
 if(n>=6u || !(enabled_spi&(1u<<n)) || !hz)return STUDIO_ARGUMENT;
 LPSPI_Type *b=spi[n];uint32_t kernel=n?12000000u:24000000u,pre,cycles=0;
 if(wait_bits(&b->SR,LPSPI_SR_MBF_MASK,0,100))return STUDIO_TIMEOUT;
 for(pre=0;pre<8;pre++){uint32_t source=kernel>>pre;cycles=(source+hz-1)/hz;if(cycles<2)cycles=2;if(cycles<=512)break;}
 if(pre==8)return STUDIO_ARGUMENT;
 uint32_t control=b->CR,command=b->TCR;b->CR=0;b->CCR=0x01010000u;b->CCR1=LPSPI_CCR1_SCKSET((cycles-2)/2)|LPSPI_CCR1_SCKHLD((cycles-2)-(cycles-2)/2);
 b->CR=control;b->TCR=(command&~LPSPI_TCR_PRESCALE_MASK)|LPSPI_TCR_PRESCALE(pre);return 0;
}
int studio_spi_transfer(unsigned n,const uint8_t *tx,uint8_t *rx,size_t count,uint32_t timeout)
{
 if(n>=6u || !(enabled_spi&(1u<<n)) || (!tx&&!rx&&count))return STUDIO_ARGUMENT;
 LPSPI_Type *b=spi[n];uint32_t start=board_millis();
 for(size_t j=0;j<count;j++){
  while(!(b->SR&LPSPI_SR_TDF_MASK))if(expired(start,timeout))goto timeout;
  b->TDR=tx?tx[j]:255u;
  while(!(b->SR&LPSPI_SR_RDF_MASK))if(expired(start,timeout))goto timeout;
  uint8_t v=(uint8_t)b->RDR;if(rx)rx[j]=v;
  if(b->SR&(LPSPI_SR_TEF_MASK|LPSPI_SR_REF_MASK))goto timeout;
 }
 while(b->SR&LPSPI_SR_MBF_MASK)if(expired(start,timeout))goto timeout;
 return 0;
 timeout:b->CR|=LPSPI_CR_RTF_MASK|LPSPI_CR_RRF_MASK;b->SR=LPSPI_SR_TEF_MASK|LPSPI_SR_REF_MASK;return STUDIO_TIMEOUT;
}
int studio_uart_write(unsigned n,const uint8_t *data,size_t count,uint32_t timeout)
{
 if(n>=16u || !(enabled_uart&(1u<<n)) || (!data&&count))return STUDIO_ARGUMENT;
 uint32_t start=board_millis();
 for(size_t j=0;j<count;j++){while(!(uart[n]->STAT&LPUART_STAT_TDRE_MASK))if(expired(start,timeout))return STUDIO_TIMEOUT;uart[n]->DATA=data[j];}
 while(!(uart[n]->STAT&LPUART_STAT_TC_MASK))if(expired(start,timeout))return STUDIO_TIMEOUT;
 return 0;
}
int studio_uart_read(unsigned n,uint8_t *data,size_t count,uint32_t timeout)
{
 if(n>=16u || !(enabled_uart&(1u<<n)) || (!data&&count))return STUDIO_ARGUMENT;
 uint32_t start=board_millis();
 for(size_t j=0;j<count;j++){
  while(!(uart[n]->STAT&LPUART_STAT_RDRF_MASK))if(expired(start,timeout))return STUDIO_TIMEOUT;
  uint32_t status=uart[n]->STAT;data[j]=(uint8_t)uart[n]->DATA;
  if(status&(LPUART_STAT_OR_MASK|LPUART_STAT_NF_MASK|LPUART_STAT_FE_MASK|LPUART_STAT_PF_MASK)){
   uart[n]->STAT=status&(LPUART_STAT_OR_MASK|LPUART_STAT_NF_MASK|LPUART_STAT_FE_MASK|LPUART_STAT_PF_MASK);return STUDIO_ERROR;}
 }
 return 0;
}
static int i2c_wait(LPI2C_Type *b,uint32_t mask,uint32_t start,uint32_t timeout)
{
 for(;;){uint32_t s=b->MSR;if(s&(LPI2C_MSR_NDF_MASK|LPI2C_MSR_ALF_MASK|LPI2C_MSR_FEF_MASK|LPI2C_MSR_PLTF_MASK))return STUDIO_ERROR;
 if(s&mask)return 0;if(expired(start,timeout))return STUDIO_TIMEOUT;}
}
static int i2c_command(LPI2C_Type *b,unsigned command,unsigned value,uint32_t start,uint32_t timeout)
{
 int rc=i2c_wait(b,LPI2C_MSR_TDF_MASK,start,timeout);if(rc)return rc;b->MTDR=LPI2C_MTDR_CMD(command)|LPI2C_MTDR_DATA(value);return 0;
}
int studio_i2c_transfer(unsigned n,uint8_t address,const uint8_t *tx,size_t nt,uint8_t *rx,size_t nr,uint32_t timeout)
{
 if(n>=2u || !(enabled_i2c&(1u<<n)) || address>127u || nt>65535u || nr>256u || (!tx&&nt)||(!rx&&nr))return STUDIO_ARGUMENT;
 LPI2C_Type *b=i2c[n];uint32_t start=board_millis();int rc;
 if(b->MSR&(LPI2C_MSR_MBF_MASK|LPI2C_MSR_BBF_MASK))return STUDIO_BUSY;
 b->MSR=0x7F00u;
 rc=i2c_command(b,4,(address<<1)|(!nt&&nr?1:0),start,timeout);if(rc)goto fail;
 for(size_t j=0;j<nt;j++){rc=i2c_command(b,0,tx[j],start,timeout);if(rc)goto fail;}
 if(nr){
  if(nt){rc=i2c_command(b,4,(address<<1)|1u,start,timeout);if(rc)goto fail;}
  rc=i2c_command(b,1,(unsigned)nr-1u,start,timeout);if(rc)goto fail;
  for(size_t j=0;j<nr;j++){rc=i2c_wait(b,LPI2C_MSR_RDF_MASK,start,timeout);if(rc)goto fail;rx[j]=(uint8_t)b->MRDR;}
 }
 rc=i2c_command(b,2,0,start,timeout);if(rc)goto fail;
 rc=i2c_wait(b,LPI2C_MSR_SDF_MASK,start,timeout);if(rc)goto fail;
 b->MSR=LPI2C_MSR_SDF_MASK;return 0;
 fail:
 /* Request STOP unless arbitration was lost; reset FIFOs before the next call. */
 b->MCR|=LPI2C_MCR_RTF_MASK|LPI2C_MCR_RRF_MASK;
 if(!(b->MSR&LPI2C_MSR_ALF_MASK)){
  b->MTDR=LPI2C_MTDR_CMD(2);
  (void)wait_bits(&b->MSR,LPI2C_MSR_MBF_MASK,0,2);
 }
 b->MSR=0x7F00u;return rc;
}
static volatile uint32_t *mailbox(unsigned n,unsigned mb){return (volatile uint32_t *)((uintptr_t)can[n]+0x80u+16u*mb);}
static int __attribute__((unused)) can_init(unsigned n,uint32_t timing,unsigned maxmb)
{
 FLEXCAN_Type *b=can[n];int rc;
 b->MCR&=~FLEXCAN_MCR_MDIS_MASK;
 rc=wait_bits(&b->MCR,FLEXCAN_MCR_LPMACK_MASK,0,100);if(rc)return rc;
 b->MCR|=FLEXCAN_MCR_SOFTRST_MASK;
 rc=wait_bits(&b->MCR,FLEXCAN_MCR_SOFTRST_MASK,0,100);if(rc)return rc;
 b->MCR=FLEXCAN_MCR_FRZ_MASK|FLEXCAN_MCR_HALT_MASK|FLEXCAN_MCR_IRMQ_MASK|FLEXCAN_MCR_SRXDIS_MASK|FLEXCAN_MCR_MAXMB(maxmb-1u);
 rc=wait_bits(&b->MCR,FLEXCAN_MCR_FRZACK_MASK,FLEXCAN_MCR_FRZACK_MASK,100);if(rc)return rc;
 b->CTRL1=timing;b->CTRL2|=FLEXCAN_CTRL2_EACEN_MASK|FLEXCAN_CTRL2_WRMFRZ_MASK;
 volatile uint32_t *ram=mailbox(n,0);for(unsigned j=0;j<maxmb*4u;j++)ram[j]=0;
 for(unsigned j=0;j<maxmb;j++)b->RXIMR[j]=0;
 b->RXMGMASK=0;b->RX14MASK=0;b->RX15MASK=0;b->RXFGMASK=0;
 b->CTRL2&=~FLEXCAN_CTRL2_WRMFRZ_MASK;
 b->IMASK1=0;b->IMASK2=0;b->IFLAG1=0xFFFFFFFFu;b->IFLAG2=0xFFFFFFFFu;
 mailbox(n,0)[0]=8u<<24; /* TX inactive */
 b->RXIMR[1]=1u<<30;b->RXIMR[2]=1u<<30; /* distinguish standard/extended, accept all IDs and RTR */
 mailbox(n,1)[0]=4u<<24;mailbox(n,2)[0]=(4u<<24)|(1u<<21);
 b->MCR&=~FLEXCAN_MCR_HALT_MASK;
 return wait_bits(&b->MCR,FLEXCAN_MCR_FRZACK_MASK,0,100);
}
int studio_can_send(unsigned n,const StudioCanFrame *f)
{
 if(n>=6u || !(enabled_can&(1u<<n)) || !f || f->length>8u || f->id>(f->extended?0x1FFFFFFFu:0x7FFu))return STUDIO_ARGUMENT;
 volatile uint32_t *mb=mailbox(n,0);if(((mb[0]>>24)&15u)!=8u)return STUDIO_BUSY;
 if(can[n]->ESR1&FLEXCAN_ESR1_BOFFINT_MASK)return STUDIO_ERROR;
 mb[1]=f->extended?f->id:f->id<<18;
 uint32_t words[2]={0};for(unsigned j=0;j<f->length;j++)words[j/4]|=(uint32_t)f->data[j]<<(24-8*(j%4));
 mb[2]=words[0];mb[3]=words[1];can[n]->IFLAG1=1u;
 mb[0]=(12u<<24)|((uint32_t)f->length<<16)|(f->extended?((1u<<21)|(1u<<22)):0)|(f->rtr?(1u<<20):0);return 0;
}
int studio_can_receive(unsigned n,StudioCanFrame *f)
{
 if(n>=6u || !(enabled_can&(1u<<n)) || !f)return STUDIO_ARGUMENT;
 for(unsigned k=1;k<=2;k++)if(can[n]->IFLAG1&(1u<<k)){
  volatile uint32_t *mb=mailbox(n,k);uint32_t cs=mb[0];unsigned code=(cs>>24)&15u;
  if(code==1u)return STUDIO_BUSY;
  if(code!=2u && code!=6u){(void)can[n]->TIMER;can[n]->IFLAG1=1u<<k;continue;}
  f->extended=(cs>>21)&1u;f->rtr=(cs>>20)&1u;f->length=(cs>>16)&15u;if(f->length>8)f->length=8;
  f->id=f->extended?mb[1]&0x1FFFFFFFu:(mb[1]>>18)&0x7FFu;
  uint32_t words[2]={mb[2],mb[3]};for(unsigned j=0;j<f->length;j++)f->data[j]=(uint8_t)(words[j/4]>>(24-8*(j%4)));
  (void)can[n]->TIMER;can[n]->IFLAG1=1u<<k;
  mb[0]=(4u<<24)|(k==2u?1u<<21:0);return code==6u?STUDIO_ERROR:0;
 }
 return STUDIO_BUSY;
}
static int __attribute__((unused)) adc_init(unsigned n)
{
 ADC_Type *b=adc[n];b->MCR=ADC_MCR_PWDN_MASK;
 b->IMR=0;b->CIMR0=0;b->CIMR1=0;b->CIMR2=0;b->NCMR0=0;b->NCMR1=0;b->NCMR2=0;
 b->CTR0=ADC_CTR0_INPSAMP(16);b->CTR1=ADC_CTR1_INPSAMP(16);b->CTR2=ADC_CTR2_INPSAMP(16);
 b->MCR=0; /* half AIPS_PLAT clock, software trigger, one-shot, right aligned */
 if(wait_bits(&b->MSR,ADC_MSR_ADCSTATUS_MASK,0,100))return STUDIO_TIMEOUT;
 b->CALBISTREG=ADC_CALBISTREG_RESN(1)|ADC_CALBISTREG_NR_SMPL(3)|ADC_CALBISTREG_AVG_EN_MASK|ADC_CALBISTREG_TEST_FAIL_MASK;
 b->CAL2&=~ADC_CAL2_ENX_MASK;
 b->CALBISTREG|=ADC_CALBISTREG_TEST_EN_MASK;
 if(wait_bits(&b->CALBISTREG,ADC_CALBISTREG_C_T_BUSY_MASK,0,1000))return STUDIO_TIMEOUT;
 return b->CALBISTREG&ADC_CALBISTREG_TEST_FAIL_MASK?STUDIO_ERROR:0;
}
int studio_adc_read(unsigned n,unsigned channel,uint16_t *value,uint32_t timeout)
{
 if(n>=3u || !(enabled_adc&(1u<<n)) || channel>=8u || !(studio_adc_channels[n]&(1u<<channel)) || !value)return STUDIO_ARGUMENT;
 ADC_Type *b=adc[n];uint32_t bit=1u<<channel;
 b->NCMR0=bit;b->CEOCFR0=0xFFu;
 b->MCR|=ADC_MCR_NSTART_MASK;
 int rc=wait_bits(&b->CEOCFR0,bit,bit,timeout);
 if(rc){b->MCR|=ADC_MCR_ABORTCHAIN_MASK;return rc;}
 uint32_t sample=b->PCDR[channel];
 if(!(sample&ADC_PCDR_VALID_MASK))return STUDIO_ERROR;
 /* RTD S32K3 wrapper: 15-bit result representation, 12-bit conversion. */
 *value=(uint16_t)((sample&0x7FFFu)>>3);return 0;
}
static uint32_t pwm_period[24];
int studio_pwm_duty(unsigned ch,unsigned duty)
{
 if(ch>=24u || !pwm_period[ch] || duty>1000u)return STUDIO_ARGUMENT;
 /* Inactive output stays in GPIO mode for exactly 0%, avoiding narrow pulses. */
 if(duty==0){IP_EMIOS_0->CH.UC[ch].C=0;return 0;}
 if(duty==1000u)return STUDIO_ARGUMENT; /* use GPIO for a constant active level */
 IP_EMIOS_0->CH.UC[ch].A=1;IP_EMIOS_0->CH.UC[ch].B=1u+pwm_period[ch]*duty/1000u;
 IP_EMIOS_0->CH.UC[ch].C=eMIOS_C_BSL(studio_pwm_bus[ch])|eMIOS_C_MODE(0x60)|eMIOS_C_EDPOL_MASK;
 return 0;
}
static int generated_init(void)
{
@CUSTOM_INIT@
 return 0;
}
int studio_init(void)
{
 studio_init_stage=1;int rc=board_init();if(rc)return studio_init_status=rc;
 studio_init_stage=2;rc=generated_init();studio_init_status=rc;
 if(!rc)studio_init_stage=100;
 return rc;
}
__attribute__((weak)) void studio_application_poll(void){}
