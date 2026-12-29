# Huawei Band watch face generator

Build installable custom `.hwt` watch faces for **Huawei Band 6, 7, 8, 9 and 10** with a 194 × 368 display (screen code `HWHD07`).

Go beyond a photo background and design a watch face with live complications. Custom digit images display the time. The firmware supplies the date, heart rate, sleep, weather, steps, calories and battery level. The generator draws the icons, waveform, tick marks and cards.

---

## Quick start

```bash
pip install pillow numpy

python build.py                      # Build the default mint face
python build.py --palette amber      # Change the palette
python build.py --title MyFace       # Write output/MyFace.hwt and matching previews
python selftest.py output/*.hwt      # Validate the packages
python tests/test_hbf.py             # Run the unit tests
```

The build produces the following files.

```text
output/Dashboard.hwt             Install this file on the band
preview/Dashboard_preview.png    Full watch face at 3× scale
preview/Dashboard_thumbnail.png  Watch face picker thumbnail
preview/Dashboard_device.png     Simulated view on the band
build/cover.jpg                  Cover, 506 × 960
build/icon.jpg                   List icon, 206 × 390
build/aod.jpg                    Simplified always-on display, 506 × 960
```

---

## Installing a watch face

Double-clicking a `.hwt` file will not install it. Use an app that can import local watch faces. There are two options.

### Option 1. Official certification for long-term use

1. Register a Huawei developer account and **verify your identity**.
2. Apply for watch face permissions as a certified Huawei Themes designer. Submit **at least five high-quality watch face designs** in JPG or PNG format. Review usually takes about a week.
3. Sign in to **Huawei Health** with the certified account.
4. Go to **Devices → Your band → Watch faces → Mine → Add watch face**. Select the `.hwt` file and install it.

> **Add watch face** appears only for accounts with the required permission.

### Option 2. Modified Huawei Health without certification

Community solutions such as `HookUtils` let you install a face without waiting for review.

1. Uninstall Huawei Health and HMS Core.
2. Install the modified Huawei Health app.
3. Sign in to your Huawei account and pair the band.
4. Open **Watch faces**, tap the menu in the upper right, choose **Add watch face** and select the `.hwt` file.

Keep these points in mind.

- On **Huawei and Honor phones**, a `ProfileService` conflict often prevents installation of the modified app. Install the face using **another Android phone**, then reconnect the band to the original phone.
- If the app says the watch does not support the file format, select the file with a third-party file manager. The Huawei app has a URI handling bug.
- **Never install a package for a different screen resolution.** The face can turn black and become impossible to uninstall, leaving a **band reset** as the only remedy.

---

## Troubleshooting

| Symptom | Cause | Solution |
|---|---|---|
| The picker crops the thumbnail vertically and the large digits disappear | Slot `001` contains the main background instead of a 126 × 238 thumbnail | The generator reserves this slot and the validator checks its dimensions |
| Only one digit appears | A single layer displays the time | Split hours and minutes into four layers with their own digit images |
| Boxes appear around the digits | Digit images have transparency or a mismatched background | Use opaque images that match the background at each position |
| The preview differs from the band | The preview and layers use different rendering logic | The generator derives the preview from the same digit images |
| Only the background appears in always-on mode | All layers use `ambient_mode=0` | Set it to `2` to render in both modes |
| Heart rate, steps or other live values are blank | Live data is outside a Container | Place live data inside a Container |
| One field is blank | The `value_type` ID is unverified | Test a package containing only that field on the band |

---

## Watch face layout

```text
┌─────────────────────────────────────┐
│ ▏   11 / 05          Wed      ● ● ● │  Date from firmware, static marker and divider
├─────────────────────────────────────┤
│ ▏▏▏▏▏▏▏▏▎▏▏▏▏▏▏▏▏▏▏▏▏▏▏▏▏▏▏▏        │  Static ruler
│                                     │
│          1 2 : 4 7                  │  Custom time digits
│                                     │
├─────────────────────────────────────┤
│ ▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬         │  Accent divider
│ Today                               │
│ ⌁⌁╱╲⌁⌁⌁╱╲⌁⌁                         │  Static ECG waveform
│ ┌──────────┐ ┌────────┐ ┌────────┐  │
│ │    ♡     │ │   ☾    │ │    ☀   │  │  Static icons
│ │    72    │ │  7h32  │ │   24   │  │  Values from firmware
│ │Heart rate│ │ Sleep  │ │Weather │  │  Static labels
│ └──────────┘ └────────┘ └────────┘  │
│ ┌──────────┐ ┌────────┐ ┌────────┐  │
│ │    ⬤⬤    │ │   ♨    │ │    ▮   │  │
│ │   7645   │ │  328   │ │   86%  │  │
│ │  Steps   │ │  kcal  │ │Battery │  │
│ └──────────┘ └────────┘ └────────┘  │
│ ▪▪▪▪▪▪▪▪▪▪▪▪▪▪▪▪▪▪▪▪▪▪▪▪▪▪▪▪▪▪▪▪    │  Static energy scale
└─────────────────────────────────────┘
```

