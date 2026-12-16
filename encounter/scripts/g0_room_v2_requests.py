"""G0 room v2 (dusk set, no mics; owner 2026-12-17): Nano Banana requests for Nithya's angles.

One Manual task per plate, at most TWO reference images each (image apps fail with more): the room
angle, and the owner's anchor_in_seat.png for Nithya (it is also the A3 medium plate). Uploads are
cleaned and face-checked against the locked anchor refs; the system picks.
Run: python scripts/g0_room_v2_requests.py
"""
from __future__ import annotations

from navura_core.cli_graph import runtime

SEL = "data/review/studio_room_v2/selected"
NITHYA_REF = f"{SEL}/anchor_in_seat.png"  # owner's image (2026-12-17): face 0.42, teal saree, dusk light -> A3 medium
FACES = ["assets/locked/anchor/w01.png", "assets/locked/anchor/w03.png", "assets/locked/anchor/w05.png"]
# Image apps fail with many references (owner 2026-12-17): every request uses only TWO images:
# image 1 = the room/camera angle, image 2 = Nithya (face, hair, saree, light).
KEEP = ("Keep the room, chairs, table, lights, window and bridge exactly as in image 1. Same pink-violet dusk "
        "light as image 2. No microphones, no mugs, nothing on the table. Photoreal, 16:9, no text, no logos.")
NITHYA = "the woman from image 2 (same face, hair, teal silk saree with gold border, earrings and watch)"
EYE = "She looks screen-right toward the empty guest chair, never into the lens, relaxed, mid-conversation."

REQ = [  # (slot, image 1, prompt)
    ("A1_wide", "assets/locked/studio/Modern Podcast Studio at Sunrise-4.png",
     f"Use image 1 only for the room layout and camera angle (table in the centre, one chair each side, window and "
     f"bridge behind). Change the sky and light to the pink-violet dusk of image 2, bridge lights on. Seat {NITHYA} "
     f"in the LEFT chair, hands resting on the table. {EYE} The RIGHT chair stays empty, turned toward her. "
     f"Remove the white streaks on the window glass. No microphones, no mugs. Photoreal, 16:9, no text, no logos."),
    ("A3_anchor_close", NITHYA_REF,
     "Same photo as image 1, same camera angle, but a tighter close-up: frame her from mid-chest up, hands out of "
     f"frame, face and earrings sharp. {EYE} The blurred window and bridge stay on the right. Change nothing else."),
    ("A4_ots_anchor", f"{SEL}/A4_ots_anchor.png",
     f"Over-the-shoulder shot: seat {NITHYA} in the FOREGROUND chair on the left, seen from behind her right "
     f"shoulder, slightly out of focus, her hair and saree shoulder visible, facing the far chair. The FAR chair on "
     f"the right stays empty. {KEEP}"),
    ("A5_ots_guest", f"{SEL}/A5_ots_guest.png",
     f"Over-the-shoulder shot: seat {NITHYA} in the FAR chair on the left, waist up, hands on the table. {EYE} "
     f"The FOREGROUND chair on the right stays empty and slightly out of focus. {KEEP}"),
    ("anchor_to_camera", f"{SEL}/anchor_to_camera.png",
     f"Seat {NITHYA} in the chair in image 1, framed from the waist up, hands resting on the table, looking straight "
     f"into the lens with a warm, welcoming smile (show intro and outro). {KEEP}"),
]


def main() -> None:
    rt = runtime()
    for t in rt.manual.open_ids_with_key_prefix("studio-v2:"):  # first round: 5 references each, too many
        rt.manual.cancel(t, "replaced by two-image requests (owner 2026-12-17)")
        print("cancelled", t)
    a3, _ = rt.manual.request(title="Room v2 (dusk): A3_anchor_medium", prompt="Owner's image anchor_in_seat.png.",
                              kind="nano_banana", stage="studio", reference_paths=[NITHYA_REF],
                              key="studio-v2b:A3_anchor_medium", slot="A3_anchor_medium", face_refs=FACES)
    if a3.status == "requested":
        a3 = rt.manual.upload(a3.id, [rt.root / NITHYA_REF])
    print("A3_anchor_medium", a3.status, a3.picked, a3.pick_reason)
    for slot, plate, prompt in REQ:
        refs = [plate] if plate == NITHYA_REF else [plate, NITHYA_REF]
        mt, new = rt.manual.request(
            title=f"Room v2 (dusk): {slot}", prompt=prompt, kind="nano_banana", stage="studio",
            reference_paths=refs, key=f"studio-v2b:{slot}", slot=slot, face_refs=FACES)
        print("new" if new else "exists", mt.id, slot, len(refs), "images")


if __name__ == "__main__":
    main()
