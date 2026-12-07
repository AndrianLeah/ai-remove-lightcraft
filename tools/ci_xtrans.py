"""rawdng.RawDNG on 2x2 Bayer and 6x6 Fuji X-Trans CFA DNGs, without LightCraft and without torch (numpy, scipy,
tifffile, PIL only): `venv/bin/python tools/ci_xtrans.py` (CI: tools/ci_smoke.py remove), exit status 1 at the first check that fails.

The DNGs are synthetic and laid out like LightCraft's export (dngCompression=uncompressed: one 16-bit CFA image in
strips, optical-black borders, ForwardMatrix, a DefaultCrop): a neutral grey ramp and a corner of blown sky. Cases:
Bayer RGGB with 2x2 black levels; X-Trans (the real pattern) with 6x6, 2x2 and 1x1 black levels.

Checks, per case: it opens; grey renders neutral; render_small / preview_lum / global_gain have the expected sizes;
filling a region with its own render gives back its values within the sensor noise; blown sky renders neutral and
fills back to clipped values; write_cfa changes only the box; noise_model is finite. For Bayer, also: render,
render_small, preview_lum, global_gain, noise_model, fill_region and saturation equal those of rawdng.py before
X-Trans support (git b0b2bcd), bit for bit. And: in the X-Trans pattern every pixel has all three colours within its
5x5 neighbourhood (what demosaic needs); with no optical black (an X-T4's DNG) and textured mid-tones, noise_model
leaves the textured bin out and finds the sensor's noise.
"""
import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import tifffile

ROOT = Path(__file__).resolve().parent.parent
BEFORE = "b0b2bcd"  # the last commit with the 2x2-only rawdng.py
H, W = 1200, 1800  # the visible frame
CROP = 6  # DefaultCropOrigin inside the active area
TOP, LEFT, BOTTOM, RIGHT = 48, 48, 6, 6  # sensor rows / columns around the active area (optical black)
WHITE = 15600
SAT = WHITE + 40
NEUTRAL = np.array([0.52, 1.0, 0.61])
FORWARD = np.array([[0.60, 0.15, 0.2142], [0.25, 0.70, 0.05], [0.02, 0.10, 0.7049]])
NOISE = (0.6, 9.0)  # variance = a * signal (DN) + b
SKY = (900, 1350)  # frame pixels below and right of this corner are blown
XTRANS = np.array([[1, 2, 1, 1, 0, 1], [0, 1, 0, 2, 1, 2], [1, 2, 1, 1, 0, 1],
                   [1, 0, 1, 1, 2, 1], [2, 1, 2, 0, 1, 0], [1, 0, 1, 1, 2, 1]])  # 0 R, 1 G, 2 B
BAYER = np.array([[0, 1], [1, 2]])
BLACK2 = np.array([[1022.5, 1024.0], [1023.5, 1025.0]])
CASES = [("bayer", BAYER, BLACK2),
         ("xtrans, 6x6 black", XTRANS, 1022 + (np.arange(36).reshape(6, 6) % 5) * 0.5),
         ("xtrans, 2x2 black", XTRANS, BLACK2),
         ("xtrans, 1x1 black", XTRANS, np.array([[1024.0]]))]


class Failed(Exception):
    pass


def expect(ok, what):
    if not ok:
        raise Failed(what)
    print("  ok   " + what, flush=True)


def load(name, source):
    spec = importlib.util.spec_from_file_location(name, source)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def rat(values, den=10000):
    return tuple(v for x in np.ravel(values) for v in (int(round(float(x) * den)), den))


def scene(xyz2srgb):
    """Linear sRGB of the active area: a neutral ramp (80..450 DN, where noise_model measures) and the blown sky."""
    y, x = np.mgrid[-CROP:H + CROP, -CROP:W + CROP].astype(np.float64)
    rgb = (0.01 + 0.04 * np.clip(x, 0, W) / W)[..., None] * np.ones(3)
    rgb[(y >= SKY[0]) & (x >= SKY[1])] = (5.6, 6.0, 6.6)
    return rgb


