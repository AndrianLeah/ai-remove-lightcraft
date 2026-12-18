"""The running LightCraft or Chromaforge, through its control channel (LC). Moved out of airemove.py, which still
offers it."""
import json
import select
import socket
import threading

import system
from errors import Fail
from i18n import _


class LC:
    """The running LightCraft (or Chromaforge: host), through its control channel: one JSON request per line on
    127.0.0.1:<port>, one reply per line (LightCraft docs/control-protocol.md). Commands go through engine.execute;
    replies are {"ok": true, "result": ...} or {"ok": false, "error": ...}. An app that wants a token (Chromaforge) gets
    it first on every new connection. One connection, one request at a time (the window's threads share it).
    The app closes a connection that has had no request for a while (LightCraft 5 minutes, Chromaforge 15): it sends
    {"ok": false, "closed": "idle", ...} first, and a request that crosses that notice is never run. The window keeps
    its connection from reading the photo to saving the result, so a closed one is opened again, and a request that
    crossed the notice sent again (_request)."""

    def __init__(self, port=None, host=None):
        self.host = host or system.LIGHTCRAFT
        self.port = port or self.host.port()
        self._lock = threading.Lock()
        self._sock, self._buf, self._id = None, b"", 0

    @property
    def name(self):
        return self.host.name

    def _not_running(self, e):
        return Fail(_("{app} does not answer on port {port} ({error}).\n\nOpen {app}. If it is open already, close "
                      "it and open it again: AI Remove talks to it through its control channel, which the "
                      "installation turns on ({variable}) but only for {app} started after it. On Linux with Wayland "
                      "{app}'s window must be visible.",
                      app=self.name, port=self.port, error=type(e).__name__, variable=self.host.var("CONTROL_PORT")))

    def _connect(self):
        """A new connection; with the app's token first when it wants one (it closes a connection that starts
        with anything else)."""
        self._sock = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        self._sock.settimeout(180)  # LightCraft gives a request up to 60 s; exports of big raws included
        token = self.host.token(self.port)
        if token:
            self._send("auth", {"token": token})
            r = self._reply()
            if not r.get("ok"):
                self.close()
                raise Fail(_("{app} did not accept AI Remove on its control channel ({error}). Close {app} and open "
                             "it again.", app=self.name, error=r.get("error")))

    def _send(self, method, params):
        self._id += 1
        self._sock.sendall((json.dumps({"id": self._id, "method": method, "params": params}) + "\n").encode())

    def _reply(self):
        while b"\n" not in self._buf:
            chunk = self._sock.recv(1 << 20)
            if not chunk:
                raise ConnectionResetError(f"connection closed by {self.name}")
            self._buf += chunk
        line, self._buf = self._buf.split(b"\n", 1)
        return json.loads(line.decode("utf-8").lstrip("﻿"))

    def close(self):
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        self._sock, self._buf = None, b""

    def _closed_by_app(self):
        """Whether the app has closed the connection since its last reply: until the next request it sends nothing
        but the idle notice before it closes, so anything to read (that notice, the end of the stream) means so."""
        if self._buf:
            return True
        try:
            return bool(select.select([self._sock], [], [], 0)[0])
        except (OSError, ValueError):
            return True

    def _request(self, method, params):
        """One request -> its reply. A connection the app has closed is opened again first. One found closed while
        sending is reopened once (the request never reached the app then; Windows says ConnectionAbortedError), and a
        request that crossed the app's idle notice is sent once more (the app did not run it). A timeout is not
        retried (the app may still be running it)."""
        for attempt in (0, 1):
            sent = False
            try:
                if self._sock is not None and self._closed_by_app():
                    self.close()
                if self._sock is None:
                    self._connect()
                self._send(method, params)
                sent = True
                reply = self._reply()
                if isinstance(reply, dict) and reply.get("closed") == "idle":
                    self.close()
                    if not attempt:
                        continue
                return reply
            except socket.timeout as e:
                self.close()
                raise Fail(_("{app} did not answer {command} in time", app=self.name,
                             command=params.get("command", method))) from e
            except (OSError, ValueError) as e:
                self.close()
                if attempt or (sent and not isinstance(e, (ConnectionResetError, ConnectionAbortedError,
                                                           BrokenPipeError))):
                    raise self._not_running(e) from e

    def run(self, cmds):
        """Run commands in order; every reply is returned (a failed one does not stop the rest)."""
        with self._lock:
            return [self._request("engine.execute", {"command": c["command"], "params": c.get("params") or {}})
                    for c in cmds]

    def one(self, cid, params=None):
        r = self.run([{"command": cid, "params": params or {}}])[0]
        if not r.get("ok"):
            raise Fail(f"{cid}: {r.get('error')}")
        return r.get("result")

    def state(self):
        return self.one("library.state")

    def call(self, method, params=None):
        """A method of the control channel other than engine.execute (ui.inspect, ui.set): its result."""
        with self._lock:
            r = self._request(method, params or {})
        if not r.get("ok"):
            raise Fail(f"{method}: {r.get('error')}")
        return r.get("result")
