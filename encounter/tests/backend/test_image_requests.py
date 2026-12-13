"""Image requests (owner rule 2026-12-13): Gemini mark cleanup, system pick, owner overrule,
reference downloads and the read-only file route."""
import io
import zipfile

import cv2
import numpy as np
import pytest

from navura_core.media.image_check import _star, clean, crop_box, find_marks, pick_best
from tests.backend.conftest import ORIGIN


def scene(w: int, h: int, seed: int = 1) -> np.ndarray:
    rng = np.random.default_rng(seed)
    img = np.zeros((h, w, 3), np.uint8)
    img[:] = (40, 70, 110)
    cv2.line(img, (0, int(h * 0.9)), (w, int(h * 0.6)), (20, 30, 60), max(2, w // 200))  # a straight edge
    img = cv2.add(img, rng.integers(0, 12, img.shape, dtype=np.uint8))
    return img


def add_mark(img: np.ndarray, x: int, y: int, d: int, alpha: float = 0.3) -> np.ndarray:
    a = _star(d)[..., None] * alpha
    reg = img[y:y + d, x:x + d].astype(np.float32)
    img[y:y + d, x:x + d] = np.clip(reg * (1 - a) + 255 * a, 0, 255).astype(np.uint8)
    return img


def test_known_gemini_size_is_cropped_clear_of_the_mark(tmp_path):
    img = add_mark(scene(2720, 1530), 2427, 1228, 122)
    src = tmp_path / "Gemini_Generated_Image_x.png"
    cv2.imwrite(str(src), img)
    chk = clean(src, tmp_path / "out.png")
    assert chk.mark_removed and chk.out_width < 2427 and abs(chk.out_width / chk.out_height - 16 / 9) < 0.01
    assert chk.out_width >= 1920 and not any("16:9" in n for n in chk.notes)
    assert find_marks(cv2.imread(str(tmp_path / "out.png"))) == []


def test_unknown_size_found_by_template_and_clean_image_untouched(tmp_path):
    img = add_mark(scene(2400, 1350, seed=2), 2150, 1090, 104, alpha=0.35)
    marks = find_marks(img)
    assert marks and abs(marks[0][0] - 2150) < 12 and abs(marks[0][1] - 1090) < 12
    x0, y0, x1, y1 = crop_box(2400, 1350, marks)
    assert x1 <= 2150 - 8 or y1 <= 1090 - 8
    plain = tmp_path / "plain.png"
    cv2.imwrite(str(plain), scene(2400, 1350, seed=3))
    chk = clean(plain, tmp_path / "plain_out.png")
    assert not chk.mark_removed and (chk.out_width, chk.out_height) == (2400, 1350)


def test_portrait_upload_gets_a_16x9_note(tmp_path):
    p = tmp_path / "tall.png"
    cv2.imwrite(str(p), scene(1080, 1920))
    assert any("16:9" in n for n in clean(p, tmp_path / "o.png").notes)


def test_pick_best_prefers_face_match_then_size():
    checks = {
        "a.png": {"out_width": 2400, "out_height": 1350, "face_ok": False, "face_distance": 0.71},
        "b.png": {"out_width": 1600, "out_height": 900, "face_ok": True, "face_distance": 0.41},
        "c.png": {"out_width": 2400, "out_height": 1350, "face_ok": True, "face_distance": 0.35},
    }
    path, why = pick_best(checks)
    assert path == "c.png" and "0.35" in why and "best of 3" in why
    assert pick_best({"x.png": {"out_width": 10, "out_height": 10}, "y.png": {"out_width": 20, "out_height": 20}})[0] == "y.png"


def test_api_upload_cleans_picks_and_owner_overrules(client, core, root, tmp_path):
    rt = core.graph_rt
    (root / "assets/locked/studio").mkdir(parents=True)
    cv2.imwrite(str(root / "assets/locked/studio/plate_master.png"), scene(640, 360))
    t, _ = rt.manual.request(title="Plate", prompt="p", key="plate:x:A1_wide", slot="A1_wide",
                             reference_paths=["assets/locked/studio/plate_master.png"])
    big = add_mark(scene(2720, 1530, seed=4), 2427, 1228, 122)
    small = cv2.resize(big, (1360, 765))
    files = []
    for name, img in (("Gemini_Generated_Image_1.png", big), ("Gemini_Generated_Image_2.jpg", small)):
        ok, buf = cv2.imencode(".png" if name.endswith(".png") else ".jpg", img)
        files.append(("files", (name, buf.tobytes(), "image/png")))
    r = client.post(f"/api/manual-tasks/{t.id}/upload", headers=ORIGIN, files=files)
    assert r.status_code == 200, r.text
    mt = r.json()
    assert mt["slot"] == "A1_wide" and mt["picked_by"] == "system"
    assert mt["picked"].endswith("Gemini_Generated_Image_1.png")
    assert all(u.endswith(".png") for u in mt["uploads"])  # cleaned copies are PNG
    assert mt["checks"][mt["picked"]]["mark_removed"] is True
    assert (root / "manual" / t.id / "originals" / "Gemini_Generated_Image_2.jpg").exists()
    # the cleaned upload and the reference are readable on the card
    assert client.get(f"/api/files/{mt['picked']}").status_code == 200
    assert client.get("/api/files/assets/locked/studio/plate_master.png").status_code == 200
    # owner overrules
    other = next(u for u in mt["uploads"] if u != mt["picked"])
    r = client.post(f"/api/manual-tasks/{t.id}/pick", headers=ORIGIN, json={"path": other})
    assert r.status_code == 200 and r.json()["picked"] == other and r.json()["picked_by"] == "owner"
    assert client.post(f"/api/manual-tasks/{t.id}/pick", headers=ORIGIN, json={"path": "manual/x.png"}).status_code >= 400
    assert any(e.type == "manual.picked" for e in core.log.list())
    # references, numbered in attach order
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/manual-tasks/{t.id}/references.zip").content))
    assert z.namelist() == ["1_plate_master.png"]


@pytest.mark.parametrize("path", ["../.env", ".env", "assets/raw/w1.png", "data/encounter.db",
                                  "library/../.env", "assets/locked/../../.env"])
def test_file_route_refuses_outside_readable_folders(client, root, path):
    (root / ".env").write_text("SECRET=1")
    r = client.get(f"/api/files/{path}")
    assert r.status_code in (400, 404) and "SECRET" not in r.text
