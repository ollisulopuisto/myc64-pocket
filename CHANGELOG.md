# Changelog

Changes of this fork, newest first. Upstream is markus-zzz/myc64-pocket.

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
