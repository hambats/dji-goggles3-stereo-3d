# Prior art & credits

This reference stands on the shoulders of the DJI Goggles 3 reverse-engineering
community. The **stereoscopic 3D display mode** documented here is, as far as we
have found, not covered by the public references below — they document the capture
side (decoded video on VOP 0, per-eye *sensor* parameters) rather than how to drive
the two panels as independent per-eye outputs. Corrections and links to earlier
work are welcome; open an issue.

Groundwork this depends on or cross-checks against:

- **Goggles 3 rooting / UI pause.** Independent left/right output requires a rooted
  goggle with DJI's UI stopped so no DJI service owns the panels. The community
  rooting methods (runtime DUML unlock; the `/cache` `upgrade_test` saved-command
  persistent-root path) are prior art — e.g. the *OpenGoggles* project and
  *tinkerglass*. This repo does not re-document rooting.
  <!-- TODO before publishing: add exact upstream URLs/authors you want to credit. -->

- **Display-unit / plane layout references.** Community write-ups of the Goggles 3
  display unit and device reference document the VOP/plane arrangement and the
  decoded-video path (VOP 0, video plane) that this mode sits alongside.
  <!-- TODO before publishing: add exact upstream URLs/authors. -->

- **The `g3view` receiver.** The timing, port, and frame-format facts here were
  determined from the `g3view` implementation, which is the reference receiver that
  drives the panels. If/when it is published, link it here as the companion
  implementation.

## A note on honesty of claims

Everything in [`docs/STEREO-3D-REFERENCE.md`](docs/STEREO-3D-REFERENCE.md) is tagged
`[fact]` or `[inference]`. Facts were observed directly in the receiver source or on
the panel of one unit on firmware `01.00.1600`. Do not assume they hold on other
firmware without checking `/proc/display/status` and `/proc/display/timing` live.
