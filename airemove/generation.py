"""A generation — a new removal, or more variants of one — as the window (ui.App) and the panel (panel.Panel) both run
it: its parts with the seconds each is expected to take on this PC, then each part done and told as it goes
(progress.JobProgress shows it). No Tk here."""
import airemove as A
from i18n import _


def plan(s, r, n, model, held, area=True):
    """[(kind, label, expected seconds)] of n variants of model for r (None: a new removal, its area not cut yet);
    held: the models loaded (holder.py); area False: r's area was seen to already in this generation."""
    def secs(m):  # a long removal's variants are filled in squares: known once its area is
        return s.variant_seconds(r, m) if r is not None else A.expected("lama" if m == "lama" else f"{m}_variant")
    reflect = model in A.REFLECTION_MODELS  # no LaMa with it: nothing is filled
    draw = model in A.DRAW_MODELS  # nor with something new drawn: LaMa would only remove
    cut = A.expected("reflection_area" if reflect else "area")
    parts = []
    if r is None:
        parts.append(("area", _("Preparing the area"), cut))
    elif area and s.leaks(r):  # made before an area could hold a long selection: it grows first (Session.fit_area)
        parts.append(("fit", _("Preparing the area"), 2 * cut))
    elif area and not s.area_ready(r):  # a reopened removal: its area is rendered from the RAW at its first change
        parts.append(("prep", _("Preparing the area"), cut))
    if model == "lama":  # only the model the user picked runs, once: its result is always the same
        if r is None or not any(c[0] == "LaMa" for c in r.candidates):
            parts.append(("lama", "LaMa", secs("lama")))
        return parts
    if r is not None and not r.candidates and not r.counts and not reflect and not draw and s.thin(r):
        parts.append(("lama", "LaMa", secs("lama")))  # a cord, a cable: LaMa in squares is the best fill, in seconds
    if not held.loaded(model):
        parts.append(("load", _("Loading {model}", model=A.MODELS[model]), A.expected(f"{model}_load")))
    return parts + [("variant", f"{A.MODELS[model]} {i + 1}/{n}", secs(model)) for i in range(n)]


def run(s, r, n, model, prompt, held, post, new, changed, named=lambda r, what: None, title=None, before=()):
    """Makes them. post(kind, data) gets the progress events; new() makes the new removal; changed(r): r has something
    new to show; named(r, what): Qwen-Image recognised what it removes, with no text to say it. title: the job's name,
    with each part told as "#id · part". before: parts of the caller's own, (f, label, seconds), f() returning the
    Session and the removal known after it (the panel reads the photo first: s is None until then)."""
    parts = list(before) + plan(s, r, n, model, held)
    post("job_start", (title or (parts[0][1] if parts else ""), sum(p[2] for p in parts)))
    done = 0.0
    while parts and not (r is not None and r.deleted):
        kind, label, secs = parts.pop(0)
        tag = f"#{r.id} · {label}" if title and r is not None else label
        post("job_part", (tag, done, secs))
        if callable(kind):
            s, r = kind()
        elif kind == "area":
            r = new()
            if model != "lama" and any(p[0] == "lama" for p in plan(s, r, n, model, held, area=False)):
                A.log(f"#{r.id}: long and thin, LaMa too")
        elif kind == "fit":
            s.fit_area(r)
            changed(r)
        elif kind == "prep":
            if model not in A.REFLECTION_MODELS:
                r.start_solver()
            s.ensure_area(r)
        elif kind == "lama":
            s.run_lama(r)
            changed(r)
        elif kind == "load":
            s.get_engine(model)
        else:
            def prog(step, total, base=done, secs=secs, tag=tag):
                what = getattr(s.qwen, "what", None) if model == "qwen" else None  # what Qwen-Image recognised
                task = _("{task} · removing: {what}", task=tag, what=what) if what else tag
                post("job_exact", (_("{task} · step {i}/{total}", task=task, i=step, total=total),
                                   base + secs * step / max(1, total)))
            s.run_model(r, model, prompt, progress=prog)
            what = getattr(s.qwen, "what", None) if model == "qwen" and not prompt else None  # a name typed is the user's
            if what:
                named(r, what)
            changed(r)
        done += secs
        if callable(kind) or kind in ("area", "fit"):  # what is left follows from what is known now
            parts = [p for p in parts if callable(p[0])] + plan(s, r, n, model, held, area=callable(kind))
            post("job_total", done + sum(p[2] for p in parts))
