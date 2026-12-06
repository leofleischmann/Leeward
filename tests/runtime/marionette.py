"""Minimal Marionette client (Python standard library only).

Marionette is Gecko's remote-control protocol and ships with Thunderbird
(chrome/remote/content/marionette in omni.ja). Packets are "<length>:<json>";
commands are [0, id, name, params], responses [1, id, error, result].
"""
from __future__ import annotations

import base64
import json
import socket
import time


class MarionetteError(Exception):
    pass


class Marionette:
    def __init__(self, host: str = "127.0.0.1", port: int = 2828, timeout: float = 60.0):
        self.host, self.port, self.timeout = host, port, timeout
        self.sock: socket.socket | None = None
        self.msg_id = 0

    # -- transport -------------------------------------------------------
    def connect(self, wait: float = 90.0) -> dict:
        deadline = time.time() + wait
        last = None
        while time.time() < deadline:
            try:
                self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
                return self._recv()
            except OSError as exc:  # server not up yet
                last = exc
                time.sleep(0.5)
        raise MarionetteError(f"cannot connect to Marionette on {self.port}: {last}")

    def _recv(self) -> object:
        assert self.sock
        length = b""
        while not length.endswith(b":"):
            chunk = self.sock.recv(1)
            if not chunk:
                raise MarionetteError("connection closed")
            length += chunk
        size = int(length[:-1])
        data = b""
        while len(data) < size:
            chunk = self.sock.recv(size - len(data))
            if not chunk:
                raise MarionetteError("connection closed")
            data += chunk
        return json.loads(data.decode("utf-8"))

    def send(self, name: str, params: dict | None = None) -> object:
        assert self.sock
        self.msg_id += 1
        payload = json.dumps([0, self.msg_id, name, params or {}]).encode("utf-8")
        self.sock.sendall(str(len(payload)).encode() + b":" + payload)
        while True:
            msg = self._recv()
            if isinstance(msg, list) and msg[0] == 1 and msg[1] == self.msg_id:
                if msg[2]:
                    raise MarionetteError(f"{name}: {msg[2]}")
                return msg[3]

    @staticmethod
    def _value(result: object) -> object:
        """Some commands wrap their result in {"value": ...}, some do not."""
        if isinstance(result, dict) and set(result) == {"value"}:
            return result["value"]
        return result

    # -- convenience -----------------------------------------------------
    def start_session(self) -> None:
        self.send("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {"unhandledPromptBehavior": "dismiss"}}})
        self.send("Marionette:SetContext", {"value": "chrome"})

    def handles(self) -> list[str]:
        return self._value(self.send("WebDriver:GetWindowHandles"))

    def switch(self, handle: str) -> None:
        self.send("WebDriver:SwitchToWindow", {"handle": handle, "focus": True})

    def js(self, script: str, args: list | None = None, timeout_ms: int = 60000) -> object:
        """Run JavaScript with chrome privileges in the current window.
        A returned promise is awaited."""
        self.send("WebDriver:SetTimeouts", {"script": timeout_ms})
        if "await" in script:
            # Marionette runs scripts as plain functions; wrap so await works.
            # Arrow functions share the outer `arguments`.
            script = "return (async () => {\n" + script + "\n})();"
        return self._value(self.send("WebDriver:ExecuteScript", {"script": script, "args": args or []}))

    def screenshot(self, path: str) -> None:
        data = self._value(self.send("WebDriver:TakeScreenshot", {"full": False, "hash": False}))
        with open(path, "wb") as fh:
            fh.write(base64.b64decode(data))

    def quit(self) -> None:
        try:
            self.send("Marionette:Quit", {"flags": ["eForceQuit"]})
        except Exception:  # noqa: BLE001 - the connection drops while quitting
            pass
        finally:
            if self.sock:
                self.sock.close()
                self.sock = None
