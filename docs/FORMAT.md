# Huawei Band watch face payload format for 194 × 368 displays

> **Sources and scope.** These observations come from comparing publicly available
> `.hwt` binaries and testing them on physical devices. This document contains no
> vendor tool source code, protobuf definition files or excerpts from proprietary
> development specifications. It records field numbers, magic values, bitmaps and
> dimensions needed for interoperability and independent reproduction.
>
> This is an unofficial compatibility implementation. Firmware updates may change
> behavior. Verify results on the device.
>
> The target is a **194 × 368** display (`screen=HWHD07`) on Huawei Band 6/7/8/9/10.
> Other resolutions share many fields, but resource sizes, slot assignments and
> preview specifications need separate investigation.

---

## 1. Package container

A `.hwt` file is a standard ZIP archive. An installable package uses the following minimum set of entries.

| Entry | Description |
|---|---|
| `com.huawei.watchface` | Binary watch face payload |
| `description.xml` | Title, author, screen, version and description |
| `ability.xml` | Data capability bitmaps |
| `hashCode` | Four comma-separated uppercase SHA-256 strings |
| `preview/cover.jpg` | Full watch face cover, observed at `506 × 960` |
| `preview/icon_small.jpg` | List icon, observed at `206 × 390` |
| `preview/aod.jpg` | **Simplified always-on display** with its own artwork, observed at `506 × 960` |
| `preview/` | Empty directory entry |

Key fields in `description.xml`

```xml
<screen>HWHD07</screen>
<version>2.2.1</version>
<briefinfo>{"en_US":"Description"}</briefinfo>
```

`HWHD07` identifies a 194 × 368 display. Third-party installers check
`height*width = "368*194"`. An incorrect screen ID can cause a black screen
after installation or prevent the watch face from appearing in the list.

The four `hashCode` segments

| Index | Value |
|---|---|
| 0 | `sha256(description.xml)` |
| 1 | `sha256(com.huawei.watchface)` |
| 2 | `sha256(ability.xml)` |
| 3 | **Fixed constant** with no matching entry hash in the package |

Across more than 40 packages, segment 3 had only two observed values, independent
of package contents. This project embeds a tested value as `HASH_TAIL` in
`src/hbf/format.py`. Repeat installation tests on the device if you change it.

`ability.xml` declares the data capabilities used by the face through three
bitmaps (`dataType`, `valueType` and `xmlType`). These are **fixed declarations**.
Rendering instructions are separate. The project embeds a device-tested set of
values without recalculating individual bits. If you generate the bitmaps from
the actual fields, test the result on the band again to check for blank values.

---

## 2. Payload layout

`com.huawei.watchface` contains four contiguous sections without an outer wrapper.

```text
┌──────────────┬────────────┬──────────┬───────────────────────────┐
│ header 16 B  │ protobuf   │ FAT      │ body (image data)         │
└──────────────┴────────────┴──────────┴───────────────────────────┘
```

The **header** uses the little-endian layout `<HHHHII>`.

| Offset | Bytes | Meaning |
|---|---|---|
| 0 | 2 | `version`, must be `2` |
| 2 | 2 | `prolen`, protobuf section size in bytes |
| 4 | 2 | `fatlen`, FAT size in bytes, a multiple of 8 because each entry occupies 8 bytes |
| 6 | 2 | Reserved, `0` |
| 8 | 4 | `bodylen`, image section size in bytes |
| 12 | 4 | Reserved, `0` |

The lengths must satisfy `16 + prolen + fatlen + bodylen == len(payload)`.
An early implementation read the header as `<HHIII>`. The missing `H` shifted
all subsequent offsets and caused a black screen on the device.

Each **FAT** entry uses `<II>` for `(offset, size)`. Measure `offset` **from the
start of the body**. Entry `i` corresponds to resource `i+1`. Resource names
are three-digit strings such as `"001"` and `"002"`.

The **body** starts with a fixed signature.

```text
55 55 55 55   01 00 00 01
```

The image blocks follow in sequence.

---

## 3. Image encoding

Each image block has this layout.

```text
[4 B block header] [w u16 LE] [h u16 LE] [pixel stream]
```

Two observed block headers identify the pixel width.

| Block header | Pixel format | Used in this project |
|---|---|---|
| `45 23 88 88` | BGRA, 4 bytes per pixel | **Yes** |
| `45 23 65 f5` | RGB565, 2 bytes per pixel | No |

The device selects the decoder from the header. Both formats are valid and can coexist in one package.

**Run-length encoding of a BGRA pixel stream**

- For **four or more** identical pixels, write one RLE group consisting of
  `89 67 45 23` + `BGRA 4 B` + `count u32 LE`.
- Write runs of one to three pixels literally to avoid increasing the stream size.
- Convert the `RGBA` bytes supplied by PIL to `BGRA` before writing.

Stop decoding after exactly `w*h` pixels. Verify that the decoded stream ends
at the start of the next block. A mismatch suggests an incorrect FAT `size` or
block header interpretation. The project validator checks every resource.

---

