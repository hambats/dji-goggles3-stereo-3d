# dji-goggles3-stereo-3d

A reverse-engineering reference for driving the **DJI Goggles 3** as a true
**stereoscopic 3D display** — independent left/right 1280×720 images, one per eye —
instead of the stock 2D mirror.

This repository documents the display mode, timing, plane layout, and the
side-by-side frame format a host sends. It is **documentation plus a small,
dependency-free reference sender**, not a full application: the receiver that
drives the panels lives in a separate program (`g3view`); here we specify the
contract it implements so anyone can build their own.

> Scope: this is about the **display only**. There is nothing here about the
> radio, the air unit, or transmitting. It covers how to put two different
> pictures on the two panels of goggles you have already rooted.

---

## What this unlocks

The DJI Goggles 3 has two 1080p micro-OLED panels. In normal operation both eyes
show the same 2D image. DJI's firmware also contains a **native 3D display mode**
where each eye is driven by its own display controller (VOP) at 1280×720. Once you
can address the two eyes independently you can show:

- real stereoscopic 3D video and games (per-eye disparity → depth),
- a 3D simulator or CAD/stereo-microscope feed,
- any content authored as a side-by-side (SBS) stereo pair.

The stock software never exposes this to an external source. The reference below
is how to reach it.

## Status & applicability

- **Reverse-engineered on** DJI Goggles 3, firmware `01.00.1600` (also seen on
  `01.00.1300`). Other firmware may differ — the mode, VIC number, and port names
  are read live from `/proc/display/*`, so verify before relying on them.
- Every claim below is tagged `[fact]` (observed directly in the `g3view`
  implementation / on the panel) or `[inference]` (reasoning). Measurements are
  from one unit; treat exact Hz figures as that unit's reported timing.
- Requires a **rooted** goggle with DJI's UI paused (so no DJI service owns the
  panels or the buttons). Rooting is out of scope here — see *Prior art & credits*.

## Contents

| Path | What |
|---|---|
| [`docs/STEREO-3D-REFERENCE.md`](docs/STEREO-3D-REFERENCE.md) | The full spec: the two display modes, VOP/port/timing, the 2D↔3D switch, and the SBS frame format with exact bytes. |
| [`tools/g3jps.py`](tools/g3jps.py) | Pure-stdlib Python 3 reference sender: tags a side-by-side JPEG as a stereo pair and streams it to a listening receiver over TCP. No dependencies. |
| [`CREDITS.md`](CREDITS.md) | Prior art this builds on. |

## Quick start

You need a rooted Goggles 3 running a receiver that implements the contract in the
reference (e.g. `g3view --listen 5800`), reachable over an ADB TCP forward:

```bash
adb forward tcp:5800 tcp:5800
```

Make a side-by-side stereo JPEG — left eye in the left half, right eye in the right
half — at either **2560×720** (native per-eye, 1:1) or **1920×1080** (half-width,
scaled). For example, from two eye images with ImageMagick:

```bash
magick left.png right.png +append -resize 2560x720! stereo.jpg
```

Send it (loops at 59.91 fps, the 3D panel rate, until you stop it):

```bash
python3 tools/g3jps.py --host 127.0.0.1 --port 5800 --loop stereo.jpg
```

The goggles blank for ~0.3 s, switch to 3D, and show each half to its own eye.
Stopping the stream returns the panels to 2D.

## How it works, in one paragraph

A frame is sent as a length-prefixed `G3VF` record carrying one JPEG. If that JPEG
begins with a **JPS APP3 segment** (`_JPSJPS_` immediately after the start-of-image
marker), the receiver treats it as a side-by-side stereo pair: on the first such
frame it brings up the second display controller (VOP 1), enables its MIPI-DSI
port, and switches the panel timing to DJI's 3D mode (`VIC 1901`, 1280×720 per eye
at ~59.91 Hz), then copies the left half to VOP 0 (left eye) and the right half to
VOP 1 (right eye). A frame without the tag, or the end of the stream, switches back
to 2D. All of this is specified byte-for-byte in the reference.

## License

MIT — see [`LICENSE`](LICENSE). This documents behavior of DJI hardware reverse-
engineered from a device the author owns; it ships no DJI code or firmware.
"DJI" and "Goggles 3" are trademarks of their owner and are used only to identify
the hardware. Not affiliated with or endorsed by DJI.
