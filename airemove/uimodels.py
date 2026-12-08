"""The models as the window and the panel show them: their names, the menu's groups and tabs, what the text field is
for, and each model's line in the menu (name, what it is for, what a variant takes here). Moved out of ui.py, which
still offers every name here (from uimodels import *)."""
import numpy as np
from PIL import Image

import airemove as A
from i18n import _, _n, N_
from uitheme import *  # noqa: F401,F403

MODEL_KEYS = ["sdxl", "flux", "lama", "osor", "qwen", "rorem", "dai", "fill"]  # tests: remove:n,i / model:i use these
# the models' own names, as the menu shows them (variant labels keep their short ones: airemove.MODELS)
MODEL_NAMES = {"sdxl": "SDXL", "flux": "FLUX Fill", "lama": "LaMa", "osor": "OSOR",
               "qwen": "Qwen-Image", "rorem": "RORem", "dai": "DAI", "fill": N_("Generative fill")}
# the menu: what fills the selection, quickest first, then what takes the object's shadow too
# the menu: four models, each with a job of its own (model_caveat says what each is not for). SDXL stays an engine
# (RORem runs on its files, "Full detail" without FLUX) and OSOR too ("Include the shadow"), out of the menu: SDXL drew
# a person back where RORem drew none, OSOR's fills are softer than FLUX's after "Include the shadow".
FILL_MENU = ("lama", "rorem", "flux", "qwen")
# then what draws something new where the selection is (airemove.DRAW_MODELS), then what takes a reflection away
# instead: "Remove reflections" works on the whole photo with nothing selected
MENU_MODELS = FILL_MENU + A.DRAW_MODELS + A.REFLECTION_MODELS
MODEL_GROUPS = ((N_("Fill the selection"), FILL_MENU), (N_("Draw something new"), A.DRAW_MODELS),
                (N_("Remove reflections"), A.REFLECTION_MODELS))
# what to do, the window's and the panel's tabs (panel.py): each with its models, the menu only where there is a choice
TABS = {"remove": (N_("Remove"), FILL_MENU), "fill": (N_("Fill"), A.DRAW_MODELS),
        "reflect": (N_("Reflections"), A.REFLECTION_MODELS)}


def tab_of(kind):
    """The tab of a model's or a removal's kind (airemove.model_kind, Removal.kind)."""
    return {"draw": "fill", "reflect": "reflect"}.get(kind, "remove")
# what the text field is for: what to put there (SDXL, FLUX Fill), the name of what to remove (Qwen-Image: it names
# the selection itself, a name corrects it), what to draw (Generative fill: required) or nothing (LaMa and OSOR read
# no text; RORem works with its authors' fixed prompt and no guidance, which a text would hardly steer; DAI has its
# own fixed prompt)
PROMPT_MODE = {"sdxl": "fill", "flux": "fill", "qwen": "name", "lama": None, "osor": None,
               "rorem": None, "dai": None, "fill": "draw"}
# every model of airemove.ENGINES (the one list of models) has a name, a place in the menu and a text mode here: a model
# added there and forgotten here stops the window at once, instead of a menu that cannot show it
assert (set(MODEL_KEYS) == set(MODEL_NAMES) == set(PROMPT_MODE) == set(A.ENGINES)
        and set(MENU_MODELS) <= set(A.ENGINES)), "ui.py's model tables differ from airemove.ENGINES"


def model_meta():
    """model -> (name, what it is for, what one variant takes on this PC from the last runs): the model menu's lines,
    in the window and in the panel (panel.py)."""
    def each(key):
        return _("~{time} each", time=_fmt_s(A.expected(key)))
    return {
        "lama": ("LaMa", _("Quick fill · plain backgrounds"), "~" + _fmt_s(A.expected("lama"))),
        "rorem": ("RORem", _("People and objects · draws no one back"), each("rorem_variant")),
        "flux": ("FLUX Fill", _("Architecture · large areas"), each("flux_variant")),
        "qwen": ("Qwen-Image", _("People and objects · complex backgrounds"), each("qwen_variant")),
        "dai": ("DAI", _("Reflections in glass · whole photo or selection"),
                "~" + _fmt_s(A.expected("dai_variant"))),
        "fill": (_(MODEL_NAMES["fill"]), _("What you describe, drawn in the selection"), each("fill_variant"))}


