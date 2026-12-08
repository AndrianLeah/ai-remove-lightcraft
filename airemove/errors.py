"""AI Remove's own errors: Fail (what the user is told, in their words) and Stopped (the window's Stop). Their
own module, so they are one class each also when airemove.py runs as a script (__main__ and airemove are
two modules then). airemove still offers both."""


class Fail(Exception):
    pass


class Stopped(Exception):
    """The window's Stop: the variant under way was dropped, between two of its steps (Session.stop)."""
