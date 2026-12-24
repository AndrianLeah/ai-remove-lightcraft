"""Every model the app runs and what each does best, as measured: sizes, squares, strengths; the names of its variants."""
import collections

import engines
import holder
import model_files
from i18n import _

# SDXL starts from pure noise (strength 1.0) on the photo with the hole masked out: nothing of the removed object can
# leak in, so it needs no LaMa pre-fill (below 1.0 the object shows through as a ghost)
SDXL_STRENGTH = 1.0
# SDXL sees the area upright, as the photo is seen. Sideways (sensor orientation, which a portrait photo has) it took
# the sky for ground — a mound or a rock where a hat stood against the sky — and filled a person-shaped hole with
# posts. Upright it fills a hole in the shape of a person with a person if something of theirs is left outside the
# selection (a bag at their side: 3 variants in 4); with the bag selected too, none.
SDXL_UPRIGHT = True
SDXL_LIKE = ("sdxl", "rorem")  # RORem is SDXL Inpainting with another UNet: everything above applies to it too
SHADOW_MARGIN = 1.35  # "Includi l'ombra" looks for the shadow in an area this many times the object's extent
# Long removals (tiles.py). When one pass would enlarge an engine's fill more than TILE_FROM times and the hole is
# long and thin (a pole, a cord, a railing — at least TILE_LONG times longer than wide, measured in the area: a pole
# 21, cords 22, a person 5-7, a person with their shadow 10) so that squares along it see the photo across it (its
# width at most TILE_WIDE of a square's side), each variant is filled in squares as small as TILE_BUDGET seconds per
# variant allow on this PC. "Full detail" redraws such a removal's chosen variant in squares as near the engine's own
# size as REFINE_BUDGET allows, at REFINE_STRENGTH: sharp, and what the variant shows stays where it is.
# Not for a person or a car: squares through such a hole each drew a piece of something (a wall, a giant bush), and
# redrawn in squares an invented bush became a felt blob or a dark silhouette, at every strength and size tried.
TILE_FROM = 3.2
TILE_LONG = 12.0
TILE_WIDE = 0.5
TILE_BUDGET = 60.0
REFINE_BUDGET = 150.0
REFINE_STRENGTH = 0.75  # on the pole: 0.5 kept the variant's blur in places (a grid of strokes on a plain wall)
# Every model the app runs, in one place (the window's names and menu: ui.py; downloads and licences: model_files):
# - label: the first word of its variants' labels ("FLUX 2", stored in projects: never change one);
# - engine: the engines class it runs on, kept in the Session attribute of the first model using it (OSOR runs on
#   FLUX's engine with its adapter); None: LaMa, a function;
# - sizes: what it draws at (tiles.py squares, Session.enlarged);
# - seed: its seed offset, so that variants of different models for the same removal differ.
ModelSpec = collections.namedtuple("ModelSpec", "label engine sizes seed")
ENGINES = {
    "lama": ModelSpec("LaMa", None, (512,), 0),
    "sdxl": ModelSpec("SDXL", "SDXL", (engines.SDXL.S,), 0),
    "rorem": ModelSpec("RORem", "RORem", (engines.SDXL.S,), 5000),
    "flux": ModelSpec("FLUX", "FLUX", engines.FLUX_SIZES, 1000),
    "osor": ModelSpec("OSOR", "FLUX", engines.FLUX_SIZES, 2000),
    "qwen": ModelSpec("Qwen", "Qwen", (engines.QWEN_SIZE,), 4000),
    "dai": ModelSpec("DAI", "DAI", (), 6000),  # no squares: it sees the whole area at engines.DAI_SIZE
    "fill": ModelSpec("Fill", "FLUX", engines.FLUX_SIZES, 3000),  # "Draw something new": FLUX drawing its prompt
}
# "Remove reflections": what these take away is a reflection's light, subtracted from the photo where the selection is
# (or everywhere), not a hole filled — no blend, no squares, the raw's own values kept (RawDNG.subtract_region). The
# model runs once per removal; how much of its light is taken away is the removal's strength (Removal.strength, the
# window's slider: 0 to model_files.REFLECTION_MAX).
REFLECTION_MODELS = ("dai",)
# projects saved before the slider had a variant per strength, in this order ("DAI 2": 100 %): the chosen one's
# becomes the removal's strength
OLD_REFLECTION_STRENGTHS = (0.75, 1.0, 0.5, 1.25)
REFLECTION_FEATHER = 0.01  # a selection's reflection fades out over this share of its area's long side, both ways
# "Draw something new" (generative fill): what the prompt describes, drawn into the selection by FLUX Fill and written
# into the RAW like a removal's fill. Measured on 6 fills of the user's photos (a bench, an amphora, a tram out of
# focus, clouds, a man walking a dog, a lemon tree in a pot), after the RAW write-back:
# - the prompt alone: none of the words that keep a removal's hole empty (engines.FLUX.fill draw=True);
# - the area square and seen upright, as the photo is seen: on its side, as removals show it to FLUX, a lemon tree in
#   a pot came out as broken pots in 2 variants of 2, upright it was drawn in 2 of 2;
# - in one pass (no squares), blended without texture transfer: the ring's texture is the surroundings', not the new
#   object's;
# - no "Full detail": its squares declined wide holes and drew an artifact under a bench.
# A removal of this kind gets only Fill variants (Removal.kind), one removal per selection (never split in parts).
DRAW_MODELS = ("fill",)
DRAW_SOFT = 2.0  # drawn more than this many times smaller than the photo: the window says it may look soft
# the attribute each engine lives in, in the holder and in a Session: sdxl, rorem, flux, qwen... (one loaded at a time)
ENGINE_ATTRS = holder.EngineHolder(ENGINES).attrs
# models AI Remove had and no longer runs, and the one that does their job now (--auto, the MCP server)
RETIRED = model_files.RETIRED
TILE_SIZES = {m: s.sizes for m, s in ENGINES.items()}
# SDXL fills a long, thin hole with a long, thin thing (a plank where a cord was, a rod where a pole was), in one pass
# and more so in squares, measured: its variants stay in one pass. It still redraws for "Full detail" without FLUX.
TILED_VARIANTS = ("flux", "lama")
# A cord, a cable, a wire, a pole selected closely: a long hole at most THIN px wide. LaMa, in squares at its own
# size, continues what is behind it best and in seconds (railing cords in front of columns, a doorway, a sign: FLUX
# redrew a column's base, SDXL drew planks): the window adds a LaMa variant to the generative ones.
THIN = 128
TILE_SCALES = (1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0)  # square side / engine size tried, smallest first
# Qwen-Image in squares (an area longer than a square): each square sees the area as it is as its condition picture,
# not the earlier squares' fill (which it still continues: engines.QWEN_LOCK), so one encoder session per removal reads
# every square of every variant (engines.Qwen.prepare). False: each square that sees an earlier one's fill is read
# again in each variant (an encoder session each, ~10-15 s). Measured on a woman in front of steps (2 squares): the
# same fill and no seam where the squares meet; reading 17 s per removal instead of 28-30 s, then ~14 s per variant.
QWEN_SQUARES_SEE_AREA = True
# Qwen-Image draws any size: an area up to QWEN_ONE_PASS times longer than wide is drawn in one pass in its own shape
# (QWEN_SIZE on its short side, engines.qwen_dims), not in squares of its short side. Measured (RX 7800 XT, woman in
# front of steps, 3456 x 4878): 79-82 s per variant instead of 101-128 s in 2 squares, no seam, the same memory (its
# condition pictures have a square's pixels). 1024 x 1792: 8.5 s/step instead of 4.1, still less than 2 squares.
QWEN_ONE_PASS = 1.75
REFINED = " HD"  # label suffix of a variant redrawn by "Full detail"
MODELS = {m: s.label for m, s in ENGINES.items()}  # model -> its variants' label
LABEL_MODELS = {v: k for k, v in MODELS.items()}  # a variant label's first word -> its model


def model_kind(model):
    """What a model's variants do: "reflect" (Remove reflections), "draw" (Draw something new) or "remove"."""
    return "reflect" if model in REFLECTION_MODELS else "draw" if model in DRAW_MODELS else "remove"


def label_text(label):
    """A variant's label as shown: model names stay, the old result's is translated (projects made before the
    translation say "Precedente")."""
    return _("Previous") if label in ("Previous", "Precedente") else label


def variant_text(r, label):
    """A variant of r as shown: its label (label_text), or for a reflection removal's, how much of the reflection it
    takes away ("DAI 75 %": its strength)."""
    if reflection_variant(label):
        return f"{label.split()[0]} {round(100 * r.strength)} %"
    return label_text(label)


def reflection_variant(label):
    """The number of a reflection removal's variant ("DAI 1" -> 1), None for any other label."""
    parts = (label or "").split()
    if len(parts) == 2 and LABEL_MODELS.get(parts[0]) in REFLECTION_MODELS and parts[1].isdigit():
        return int(parts[1])
    return None