**Draw static graphics on the background and reserve layers for changing data.**

The device displays the background pixel for pixel. Firmware fonts, alignment and data availability affect `TEXT` and `SelectedRes` layers. Drawing cards, icons, waveforms and ticks on the background keeps the graphics consistent with the preview and avoids gaps from unsupported decorative layers.

---

## Customizing the design

Edit `Theme` in `src/hbf/theme.py` to change the design independently of rendering and packaging.

```python
theme = Theme(palette=MINT)
theme.title = "MyFace"
theme.brief = "My custom watch face with complications"
theme.time_y = 62                    # Vertical position of the time
theme.row1_value_y = 213             # Vertical position of first-row values
theme.card_columns = (42, 97, 151)   # Horizontal centers of the three columns
```

Define a `Palette` in `src/hbf/theme.py` or edit the fields of `MINT`, `AMBER` or `INDIGO` directly.

**Choosing colors**

- Use **solid background regions**. Large gradients can show banding on AMOLED displays at low brightness.
- Use one accent color to preserve the visual hierarchy.
- Keep digit images **opaque** and match their fill to the local background to prevent visible boxes.

To add an icon, define its geometry in `ICONS` in `src/hbf/icons.py`. Use normalized coordinates from 0 to 1 to keep the drawing inside the canvas.

For new data fields, consult the data ID table in [docs/FORMAT.md](docs/FORMAT.md#7-data-field-ids-value_type). **Test each new ID in isolation on the band** before integrating it. Untested fields may appear blank.

---

## Resources and package structure

A `.hwt` file is a standard ZIP archive.

| Entry | Description |
|---|---|
| `com.huawei.watchface` | Binary watch face payload |
| `description.xml` | Title, author, screen ID, version and description |
| `ability.xml` | Data capability bitmaps |
| `hashCode` | Four comma-separated uppercase SHA-256 strings |
| `preview/cover.jpg` | Full watch face cover, 506 × 960 |
| `preview/icon_small.jpg` | List icon, 206 × 390 |
| `preview/aod.jpg` | Simplified always-on display, 506 × 960 |

**Resource slots are a common source of errors.**

- Reserve `001` for the **126 × 238** watch face picker thumbnail. Never reference it in protobuf.
- Layer resources start at `002`.

The picker always displays `001` in a 126 × 238 frame. A 194 × 368 background in this slot gets scaled and cropped, spilling into adjacent cards. The top and bottom of the thumbnail are cut off and the large time digits disappear.

**Official validation limits** for 194 × 368 are 0.8 MB for the payload, 1.3 MB for the HWT package and 19 KB for all layers combined.

---

## Project structure

```text
build.py                 Command-line entry point
selftest.py              Standalone validator
src/hbf/
  format.py              HWT payload, protobuf, FAT, RLE and packaging
  render.py              Background, digit images and AOD rendering
  icons.py               Icon geometry and mask drawing
  theme.py               Font lookup, palettes and layout settings
  builder.py             Resource and layer assembly, HWT generation
  device.py              Simulated view on the band
  selftest.py            Package structure checks
tests/test_hbf.py        Unit tests
docs/FORMAT.md           Payload format and common pitfalls
```

---

## Validation coverage

Run `python selftest.py <file.hwt>` to perform the following checks.

1. The ZIP contains all required entries and `description.xml` declares `HWHD07`.
2. `version == 2` and `16 + prolen + fatlen + bodylen == len(payload)`.
3. Each image block has one FAT entry, decodes to exactly `w*h` pixels and ends where the next block begins.
4. Resource `001` measures 126 × 238.
5. The first three `hashCode` segments match their corresponding entries.
6. Protobuf contains no references to `001`.
7. All three preview images exist and have the correct dimensions.
8. The payload and HWT package stay within their size limits.

`python tests/test_hbf.py` runs ten tests covering RLE round trips, icon bounds and uniqueness, payload structure and end-to-end builds.

---

## Format provenance

This implementation contains **no vendor source code, protobuf definitions or original specification text**. The project records field numbers, magic values, bitmaps and dimensions observed in publicly available `.hwt` files.

This is an **unofficial compatibility implementation**. Firmware updates may change behavior. Verify results on the device.

The generator uses fixed values for `ability.xml` and the fourth `hashCode` segment that have passed device tests. If you recalculate the bitmaps for individual data fields, test the changes on the band to check for blank fields.

MIT license.
