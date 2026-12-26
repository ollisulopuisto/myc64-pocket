"""Cycle-level checks of the C64 core's Amaranth RTL (VIC-II, CIA, 6510 port).

Needs only `pip install amaranth`; the T65 CPU is replaced by a scripted bus
master, so no VHDL tools are involved.

Usage: python3 tests/test_c64_rtl.py [unittest arguments]
"""
import pathlib
import sys
import unittest
import warnings

warnings.simplefilter("ignore", DeprecationWarning)
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "src/fpga/core/myc64-rtl"))

from amaranth import *
from amaranth.sim import Simulator

import cpu6510
import myc64
from cia import Cia
from vicii import VicII

LINE = 504  # 8 MHz pixels per raster line (63 cycles)


def run(dut, process):
  sim = Simulator(dut)
  sim.add_clock(1e-6)
  sim.add_testbench(process)
  sim.run()


class VicBench:
  """Drives a VicII with the 1 MHz phases and a flat memory image."""

  def __init__(self, mem=None):
    self.dut = VicII()
    self.mem = mem or (lambda addr: 0)
    self.t = 0
    self.pending = None

  async def step(self, ctx):
    d = self.dut
    phase = self.t % 8
    ctx.set(d.clk_8mhz_en, 1)
    ctx.set(d.clk_1mhz_ph1_en, phase == 7)
    ctx.set(d.clk_1mhz_ph2_en, phase == 3)
    ctx.set(d.i_data, self.mem(ctx.get(d.o_addr)))
    await ctx.tick()
    self.t += 1

  async def access(self, ctx, addr, data=None):
    d = self.dut
    while self.t % 8 != 0:
      await self.step(ctx)
    ctx.set(d.i_reg_cs, 1)
    ctx.set(d.i_reg_addr, addr & 0x3f)
    ctx.set(d.i_reg_we, data is not None)
    ctx.set(d.i_reg_data, data or 0)
    for _ in range(3):
      await self.step(ctx)
    value = ctx.get(d.o_reg_data)
    await self.step(ctx)
    ctx.set(d.i_reg_cs, 0)
    ctx.set(d.i_reg_we, 0)
    return value

  async def poke(self, ctx, addr, data):
    await self.access(ctx, addr, data)

  async def peek(self, ctx, addr):
    return await self.access(ctx, addr)

  async def to_line(self, ctx, line):
    """Runs until raster line `line` begins."""
    y = self.y
    while ctx.get(y) == line:
      await self.step(ctx)
    while ctx.get(y) != line:
      await self.step(ctx)

  @property
  def y(self):
    return self._y


def vic(mem=None):
  """A VicII bench whose raster counter is observable through $D011/$D012."""
  bench = VicBench(mem)
  raster = Signal(9)
  # The raster position is only reachable through the registers, so follow the
  # line ends: o_hsync pulses once per line and o_vsync marks line 0.
  m = Module()
  m.submodules.vic = bench.dut
  with m.If(bench.dut.o_hsync):
    m.d.sync += raster.eq(Mux(raster == 311, 0, raster + 1))
  bench._y = raster
  bench.top = m
  return bench


