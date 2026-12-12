import cv2
import numpy as np
import pytest

from navura_core.db import connect
from navura_core.events import EventLog
from navura_core.media import color, watermark


def test_watermark_inpaint_removes_corner_mark(tmp_path, watermarked):
    src, clean = watermarked
    before = src.read_bytes()
    log = EventLog(connect(tmp_path / "t.db"))
    res = watermark.remove_watermark(src, tmp_path / "out" / "w03.png", log=log, episode_id="e1")
    out = cv2.imread(str(res.dst))
    box = (slice(1240, 1350), slice(2520, 2630))
    marked = cv2.imread(str(src))
    err_before = np.abs(marked[box].astype(int) - clean[box]).mean()
    err_after = np.abs(out[box].astype(int) - clean[box]).mean()
    assert err_before > 10 and err_after < 3
    # rest of the image untouched, original untouched
    assert np.array_equal(out[:1000, :2000], clean[:1000, :2000])
    assert src.read_bytes() == before
    assert res.refined and log.list()[0].artifacts == [str(res.dst)]


def test_watermark_refuses_overwrite_and_batch_names(tmp_path, watermarked):
    src, _ = watermarked
    with pytest.raises(ValueError):
        watermark.remove_watermark(src, src)
    out = watermark.remove_batch([src], tmp_path / "anchor")
    assert out[0].dst.name == "w03.png"
    assert watermark.main([str(src), "--out-dir", str(tmp_path / "cli"), "--no-refine"]) == 0
    assert (tmp_path / "cli" / "w03.png").exists()


def test_watermark_keeps_alpha(tmp_path):
    img = np.full((300, 500, 4), 200, np.uint8)
    p = tmp_path / "a.png"
    cv2.imwrite(str(p), img)
    watermark.remove_watermark(p, tmp_path / "o" / "a.png")
    assert cv2.imread(str(tmp_path / "o" / "a.png"), cv2.IMREAD_UNCHANGED).shape[2] == 4


def test_colour_match_reduces_lab_delta(tmp_path):
    rng = np.random.default_rng(0)
    plate = np.clip(rng.normal((60, 110, 170), 20, (120, 160, 3)), 0, 255).astype(np.uint8)
    shot = np.clip(rng.normal((150, 120, 80), 25, (120, 160, 3)), 0, 255).astype(np.uint8)
    d0 = color.mean_lab_delta(shot, plate)
    out = color.match_to_plate(shot, plate, tmp_path / "m.png")
    assert d0 > 20 and color.mean_lab_delta(out, plate) < 1.5
    half = color.match_to_plate(shot, plate, strength=0.5)
    assert 1.5 < color.mean_lab_delta(half, plate) < d0


def test_media_cli_watermark(tmp_path, watermarked):
    from typer.testing import CliRunner
    from navura_core.media.cli import app
    src, _ = watermarked
    r = CliRunner().invoke(app, ["watermark", str(src), "--out-dir", str(tmp_path / "o")])
    assert r.exit_code == 0, r.output
    assert (tmp_path / "o" / "w03.png").exists()
