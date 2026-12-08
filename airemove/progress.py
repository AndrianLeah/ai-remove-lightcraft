"""A generation's progress as the window (ui.App) and the panel (panel.Panel) show it: a plan of expected seconds per
part (the job_start / job_part / job_exact / job_total events), then the bar and "what · 42% · ~12 s". Both inherit
it: the panel used to borrow these methods from the window. The class using it has self.job, self.task,
self.task_t0, self.jobs, self.bar and self.status."""
import time

from i18n import _n


class JobProgress:
    def update_progress(self):
        j = self.job
        if j is None:
            if self.task:
                self.status.configure(text=f"{self.task}…  {time.time() - self.task_t0:.0f}s")
            return
        now = time.time()
        if j["mode"] == "timed":
            done = j["base"] + min(0.95, (now - j["t_part"]) / max(j["secs"], 0.1)) * j["secs"]
        else:
            done = j["exact"]
        frac = min(0.99, done / max(j["total"], 0.1))
        elapsed = now - j["t0"]
        speed = elapsed / done if done > 0.05 * j["total"] else 1.0
        eta = max(0, (j["total"] - done) * speed)
        queued = self.jobs.qsize()
        self.bar.configure(value=int(frac * 1000))
        self.status.configure(text=f"{j['label']} · {frac * 100:.0f}% · ~{self.fmt_s(eta)}"
                                   + (" · " + _n("{n} queued", "{n} queued", queued) if queued else ""))

    @staticmethod
    def fmt_s(s):
        return f"{s:.0f} s" if s < 90 else f"{s / 60:.1f} min"

    def on_job_total(self, total):
        if self.job:
            self.job["total"] = total

    def on_job_part(self, data):
        label, base, secs = data
        if self.job:
            self.job.update(label=label, mode="timed", base=base, secs=secs, t_part=time.time())

    def on_job_exact(self, data):
        label, done = data
        if self.job:
            self.job.update(label=label, mode="exact", exact=done)