class VicTests(unittest.TestCase):
  def stolen(self, den):
    b = vic()

    async def tb(ctx):
      await b.poke(ctx, 0xd011, 0x0b | (0x10 if den else 0))
      await b.to_line(ctx, 0x33)
      n = 0
      for _ in range(LINE):
        n += ctx.get(b.dut.o_steal_bus)
        await b.step(ctx)
      b.result = n

    run(b.top, tb)
    return b.result

  def test_bad_line_steals_the_bus_when_the_screen_is_on(self):
    self.assertGreater(self.stolen(True), 300)

  def test_no_bad_lines_when_the_screen_is_off(self):
    self.assertEqual(self.stolen(False), 0)

  def test_blanking_and_restoring_the_display_uses_the_frame_latch(self):
    b = vic()  # No sprite DMA: count only CPU stalls due to bad lines.

    async def stolen(ctx, line):
      await b.to_line(ctx, line)
      count = 0
      for _ in range(LINE):
        count += ctx.get(b.dut.o_steal_bus)
        await b.step(ctx)
      return count

    async def tb(ctx):
      await b.poke(ctx, 0xd011, 0x1b)  # DEN on, YSCROLL 3.
      enabled = await stolen(ctx, 0x33)
      await b.poke(ctx, 0xd011, 0x0b)  # Too late to stop bad lines in this frame.
      already_latched = await stolen(ctx, 0x3b)
      blanked = await stolen(ctx, 0x33)  # Next frame, after line $30.
      await b.poke(ctx, 0xd011, 0x1b)  # Too late to start them in this frame.
      still_blanked = await stolen(ctx, 0x3b)
      restored = await stolen(ctx, 0x33)
      b.result = (enabled, already_latched, blanked, still_blanked, restored)

    run(b.top, tb)
    enabled, _, _, _, _ = b.result
    self.assertGreater(enabled, 300)
    self.assertEqual(b.result, (enabled, enabled, 0, 0, enabled))

  def sprite_lines(self, expand):
    # Pointer block 0x3f8.. -> 1, sprite data all ones.
    b = vic(lambda a: 1 if (a & 0x3f8) == 0x3f8 else 0xff)

    async def tb(ctx):
      await b.poke(ctx, 0xd000, 100)
      await b.poke(ctx, 0xd001, 100)
      await b.poke(ctx, 0xd027, 7)
      await b.poke(ctx, 0xd017, 1 if expand else 0)
      await b.poke(ctx, 0xd021, 0)
      await b.poke(ctx, 0xd015, 1)
      await b.poke(ctx, 0xd018, 0x10)
      await b.poke(ctx, 0xd020, 0)
      await b.poke(ctx, 0xd011, 0x1b)
      await b.poke(ctx, 0xd016, 0x08)
      await b.to_line(ctx, 95)
      lines = 0
      for _ in range(60):
        seen = False
        for _ in range(LINE):
          seen |= ctx.get(b.dut.o_color) == 7
          await b.step(ctx)
        lines += seen
      b.result = lines

    run(b.top, tb)
    return b.result

  def test_sprite_is_21_lines_high(self):
    self.assertEqual(self.sprite_lines(False), 21)

  def test_y_expanded_sprite_is_42_lines_high(self):
    self.assertEqual(self.sprite_lines(True), 42)

  def test_ecm_text_foreground_hides_a_sprite_behind_it(self):
    # Solid characters: every graphics pixel is foreground, sprite is behind.
    b = vic(lambda a: 1 if (a & 0x3f8) == 0x3f8 else 0x5ff)

    async def tb(ctx):
      for reg, value in ((0xd000, 150), (0xd001, 100), (0xd027, 7), (0xd015, 1), (0xd01b, 1),
                         (0xd018, 0x10), (0xd016, 0x08), (0xd011, 0x5b)):
        await b.poke(ctx, reg, value)
      await b.to_line(ctx, 105)
      colors = set()
      for _ in range(LINE * 4):
        colors.add(ctx.get(b.dut.o_color))
        await b.step(ctx)
      b.result = colors, await b.peek(ctx, 0xd01f)

    run(b.top, tb)
    colors, collision = b.result
    self.assertIn(5, colors)  # the characters are there
    self.assertNotIn(7, colors)  # and cover the sprite
    self.assertEqual(collision & 1, 1)

  def test_collision_irq_fires_once_until_the_latch_is_read(self):
    b = vic(lambda a: 1 if (a & 0x3f8) == 0x3f8 else 0xff)

    async def tb(ctx):
      for reg, value in ((0xd000, 100), (0xd002, 100), (0xd001, 60), (0xd003, 60), (0xd015, 3), (0xd018, 0x10)):
        await b.poke(ctx, reg, value)
      await b.to_line(ctx, 64)
      first = await b.peek(ctx, 0xd019)
      await b.poke(ctx, 0xd019, 0x0f)
      await b.to_line(ctx, 67)
      second = await b.peek(ctx, 0xd019)
      latch = await b.peek(ctx, 0xd01e)
      await b.to_line(ctx, 70)
      third = await b.peek(ctx, 0xd019)
      b.result = first, second, latch, third

    run(b.top, tb)
    first, second, latch, third = b.result
    self.assertEqual(first & 4, 4)
    self.assertEqual(second & 4, 0, "acknowledged interrupt came back without a new collision")
    self.assertEqual(latch, 3)
    self.assertEqual(third & 4, 4, "reading the latch must re-arm the interrupt")

  def test_acknowledge_does_not_swallow_a_simultaneous_interrupt(self):
    # Acknowledge the collision interrupt on every cycle around the raster
    # interrupt; the raster interrupt was never acknowledged after it fired.
    for offset in range(0, 24, 8):
      b = vic()

      async def tb(ctx):
        await b.poke(ctx, 0xd012, 20)
        await b.to_line(ctx, 19)
        while not ctx.get(b.dut.o_hsync):
          await b.step(ctx)
        for _ in range(offset):
          await b.step(ctx)
        await b.poke(ctx, 0xd019, 0x06)
        await b.to_line(ctx, 22)
        b.result = await b.peek(ctx, 0xd019)

      run(b.top, tb)
      self.assertEqual(b.result & 1, 1, offset)

  def test_idle_lines_show_the_idle_byte_not_the_last_character(self):
    # FLD: moving YSCROLL ahead of the raster keeps the VIC idle from line 0x33.
    def mem(a):
      return 0 if (a & 0x3fff) == 0x3fff else 0x5ff

    b = vic(mem)

    async def tb(ctx):
      for reg, value in ((0xd018, 0x10), (0xd016, 0x08), (0xd021, 2), (0xd020, 0), (0xd011, 0x1b)):
        await b.poke(ctx, reg, value)
      await b.to_line(ctx, 0x3a)  # last line of the first row
      line_y = 0x3b
      colors = set()
      for _ in range(6):
        await b.poke(ctx, 0xd011, 0x18 | ((line_y + 2) & 7))
        await b.to_line(ctx, line_y)
        line_y += 1
        if line_y > 0x3d:
          for _ in range(300):
            if ctx.get(b.dut.o_visib):
              colors.add(ctx.get(b.dut.o_color))
            await b.step(ctx)
      b.result = colors

    run(b.top, tb)
    self.assertIn(2, b.result)
    self.assertNotIn(5, b.result)


