"""G0 room v2 (dusk set, no mics; owner 2026-12-17): Nano Banana requests for Nithya's angles.

One Manual task per plate. References: the selected dusk plate (image 1), Nithya's outfit plate
(teal silk saree), and her face references. Uploads are cleaned and face-checked; the system picks.
Run: python scripts/g0_room_v2_requests.py
"""
from __future__ import annotations

from navura_core.cli_graph import runtime

SEL = "data/review/studio_room_v2/selected"
OUTFIT = "library/wardrobe/teal_silk_saree/angles/A1_wide.png"
FACES = ["assets/locked/anchor/w01.png", "assets/locked/anchor/w03.png", "assets/locked/anchor/w05.png"]
ROOM = ("the same dusk studio: dark acoustic wall panels with warm orange LED strips above and teal LED strips "
        "below, black mesh office chairs, a walnut table, a floor-to-ceiling window onto a river and a lit "
        "cable-stayed bridge with one blue-lit tower, pink-violet dusk sky")
KEEP = ("Keep the room, chairs, table, lights, window and bridge exactly as in image 1. No microphones, no mugs, "
        "nothing on the table (ignore the microphones and mugs in image 2). Photoreal, cinematic, 16:9, no text, "
        "no logos.")
NITHYA = ("Nithya, the woman from images 3-5 (same face, hair and build), wearing the teal silk saree with gold "
          "border from image 2")
EYE = "She looks screen-right toward the empty guest chair, never into the lens, relaxed, mid-conversation."

REQ = [
    ("A1_wide", "assets/locked/studio/Cinematic Podcast Studio Shot Board-2.png",
     f"One single photo (not a collage): a wide two-shot of {ROOM}. Use the 'Two-Shot (Medium)' panel of image 1 for "
     f"the layout: camera at the room end looking at the window, walnut table in the centre, one chair on each side "
     f"facing each other. {NITHYA} sits in the LEFT chair, hands resting on the table. {EYE} The RIGHT chair stays "
     f"empty, turned toward her. Dusk light, colours and sky as image 1. No microphones, no mugs, nothing on the "
     f"table. Ignore the microphones in image 2. Photoreal, cinematic, 16:9, no text, no labels, no logos."),
    ("A3_anchor_medium", f"{SEL}/A3_anchor_medium.png",
     f"Place {NITHYA} seated in the chair in image 1, framed from the waist up, hands resting on the table. {EYE} "
     f"Warm window rim light on her right side as in image 1. {KEEP}"),
    ("A3_anchor_close", f"{SEL}/A3_anchor_medium.png",
     f"A tighter close-up of the same camera angle as image 1: {NITHYA} seated in that chair, framed from mid-chest up, "
     f"hands out of frame. {EYE} The blurred window and bridge stay on the right of the frame. {KEEP}"),
    ("A4_ots_anchor", f"{SEL}/A4_ots_anchor.png",
     f"Over-the-shoulder shot: {NITHYA} sits in the FOREGROUND chair on the left, seen from behind her right shoulder, "
     f"soft and slightly out of focus, her hair and the saree's shoulder visible, facing the far chair. The FAR chair "
     f"on the right stays empty. {KEEP}"),
    ("A5_ots_guest", f"{SEL}/A5_ots_guest.png",
     f"Over-the-shoulder shot: {NITHYA} sits in the FAR chair on the left, facing the camera side, waist up, hands on "
     f"the table. {EYE} The FOREGROUND chair on the right stays empty and slightly out of focus. {KEEP}"),
    ("anchor_to_camera", f"{SEL}/anchor_to_camera.png",
     f"Place {NITHYA} seated in the chair in image 1, framed from the waist up, hands resting on the table, looking "
     f"straight into the lens with a warm, welcoming smile (show intro and outro). {KEEP}"),
]


def main() -> None:
    rt = runtime()
    for t in rt.manual.open_ids_with_key_prefix("guest:gandhi-1931:"):
        rt.manual.cancel(t, "old room plate; room v2 selected at G0 (2026-12-17)")
        print("cancelled", t)
    for slot, plate, prompt in REQ:
        mt, new = rt.manual.request(
            title=f"Room v2 (dusk): {slot}", prompt=prompt, kind="nano_banana", stage="studio",
            reference_paths=[plate, OUTFIT, *FACES], key=f"studio-v2:{slot}", slot=slot, face_refs=FACES)
        print("new" if new else "exists", mt.id, slot)


if __name__ == "__main__":
    main()
