"""The variants of a removal: each model on its area, in one pass or in squares, "Full detail", reflections, the shadow
search."""
import time

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

import blend
import engines
import tiles
from areas import SRGB16, tone_curve
from errors import Fail, Stopped
from geometry import apply_t, feathered, grow, invert_t
from i18n import _
from kept import expected, log, measured
from modelspecs import (DRAW_MODELS, ENGINES, LABEL_MODELS, MODELS, QWEN_ONE_PASS, QWEN_SQUARES_SEE_AREA,
                        REFINE_BUDGET, REFINE_STRENGTH, REFINED, REFLECTION_FEATHER, REFLECTION_MODELS, SDXL_LIKE,
                        SDXL_STRENGTH, SDXL_UPRIGHT, SHADOW_MARGIN, THIN, TILE_BUDGET, TILE_FROM, TILE_LONG,
                        TILE_SCALES, TILE_SIZES, TILE_WIDE, TILED_VARIANTS, reflection_variant)
from removal import plan_region, split_selection


class Fills:
    """Part of airemove.Session: what it calls on self is there."""

    def load_sam(self):
        """SAM 3's model on the GPU, without a photo: the window loads it while the photo is being prepared."""
        return self.holder.load_sam()

    def get_sam(self):
        """SAM 3 with this photo analysed; reloaded if FLUX pushed it off the GPU."""
        return self.holder.sam_on(getattr(self, "base", None))

    def free_engines(self):
        """Every model but SAM 3 off the graphics card (out of memory: Session.run_model); get_engine loads one
        again. SAM 3 stays, as when SDXL's weights move to RAM: selecting goes on."""
        self.holder.free()

    def engine_loaded(self, model):
        return self.holder.loaded(model)

    def get_engine(self, model):
        """SDXL, RORem, FLUX or Qwen-Image on the GPU — one at a time (16 GB): switching unloads the
        others, and SAM 3 for FLUX and Qwen-Image. OSOR is FLUX's engine with OSOR's adapter (loaded the first time).
        A card with less memory keeps SDXL's and RORem's weights in RAM and moves them per step, or layer by layer
        when another program leaves too little free (engines.SDXL.offload), and DAI's UNet and ControlNet
        (engines.DAI.offload), so SAM 3 stays there and a removal still runs."""
        return self.holder.get(model)

    # -------------------------------------------------------------- generation
    def run_lama(self, r):
        t0 = time.time()
        self.check_stop()
        r.start_solver()
        plan = self.tile_plan(r, "lama")
        raw = (engines.lama(r.src, r.mask_img) if plan is None else
               self._tiled(r, "lama", None, plan, "", r.id, progress=self.check_stop))
        im = blend.seamless(raw, r.src, r.reg_mask, r.membrane, seed=r.id, texture=self.texture(r, "lama", plan))
        r.prefill = Image.composite(im, r.src, r.mask_img)  # diffusion starts from this, not from the object
        r.scale["LaMa"] = self.enlarged(r, "lama", plan)
        self.add_candidate(r, "LaMa", im)
        if plan is None:
            measured("lama", time.time() - t0)
        log(f"#{r.id} LaMa in {time.time() - t0:.1f}s")
        return "LaMa", im

    def check_stop(self, *__):
        """Raise Stopped when the window's Stop was pressed (called at every step and square)."""
        if self.stop.is_set():
            raise Stopped()

    def run_model(self, r, model, prompt, progress=None):
        """One variant of `model` for r: (label, image). Session.stop ends it at its next step: Stopped, and nothing
        is added (its number is used again by the next one)."""
        k = r.counts.get(model, 0)

        def step(i, total):
            self.check_stop()
            if progress:
                progress(i, total)

        def not_made():  # its number is free again; a removal without any still waits for its first (App.waiting)
            if k:
                r.counts[model] = k
            else:
                r.counts.pop(model, None)
            r.holes.pop(f"{MODELS[model]} {k + 1}", None)
        try:
            self.check_stop()
            return self.on_card(model, f"#{r.id}: {MODELS[model]} {k + 1}",
                                lambda: self._run_model(r, model, prompt, step))
        except BaseException:
            not_made()
            raise

    def on_card(self, model, what, work):
        """work(), which runs `model` on the graphics card. Stopped: what it left there is given back. Out of its
        memory: the models are taken off it, and Fail says what to do."""
        try:
            return work()
        except Stopped:
            engines._free_gpu()
            log(f"{what}: stopped")
            raise
        except Exception as e:
            if not engines._out_of_memory(e):
                raise
            oom = (str(e).splitlines() or [type(e).__name__])[0][:160]
        # out of the except: its traceback no longer holds the step's tensors on the card
        self.free_engines()
        log(f"{what}: out of video memory ({oom}): the models are off the card")
        raise Fail(_("The graphics card ran out of memory for {model}. AI Remove has freed it: try again, or first "
                     "close the programs using the card (games, other AI apps), or choose LaMa, which needs the "
                     "least.", model=MODELS[model]))

    def _run_model(self, r, model, prompt, progress):
        if model not in REFLECTION_MODELS:
            r.start_solver()
        eng = self.get_engine(model)
        if model in REFLECTION_MODELS:
            return self._reflection_variant(r, model, eng, progress)
        if model == "qwen":
            eng.hint = ", ".join(r.hints)
        if model in DRAW_MODELS:
            prompt = prompt.strip()
            if not prompt:
                raise Fail(_("Describe what to draw, in English (e.g. a wooden bench)."))
        k = r.counts.get(model, 0) + 1
        r.counts[model] = k
        seed = self.seed + 97 * r.id + ENGINES[model].seed + k
        if model == "flux":  # the text is encoded once per prompt (CPU, slow): not part of a variant's time
            eng.embeddings(f"{prompt}, {engines.DEFAULT_PROMPT}" if prompt else engines.DEFAULT_PROMPT, log)
        elif model in DRAW_MODELS:
            eng.embeddings(prompt, log)
        elif model == "osor":
            eng.embeddings(engines.OSOR_PROMPT, log, tokens=512)
        t0 = time.time()
        label = f"{MODELS[model]} {k}"
        plan = self.tile_plan(r, model)
        if plan is not None and model == "osor":  # an oblong area: in squares, effects joined
            effect = np.zeros(r.reg_mask.shape, np.uint8)
            raw_fill = self._tiled(r, model, eng, plan, prompt, seed, progress, effect=effect)
            hole = self._effect_hole(r, Image.fromarray(effect))
            if hole is not None:
                r.holes[label] = hole
        elif plan is not None:  # a long removal: in squares along the hole (tiles.py)
            raw_fill = self._tiled(r, model, eng, plan, prompt, seed, progress)
        elif model in SDXL_LIKE:
            # upright (SDXL_UPRIGHT); the sky the hole continues is held for the first steps (its colour is fixed
            # after the blend)
            up, down = (self._up, self._down) if SDXL_UPRIGHT else (lambda a: a, lambda a: a)
            flat = self.flat(r)
            hold = None if flat is None else (up(Image.fromarray(flat[1])), up(flat[0]))
            raw_fill = down(eng.fill(up(r.src), up(r.mask_img), prompt, seed, strength=SDXL_STRENGTH,
                                     progress=progress, hold=hold))
        elif model in DRAW_MODELS:  # upright, the prompt alone, in one pass (DRAW_MODELS)
            raw_fill = self._down(eng.fill(self._up(r.src), self._up(r.mask_img), prompt, seed, progress=progress,
                                           log=log, draw=True))
        elif model == "flux":
            # FLUX sees the area as the sensor stores it (a portrait photo on its side), unlike SDXL: sideways it keeps
            # skies clean, and upright it fills a standing, person-shaped hole with something standing — a signboard
            # on a path (4 variants in 8), a flag on a tower's edge (2 in 8), a new woman holding the bag left outside
            # the selection (6 in 8). Sideways: no signboards or flags, and a person once (legs, upside down).
            raw_fill = eng.fill(r.src, r.mask_img, prompt, seed, progress=progress, log=log)
        elif model == "qwen":
            raw_fill = self._qwen(eng, r.src, r.mask_img, prompt, seed, progress)
        else:  # OSOR: no prompt; it also says how far the object's shadow and reflection go
            raw_fill, effect = self._effect_fill(model, eng, r.src, r.reg_mask, seed, progress)
            hole = self._effect_hole(r, effect)
            if hole is not None:
                r.holes[label] = hole
        hole = r.holes.get(label)
        texture = self.texture(r, model, plan)
        if hole is None:
            im = blend.seamless(raw_fill, r.src, r.reg_mask, r.membrane, seed=seed, texture=texture)
        else:
            im = blend.seamless(raw_fill, r.src, hole, seed=seed, texture=texture)
        # SDXL only: its colours drift (a blue sky comes out grey) and seamless() over-corrects the held sky, which
        # match_flat puts right. RORem keeps the photo's colours: there match_flat only pulled the region towards
        # the colours spread in from the edge, and its border showed as a ghost of the selection's shape (a bin on a
        # wall, a pole's band in the sky, curves in a doorway: 6 of 22 removals on the bench, gone without it; a held
        # blue sky stays within 3 levels of the photo's)
        if model == "sdxl" and r.flat is not None:
            im = blend.match_flat(im, r.flat[1], r.flat[0])
        r.scale[label] = self.enlarged(r, model, plan)
        self.add_candidate(r, label, im)
        if plan is None:  # a tiled variant's time is the squares' (measured each)
            measured(f"{model}_variant", (time.time() - t0) / self.pass_cost(r, model))
        oblong = model == "qwen" and plan is None and self.pass_cost(r, model) > 1
        log(f"#{r.id} {label} in {time.time() - t0:.0f}s"
            + (f" ({len(plan[1])} squares of {plan[1].T} px at {plan[0]})" if plan is not None else "")
            + (" (one pass at {}x{})".format(*eng.drawn) if oblong else "")
            + (f" (prompt: {prompt or 'default'})" if model in ("sdxl", "flux") + DRAW_MODELS else "")
            + (f" (removing: {eng.what})" if model == "qwen" and eng.what else "")
            + (f" | shadow/reflection: +{int((hole & ~r.reg_mask).sum())} px" if hole is not None else ""))
        return label, im

    def _reflection_variant(self, r, model, eng, progress):
        """A reflection removal's result ("Remove reflections"): the reflection's light, found once (the model sees
        the area upright, as the photo is seen), taken away where the selection is and fading out around it
        (REFLECTION_FEATHER; a whole-photo selection: everywhere), as much as its strength says (set_strength). One
        result per removal: asked again, it is the same one."""
        done = next(((lb, im) for lb, im in r.candidates if reflection_variant(lb)), None)
        if done is not None:
            return done
        r.counts[model] = 1
        label = f"{MODELS[model]} 1"
        t0 = time.time()
        if r.light is None:  # from the area rendered as floats (r.src is rounded to 8 bits, for the window)
            srgb, __ = self.raw.render(r.box, r.gain, cfa=self.working_cfa(r))
            up = self._up(srgb.astype(np.float32))
            del srgb
            clean, __ = eng.remove(up, progress)
            r.light = engines.reflection_light(up, clean)
            del up
            measured(f"{model}_variant", time.time() - t0)
        im = self._reflection_result(r, label)
        self.add_candidate(r, label, im)
        log(f"#{r.id} {label} in {time.time() - t0:.1f}s: the reflection's light is "
            f"{float(r.light.mean()) / max(1e-6, float(self._reflection_area(r).mean())):.1%} of the area's; "
            f"{round(100 * r.strength)} % of it taken away")
        return label, im

    def _reflection(self, r):
        """(light, alpha) of a reflection removal at its area's size, sensor orientation: its light (Removal.light)
        enlarged, and where it is taken away — the selection, fading out around it (feathered). For the DNG; kept for
        the last removal asked about."""
        key = (r.id, id(r.light), r.reg_mask.shape)
        if getattr(self, "_reflection_of", (None,))[0] != key:
            up_size = self._up(np.zeros(r.reg_mask.shape, bool)).shape[::-1]  # (width, height) upright
            light = self._down(engines.enlarged_light(r.light, up_size))
            self._reflection_of = (key, light, feathered(r.reg_mask, REFLECTION_FEATHER * max(r.reg_mask.shape)))
        return self._reflection_of[1:]

    def _reflection_area(self, r):
        """A reflection removal's area for the window (Removal.small): linear light (render space, float32), as the
        photo is seen, at base.png's size, from the data before it — through RawDNG.render_small, a whole photo in
        ~0.5 s where demosaicing it at full size takes 4. Its gain, the first time, from it (as render's). And its
        curve to base.png's look (Removal.lut): its result differs from the photo a little all over (a whole-photo
        one has no "around"), so it is fitted on all of the area, the photo as it was."""
        if r.small is None:
            with self._area_lock:
                lin, r.gain = self.raw.render_small(r.box, r.gain, cfa=self.working_cfa(r))
            lin = self._up(lin)
            Y0, Y1, X0, X1 = r.base_rect
            size = (max(1, X1 - X0), max(1, Y1 - Y0))
            r.small = np.clip(engines._resized(lin, size, Image.BOX), 0, None)
            # bilinear, as a fill's curve: from values with their noise, which base.png's own development sees (box
            # averaged: 0.3 levels further from LightCraft's render of the DNG)
            src_o = np.asarray(Image.fromarray(SRGB16[(np.clip(lin, 0, 1) * 65535 + 0.5).astype(np.uint16)])
                               .resize(size, Image.BILINEAR))
            base_c = self.base_arr[Y0:Y0 + size[1], X0:X0 + size[0]]
            r.lut = [tone_curve(src_o[..., c].ravel(), base_c[..., c].ravel()) for c in range(3)]
        return r.small

    def _reflection_result(self, r, label):
        """A reflection removal's result as a variant: its scale (1: nothing is redrawn) and no picture — the window
        shows it from its area and light at its strength (_reflection_preview), the raw gets that light
        (working_cfa)."""
        r.scale[label] = 1.0
        return None

    def set_strength(self, r, strength):
        """How much of a reflection removal's light is taken away (0 to model_files.REFLECTION_MAX): its preview
        and the DNG follow."""
        r.strength = float(np.clip(strength, 0.0, engines.mf.REFLECTION_MAX))
        r.preview.clear()

    def _reflection_preview(self, r):
        """A reflection removal at its strength in base.png's frame and look: base.png with only the change (a tone
        curve over the whole photo would lose its local look — clarity, texture), computed at base.png's size, so
        that the window's slider redraws it at once. What does not change with the strength is kept for the last
        removal asked about."""
        Y0, Y1, X0, X1 = r.base_rect
        key = (r.id, id(r.light), id(r.small))
        if getattr(self, "_reflection_base", (None,))[0] != key:
            lin = self._reflection_area(r)
            size = lin.shape[1::-1]
            light = r.light.astype(np.float32)  # upright, as base.png
            light = np.clip(engines._resized(light, size, Image.BICUBIC if size[0] > light.shape[1] else Image.BOX),
                            0, None)
            take = light * feathered(r.base_alpha > 0.5, REFLECTION_FEATHER * max(size))[..., None]
            tabs = [r.lut[c][SRGB16] for c in range(3)]  # linear light, 16 bits -> base.png's look, per channel
            before = self._look(tabs, lin)
            self._reflection_base = (key, lin, take, tabs, before)
        __, lin, take, tabs, before = self._reflection_base
        d = self._look(tabs, lin - r.strength * take) - before
        h, w = d.shape[:2]
        return np.clip(self.base_arr[Y0:Y0 + h, X0:X0 + w] + d, 0, 255).astype(np.uint8)

    @staticmethod
    def _look(tabs, lin):
        """Linear light (render space, 0..1) in base.png's look, through 16-bit tables (tabs: one per channel): a
        whole photo in ~0.1 s, not 0.2 as through the sRGB curve itself — the same, but for a level on 0.1 % of
        the pixels."""
        i = (np.clip(lin, 0, 1) * 65535 + 0.5).astype(np.uint16)
        return np.stack([tabs[c][i[..., c]] for c in range(3)], -1).astype(np.int16)

    def _qwen(self, eng, src, mask, prompt, seed, progress=None, seen=None, what=None):
        """Qwen-Image sees the area upright, as the photo is seen: it names the selection first, and on its side a
        pole across columns was named "the overhead cable" and stayed (upright: "the floor lamp", removed). seen,
        what: a square's condition picture and the removal's name (Session._tiled)."""
        return self._down(eng.fill(self._up(src), self._up(mask), prompt, seed, progress=progress, log=log,
                                   seen=None if seen is None else self._up(seen), what=what))

    def _up(self, a):
        """An area image or array (sensor orientation) as the photo is seen; PIL in, PIL out."""
        o = np.ascontiguousarray(apply_t(np.asarray(a), self.t))
        return Image.fromarray(o) if isinstance(a, Image.Image) else o

    def _down(self, a):
        """The inverse of _up."""
        o = np.ascontiguousarray(invert_t(np.asarray(a), self.t))
        return Image.fromarray(o) if isinstance(a, Image.Image) else o

    def flat(self, r):
        """The part of r's hole that continues a sky (or another flat surface) and its colours (blend.flat_region),
        once per removal; None when it is too small to matter."""
        if r.flat is False:
            region, field = blend.flat_region(np.asarray(r.src), r.reg_mask, r.membrane)
            r.flat = (region, field) if region.sum() >= max(400, 0.01 * r.reg_mask.sum()) else None
        return r.flat

    # -------------------------------------------------------------- long removals, in squares (tiles.py)
    @staticmethod
    def tile_seconds(model, size, refine=False):
        """What one square takes on this PC (measured), drawn or redrawn ("Full detail")."""
        return expected(f"{model}_{'refine' if refine else 'tile'}{size}")

    def tile_plan(self, r, model, label=None, refine=False):
        """(engine size, tiles.Plan) to fill r's hole in squares, or None for one pass as before. label: the variant
        whose hole it is (OSOR variants have their own). For a variant: only a thin hole, only when one
        pass would enlarge the fill more than TILE_FROM times, in squares as small as TILE_BUDGET allows. For a
        refinement ("Full detail"): any hole, as near the engine's size as REFINE_BUDGET allows. An area longer than
        a square (plan_region square=False) is always filled in squares, by every engine: at worst squares of its
        short side, each as one pass would be; by Qwen-Image only beyond QWEN_ONE_PASS. Something new drawn
        (DRAW_MODELS): always one pass, in its square area."""
        sizes = TILE_SIZES.get(model)
        oblong = r.reg_mask.shape[0] != r.reg_mask.shape[1]
        if not sizes or model in DRAW_MODELS or (not refine and not oblong and model not in TILED_VARIANTS):
            return None
        if model == "qwen" and not refine and self.qwen_one_pass(r):
            return None
        own = label if label in r.holes else None
        key = (model, refine, own)  # decided once per removal: its variants are all made alike
        if key not in r.plans:
            r.plans[key] = self._tile_plan(r.holes[own] if own else r.reg_mask, model, sizes, refine)
        return r.plans[key]

    @staticmethod
    def qwen_one_pass(r):
        """Whether Qwen-Image draws r's area in one pass, in its own shape (QWEN_ONE_PASS)."""
        return max(r.reg_mask.shape) <= QWEN_ONE_PASS * min(r.reg_mask.shape)

    @staticmethod
    def pass_cost(r, model):
        """What one pass of `model` over r's area takes, in passes over a square area: Qwen-Image draws an oblong area
        in its own shape (QWEN_ONE_PASS), so its time grows with the area's length."""
        return max(r.reg_mask.shape) / min(r.reg_mask.shape) if model == "qwen" else 1.0

    def _tile_plan(self, hole, model, sizes, refine):
        short = min(hole.shape)
        oblong = hole.shape[0] != hole.shape[1]
        one = sizes[0] if short <= sum(sizes) // 2 else sizes[-1]  # the size one pass uses
        if not oblong and short <= (1.5 if refine else TILE_FROM) * one:
            return None
        width, length = tiles.shape(hole)
        if not refine and not oblong and length < TILE_LONG * width:
            return None
        budget = REFINE_BUDGET if refine else TILE_BUDGET
        best = None
        if refine or model in TILED_VARIANTS:
            for size in sizes:
                secs = self.tile_seconds(model, size, refine)
                for f in TILE_SCALES:
                    T = int(size * f) // 16 * 16
                    if T >= 0.8 * short:  # hardly better than one pass
                        break
                    if width > TILE_WIDE * T:  # each square must see the photo across the hole
                        continue
                    n = len(tiles.squares(hole, T))
                    if n * secs <= budget:
                        if best is None or (f, n) < best[:2]:
                            best = (f, n, size, T)
                        break  # larger squares only enlarge more
        if best is None:
            if not oblong:
                return None
            best = (0, 0, one, short)  # squares of the short side: each as one pass would be
        __, __, size, T = best
        return size, tiles.Plan(hole, T)

    @staticmethod
    def long(r):
        """Whether r's hole is long and thin (a pole, a cable, a railing; not a person): TILE_LONG."""
        if r.shape is None:
            r.shape = tiles.shape(r.reg_mask)
        width, length = r.shape
        return length >= TILE_LONG * width

    @classmethod
    def thin(cls, r):
        """Whether r's hole is a cord, a cable, a wire or a closely selected pole: long and at most THIN px wide."""
        return cls.long(r) and r.shape[0] <= THIN

    def variant_seconds(self, r, model):
        """What one variant of `model` will take for r (for the progress bar)."""
        plan = self.tile_plan(r, model)
        if plan is None:
            return expected("lama" if model == "lama" else f"{model}_variant") * self.pass_cost(r, model)
        return len(plan[1]) * self.tile_seconds(model, plan[0]) + expected("tiled_blend")

    def _tiled(self, r, model, eng, plan, prompt, seed, progress=None, src=None, strength=1.0, effect=None):
        """r's raw fill made square by square (tiles.Plan.fill); src (default: the area) and strength < 1 redraw a
        fill already in the hole. SDXL sees each square upright, with the sky it continues held. OSOR:
        `effect` (uint8, the area's shape) gets what each square changed (their shadow and reflection maps)."""
        size, P = plan
        up, down = (self._up, self._down) if model in SDXL_LIKE and SDXL_UPRIGHT else (lambda a: a, lambda a: a)
        flat = self.flat(r) if model in SDXL_LIKE and strength >= 1 else None
        key = f"{model}_{'tile' if strength >= 1 else 'refine'}{size}"
        what, seen = None, {}
        t0 = time.time()
        if model == "qwen":  # named once in the whole area, its squares read in one encoder session (Qwen.prepare)
            area = np.asarray(r.src.convert("RGB"))
            seen = {k: Image.fromarray(np.ascontiguousarray(area[st[0]])) for k, st in enumerate(P.steps) if st}
            if not QWEN_SQUARES_SEE_AREA:  # only the first square: the others see the earlier squares' fill
                seen = dict(list(seen.items())[:1])
            what = eng.prepare(self._up(r.src), self._up(r.mask_img),
                               [(self._up(im), self._up(Image.fromarray(P.steps[k][1].astype(np.uint8) * 255)))
                                for k, im in seen.items()], prompt, log)

        def one(img, mask, k):
            s = seed + 7919 * k
            if model == "flux":
                out = eng.fill(img, mask, prompt, s, log=log, strength=strength, size=size, progress=self.check_stop)
            elif model == "lama":
                out = engines.lama(img, mask)
            elif model == "qwen":
                out = self._qwen(eng, img, mask, prompt, s, self.check_stop, seen.get(k), what)
            elif model == "osor":
                out, eff = self._effect_fill(model, eng, img, np.asarray(mask) > 127, s, self.check_stop)
                sl = P.steps[k][0]
                effect[sl] = np.maximum(effect[sl], np.asarray(eff.convert("L")))
            else:
                hold = None
                if flat is not None:
                    sl = P.steps[k][0]
                    region = flat[0][sl] & (np.asarray(mask) > 127)
                    if region.sum() >= 400:
                        hold = (up(Image.fromarray(np.ascontiguousarray(flat[1][sl]))), up(region))
                out = down(eng.fill(up(img), up(mask), prompt, s, strength=SDXL_STRENGTH if strength >= 1 else strength,
                                    hold=hold, progress=self.check_stop))
            return out
        out = P.fill(r.src if src is None else src, one, progress)
        secs = time.time() - t0
        measured(key, secs / max(1, len(P)))  # a square with its share of the matching (blend.Membrane)
        redrawn = "" if strength >= 1 else f", redrawn at {strength}"
        log(f"#{r.id}: {len(P)} squares of {P.T} px ({model} at {size}{redrawn}) in {secs:.0f}s")
        return out

    @staticmethod
    def texture(r, model, plan):
        """Whether the blend adds texture copied from around the hole (blend.texture_field): only to a fill made in
        one pass, as before. Along a long removal the copied patches carry the edges next to it (columns beside a
        plain wall) into the fill as streaks — measured at every square size, 1.25x to 3.5x. Nor to an oblong area
        drawn by Qwen-Image in one pass (QWEN_ONE_PASS): on steps next to a paved floor it added dark pits. Nor to
        something new drawn (DRAW_MODELS): the ring's texture is the surroundings', not the new object's."""
        return plan is None and r.reg_mask.shape[0] == r.reg_mask.shape[1] and model not in DRAW_MODELS

    def refine_model(self):
        """The engine "Full detail" redraws with: FLUX (the most detail), else SDXL; None without a GPU model."""
        return next((m for m in ("flux", "sdxl") if engines.usable(m, engines.likely_device())), None)

    @staticmethod
    def enlarged(r, model, plan=None):
        """How many photo pixels one pixel of a fill of `model` for r covers (1: drawn at the photo's resolution)."""
        if plan is not None:
            return plan[1].T / plan[0]
        if model == "qwen":  # in the area's own shape, QWEN_SIZE on its short side
            return min(r.reg_mask.shape) / engines.QWEN_SIZE
        side = max(r.reg_mask.shape)
        if model in ("flux", "osor") + DRAW_MODELS:
            return side / (engines.FLUX_SIZES[0] if side <= sum(engines.FLUX_SIZES) // 2 else engines.FLUX_SIZES[1])
        return side / ENGINES[model].sizes[0]

    def refine_check(self, r):
        """Whether "Full detail" would redraw r's chosen variant sharper — a long removal's variant drawn smaller than
        the photo (more than 1.6 times), not redrawn already — and why not, for the window: (ok, why) with why one of
        "ok", "none" (no variant chosen), "done" (redrawn already), "model" (no FLUX nor SDXL), "shape" (not a long
        removal: in squares a person's or a car's hole gets pieces of things drawn in it), "sharp" (drawn near the
        photo's resolution already: a reflection removal redraws nothing) or "draw" (something new drawn: DRAW_MODELS,
        never redrawn)."""
        label = r.chosen_label()
        if label is None:
            return False, "none"
        if reflection_variant(label):
            return False, "sharp"
        if r.draws():
            return False, "draw"
        if label.endswith(REFINED):
            return False, "done"
        if self.refine_model() is None:
            return False, "model"
        if not self.long(r):
            return False, "shape"
        f = r.scale.get(label)  # unknown for variants of a reopened project: made in one pass
        if f is None:
            f = self.enlarged(r, LABEL_MODELS.get(label.split()[0], "lama"))
        return (True, "ok") if f > 1.6 else (False, "sharp")

    def can_refine(self, r):
        return self.refine_check(r)[0]

    def refine_seconds(self, r):
        model = self.refine_model()
        plan = self.tile_plan(r, model, r.chosen_label(), refine=True) if model else None
        return 0.0 if plan is None else len(plan[1]) * self.tile_seconds(model, plan[0], True) + expected("tiled_blend")

    def refine(self, r, prompt="", progress=None):
        """"Full detail": r's chosen variant redrawn in squares near the engine's own size (tiles.py), at
        REFINE_STRENGTH — what it shows stays, its detail is drawn at the photo's resolution. A new variant
        "<label> HD", chosen. Returns (label, image) or None when there is nothing to gain."""
        label = r.chosen_label()
        model = self.refine_model()
        plan = self.tile_plan(r, model, label, refine=True) if self.can_refine(r) else None
        if plan is None:
            return None
        return self.on_card(model, f"#{r.id}: Full detail", lambda: self._refine(r, model, label, plan, prompt, progress))

    def _refine(self, r, model, label, plan, prompt, progress):
        if label not in r.holes:
            r.start_solver()
        eng = self.get_engine(model)
        if model == "flux":
            eng.embeddings(f"{prompt}, {engines.DEFAULT_PROMPT}" if prompt else engines.DEFAULT_PROMPT, log)
        t0 = time.time()
        mask_img, __, __ = self.hole(r, label)
        src = Image.composite(r.candidates[r.chosen][1], r.src, mask_img)
        seed = self.seed + 97 * r.id + 5000 + len(r.candidates)
        raw = self._tiled(r, model, eng, plan, prompt, seed, progress, src=src, strength=REFINE_STRENGTH)
        hole = r.holes.get(label)
        if hole is None:
            im = blend.seamless(raw, r.src, r.reg_mask, r.membrane, seed=seed, texture=self.texture(r, model, plan))
        else:
            im = blend.seamless(raw, r.src, hole, seed=seed, texture=self.texture(r, model, plan))
        labels = {c[0] for c in r.candidates}
        new, n = label + REFINED, 2
        while new in labels:
            new, n = f"{label}{REFINED} {n}", n + 1
        if hole is not None:
            r.holes[new] = hole
        r.scale[new] = self.enlarged(r, model, plan)
        self.add_candidate(r, new, im)
        r.chosen = len(r.candidates) - 1
        log(f"#{r.id} {new} in {time.time() - t0:.0f}s")
        return new, im

    def _effect_fill(self, model, eng, src, hole, seed, progress=None):
        """OSOR on an area (sensor orientation), shown to it upright — as the photo is seen: it recognises a shadow
        by where the light comes from and where the ground is — and turned back. Returns (image, effect) in the
        area's orientation."""
        img, effect = eng.fill_osor(self._up(src), self._up(Image.fromarray((hole * 255).astype(np.uint8))), seed=seed,
                           progress=progress, log=log)
        return self._down(img), self._down(effect)

    def _effect_hole(self, r, effect):
        """The hole of an OSOR variant: the area's hole plus what the model changed beyond it (the
        object's shadow, its reflection), slightly grown like the object's own hole. None if that adds nothing
        worth it. The very edge of the area stays out: the blend needs photo all around the hole."""
        e = np.asarray(effect.convert("L")) > 127
        side = max(e.shape)
        e = grow(e, max(3, side // 250))
        b = max(2, side // 100)
        e[:b], e[-b:], e[:, :b], e[:, -b:] = False, False, False, False
        extra = e & ~r.reg_mask
        if extra.sum() < max(50, 0.02 * r.reg_mask.sum()):
            return None
        return r.reg_mask | e

    def shadow_model(self):
        """The model "Includi l'ombra" uses besides SAM 3: OSOR, when it is installed and usable."""
        return next((m for m in engines.SHADOW_MODELS if engines.usable(m, engines.likely_device())), None)

    def _shadow_pass(self, model, eng, mask_e, margin, progress=None):
        """The model's effect map over the area around mask_e (side = margin x the object), on the whole sensor
        frame, and whether it reaches the area's edge (the shadow goes on beyond it)."""
        _t, box, hole = plan_region(self.raw, mask_e, self.lum_e, self.t, margin=margin)
        srgb, __ = self.raw.render(box, None, cfa=self.working_cfa())
        src = Image.fromarray((srgb * 255).round().astype(np.uint8))
        __, effect = self._effect_fill(model, eng, src, hole, self.seed, progress)
        a = np.asarray(effect.convert("L")) > 127
        b = max(2, a.shape[0] // 50)
        edge = np.ones_like(a)
        edge[b:-b, b:-b] = False
        e = np.zeros(self.raw.cfa.shape[:2], bool)  # a picture's pixels have a third axis, its colours
        y0, y1, x0, x1 = box
        e[y0:y1, x0:x1] = a
        return e, box, (a & edge).sum() > 0.005 * edge.sum()

    def find_shadow(self, mask_e, progress=None, margin=SHADOW_MARGIN, parts=None):
        """"Includi l'ombra": what OSOR removes together with the selected objects — their shadows,
        their reflections — as a bool mask in base.png's frame, outside the selection; None if there is nothing.
        Looked for part by part (split_selection, as the removals will be made; parts: already split): in one area
        around people all over a photo, each would be a few pixels in the model's view, and so would its shadow."""
        model = self.shadow_model()
        if model is None:
            raise Fail(_("OSOR is not installed: it finds the shadow (see the installer)"))
        parts = split_selection(mask_e, self.base_scale) if parts is None else parts
        found = [m for m in self.on_card(model, "shadow", lambda: [self._shadow_of(model, p, progress, margin)
                                                                   for p in parts]) if m is not None]
        if not found:
            return None
        m = np.logical_or.reduce(found) & ~mask_e  # one part's shadow is never another part
        if len(parts) > 1:
            log(f"shadow: {len(found)} of {len(parts)} parts have one, {int(m.sum())} px")
        return m if m.any() else None

    def _shadow_of(self, model, mask_e, progress, margin):
        """One part's shadow (find_shadow). Its area is the size of a removal's: the smaller the object is in the
        model's 512/768 px view, the less it sees of its shadow. When the shadow reaches the area's edge, once more in
        a larger area."""
        t0 = time.time()
        eng = self.get_engine(model)
        e, box, beyond = self._shadow_pass(model, eng, mask_e, margin, progress)
        if beyond:
            e2, box2, __ = self._shadow_pass(model, eng, mask_e, margin * 1.6, progress)
            if box2[1] - box2[0] > box[1] - box[0]:  # not already the whole photo's height or width
                log("shadow: it goes beyond the area, looked again in a larger one")
                e, box = e2, box2
        y0, y1, __, __ = box
        # the effect map is coarse (OSOR: 1/8 of its 512/768 px view): the band of one
        # or two of its cells around the object is its blur, not a shadow
        side = y1 - y0
        view = engines.FLUX_SIZES[0] if side <= sum(engines.FLUX_SIZES) // 2 else engines.FLUX_SIZES[1]
        cell = side / (view / 8)
        band_px = max(2, int(round(1.5 * cell * self.base_scale)))
        eff = self._sensor_to_base(e) & ~mask_e
        band = grow(mask_e, band_px) & ~mask_e
        m = eff & ~band
        lab, n = ndi.label(m)
        if n:  # specks are not a shadow
            sizes = ndi.sum(m, lab, range(1, n + 1))
            keep = np.zeros(n + 1, bool)
            keep[1:] = sizes >= max(30, 0.01 * mask_e.sum())
            m = keep[lab]
        if m.any():
            m |= eff & band & grow(m, band_px)  # the band only where a shadow crosses it, joining it to the object
        measured("shadow", time.time() - t0)
        log(f"shadow ({MODELS[model]}): {int(m.sum())} px next to a {int(mask_e.sum())} px selection, "
            f"in {time.time() - t0:.1f}s")
        return m if m.any() else None
