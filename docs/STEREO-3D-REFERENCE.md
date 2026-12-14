# DJI Goggles 3 stereoscopic 3D display — reference

How to drive the two panels of a rooted DJI Goggles 3 as independent per-eye
outputs. Reverse-engineered from the `g3view` receiver on firmware `01.00.1600`.

Claims are tagged `[fact]` (observed in the receiver source or on the panel) or
`[inference]` (reasoning). Register/port/timing values are read live from
`/proc/display/*`; verify on your firmware.

---

## 1. The two display modes

The goggles' display controller has two video output processors (VOPs), one per
eye panel.

**2D mode (stock)** `[fact]`
- A single framebuffer, **1920×1080**, shown on **graphics plane 5**.
- Panel refresh **100.08 Hz** (the unit's reported native timing, `res 2026`).
- Both eyes show the same picture. This is what every normal source gets.

**3D mode (DJI's own)** `[fact]`
- Both VOPs run **1280×720**, panel timing **`VIC 1901` ≈ 59.912 Hz**.
- **Left eye = VOP 0, right eye = VOP 1.** Each eye is an independent framebuffer.
- VOP 1 presents on **plane 6**; its output port is **`DUSS_DISP_PORT_DSI` (port
  id 3)**, which appears as **`MIPI-DSI`** in `/proc/display/status`. VOP 0's port
  appears as **`DSI2DSI`**.
- This is a mode already present in DJI's firmware (used by the stock stereo
  pipeline); we are re-entering it from an external source, not inventing timing.

Switching between the two **blanks both panels for ~0.3 s** `[fact]`.

Observable state:
- `/proc/display/status` — lines like `VOP 0 ... out port: MIPI-DSI(on:1)`; the
  `(on:N)` tells you whether a VOP's port is lit (`1`), requested-but-dark (`0`),
  or not listed (`-1`) `[fact]`.
- `/proc/display/timing` — the active VIC / resolution `[fact]`.

---

## 2. Bringing up 3D (the receiver's job)

This is what a receiver does on the first stereo frame. Order matters.

1. **Create VOP 1's resources while still in 2D** `[fact]`:
   - open display VOP 1, acquire **plane 6**, set its blending,
   - allocate the per-eye framebuffers (1280×720 each; the reference uses 5 buffer
     pairs — see §5),
   - register a frame-cycle callback on VOP 1,
   - **enable VOP 1's port (`DUSS_DISP_PORT_DSI`, id 3) now, in 2D.** `[fact]`
     This is the key ordering rule: **DJI's 3D timing switch only re-lights ports
     that are already on.** `[fact]` Enable the port before the switch or the right
     eye stays dark.
   - The port enable is applied by delayed kernel work — **wait up to ~1.5 s** for
     `MIPI-DSI(on:1)` to appear before continuing `[fact]`.

2. **Switch the panel timing to 3D** `[fact]`:
   - set VOP 0 timing resolution to **`VIC 1901`** (the panel's 3D timing),
   - confirm by reading VOP 0's resolution back as `1901`,
   - switch the host's frame pacing to the 3D panel period (1 / 59.912 Hz).
   - The panels blank ~0.3 s during this.

3. **Present pairs**: for each stereo frame, write the left half into VOP 0's
   buffer and the right half into VOP 1's buffer, then push both. The two VOPs are
   **not phase-locked**, so push the pair a few microseconds apart (the reference
   pushes right eye, then left) `[fact]`.

### Returning to 2D `[fact]`
Set VOP 0 timing resolution back to `0` (the panel's native 2D timing — DJI's own
way back). The receiver does this on:
- any frame that is **not** a stereo pair (see §3), or
- end of stream / client disconnect, or
- any exit path (clean exit, SIGINT/SIGTERM).

A good receiver treats "back to safe 2D" as the default it always falls back to, so
a crash or disconnect never leaves the goggles stuck in a blanked 3D state. On
startup, if VOP 0 is still in `VIC 1901` from a previous run, reset it to 2D.

---

## 3. The stereo frame format (what the host sends)

### 3.1 Transport record: `G3VF`

Every frame is one length-prefixed record. All multi-byte fields **little-endian**
`[fact]`:

```
offset  size  field
0       4     magic   = "G3VF"  (0x47 0x33 0x56 0x46)
4       2     width   (u16)
6       2     height  (u16)
8       4     fmt     (u32)
12      4     bytes   (u32)   length of payload that follows
16      bytes payload
```

`fmt` values `[fact]`:
- `0x4745504A` `"JPEG"` — one JPEG image (the stereo path uses this),
- `0x34363248` `"H264"` — one H.264 access unit (Annex B, no B-frames; first must be
  an IDR with SPS+PPS). *2D only in the reference receiver.*
- `20015` — raw 1920×1080 BGRA. *2D only.*

For a stereo pair, send `fmt = "JPEG"` with `width`/`height` set to the JPEG's real
dimensions (2560×720 or 1920×1080).

### 3.2 Stereo tag: the JPS APP3 segment

A JPEG is treated as a **side-by-side stereo pair** if and only if it begins with a
**JPS APP3 segment** — the ASCII tag `_JPSJPS_` immediately after the JPEG
start-of-image marker. The receiver's exact test is `[fact]`:

```
bytes[0] == 0xFF && bytes[1] == 0xD8   // SOI
bytes[2] == 0xFF && bytes[3] == 0xE3   // APP3 marker
memcmp(bytes + 6, "_JPSJPS_", 8) == 0  // tag at offset 6
```

So the first bytes of a stereo JPEG are:

```
FF D8            SOI
FF E3            APP3 marker
LL LL            APP3 segment length (big-endian, JPEG convention; covers these
                 2 length bytes + the payload)
5F 4A 50 53 4A 50 53 5F   "_JPSJPS_"   <-- lands at offset 6
.. ..            rest of the JPS block (receiver ignores it; keep it valid so
                 ordinary JPEG/.JPS decoders still parse the file)
...              normal JPEG stream (SOF, DHT, SOS, scan data, EOI)
```

The receiver only checks the 8-byte `_JPSJPS_` tag. The bytes after it follow the
`.JPS` (stereo JPEG) convention so the same file is also a valid stereo JPEG for
other tools. A minimal, conventional block the reference sender emits:

```
FF E3 00 0E  _JPSJPS_  00 04 01 02
             ^tag      ^blocklen=4  ^type=stereoscopic  ^layout=side-by-side (L|R)
```

A JPEG **without** this tag is an ordinary 2D frame and makes the receiver return to
2D.

### 3.3 Side-by-side layout and sizes

Left eye occupies the **left half** of the image, right eye the **right half**. Two
sizes are accepted `[fact]`:

| JPEG size | Per-half | Receiver handling |
|---|---|---|
| **2560×720** | 1280×720 | **native** — each half copied 1:1 into its VOP buffer, no scaling (sharpest) |
| **1920×1080** | 960×1080 | **half-width** — each 960×1080 half scaled to 1280×720 |

Prefer 2560×720 when you can render it: it matches the panels 1:1.

### 3.4 Pacing
The 3D panel runs at ~59.91 Hz. **Pace stereo frames at 59.91 fps** `[fact]`.
Pacing at a round 60 will slip a frame periodically. Hold every frame for the same
number of refreshes for smooth motion.

---

## 4. Buttons while streaming (optional)

When a receiver has grabbed the goggles' input devices (so DJI services don't act on
them behind the picture), button presses are forwarded to the host in a 12-byte
record `[fact]`:

```
"G3KY" (4) + u32 key_code + u32 value(=1)
```

Holding **Back ~1.5 s** is the receiver's "leave and restore DJI's UI" gesture
`[fact]`. (With DJI's UI paused, only `gpio_keys` — Back, Enter — is guaranteed
present; the 5-way stick `omc_keys`, `ext_key`, and `ext_touch` are uinput devices
DJI's UI creates, so they exist only while that UI runs `[inference]`.)

---

## 5. Resource notes `[fact]`

- With DJI's UI stopped, ION has roughly 120 MB free. The 2D path's 8 buffers of
  1920×1080×4 use ~66 MB; the reference 3D path uses **5 buffer pairs** of
  1280×720 (~3.7 MB each, ~37 MB for both eyes), which fits alongside. Eight pairs
  would not.
- VOP 0 and VOP 1 are not phase-locked; a stereo pair is two independent pushes.

---

## 6. Minimal checklist to implement a receiver

1. In 2D, create VOP 1 + plane 6 + per-eye buffers + frame-cycle callback.
2. Enable VOP 1's DSI port (id 3) **now**; wait for `MIPI-DSI(on:1)`.
3. On first `_JPSJPS_` frame: set VOP 0 timing to `VIC 1901`; confirm; repace to
   59.91 fps.
4. Per pair: left half → VOP 0 buffer, right half → VOP 1 buffer; push right then
   left.
5. On a non-stereo frame, end of stream, or any exit: set VOP 0 timing back to `0`.
6. On startup, if VOP 0 is already `1901`, reset to `0` first.
