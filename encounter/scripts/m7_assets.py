"""Use the owner's asset library (assets/locked/) as the one source for the set and the anchor.

Owner 2026-12-18: "I have given everything": the studio folder holds a 3x3 camera-angle board of ONE room
(`Cinematic Podcast Studio Camera Angles-3.png`), so every shot of the video must come from those angles
(same room, same light, so one colour look), and Nithya from her photos in assets/locked/anchor/.
This cuts the board into named angle plates (label pills cropped off) and writes a manifest the frame and
video scripts read. Output: data/library/studio_angles/{<angle>.png, manifest.json}. assets/locked is
read-only for Claude, so derived files live under data/library.

    python scripts/m7_assets.py
"""

from __future__ import annotations

import json
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[1]
LOCKED = ROOT / "assets/locked"
BOARD = LOCKED / "studio/Cinematic Podcast Studio Camera Angles-3.png"
OUT = ROOT / "data/library/studio_angles"
# board layout measured 2026-12-18: 1 px gutters at x 557/1114, y ~312/624; labels sit in the bottom-left
NAMES = [["wide_master", "long_room", "two_shot_medium"],
         ["anchor_view", "guest_view", "anchor_close"],
         ["guest_close", "overhead", "table_detail"]]
XS, YS = [(0, 557), (558, 1114), (1115, 1672)], [(0, 312), (313, 624), (625, 941)]
LABEL_CROP = 0.0  # keep 16:9; the frame prompt removes the small camera label (bottom-left)

ANCHOR = {  # assets/locked/anchor, by look (wardrobe.py has the same sets)
    "blazer": ["w08.png", "w09.png", "w10.png"],
    "saree_teal": ["w01.png", "w02.png"],
}
VOICE_REF = LOCKED / "voice/nithya_voice_ref_trim.wav"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    board = cv2.imread(str(BOARD))
    if board is None or board.shape[:2] != (941, 1672):
        raise SystemExit(f"unexpected board {BOARD}: {None if board is None else board.shape}")
    plates = {}
    for r, (y0, y1) in enumerate(YS):
        for c, (x0, x1) in enumerate(XS):
            tile = board[y0:y1, x0:x1]
            tile = tile[: int(tile.shape[0] * (1 - LABEL_CROP))]
            p = OUT / f"{NAMES[r][c]}.png"
            cv2.imwrite(str(p), tile)
            plates[NAMES[r][c]] = str(p.relative_to(ROOT))
    man = {"source_board": str(BOARD.relative_to(ROOT)), "plates": plates,
           "anchor": {k: [f"assets/locked/anchor/{f}" for f in v] for k, v in ANCHOR.items()},
           "voice_ref": str(VOICE_REF.relative_to(ROOT)),
           "shot_map": {"opener": "two_shot_medium", "wide": "wide_master", "nithya_single": "anchor_close",
                        "gandhi_single": "guest_close", "nithya_ots": "guest_view", "gandhi_ots": "anchor_view"}}
    (OUT / "manifest.json").write_text(json.dumps(man, indent=2) + "\n")
    print(json.dumps(man["plates"], indent=1))


if __name__ == "__main__":
    main()
