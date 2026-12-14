"""Lets the layout window talk to the running EdgeHop on the same computer.

The running EdgeHop already holds a local-only socket (it keeps a second copy from starting);
the window connects to it. A random key in the user's home folder proves the window was
started by the same user. One JSON line in, one JSON line out.
"""
import hmac, json, os, secrets, socket, threading, time
from pathlib import Path

import core


def key_file(home):
    return Path(home) / ".edgehop.control"


def serve(listener, engine, home):
    token = secrets.token_hex(16)
    path = key_file(home)
    try:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)   # private from the start
        with os.fdopen(fd, "w") as f:
            f.write(json.dumps({"port": listener.getsockname()[1], "token": token}))
    except OSError as e:
        core.log("the layout window will not connect:", e)
        return
    listener.listen(5)
    slots = threading.BoundedSemaphore(4)

    def handle(conn):
        try:
            try:
                conn.settimeout(5)
                data = b""
                while not data.endswith(b"\n") and len(data) < 1_000_000:
                    chunk = conn.recv(65536)
                    if not chunk:
                        return
                    data += chunk
                req = json.loads(data)
                if not hmac.compare_digest(str(req.get("token", "")), token):
                    reply = {"ok": False, "error": "not allowed"}
                else:
                    reply = answer(engine, req)
            except Exception as e:
                reply = {"ok": False, "error": str(e)}
            try:
                conn.sendall(json.dumps(reply).encode() + b"\n")
            except OSError:
                pass
        finally:                    # every way out frees the slot
            conn.close()
            slots.release()

    def loop():
        while True:
            try:
                conn, _ = listener.accept()
            except OSError:
                return
            if not slots.acquire(blocking=False):
                conn.close()
                continue
            threading.Thread(target=handle, args=(conn,), daemon=True, name="control").start()

    threading.Thread(target=loop, daemon=True, name="control-accept").start()


def stop_engine(engine):
    def stop():
        time.sleep(0.2)                     # let an answer leave first
        last = threading.Timer(6.0, lambda: os._exit(0))
        last.daemon = True                  # only matters if something hangs
        last.start()
        engine.stop()
    threading.Thread(target=stop, daemon=True, name="quit").start()


def answer(engine, req):
    cmd = req.get("cmd")
    if cmd == "status":
        sender = engine._current_sender()
        connected = bool(sender and sender.alive)
        return {"ok": True, "connected": connected, "address": engine.peer_address,
                "name": engine.desk.state().get("names", {}).get(engine.desk.peer_role, "")
                if connected else "",
                "log": list(core.recent)[-8:], "pid": os.getpid()}
    if cmd == "quit":
        core.log("stopped from the EdgeHop window")
        stop_engine(engine)
        return {"ok": True}
    if cmd == "state":
        sender = engine._current_sender()
        return dict(engine.desk.state(), ok=True,
                    connected=bool(sender and sender.alive))
    if cmd == "set_layout":
        pos = req.get("pos")
        if not isinstance(pos, dict):
            return {"ok": False, "error": "no positions"}
        engine.apply_layout({str(k): (int(v[0]), int(v[1])) for k, v in pos.items()})
        return {"ok": True}
    return {"ok": False, "error": f"unknown command {cmd!r}"}


def ask(home, request, timeout=3.0):
    """From the layout window: sends one request to the running EdgeHop. Raises OSError
    if EdgeHop is not running."""
    try:
        info = json.loads(key_file(home).read_text())
    except (OSError, ValueError):
        raise OSError("EdgeHop is not running") from None
    with socket.create_connection(("127.0.0.1", int(info["port"])), timeout=timeout) as s:
        s.sendall(json.dumps(dict(request, token=info["token"])).encode() + b"\n")
        data = b""
        while not data.endswith(b"\n"):
            chunk = s.recv(65536)
            if not chunk:
                break
            data += chunk
    reply = json.loads(data or b"{}")
    if not reply.get("ok"):
        raise OSError(reply.get("error", "no answer"))
    return reply
