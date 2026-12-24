"""What must not be cut half way: the app's photo made neutral for a moment (airemove.render_neutral), its masks being
replaced, a result or a project being written. The process ends at once when a window closes (system.hard_exit), so
the window and the panel ask first whether they can leave."""
import contextlib
import threading

from errors import Stopped


class Unfinished:
    def __init__(self):
        self._lock, self._n, self._left = threading.Lock(), 0, False

    def begin(self):
        """A step starts; Stopped when the process is about to end: nothing new is started then."""
        with self._lock:
            if self._left:
                raise Stopped()
            self._n += 1

    def end(self):
        with self._lock:
            self._n -= 1

    @contextlib.contextmanager
    def step(self):
        self.begin()
        try:
            yield
        finally:
            self.end()

    def leave(self):
        """True when nothing is under way, and nothing starts any more: the process can end. False: ask again later."""
        with self._lock:
            self._left = self._left or not self._n
            return self._left


UNFINISHED = Unfinished()  # the process's own (airemove.py run as a script is two modules: this one is one)
