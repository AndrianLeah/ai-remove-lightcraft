"""What is selected in the window: the steps that made it, one over the other, and their undo. No Tk here: ui.App shows
it, SAM 3's worker answers its clicks."""
import numpy as np


class Selection:
    """`ops`, in order: dicts of a kind ("obj": an object SAM 3 cut out, with its clicks; "add"; "erase"), a mask and
    an id. `mask`: all of them together, as last shown (`paint`)."""
    UNDO = 60  # steps kept

    def __init__(self):
        self.last_id, self.mask = 0, None
        self.reset()

    def reset(self, mask=None):
        """Nothing selected and nothing to undo; or mask alone."""
        self.history, self.asked = [], {}  # asked: {op's id: all the clicks sent to SAM 3 for it}
        self.ops = [self.op("add", mask)] if mask is not None else []

    def op(self, kind, mask, **extra):
        self.last_id += 1
        return dict(kind=kind, mask=mask, id=self.last_id, **extra)

    def change(self, ops):
        """Every change goes through here, so undo takes it back."""
        self.history = (self.history + [self.ops])[-self.UNDO:]
        self.ops = ops

    def add(self, *ops):
        self.change(self.ops + list(ops))

    def undo(self):
        """Whether there was a change to take back."""
        if not self.history:
            return False
        self.ops, self.asked = self.history.pop(), {}
        return True

    def take(self):
        """Its steps, for a job: nothing is selected any more (Stop may bring them back)."""
        ops = self.ops
        self.reset()
        return ops

    def any(self):
        return self.mask is not None and bool(self.mask.any())

    def paint(self, shape):
        """(the selection, the part of it "Include the shadow" added), as masks of that shape."""
        sel, shadow = np.zeros(shape, bool), np.zeros(shape, bool)
        for op in self.ops:
            if op["kind"] == "erase":
                sel &= ~op["mask"]
                shadow &= ~op["mask"]
            else:
                sel |= op["mask"]
                if op.get("shadow"):
                    shadow |= op["mask"]
        self.mask = sel
        return sel, shadow

    def parts(self):
        """The selection's objects (each Describe instance, SAM click, brush stroke: split_selection's units) and
        what Describe found, as (mask, text)."""
        units = [op["mask"] for op in self.ops if op["kind"] != "erase"]
        return units, [(op["mask"], op["describe"]) for op in self.ops if op.get("describe")]

    def drop_at(self, x, y):
        """Takes the last thing selected at that pixel out; whether there was one."""
        hit = next((o for o in reversed(self.ops) if o["kind"] != "erase" and o["mask"][y, x]), None)
        if hit is not None:
            self.change([o for o in self.ops if o is not hit])
        return hit is not None

    def click(self, x, y, belongs):
        """What to ask SAM 3 for a click on a part that belongs to its object (added to the one under the click, else
        to the last one) or does not: ("new", x, y), ("refine", id, points, labels, logit), ("outside",) for a part to
        take out where no object is, or None with no object at all."""
        objs = [o for o in self.ops if o["kind"] == "obj"]
        if not objs:
            return ("new", x, y) if belongs else None
        target = next((o for o in reversed(objs) if o["mask"][int(y), int(x)]), None)
        if target is None:
            if not belongs:
                return ("outside",)
            target = objs[-1]
        pts, labels = self.asked.get(target["id"], (target["pts"], target["labels"]))
        pts, labels = pts + [(x, y)], labels + [1 if belongs else 0]
        self.asked[target["id"]] = (pts, labels)
        return "refine", target["id"], pts, labels, target["logit"]

    def answer(self, data):
        """SAM 3's object (id None: a new one; else that one with the clicks since); False when it was undone in the
        meantime."""
        fields = {k: data[k] for k in ("logit", "pts", "labels")}
        if data["id"] is None:
            self.add(self.op("obj", data["mask"], **fields))
            return True
        i = next((i for i, o in enumerate(self.ops) if o["id"] == data["id"]), None)
        if i is None:
            return False
        ops = list(self.ops)
        ops[i] = dict(ops[i], mask=data["mask"], **fields)
        self.change(ops)
        return True