class CiaTests(unittest.TestCase):
  def bench(self, body):
    dut = Cia()

    async def step(ctx, n=1):
      for _ in range(n):
        await ctx.tick()

    async def access(ctx, addr, data=None):
      ctx.set(dut.i_cs, 1)
      ctx.set(dut.i_addr, addr)
      ctx.set(dut.i_we, data is not None)
      ctx.set(dut.i_data, data or 0)
      await ctx.delay(1e-8)
      value = ctx.get(dut.o_data)
      await ctx.tick()
      ctx.set(dut.i_cs, 0)
      ctx.set(dut.i_we, 0)
      return value

    async def tb(ctx):
      ctx.set(dut.clk_1mhz_ph_en, 1)
      self.result = await body(ctx, access, step, dut)

    run(dut, tb)
    return self.result

  TENTH = 98525  # PHI2 cycles in 1/10 s on a PAL machine

  def tod(self, hr, mn, sec, tenths, wait, cra=0x80):
    async def body(ctx, access, step, dut):
      await access(ctx, 14, cra)
      for reg, value in ((11, hr), (10, mn), (9, sec), (8, tenths)):
        await access(ctx, reg, value)
      await step(ctx, wait)
      return [await access(ctx, reg) for reg in (11, 10, 9, 8)]

    return self.bench(body)

  def test_tod_reads_back_what_was_set(self):
    self.assertEqual(self.tod(0x91, 0x23, 0x45, 0x6, 10), [0x91, 0x23, 0x45, 0x6])

  def test_tod_counts_tenths_from_the_50hz_input(self):
    self.assertEqual(self.tod(0x01, 0x00, 0x00, 0x0, self.TENTH * 2 + 1000), [0x01, 0x00, 0x00, 0x2])

  def test_tod_carries_from_tenths_to_hours_and_flips_am_pm(self):
    self.assertEqual(self.tod(0x11, 0x59, 0x59, 0x9, self.TENTH + 1000), [0x92, 0x00, 0x00, 0x0])
    self.assertEqual(self.tod(0x12 & 0x1f, 0x59, 0x59, 0x9, 0)[1:], [0x59, 0x59, 0x9])
    self.assertEqual(self.tod(0x09, 0x59, 0x59, 0x9, self.TENTH + 1000), [0x10, 0x00, 0x00, 0x0])

  def test_tod_is_held_while_the_hours_are_written_and_latched_while_read(self):
    async def body(ctx, access, step, dut):
      await access(ctx, 14, 0x80)
      for reg, value in ((11, 1), (10, 0), (9, 0)):
        await access(ctx, reg, value)
      await step(ctx, self.TENTH + 1000)
      held = [await access(ctx, reg) for reg in (11, 10, 9, 8)]
      await access(ctx, 8, 0)
      await access(ctx, 11)
      await step(ctx, self.TENTH + 1000)
      latched = await access(ctx, 8)
      live = await access(ctx, 8)
      return held[3], latched, live

    self.assertEqual(self.bench(body), (0, 0, 1))

  def test_tod_alarm_raises_the_interrupt(self):
    async def body(ctx, access, step, dut):
      await access(ctx, 15, 0x80)  # writes go to the alarm
      for reg, value in ((11, 1), (10, 0), (9, 0), (8, 1)):
        await access(ctx, reg, value)
      await access(ctx, 15, 0)
      await access(ctx, 14, 0x80)
      await access(ctx, 13)  # the half-written alarm may have matched already
      await access(ctx, 13, 0x84)
      for reg, value in ((11, 1), (10, 0), (9, 0), (8, 0)):
        await access(ctx, reg, value)
      before = ctx.get(dut.o_irq)
      await step(ctx, self.TENTH + 1000)
      after = ctx.get(dut.o_irq)
      return before, after, await access(ctx, 13)

    self.assertEqual(self.bench(body), (0, 1, 0x84))


