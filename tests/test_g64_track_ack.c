// The real g64.c: every head step must be acknowledged to warp mode, also onto a
// half-track the image leaves empty, or warp stops to wait for a track that never comes.
#include <assert.h>
#include <stdio.h>
#undef NULL
#include "../src/bios/bios.h"
#undef C1541_STATUS
#undef C1541_TRACK_LEN
#undef C1541_TRACK_ACK
#undef TARGET_0
#undef TARGET_20
#undef TARGET_24
#undef TARGET_28
#undef TARGET_2C
static uint32_t reg_status, track_len, track_ack, slot, offset, address, length, commands;
static uint32_t *target_0(void) { static uint32_t t; if (t == 0x636D0180) commands++; t = 0x6F6B0000; return &t; }
#define C1541_STATUS (&reg_status)
#define C1541_TRACK_LEN (&track_len)
#define C1541_TRACK_ACK (&track_ack)
#define TARGET_0 target_0()
#define TARGET_20 (&slot)
#define TARGET_24 (&offset)
#define TARGET_28 (&address)
#define TARGET_2C (&length)

volatile uint32_t timer_ticks;
uint8_t updated_slots;
osd_mode_t osd_mode = OSD_OFF;
volatile uint8_t osd_dirty;
void osd_printf(int x, int y, const char *fmt, ...) { (void)x; (void)y; (void)fmt; }
void bridge_ds_read(uint16_t s, uint32_t o, uint32_t l, uint8_t *d) { (void)s; (void)o; (void)l; (void)d; }
uint16_t bridge_ds_get_uint16(uint16_t s, uint32_t o) { (void)s; (void)o; return 7692; }

#include "../src/bios/g64.c"

int main(void) {
  g64_loaded = 1;
  for (int t = 0; t < 70; t += 2) track_offsets[t] = 684 + 2 + t * 4000;  // whole tracks only
  for (uint32_t t = 0; t < 70; t++) {
    reg_status = t;
    commands = 0;
    g64_irq();
    target_0();
    assert(track_ack == (0x80 | t));
    assert(track_len == (t & 1 ? 0 : 7692));
    assert(commands == (t & 1 ? 0 : 1));
  }
  printf("test_g64_track_ack: 70 head steps acknowledged\n");
  return 0;
}
