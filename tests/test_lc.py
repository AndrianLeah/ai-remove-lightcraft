"""The control-channel client (lc.LC) against a stand-in for the app's control server. LightCraft closes a connection
after 5 minutes without a request, Chromaforge after 15: first a notice, {"ok": false, "closed": "idle", ...}, then
the close; a request that crosses the notice is never run, so a client may send it again. The window keeps its
connection from reading the photo to saving the result, so its next request used to fail ("LightCraft does not
answer… close it and open it again") or take the notice for its own reply."""
import json
import socket
import threading
import time
import types

import lc as L

IDLE = {"ok": False, "error": "control connection idle read timed out; closing the connection", "closed": "idle"}


class App:
    """Answers each request {"ok": true, "result": {"ran": command}} and records it in `ran`. `idle` decides what
    happens after an answer: "notice" sends the idle notice and closes (the app's timeout, while the client waits),
    "cross" answers the next request with the notice instead of running it, then closes (the request crossed it);
    "fail" answers every request with an ordinary error."""

    def __init__(self, idle=None):
        self.idle, self.ran, self.connections = idle, [], 0
        self.srv = socket.create_server(("127.0.0.1", 0))
        self.port = self.srv.getsockname()[1]
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            self.connections += 1
            threading.Thread(target=self.connection, args=(c,), daemon=True).start()

    def connection(self, c):
        f = c.makefile("rb")
        with c:
            while True:
                line = f.readline()
                if not line:
                    return
                command = json.loads(line)["params"].get("command")
                if self.idle == "cross" and self.ran:  # it crossed the notice: not run
                    c.sendall((json.dumps(IDLE) + "\n").encode())
                    c.shutdown(socket.SHUT_RDWR)
                    self.idle = None
                    return
                self.ran.append(command)
                if self.idle == "fail":
                    c.sendall((json.dumps({"ok": False, "error": "no such photo"}) + "\n").encode())
                    continue
                c.sendall((json.dumps({"ok": True, "result": {"ran": command}}) + "\n").encode())
                if self.idle == "notice":
                    time.sleep(0.05)
                    c.sendall((json.dumps(IDLE) + "\n").encode())
                    c.shutdown(socket.SHUT_RDWR)
                    self.idle = None
                    return


def client(app):
    host = types.SimpleNamespace(name="LightCraft", port=lambda: app.port, token=lambda port=None: None,
                                 var=lambda name: f"LIGHTCRAFT_{name}")
    return L.LC(port=app.port, host=host)


def test_a_connection_the_app_closed_while_idle_is_opened_again():
    app = App(idle="notice")
    lc = client(app)
    assert lc.one("library.state") == {"ran": "library.state"}
    time.sleep(0.3)  # the user works on the photo; the app closes the idle connection
    assert lc.one("photo.inspect", {"id": 1}) == {"ran": "photo.inspect"}
    assert app.ran == ["library.state", "photo.inspect"] and app.connections == 2


def test_a_request_that_crossed_the_idle_notice_is_sent_again():
    app = App(idle="cross")
    lc = client(app)
    lc.one("library.state")
    assert lc.one("library.import", {"paths": ["x.dng"]}) == {"ran": "library.import"}
    assert app.ran == ["library.state", "library.import"]  # run once, on the new connection
    assert app.connections == 2


def test_an_error_reply_is_not_sent_again():
    app = App(idle="fail")
    lc = client(app)
    assert lc.run([{"command": "photo.rate"}])[0] == {"ok": False, "error": "no such photo"}
    assert lc.run([{"command": "photo.pick"}])[0] == {"ok": False, "error": "no such photo"}
    assert app.ran == ["photo.rate", "photo.pick"] and app.connections == 1