def model_infos():
    """What each model is good at, a few lines each: the window's and the panel's "What it does"."""
    flux = A.expected("flux_variant")
    info = {
        "lama": _("LaMa — on the processor, a single result in ~{time}. It continues what is around (wall, sky, "
                  "lawn, tarmac): very good for small and medium objects on plain or repetitive backgrounds. On "
                  "large areas or structures (doors, windows, people in front of buildings) it tends to blur.",
                  time=_fmt_s(A.expected("lama"))),
        "flux": _("FLUX Fill — the most realistic: it respects light, perspective and the lines of architecture; "
                  "best for large or difficult areas. ~{time} per variant (Turbo, 8 steps). It takes almost the "
                  "whole GPU: switching to FLUX unloads RORem and SAM (~15 s the first time; SAM reloads by itself "
                  "at the next click). Non-commercial licence (FLUX.1 [dev]).",
                  time=_fmt_s(flux)),
        "qwen": _("Qwen-Image — it first recognises what you selected (the progress bar says what), then removes "
                  "it and redraws the scene behind it: steps, columns, railings carry on. For large areas on "
                  "complex backgrounds, where FLUX invents a bush or a blob. ~{time} per variant, ~1 min more for "
                  "the first one of a removal. Select the whole object (a bag, a shadow): what is left outside "
                  "stays. If it names the object wrongly, write its name in English (e.g. \"the lamp post\"). It "
                  "takes almost the whole GPU. Non-commercial licence (Qwen Research).",
                  time=_fmt_s(A.expected("qwen_variant"))),
        "rorem": _("RORem — SDXL retrained only to remove, ~{time} per variant, each one different. Where SDXL "
                   "draws a person or an odd object back into the hole (the other one of two people, the owner of a "
                   "bag left outside the selection), RORem draws what is behind. On a long thin hole (a pole) or up a "
                   "path it can leave a seam or a rock face: there LaMa or FLUX Fill. It uses SDXL's files. "
                   "Licence Apache-2.0 (commercial use allowed).",
                   time=_fmt_s(A.expected("rorem_variant"))),
        "dai": _("DAI (Dereflection Any Image) — it finds the light the glass reflects over the photo (the "
                 "street in a shop window, a veil over what is behind it) and takes it away from the RAW itself: "
                 "every detail stays, nothing is redrawn. With nothing selected, the whole photo; with a "
                 "selection, there, fading out around it. ~{time}; then Strength, under the result, says how much "
                 "of it goes, 0 to 150 % (75 % at first). Licence Apache-2.0.",
                 time=_fmt_s(A.expected("dai_variant"))),
        "fill": _("Generative fill — FLUX Fill draws what you describe (in English) in the selection, with the "
                  "photo's light and focus, and it is written into the RAW like a removal. The selection is the "
                  "shape it fills: for something that stands, select down to the ground. It draws no shadow on "
                  "the ground. A large selection is drawn smaller than the photo and looks soft (the variant says "
                  "how much). ~{time} per variant. Non-commercial licence (FLUX.1 [dev]).",
                  time=_fmt_s(A.expected("fill_variant")))}
    return info


def tile_image(s, r, idx, size):
    """Candidate idx of r on the photo around what it filled (base.png look), as a square thumbnail: the whole
    hole for an object, a piece of it a few times its width for a pole or a cord (all of a long one would be a
    thin line, and the variants would all look the same)."""
    patch, al = s.variant_view(r, idx)
    Y0, Y1, X0, X1 = r.base_rect
    base = s.base_arr[Y0:Y1, X0:X1].astype(np.float32)
    ph, pw = base.shape[:2]
    im = base * (1 - al[:ph, :pw, None]) + patch[:ph, :pw].astype(np.float32) * al[:ph, :pw, None]
    out = Image.fromarray(np.clip(im, 0, 255).astype(np.uint8))
    ys, xs = np.nonzero(al[:ph, :pw] > 0.02)
    if len(ys):
        hh, ww = ys.max() - ys.min() + 1, xs.max() - xs.min() + 1
        side = int(min(np.clip(3 * min(hh, ww) + 48, 160, max(hh, ww) + 48), ph, pw))
        cy, cx = (int(ys.mean()), int(xs.mean())) if max(hh, ww) > 4 * min(hh, ww) else \
            ((ys.min() + ys.max()) // 2, (xs.min() + xs.max()) // 2)
        y0, x0 = int(np.clip(cy - side // 2, 0, ph - side)), int(np.clip(cx - side // 2, 0, pw - side))
        out = out.crop((x0, y0, x0 + side, y0 + side))
    else:
        s = min(out.size)
        out = out.crop(((out.width - s) // 2, (out.height - s) // 2, (out.width + s) // 2, (out.height + s) // 2))
    return out.resize((size, size), Image.LANCZOS)


def _fmt_s(s):
    """A time as the window says it (ui.App.fmt_s): looked up when a line is made, ui imports this module."""
    from ui import App
    return App.fmt_s(s)