def write_dng(path, pattern, black, xyz2srgb, rgb=None, border=(TOP, LEFT, BOTTOM, RIGHT)):
    """The scene (or `rgb`: linear sRGB of the active area) through a sensor with `pattern` (tile) and `black` (its
    own repeat size), `border` rows / columns around the active area, into an uncompressed CFA DNG.
    Returns the mosaic and the noise-free one."""
    rgb = scene(xyz2srgb) if rgb is None else rgb
    top, left, bottom, right = border
    ah, aw = rgb.shape[:2]
    ph, pw = pattern.shape
    cam = np.einsum("ij,hwj->hwi", np.linalg.inv(xyz2srgb @ FORWARD), rgb) * NEUTRAL
    rows, cols = top + ah + bottom, left + aw + right
    yy, xx = np.mgrid[0:rows, 0:cols]
    py, px = (yy - top) % ph, (xx - left) % pw
    blk = np.tile(black, (ph // black.shape[0], pw // black.shape[1]))[py, px]
    ch = pattern[py, px]
    act = (slice(top, top + ah), slice(left, left + aw))
    signal = np.zeros((rows, cols))
    signal[act] = np.clip(np.take_along_axis(cam, ch[act][..., None], axis=2)[..., 0], 0, None) * (WHITE - blk[act])
    noise = np.random.default_rng(1).normal(0, 1, (rows, cols)) * np.sqrt(NOISE[0] * signal + NOISE[1])
    cfa = np.clip(np.round(blk + signal + noise), 0, SAT).astype(np.uint16)
    cm = np.diag(NEUTRAL) @ np.linalg.inv(FORWARD)
    tags = [(33421, 3, 2, (ph, pw), True), (33422, 1, ph * pw, tuple(int(v) for v in pattern.ravel()), True),
            (50706, 1, 4, (1, 4, 0, 0), True), (50707, 1, 4, (1, 3, 0, 0), True),
            (50708, "s", 0, "AI Remove CI", True), (50710, 1, 3, (0, 1, 2), True), (50711, 3, 1, 1, True),
            (50713, 3, 2, tuple(black.shape), True), (50714, 5, black.size, rat(black), True),
            (50717, 4, 1, WHITE, True), (50719, 4, 2, (CROP, CROP), True),
            (50720, 4, 2, (aw - 2 * CROP, ah - 2 * CROP), True), (50721, 10, 9, rat(cm), True),
            (50728, 5, 3, rat(NEUTRAL, 1000000), True), (50778, 3, 1, 21, True),
            (50829, 4, 4, (top, left, top + ah, left + aw), True), (50964, 10, 9, rat(FORWARD), True)]
    tifffile.imwrite(path, cfa, photometric=32803, rowsperstrip=6, compression=None, extratags=tags, metadata=None,
                     software="AI Remove ci_xtrans.py")
    return cfa, blk + signal


def run_case(name, pattern, black, tmp, mod, old_mod):
    print(f"{name}:", flush=True)
    path = tmp / (name.replace(", ", "-").replace(" ", "") + ".dng")
    cfa, clean = write_dng(path, pattern, black, mod.XYZD50_TO_SRGB)
    ph, pw = pattern.shape
    raw = mod.RawDNG(str(path))
    b = 2 if ph == 2 else 3
    expect(raw.pdim == (ph, pw) and raw.bin == b and (raw.pattern == pattern).all(), f"opens: pattern {ph}x{pw}, bin {b}")
    expect(raw.black.shape == (ph, pw), f"black level resized to {ph}x{pw}")
    fy, fx, fh, fw = raw.frame
    expect((fh, fw) == (H, W) and fy % ph == 0 and fx % pw == 0, f"frame {fw}x{fh}")
    gain = raw.global_gain()
    expect(np.isfinite(gain) and 0.5 <= gain <= 64, f"global_gain {gain:.2f}")
    lum = raw.preview_lum()
    expect(lum.shape == (H // b, W // b) and np.isfinite(lum).all() and lum.max() > 0, f"preview_lum {lum.shape}")

    grey = (fy + 300, fy + 420, fx + 600, fx + 720)
    img, g = raw.render(grey, gain)
    mean = img.reshape(-1, 3).mean(0)
    expect(np.isfinite(img).all() and g == gain and np.ptp(mean) < 0.02 and 0.05 < mean.mean() < 0.95,
           f"grey renders neutral grey ({mean.round(3)})")
    small, __ = raw.render_small(grey, gain)
    expect(small.shape == (120 // b, 120 // b, 3) and np.isfinite(small).all(), f"render_small {small.shape}")
    off, __ = raw.render_small((grey[0] + 1, grey[1] + 1, grey[2] + 1, grey[3] + 1), gain)  # an unaligned box
    expect(np.isfinite(off).all() and off.shape[0] in (120 // b, 120 // b - 1), f"render_small, unaligned box {off.shape}")
    lin = mod.RawDNG.inv_oetf(img).reshape(-1, 3).mean(0)
    expect(abs(small.reshape(-1, 3).mean(0) / lin - 1).max() < 0.03, "render_small agrees with render")

    region = (slice(grey[0], grey[1]), slice(grey[2], grey[3]))
    new = raw.fill_region(grey, img, gain, np.ones((120, 120)))
    sigma = float(np.std(cfa[region] - clean[region]))  # the sensor's noise in the box
    err = new.astype(float) - cfa[region]
    expect(abs(err.mean()) < 0.5 * sigma and err.std() < 2.2 * sigma,
           f"fill with its own render: error {err.std():.1f} DN rms, sensor noise {sigma:.1f}")

    sky = (fy + 960, fy + 1140, fx + 1440, fx + 1620)
    sg = 1.0  # the ramp is dark: at its gain the sky's white is far past render's (fill_region then leaves it alone)
    simg, __ = raw.render(sky, sg)
    expect(np.isfinite(simg).all() and np.ptp(simg.reshape(-1, 3).mean(0)) < 0.02, f"blown sky renders neutral ({simg.reshape(-1, 3).mean(0).round(3)})")
    sfill = raw.fill_region(sky, simg, sg, np.ones((180, 180)))
    syy, sxx = np.mgrid[sky[0]:sky[1], sky[2]:sky[3]]
    sblk = raw.black[(syy - TOP) % ph, (sxx - LEFT) % pw]
    expect((sfill >= sblk + 0.98 * (WHITE - sblk)).mean() > 0.95, "blown sky fills back to clipped values")

    work = cfa.copy()
    work[region] = new
    out = tmp / "out.dng"
    raw.write_cfa(str(out), work, [grey])
    back = tifffile.imread(out)
    diff = back != cfa
    inside = np.zeros_like(diff)
    inside[region] = True
    expect(not diff[~inside].any() and diff[inside].any() and (back == work).all(), "write_cfa changes only the box")
    a, bb = raw.noise_model()
    expect(np.isfinite([a, bb]).all() and 0.05 <= a <= 8 and abs(a - NOISE[0]) < 0.3, f"noise_model a={a:.2f} b={bb:.1f}")

    if ph == 2 and old_mod:  # Bayer: nothing may have changed
        old = old_mod.RawDNG(str(path))
        same = lambda x, y: np.array_equal(x, y) and np.asarray(x).dtype == np.asarray(y).dtype
        o_img, o_g = old.render(grey, gain)
        expect(same(img, o_img) and o_g == g, "Bayer: render equals the version before X-Trans")
        expect(same(raw.render(grey)[0], old.render(grey)[0]), "Bayer: render with its own gain equals")
        expect(same(small, old.render_small(grey, gain)[0]), "Bayer: render_small equals")
        expect(same(raw.render_small(sky)[0], old.render_small(sky)[0]), "Bayer: render_small on sky equals")
        expect(same(off, old.render_small((grey[0] + 1, grey[1] + 1, grey[2] + 1, grey[3] + 1), gain)[0]),
               "Bayer: render_small, unaligned, equals")
        expect(same(lum, old.preview_lum()) and gain == old.global_gain(), "Bayer: preview_lum and global_gain equal")
        expect(raw.noise_model() == old.noise_model() and same(raw.saturation(), old.saturation()),
               "Bayer: noise_model and saturation equal")
        expect(same(new, old.fill_region(grey, img, gain, np.ones((120, 120)))), "Bayer: fill_region equals")
        expect(same(sfill, old.fill_region(sky, simg, sg, np.ones((180, 180)))), "Bayer: fill_region on sky equals")
        old.close()
    raw.close()


def noise_case(tmp, mod):
    """X-Trans with the X-T4's borders in LightCraft's DNG (13 rows, 6 columns: no optical black, so noise_model fits
    the noise floor too), a ramp from shadows to highlights (green 30..1500 DN), textured where green is 200-450 DN
    like foliage with no flat patch: that bin must be left out, the floor stay the sensor's."""
    print("xtrans, no optical black, textured mid-tones:", flush=True)
    from scipy import ndimage as ndi
    xyz2srgb = mod.XYZD50_TO_SRGB
    h, w = 2400, 3600  # every bin needs over 300 8x8 blocks in each of the 36 planes
    green = (np.linalg.inv(xyz2srgb @ FORWARD) @ np.ones(3) * NEUTRAL)[1] * (WHITE - 1024)  # DN per unit of grey
    x = np.arange(w + 2 * CROP) / (w + 2 * CROP)
    level = 30 * 50 ** x  # green DN, log ramp: each bin a fifth of the frame or more
    blobs = ndi.gaussian_filter(np.random.default_rng(2).normal(0, 1, (h + 2 * CROP, w + 2 * CROP)), 6)
    tex = 1 + 0.15 * blobs / blobs.std() * ((level >= 200) & (level < 450))
    rgb = (level / green * tex)[..., None] * np.ones(3)
    path = tmp / "xtrans-noise.dng"
    write_dng(path, XTRANS, np.array([[1022.0]]), xyz2srgb, rgb, border=(13, 6, 6, 6))
    raw = mod.RawDNG(str(path))
    try:  # closed also on a failure: Windows cannot delete the temporary folder with the DNG open
        expect(raw.read_noise() is None, "no optical black to measure the noise floor from")
        a, b = raw.noise_model()
        expect(abs(a - NOISE[0]) < 0.15 and b < 3 * NOISE[1],
               f"noise_model a={a:.2f} b={b:.1f} (made with {NOISE[0]} and {NOISE[1]}): the textured bin left out")
    finally:
        raw.close()


def main():
    mod = load("rawdng_new", ROOT / "airemove" / "rawdng.py")
    src = subprocess.run(["git", "show", f"{BEFORE}:airemove/rawdng.py"], cwd=ROOT, capture_output=True, text=True)
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        old_mod = None
        if src.returncode == 0:
            old_path = tmp / "rawdng_before.py"
            old_path.write_text(src.stdout)
            old_mod = load("rawdng_before", old_path)
        else:  # a shallow checkout (CI's): no rawdng.py from before to compare Bayer with
            print(f"  skip  Bayer equal to {BEFORE}: that commit is not in this checkout")
        wrap = np.pad(XTRANS, 2, mode="wrap")
        ok = all({0, 1, 2} <= set(wrap[i:i + 5, j:j + 5].ravel()) for i in range(6) for j in range(6))
        expect(ok, "X-Trans: every pixel has R, G and B within its 5x5 neighbourhood")
        for case in CASES:
            run_case(*case, tmp, mod, old_mod)
        noise_case(tmp, mod)
    print("all ok")


if __name__ == "__main__":
    try:
        main()
    except Failed as e:
        print("FAILED: " + str(e))
        sys.exit(1)
