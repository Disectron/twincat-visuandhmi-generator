#!/usr/bin/env python3
"""Build the packaged TF1800 member map from a folder of .TcVIS files (development tool, not a unit test).

    python tools/tf1800_build_map.py <corpus folder> [--out src/twincat_visu_mcp/tf1800/data/member_map.json]

DECODED entries come from the files' own type-node trees. DICTIONARY entries come from hashing a generated
vocabulary of CODESYS-style names (Hungarian prefix + property word) alone and under known parents; only
hits that pass members.plausible() are kept. The chance-hit estimate is printed and stored.

Version history
  1.0  2026-12-05  First version.
"""
import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from twincat_visu_mcp.tf1800 import members, tcvis  # noqa: E402

WORDS = """Text Texts Tooltip Font FontName FontSize FontColor HorizontalAlignment VerticalAlignment TextFormat Format FillColor FrameColor
LineColor AlarmFillColor AlarmFrameColor AlarmColor Color Colors Transparent Transparency LineWidth LineStyle FrameWidth FillAttributes Variable
ToggleVariable TapVariable TapFalse Toggle Invisible Deactivate Image ImageId Bitmap Background BackgroundColor Visible Name Id Value Min Max
Scale ScaleStart ScaleEnd SubScale MainScale Unit Label Labels Angle Rotation Offset Radius Position Size Width Height X Y Left Top Right Bottom
Movement Points Elements State ShowFrame Frame Border BorderColor Gradient Style Corner Type Appearance Input Caption Title Header Column Columns
Row Rows Tab Tabs Index Count Data DataArray Step Precision Needle NeedleColor Arrow Mode Orientation Direction Diagram Bar Fill Line Clip
Clipping TransparentColor Stretch Element Reference References Parameter Parameters Selected Active Enabled Editable Pivot Center""".split()
PREFIXES = ["", "m_", "m_i", "m_dw", "m_s", "m_ws", "m_x", "m_b", "m_e", "m_r", "m_p", "m_st", "i", "dw", "s", "ws", "x", "b", "e", "r", "p", "st"]
PARENTS = ["m_StaticPosition", "m_Scale", "m_Colors", "m_Labels", "m_Radius", "m_Bar", "m_Font", "m_Text", "m_TextProperties"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "src/twincat_visu_mcp/tf1800/data/member_map.json"))
    a = ap.parse_args()
    files = tcvis.collect([Path(a.folder)])
    visus, roots = [], []
    for i, f in enumerate(files, 1):
        text = f.read_text(encoding="utf-8-sig", errors="replace")
        try:
            visus.append(tcvis.parse_text(text, str(f)))
            roots.append(ET.fromstring(text))
        except (tcvis.TcVisError, ET.ParseError):
            pass
        if i % 200 == 0:
            print(f"[read {i}/{len(files)}]", flush=True)
    leaves = {p + w for p in PREFIXES for w in WORDS}
    result = members.build_map(visus, roots, leaves, PARENTS)
    result["note"] = ("Built by tools/tf1800_build_map.py from public .TcVIS files. Member id = CRC-32 of the property path. "
                      "See tf1800/members.py for the evidence levels.")
    result["built"] = "2026-12-05"
    result["files"] = len(visus)
    Path(a.out).write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result["stats"], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
