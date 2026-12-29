#include "bios.h"

uint32_t bridge_ds_get_length(uint16_t slot_id) {
  volatile uint32_t *p = BRIDGE_DS_TABLE;

  for (unsigned idx = 0; idx < 32; idx++) {
    uint16_t ds_slot_id = p[idx * 2 + 0] & 0xffff;
    uint32_t ds_length = p[idx * 2 + 1];
    if (ds_slot_id == slot_id)
      return ds_length;
  }
  return 0;
}

uint16_t bridge_ds_get_uint16(uint16_t slot_id, uint32_t offset) {
  volatile uint16_t *p = (volatile uint16_t *)0x70000000;
  *TARGET_20 = slot_id; // slot-id
  *TARGET_24 = offset;  // slot-offset
  *TARGET_28 = (uint32_t)p;
  *TARGET_2C = 2; // length
  *TARGET_0 = 0x636D0180;
  while ((*TARGET_0 >> 16) != 0x6F6B)
    ; // XXX: Maybe should read in one go and check the actual status as well.
  return *p;
}

uint32_t bridge_ds_get_uint32(uint16_t slot_id, uint32_t offset) {
  volatile uint32_t *p = (volatile uint32_t *)0x70000000;
  *TARGET_20 = slot_id; // slot-id
  *TARGET_24 = offset;  // slot-offset
  *TARGET_28 = (uint32_t)p;
  *TARGET_2C = 4; // length
  *TARGET_0 = 0x636D0180;
  while ((*TARGET_0 >> 16) != 0x6F6B)
    ;
  return *p;
}

void bridge_ds_read(uint16_t slot_id, uint32_t offset, uint32_t length,
                    uint8_t *dst) {
  const uint32_t buf_size = BRIDGE_DPRAM_SIZE;

  while (length > 0) {
    uint32_t chunk_size = MIN(length, buf_size);
    *TARGET_20 = slot_id;
    *TARGET_24 = offset;
    *TARGET_28 = 0x70000000;
    *TARGET_2C = chunk_size;
    *TARGET_0 = 0x636D0180;
    while ((*TARGET_0 >> 16) != 0x6F6B)
      ;

    volatile uint8_t *p = (volatile uint8_t *)0x70000000;

    // The external-memory bridge only supports byte write strobes. Keep these
    // stores volatile and byte-sized; aligned 32-bit stores are dropped.
    // DPRAM at 0x70000000 is always word-aligned, so reading it a 32-bit word
    // at a time cuts volatile bus reads by 75% for any dst alignment.
    volatile const uint32_t *sp = (volatile const uint32_t *)p;
    volatile uint8_t *dst_bytes = (volatile uint8_t *)dst;
    uint32_t words = chunk_size >> 2;
    for (uint32_t idx = 0; idx < words; idx++) {
      uint32_t w = sp[idx];
      dst_bytes[0] = (uint8_t)w;
      dst_bytes[1] = (uint8_t)(w >> 8);
      dst_bytes[2] = (uint8_t)(w >> 16);
      dst_bytes[3] = (uint8_t)(w >> 24);
      dst_bytes += 4;
    }
    volatile uint8_t *tail = (volatile uint8_t *)(sp + words);
    for (uint32_t idx = 0; idx < (chunk_size & 3); idx++) {
      *dst_bytes++ = tail[idx];
    }
    dst += chunk_size;

    length -= chunk_size;
    offset += chunk_size;
  }
}
