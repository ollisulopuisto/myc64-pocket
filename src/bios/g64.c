/*
 * Copyright (C) 2024 Markus Lavin (https://www.zzzconsulting.se/)
 *
 * All rights reserved.
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program.  If not, see <https://www.gnu.org/licenses/>.
 *
 */

#include "bios.h"

#define G64_NUM_TRACKS 84
#define G64_TRACK_OFFSET_TABLE 12

static uint32_t track_offsets[G64_NUM_TRACKS];
static volatile uint16_t track_sizes[G64_NUM_TRACKS];

static volatile uint8_t track_no = 0xff;
static volatile uint8_t led_on;
static volatile uint8_t motor_on;
static volatile uint8_t g64_loaded = 0;

static volatile uint32_t status_bar_timeout;

static void load_track(uint8_t track_id) {
  // Empty half-tracks have offset 0: avoid a blocking wait and zero-length bridge read.
  if (!track_offsets[track_id]) {
    *C1541_TRACK_LEN = 0;
    *C1541_TRACK_ACK = 0x80 | track_id; // nothing to fetch: warp mode need not wait
    return;
  }
  while ((*TARGET_0 >> 16) != 0x6F6B)
    ;

  // On-demand lazy fetch & cache: if track size hasn't been fetched yet, read
  // the 16-bit track length prefix once and cache it in track_sizes[track_id].
  // Subsequent seeks to this track reuse the cached value with 0 bridge overhead.
  if (track_sizes[track_id] == 0) {
    track_sizes[track_id] =
        bridge_ds_get_uint16(G64_SLOT_ID, track_offsets[track_id] - 2);
  }

  // Write to track size register before we fire off the refill
  *C1541_TRACK_LEN = track_sizes[track_id];

  *TARGET_20 = G64_SLOT_ID;             // slot-id
  *TARGET_24 = track_offsets[track_id]; // slot-offset
  *TARGET_28 = 0x90000000;              // DP track memory
  *TARGET_2C = track_sizes[track_id];   // length
  *TARGET_0 = 0x636D0180;
  // Wait for the DMA so warp mode can be told the track is in place
  while ((*TARGET_0 >> 16) != 0x6F6B)
    ;
  *C1541_TRACK_ACK = 0x80 | track_id;
}

void load_g64() {
  // Batch read the entire 84-entry track offset table (336 bytes) in a single
  // bridge transaction instead of 84 individual 4-byte transactions. Because
  // track_offsets is a 4-byte aligned uint32_t buffer and 336 is word-aligned,
  // bridge_ds_read hits the fast 32-bit copy path, cutting 83 bridge transactions
  // and eliminating ~415 hardware register accesses/polling loops in the IRQ handler.
  bridge_ds_read(G64_SLOT_ID, G64_TRACK_OFFSET_TABLE, sizeof(track_offsets),
                 (uint8_t *)track_offsets);
  for (unsigned i = 0; i < G64_NUM_TRACKS; i++) {
    if (track_offsets[i])
      track_offsets[i] += 2; // skip the 16 bit track length field (if defined)
  }

  // Reset track sizes for lazy on-demand loading. Eliminates 35-84 scalar
  // bridge transactions (up to 420 register writes and 84 blocking spin loops)
  // during disk insertion inside the IRQ handler.
  for (unsigned i = 0; i < G64_NUM_TRACKS; i++) {
    track_sizes[i] = 0;
  }

  track_no = 0xff;
  g64_loaded = 1;
}

void g64_irq() {
  if (updated_slots & (1 << G64_SLOT_ID)) {
    load_g64();
    return;
  }

  if (!g64_loaded)
    return;

  uint8_t prev_led = led_on;
  uint8_t prev_motor = motor_on;
  uint8_t prev_track = track_no;

  uint32_t status = *C1541_STATUS;
  uint8_t req_track_no = status & 0x7f;
  led_on = (status >> 7) & 1;
  motor_on = (status >> 8) & 1;
  if (req_track_no != track_no) {
    load_track(req_track_no);
    track_no = req_track_no;
  }

  if (osd_mode == OSD_OFF || osd_mode == OSD_STATUS_BAR) {
    if (led_on || motor_on) {
      if (osd_mode != OSD_STATUS_BAR)
        osd_dirty = 1;
      osd_mode = OSD_STATUS_BAR;
      status_bar_timeout = timer_ticks + 300;
    }

    if (osd_mode == OSD_STATUS_BAR && timer_ticks > status_bar_timeout) {
      osd_mode = OSD_OFF;
    }
  }

  if (osd_mode == OSD_STATUS_BAR &&
      (prev_led != led_on || prev_motor != motor_on || prev_track != track_no)) {
    osd_dirty = 1;
  }
}

void g64_draw_status_bar() {
  osd_printf(0, 0, "[G64 MOTOR:%c LED:%c TRACK:$%x%s] ", motor_on ? '1' : '0',
             led_on ? '1' : '0', track_no,
             (*C1541_STATUS & C1541_STATUS_WARP) ? " WARP" : "");
}