class SystemTests(unittest.TestCase):
  def bench(self, body):
    cpus = []

    class Cpu(cpu6510.Cpu6510):
      """The 6510's I/O port with a scripted bus master in place of the T65."""

      def __init__(self):
        super().__init__()
        self.bus = Signal(16), Signal(8), Signal()
        cpus.append(self)

      def elaborate(self, platform):
        keep = self.bus
        real = cpu6510.Instance

        def instance(name, **ports):
          m = Module()
          m.d.comb += [ports["o_A"].eq(keep[0]), ports["o_DO"].eq(keep[1]), ports["o_R_W_n"].eq(~keep[2])]
          self.di = ports["i_DI"]
          return m

        cpu6510.Instance = instance
        try:
          return cpu6510.Cpu6510.elaborate(self, platform)
        finally:
          cpu6510.Instance = real

    real = myc64.Cpu6510
    myc64.Cpu6510 = Cpu
    try:
      dut = myc64.MyC64()
      fragment = Fragment.get(dut, None)
    finally:
      myc64.Cpu6510 = real
    ram = {}

    async def cycle(ctx, addr, data=None):
      """One CPU cycle; returns the byte the CPU sees."""
      a, d, we = cpus[0].bus
      for phase in range(8):
        ctx.set(dut.i_clk_1mhz_ph1_en, phase == 7)
        ctx.set(dut.i_clk_1mhz_ph2_en, phase == 3)
        if phase == 0:
          ctx.set(a, addr)
          ctx.set(d, data or 0)
          ctx.set(we, data is not None)
        # RAM: registered read data, as the block RAM in core_top.
        ba = ctx.get(dut.o_bus_addr)
        if ctx.get(dut.o_ram_main_we):
          ram[ba] = ctx.get(dut.o_ram_main_data)
        value = ctx.get(cpus[0].di)
        await ctx.tick()
        ctx.set(dut.i_ram_main_data, ram.get(ba, ba & 0xff ^ 0xa5))
      return value

    async def tb(ctx):
      ctx.set(dut.i_ce, 1)
      for _ in range(4):
        await cycle(ctx, 0x2000)
      self.result = await body(ctx, cycle, ram, dut)

    run(fragment, tb)
    return self.result

  def test_port_inputs_read_high_so_no_tape_key_is_pressed(self):
    async def body(ctx, cycle, ram, dut):
      await cycle(ctx, 0, 0x2f)
      await cycle(ctx, 1, 0x37)
      return await cycle(ctx, 1), await cycle(ctx, 0)

    self.assertEqual(self.bench(body), (0x37, 0x2f))

  def test_port_write_leaves_the_vic_byte_in_ram(self):
    async def body(ctx, cycle, ram, dut):
      seen = []
      for data in (0x2f, 0x37):
        # The byte on the bus at the end of the VIC-II's half cycle.
        a = data == 0x37
        await cycle(ctx, 0x2000)
        await cycle(ctx, int(a), data)
        seen.append(ram[int(a)])
      await cycle(ctx, 0x0002, 0x5a)
      seen.append(ram[2])
      return seen

    first, second, normal = self.bench(body)
    # Refresh/pointer fetches come from the background pattern, never the CPU.
    self.assertNotEqual(first, 0x2f)
    self.assertNotEqual(second, 0x37)
    self.assertEqual(normal, 0x5a)


if __name__ == "__main__":
  unittest.main()
