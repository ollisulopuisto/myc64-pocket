# Changelog

Changes of this fork, newest first. Upstream is markus-zzz/myc64-pocket.

## [v26.12.30.1] - 2026-12-30

Work from October that never reached a release, now on top of the current core:

- Save states (Memories) and sleep. A state holds the C64, the 1541, memory,
  sound registers and cartridge memory. Reinsert the same disk or cartridge
  before loading a state. States from the October test builds do not load.
- Warp while a disk loads (menu: Warp, on by default).
- Retro Replay cartridges and a freeze button (L + R + Select).
- 1541 drive sounds, if you add the sample file.
- R + a face button types LOAD, RUN, LIST or the directory command.
- The menu shows the current settings, and every load starts from cleared
  memory.
- L and R are only pedals in Driving mode.
- Not tried on a Pocket in this combination.

## [v26.12.23.1] - 2026-12-23

- Programs that blank the screen to go faster now do: with the display off the
  video chip no longer stops the processor on every eighth line.
- The CIA clocks run (they read a frozen time), with alarm, stop and latch.
- Sprite collision interrupts fire once per collision until the register is
  read, and acknowledging one interrupt no longer loses another that arrives
  at the same moment.
- Double-height sprites are 42 lines high, not 41. Sprite priority and
  collisions are right in extended-colour mode. The idle area shows what the
  real chip shows.
- Writing to addresses 0 and 1 leaves the byte on the video bus in memory
  (upstream issue 39), and the cassette sense line reads as on a C64 with no
  cassette button down.
- Not tried on a Pocket yet.
