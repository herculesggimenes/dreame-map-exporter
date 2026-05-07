# Opening the DXF in QCAD

QCAD works well on macOS and opens the exported DXF directly.

Install with Homebrew:

```bash
brew install --cask qcad
```

Open the generated file:

```bash
open -a QCAD dreame_export/output/floorplan_reference_librecad_mm.dxf
```

The drawing units are millimeters. Use the `SCALE` layer to verify the 1 meter scale bar.

Useful starting steps:

1. Lock the reference layers you do not want to edit.
2. Trace final architectural walls on a new layer.
3. Use a known real-world measurement to calibrate/check the map.
4. Add doors, fixtures, and furniture as separate layers.