## 4. Resource slots in the watch face picker

Repeated tests established the following convention.

| Slot | Size | Content | Referenced by protobuf |
|---|---|---|---|
| `001` | **126 × 238** | Thumbnail of the entire watch face | **No**, reserved for the system |
| `002` onward | Any size, 194 × 368 for the background | Assets used by layers | Yes |

Every sample used a 126 × 238 thumbnail of the complete face in `001`.
The lowest resource name referenced in protobuf was `002` or `003`.
The system uses a **fixed 126 × 238 frame** for `001` in the watch face picker.

Early builds placed the 194 × 368 background in `001`. The picker drew it at
its original size, then enlarged and cropped it. The image spilled into adjacent
cards. The top and bottom were cut off, only background decorations remained
and the large time digits disappeared. Layer rendering and always-on display
(AOD) settings have no effect on this slot. Changing `aod.jpg` or
`ambient_mode` will not fix the thumbnail.

> **Fix.** Insert a 126 × 238 thumbnail as `001`, increment all other resource
> numbers by one and update the names in protobuf. The validator enforces the
> dimensions of `001`.

---

## 5. Protobuf layout

The payload uses the standard protobuf wire format with `tag = (field << 3) | wire`.
Integers use varints. Strings and messages use length prefixes (`wire=2`).

### 5.1 Encoding primitives

| Construct | Encoding |
|---|---|
| `pb_var(f, n)` | `tag(f,0) + varint(n)` |
| `pb_bytes(f, data)` | `tag(f,2) + varint(len) + data` |
| `pb_int32(f, n)` | Encode negative numbers in 64-bit two's complement as a 10-byte varint |
| `point(x, y)` | `pb_var(1,x) + pb_var(2,y)` |
| `rect(x,y,w,h)` | Fields 1–4 hold x, y, w and h in that order |
| `color(r,g,b,a)` | Fields 1–4 hold r, g, b and a in that order |

### 5.2 Top level

| Field | Type | Meaning |
|---|---|---|
| 1 | repeated message | List of `Element` messages |
| 2 | string | Watch face title |
| 3 | string | Same title as field 2 for firmware compatibility |
| 4 | string | Screen ID such as `HWHD07` |

### 5.3 Element

| Field | Meaning |
|---|---|
| 1 | `label` (observed values 0, 1 and 3) |
| 2 | `is_support_option`, fixed at `0` |
| 5 | repeated `Layer` |
| 8 | repeated `Container` |

> Device tests showed that duplicate `Element` labels can conflict and hide
> data fields. This project uses `label=0` for the background, `1` for time
> and `3` for data containers.

### 5.4 Layer

| Field | Meaning |
|---|---|
| 1 | `index`, the layer number within the Element |
| 2 | `draw_type` with `0` for TEXT, `1` for SingleRes and `2` for SelectedRes |
| 3 | TEXT payload |
| 4 | SingleRes payload |
| 5 | SelectedRes payload |

### 5.5 Three layer payloads

**SingleRes** displays a static image such as the background.

| Field | Meaning |
|---|---|
| 1 | Resource name string |
| 2 | `point(x, y)` |
| 5 | `ambient_mode` (see §8) |

**SelectedRes** selects an image by value, for example a time digit.

| Field | Meaning |
|---|---|
| 1 | Repeated resource names indexed by value |
| 2 | `point(x, y)` |
| 3 | `value_type` |
| 6 | `ambient_mode` |

> Use this layer for fixed-width data with a known range, such as a time digit.
> Variable-width values such as steps or heart rate may show a single digit
> or a blank field. Use TEXT for these values.

**TEXT** renders live data using a device font.

| Field | Meaning |
|---|---|
| 1 | `rect`, display bounds |
| 2 | `color`, text color |
| 3 | `font_type` (observed values 146, 163 and 127) |
| 4 | `align` (observed values 0, 1 and 2) |
| 5 | `value_type` |
| 7 | `ambient_mode` |

### 5.6 Container

In the tested layout, live data **must** be inside a `Container` to render.
Attaching TEXT directly to an Element as a Layer left the field blank.

| Field | Meaning |
|---|---|
| 1 | `index` |
| 2 | Fixed at `0` |
| 5 | `rect`, container bounds |
| 6 | Embedded TEXT layer |
| 7 | Empty message |
| 8 | Fixed at `10` |

---

## 6. Displaying time with four layers

Split `HH:MM` across four independent SelectedRes layers. Give each layer its own set of digit images.

| Layer | `value_type` | Resource set | Example x |
|---|---|---|---|
| Hour tens | `59` | 0–2 (3 images) | 13 |
| Hour units | `60` | 0–9 (10 images) | 55 |
| Minute tens | `61` | 0–5 (6 images) | 109 |
| Minute units | `62` | 0–9 (10 images) | 151 |

Early single-layer builds displayed only one digit on the band. The background
includes two static dots for the colon. They fit in the gap at x = 97–109,
clear of the digit images, saving an extra layer.

Use **opaque** digit images with a solid fill matching the background at each
position. Transparency or mismatched colors create visible boxes on the device.

