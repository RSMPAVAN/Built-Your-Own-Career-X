"""Nano Banana prompts for the M4 camera-angle plates (spec §2.3, §21.1–21.2).

One set per outfit. The owner generates each in the Gemini app with the listed reference
images attached, uploads 2 versions per plate on the Manual tasks page, and picks at gate G0.
Rules baked into every prompt: locked studio (C2), locked anchor (C3), photoreal (C4),
180-degree rule (Nithya screen-left looking screen-right), eyelines, mic never over the lips,
hands calm, guest chair empty (the guest is composited per episode).
"""

from __future__ import annotations

STUDIO = (
    "Keep the studio EXACTLY as in Image 1: floor-to-ceiling glass wall with a sunset view of a "
    "cable-stayed bridge over a river and city lights; a long walnut table; two black mesh office "
    "chairs facing each other across the table (left and right); two black boom-arm podcast mics "
    "with 'NM' on the grille; two dark 'NM' mugs on the table; dark acoustic wall panels with warm "
    "orange LED strips at the top and teal LED strips at the bottom. Do not add, remove, move or "
    "restyle anything. Same sunset time of day and the same warm window rim light."
)

NITHYA = (
    "The host is EXACTLY the woman in Images 2 and 3: same face, skin tone, hair and age, wearing "
    "the same charcoal-grey blazer over a black top with grey trousers. She sits in the LEFT chair "
    "(screen-left) and faces screen-right toward the empty right chair, looking at where a seated "
    "guest's eyes would be, not at the camera. Relaxed, warm, attentive expression. Her hands rest "
    "on the table or make a small open gesture; no extra fingers, no jewellery changes. The boom "
    "mic sits slightly to the side of her mouth and never covers her lips."
)

STYLE = (
    "Photorealistic photograph, not CGI, not illustration: natural skin texture, real fabric, "
    "cinema camera look, 35-50 mm lens, gentle depth of field, Rec.709 colour, no text, no "
    "captions, no logo other than the existing NM marks, no watermark. 16:9 landscape, highest "
    "resolution available. Generate 2 versions."
)

EMPTY_GUEST = "The right (guest) chair stays EMPTY; nobody else is in the room."

# plate id -> (title, shot description, needs Nithya)
PLATES: dict[str, tuple[str, str, bool]] = {
    "A1_wide": ("A1 wide two-shot",
                "Wide shot from the same viewpoint as Image 1, slightly lower and centred on the table, "
                "showing the whole set: Nithya seated in the left chair, the right chair empty.", True),
    "A2_guest_medium": ("A2 guest medium (empty chair)",
                        "Medium shot of the EMPTY right chair, framed as if a seated guest were in it "
                        "from mid-chest up, seen three-quarter from the front-left so a guest would face "
                        "screen-left. Background: the right part of the window and the right acoustic panel.", False),
    "A2_guest_close": ("A2 guest close (empty chair)",
                       "Close shot of the EMPTY right chair at the height of a seated guest's face, same "
                       "direction as the guest medium. The guest's boom mic visible at the edge, to the side.", False),
    "A3_anchor_medium": ("A3 anchor medium",
                         "Medium shot of Nithya from mid-chest up, seen three-quarter from the front-right; she "
                         "looks screen-right just past the lens toward the guest. Background: the left part of "
                         "the window and the left acoustic panel with its orange and teal LEDs.", True),
    "A3_anchor_close": ("A3 anchor close",
                        "Close-up of Nithya from upper chest up, same direction as the anchor medium, looking "
                        "screen-right toward the guest. Mic slightly to the side of her mouth.", True),
    "A3_anchor_to_camera": ("A3 anchor close, to camera (intro/outro only)",
                            "Close-up of Nithya from upper chest up, looking DIRECTLY into the lens with a warm "
                            "welcoming expression, as if opening the show. Same lighting and background as the "
                            "anchor close.", True),
    "A4_ots_anchor": ("A4 over Nithya's shoulder",
                      "Over-the-shoulder shot from behind and slightly to the left of Nithya: her left shoulder "
                      "and the back of her head soft in the left foreground, looking across the table to the "
                      "EMPTY right chair in focus.", True),
    "A5_ots_guest": ("A5 over the guest's shoulder",
                     "Over-the-shoulder shot from behind the EMPTY right chair: the chair's backrest soft in the "
                     "right foreground, looking across the table at Nithya in focus on screen-left, facing "
                     "screen-right toward the camera side, eyes on the guest position.", True),
    "A6_insert_mic": ("A6 insert: mic",
                      "Insert close-up of the left boom-arm mic with the NM grille, shallow depth of field, the "
                      "sunset window as soft bokeh behind. No people.", False),
    "A6_insert_mug": ("A6 insert: mug",
                      "Insert close-up of one NM mug on the walnut table, gentle steam, window bokeh behind. "
                      "No people.", False),
    "window_cutaway": ("Window cutaway",
                       "Cutaway through the glass wall: the cable-stayed bridge and river at sunset, a faint "
                       "reflection of the warm studio lights on the glass. No people.", False),
}


def prompt(plate_id: str, outfit: str = "grey blazer") -> str:
    title, shot, with_nithya = PLATES[plate_id]
    parts = [f"Camera-angle plate {plate_id} ({title}) for a podcast studio.", shot, STUDIO]
    parts.append(NITHYA if with_nithya else "Nobody is in the frame.")
    if with_nithya or plate_id.startswith("A2"):
        parts.append(EMPTY_GUEST)
    parts.append(STYLE)
    return "\n\n".join(parts)
