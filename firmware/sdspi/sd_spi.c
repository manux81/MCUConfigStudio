/* SD v2 SPI block driver for FatFs. Single owner, polling, 512-byte sectors.
 * Supports SDSC v2 and SDHC/SDXC with FAT volumes. MMC/SD v1 are rejected.
 * Single-block commands keep the implementation bounded and simple.
 * Protocol reference: https://elm-chan.org/docs/mmc/mmc_e.html */
#include "sd_spi.h"
#include "ff.h"
#include "diskio.h"
#include <string.h>
static SdSpiPort io;
static DSTATUS state=STA_NOINIT;
static uint32_t speed;
static LBA_t sectors;
static int block_addressed, failed;
static uint8_t xfer(uint8_t b) {
    uint8_t r=0xff;
    if (failed || io.transfer(b,&r)!=0) failed=1;
    return r;
}
static void release(void) { io.select(0); (void)xfer(0xff); }
static int wait_ready(uint32_t timeout) {
    uint32_t start=io.millis();
    do { if (xfer(0xff)==0xff && !failed) return 1; }
    while (!failed && (uint32_t)(io.millis()-start)<timeout);
    return 0;
}
static uint8_t crc7(const uint8_t *p,size_t n) {
    uint8_t crc=0;
    while(n--) { uint8_t d=*p++; for(unsigned i=0;i<8;i++) {
        crc<<=1; if ((d^crc)&0x80) crc^=9; d<<=1;
    }}
    return (uint8_t)((crc<<1)|1);
}
static uint16_t crc16(uint16_t crc,uint8_t b) {
    crc^=(uint16_t)b<<8;
    for(unsigned i=0;i<8;i++) crc=(uint16_t)((crc&0x8000)?(crc<<1)^0x1021:crc<<1);
    return crc;
}
static uint8_t command(unsigned cmd,uint32_t arg) {
    release(); io.select(1);
    if (!wait_ready(500)) return 0xff;
    uint8_t packet[6]={ (uint8_t)(0x40|cmd),(uint8_t)(arg>>24),
        (uint8_t)(arg>>16),(uint8_t)(arg>>8),(uint8_t)arg,0 };
    packet[5]=crc7(packet,5);
    for(unsigned i=0;i<6;i++) (void)xfer(packet[i]);
    for(unsigned i=0;i<10;i++) { uint8_t r=xfer(0xff); if (!(r&0x80)) return r; }
    return 0xff;
}
static int receive(uint8_t *p,size_t n) {
    uint32_t start=io.millis(); uint8_t token;
    do { token=xfer(0xff); if(token!=0xff) break; }
    while(!failed && (uint32_t)(io.millis()-start)<500);
    if (failed || token!=0xfe) return 0;
    uint16_t crc=0;
    for(size_t i=0;i<n;i++) { p[i]=xfer(0xff);crc=crc16(crc,p[i]); }
    uint16_t got=(uint16_t)xfer(0xff)<<8;got|=xfer(0xff);
    return !failed && crc==got;
}
int sd_spi_bind(const SdSpiPort *p,uint32_t run_hz) {
    if(!p || !p->transfer || !p->select || !p->set_hz || !p->millis || !p->delay_ms || run_hz<100000 || run_hz>25000000) return -1;
    io=*p;speed=run_hz;state=STA_NOINIT;sectors=0;failed=0;io.select(0);return 0;
}
void sd_spi_removed(void) { state=STA_NOINIT;sectors=0; }
DSTATUS disk_status(BYTE drive) { return drive ? STA_NOINIT : state; }
DSTATUS disk_initialize(BYTE drive) {
    if(drive || !io.transfer) return STA_NOINIT;
    state=STA_NOINIT;sectors=0;failed=0;block_addressed=0;
    io.select(0);
    if(io.set_hz(400000)!=0) return state;
    io.delay_ms(10);
    for(unsigned i=0;i<10;i++) (void)xfer(0xff); /* 80 clocks with CS high */
    if(command(0,0)!=1 || command(8,0x1aa)!=1) goto done;
    uint32_t r7=0;
    for(unsigned i=0;i<4;i++) r7=(r7<<8)|xfer(0xff);
    if(r7!=0x1aa) goto done;
    uint32_t start=io.millis();uint8_t r;
    do {
        if(command(55,0)!=1) goto done;
        r=command(41,0x40000000);
        if(r==0) break;
        if(r!=1 || failed) goto done;
    } while((uint32_t)(io.millis()-start)<2000);
    if(r!=0 || command(58,0)!=0) goto done;
    uint32_t ocr=0;
    for(unsigned i=0;i<4;i++) ocr=(ocr<<8)|xfer(0xff);
    if(!(ocr&0x80000000u) || !(ocr&0x00300000u)) goto done;
    block_addressed=(ocr&0x40000000u)!=0;
    if(!block_addressed && command(16,512)!=0) goto done;
    uint8_t csd[16];
    if(command(9,0)!=0 || !receive(csd,sizeof csd)) goto done;
    if((csd[0]>>6)==1) {
        uint32_t size=((uint32_t)(csd[7]&63)<<16)|((uint32_t)csd[8]<<8)|csd[9];
        uint64_t count=((uint64_t)size+1)*1024;
        if(count>0xffffffffu) goto done; /* 32-bit LBA configuration */
        sectors=(LBA_t)count;
    } else if((csd[0]>>6)==0 && !block_addressed) {
        uint32_t size=((uint32_t)(csd[6]&3)<<10)|((uint32_t)csd[7]<<2)|(csd[8]>>6);
        unsigned bits=(csd[5]&15)+(((csd[9]&3)<<1)|(csd[10]>>7))+2;
        if(bits<9 || bits>31) goto done;
        uint64_t count=((uint64_t)size+1)<<(bits-9);
        if(count>0xffffffffu) goto done;
        sectors=(LBA_t)count;
    } else goto done;
    release();
    if(failed || !sectors || io.set_hz(speed)!=0) goto done;
    state=0;
done:
    release();if(failed) state=STA_NOINIT;
    return state;
}
static int valid(BYTE drive,LBA_t sector,UINT count) {
    return !drive && count && sector<sectors && count<=sectors-sector;
}
static uint32_t address(LBA_t sector) { return block_addressed?(uint32_t)sector:(uint32_t)sector*512u; }
DRESULT disk_read(BYTE drive,BYTE *buffer,LBA_t sector,UINT count) {
    if(drive || !buffer || !count) return RES_PARERR;
    if(state) return RES_NOTRDY;
    if(!valid(drive,sector,count)) return RES_PARERR;
    for(UINT i=0;i<count;i++) {
        if(command(17,address(sector+i))!=0 || !receive(buffer+512u*i,512)) {
            release();if(failed) state=STA_NOINIT;return RES_ERROR;
        }
    }
    release();return RES_OK;
}
#if !FF_FS_READONLY
DRESULT disk_write(BYTE drive,const BYTE *buffer,LBA_t sector,UINT count) {
    if(drive || !buffer || !count) return RES_PARERR;
    if(state) return RES_NOTRDY;
    if(!valid(drive,sector,count)) return RES_PARERR;
    for(UINT i=0;i<count;i++) {
        if(command(24,address(sector+i))!=0 || !wait_ready(500)) goto error;
        (void)xfer(0xff);(void)xfer(0xfe);uint16_t crc=0;
        for(unsigned j=0;j<512;j++) {uint8_t b=buffer[512u*i+j];crc=crc16(crc,b);(void)xfer(b);}
        (void)xfer((uint8_t)(crc>>8));(void)xfer((uint8_t)crc);
        if((xfer(0xff)&31)!=5 || !wait_ready(1000)) goto error;
    }
    release();return RES_OK;
error:
    release();if(failed) state=STA_NOINIT;return RES_ERROR;
}
#endif
DRESULT disk_ioctl(BYTE drive,BYTE cmd,void *buffer) {
    if(drive) return RES_PARERR;
    if(state) return RES_NOTRDY;
    if(cmd==CTRL_SYNC) {io.select(1);int ok=wait_ready(1000);release();return ok?RES_OK:RES_ERROR;}
    if(!buffer) return RES_PARERR;
    switch(cmd) {
        case GET_SECTOR_COUNT:*(LBA_t*)buffer=sectors;return RES_OK;
        case GET_SECTOR_SIZE:*(WORD*)buffer=512;return RES_OK;
        case GET_BLOCK_SIZE:*(DWORD*)buffer=1;return RES_OK;
        default:return RES_PARERR;
    }
}