---

## 7. Data field IDs (`value_type`)

These IDs come from observation. **Verified** means confirmed on a physical device using a package built by this project.

| ID | Purpose | Layer | Status |
|---|---|---|---|
| `0` | Steps | TEXT | Verified |
| `1` | Calories (kcal) | TEXT | Verified |
| `2` | Heart rate | TEXT | Verified |
| `4` | Temperature / weather value | TEXT | Verified as a number with a static `°` symbol |
| `9` | Battery level | TEXT | Verified |
| `17` | Day of month | TEXT | Verified |
| `51` | Month | TEXT | Verified |
| `59`–`62` | Four time digits | SelectedRes | Verified |
| `142` | Sleep text | TEXT | Verified as part of the data container test |
| `231` | Weekday text | TEXT | No individual report. Test in isolation |
| `146` / `163` / `127` | `font_type` | — | Observed font IDs only |
| `153` / `154` | Minute / second ratio | ArcRes | Previously rendered successfully |
| `158` / `159` / `161` / `163` | Calories / standing / steps / battery ratio | ArcRes | Previously rendered successfully |

> Both `font_type` and `DATA_POWER_RATIO` use `163` in different contexts.
> Keep these identifiers separate.

**Adding a field.** Build a test package containing only the new field. Confirm
it displays on the device before integrating it. Adding several IDs at once
makes it difficult to distinguish incorrect IDs from missing firmware support
or a malformed container.

---

## 8. Always-on display and watch face switching

Each layer has an `ambient_mode` field. SingleRes uses field 5, SelectedRes uses field 6 and TEXT uses field 7.

| Value | Meaning |
|---|---|
| `0` | `NORMAL_ONLY` (default, skipped in AOD mode) |
| `1` | `AMBIENT_ONLY` |
| `2` | `AMBIENT_NORMAL` (render in both modes) |

The default is `0`. If all layers omit the setting, the system skips the time
and data layers in ambient or preview mode, leaving only the background.

**Observed AOD data support** includes time (59–62), month (51), day (17),
weekday (231), temperature (4) and battery (9). It excludes steps, calories,
heart rate and sleep. This matches the simplified `aod.jpg` images in sample
packages, which generally show only outlined time digits and the date.

> **Important.** The picker reads resource `001` directly (see §4) without
> rendering the layers live. If elements are missing in the picker, check
> the dimensions and contents of `001` before investigating `ambient_mode`.

This project sets `ambient_mode=2` on all layers and provides a separate
simplified `aod.jpg` with outlined time digits, a date and few lit pixels.
The two settings work together.

---

## 9. Preview image specifications

| File | Dimensions | Content |
|---|---|---|
| `cover.jpg` | 506 × 960 | Full watch face |
| `icon_small.jpg` | 206 × 390 | Smaller view of the full watch face |
| `aod.jpg` | 506 × 960 | **Simplified AOD** with substantially fewer elements than the cover |

Use dimensions comparable to the official samples. All three images must
match the design so the app preview agrees with the device. The cover, icon
and thumbnail all derive from the same rendered design (`pv`).

---

## 10. Drawing static graphics on the background

The device displays the background **pixel for pixel**. Firmware fonts,
alignment and data availability affect TEXT and SelectedRes layers.
Draw cards, icons, waveforms, ticks, dividers and accents on **background
resource `002`**. Reserve layers for changing content.

| Element | Implementation |
|---|---|
| Cards, outline icons, ECG waveform, ruler and header | Static background pixels |
| Colon, date slash and `°` | Static background pixels |
| Hours (white) and minutes (cyan) | Two sets of SelectedRes digit images |
| Date, heart rate, sleep, weather, steps, calories and battery | TEXT + Container |

This keeps the preview graphics consistent with the band and avoids gaps
caused by unsupported decorative layers.

Use **solid background regions**. Large gradients can produce visible bands
on AMOLED displays at low brightness.

---

## 11. Reproduction checklist

Use the following checks from `selftest.py` as a baseline for new watch faces.

1. The ZIP contains all required entries and `description.xml` declares `HWHD07`.
2. `version == 2` and `16 + prolen + fatlen + bodylen == len(payload)`.
3. Each image block has one FAT entry, decodes to exactly `w*h` pixels and ends where the next block begins.
4. **Resource `001` measures 126 × 238.**
5. The first three `hashCode` segments match their corresponding entries.
6. Protobuf contains **no references** to `001`.
7. All three preview images exist and have the correct dimensions.

## 12. Known limitations

- The `ability.xml` bitmaps use tested constants. The generator does not recalculate individual bits for each field. Test changes on the band.
- Segment 3 of `hashCode` is a fixed constant of unknown origin. The tested value allows installation.
- Weekday text (`231`) and sleep text (`142`) lack individual test reports. Verify each separately as needed.
- This project has not tested additional data fields, dynamic rings or tap navigation. Their behavior falls outside the scope of this document.
- Firmware versions may change field behavior. These findings come from tests on 194 × 368 devices.
