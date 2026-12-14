"""Copy files on one computer, paste them on the other.

Files and folders on the clipboard travel when control moves, like copied text. They are
sent in small pieces between keyboard and mouse messages, so input stays responsive during
a big transfer. The other computer saves them in Downloads/EdgeHop and puts them on its
clipboard, so Paste in Explorer or Finder works there too.
"""
import base64, os, queue, re, shutil, threading, time
from pathlib import Path

CHUNK = 32 * 1024              # small pieces keep the mouse responsive on slow Wi-Fi
LIST_BATCH = 1000              # file names per message
MAX_TOTAL = 2 * 1024 ** 3       # bytes in one copy
MAX_ITEMS = 20000               # files and folders in one copy
_BAD_CHARS = re.compile(r'[<>:"|?*\\\x00-\x1f]')
_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
             *(f"lpt{i}" for i in range(1, 10))}


def _log(*a):
    import core
    core.log(*a)


def human(n):
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024


def signature(paths):
    """Changes when the copied files change, so the same copy is not sent twice."""
    sig = []
    for p in paths:
        try:
            st = os.stat(p)
            sig.append((os.path.abspath(p), st.st_size, st.st_mtime_ns))
        except OSError:
            sig.append((os.path.abspath(p), None, None))
    return tuple(sorted(sig))


def gather(paths):
    """[(source path or None for a folder, relative path with /, size)] for every file
    and folder, folders first. Raises ValueError if the copy is too big."""
    items, total = [], 0
    for top in paths:
        top = os.path.abspath(top)
        name = os.path.basename(top.rstrip("\\/")) or "drive"
        if os.path.isdir(top):
            items.append((None, name, 0))
            for folder, dirs, names in os.walk(top):
                dirs.sort()
                rel_folder = os.path.relpath(folder, top)
                base = name if rel_folder == "." else name + "/" + rel_folder.replace(os.sep, "/")
                for d in dirs:
                    items.append((None, base + "/" + d, 0))
                for f in sorted(names):
                    src = os.path.join(folder, f)
                    if os.path.islink(src) or not os.path.isfile(src):
                        continue
                    size = os.path.getsize(src)
                    items.append((src, base + "/" + f, size))
                    total += size
                if len(items) > MAX_ITEMS:
                    raise ValueError(f"more than {MAX_ITEMS} files")
        elif os.path.isfile(top):
            size = os.path.getsize(top)
            items.append((top, name, size))
            total += size
        if total > MAX_TOTAL:
            raise ValueError(f"more than {human(MAX_TOTAL)}")
        if len(items) > MAX_ITEMS:
            raise ValueError(f"more than {MAX_ITEMS} files")
    return items, total


def safe_parts(rel):
    """Path pieces that stay inside the receiving folder and are valid on Windows and Macs."""
    parts = []
    for piece in str(rel).split("/"):
        piece = _BAD_CHARS.sub("_", piece).rstrip(" .")
        if piece in ("", ".", ".."):
            raise ValueError(f"unsafe path: {rel!r}")
        if piece.split(".")[0].lower() in _RESERVED:
            piece = "_" + piece
        parts.append(piece[:200])
    if not parts:
        raise ValueError("empty path")
    return parts


def unique(folder, name):
    """name, or "name (2)" and so on if it already exists in folder."""
    stem, ext = os.path.splitext(name)
    if not (folder / name).exists():
        return name
    n = 2
    while (folder / f"{stem} ({n}){ext}").exists():
        n += 1
    return f"{stem} ({n}){ext}"


class Outgoing:
    """Sends one copy of files. Runs on its own thread; a newer copy cancels it."""

    _lock = threading.Lock()
    _state = threading.Lock()
    _current = None
    _generation = 0
    _next_id = 0

    def __init__(self, sender, paths):
        self.sender, self.paths = sender, paths
        self.cancelled = threading.Event()

    def run(self):
        """True once everything was handed to the connection."""
        with Outgoing._state:
            Outgoing._generation += 1
            mine = Outgoing._generation
            if Outgoing._current:
                Outgoing._current.cancelled.set()
        self.mine = mine
        with Outgoing._lock:
            with Outgoing._state:
                if mine != Outgoing._generation:
                    return False        # an even newer copy is waiting: it wins
                Outgoing._current = self
            Outgoing._next_id += 1
            try:
                return self._send(Outgoing._next_id)
            finally:
                with Outgoing._state:
                    if Outgoing._current is self:
                        Outgoing._current = None

    def _newer_waiting(self):
        return Outgoing._generation != self.mine

    def _put(self, msg):
        while self.sender.alive and not self.cancelled.is_set() and not self._newer_waiting():
            if self.sender.put_bulk(msg, timeout=0.5):
                return True
        return False

    def _send(self, xid):
        try:
            items, total = gather(self.paths)
        except (OSError, ValueError) as e:
            _log(f"copied files not sent: {e}")
            return
        files = sum(1 for src, _, _ in items if src)
        _log(f"sending {files} file{'s' * (files != 1)} ({human(total)})...")
        listing = [{"p": rel, "s": size, "d": src is None} for src, rel, size in items]
        for start in range(0, max(1, len(listing)), LIST_BATCH):    # names in batches
            batch = listing[start:start + LIST_BATCH]
            msg = ({"t": "files", "id": xid, "total": total, "count": len(listing),
                    "items": batch} if start == 0 else
                   {"t": "files_list", "id": xid, "items": batch})
            if not self._put(msg):
                return self._stopped()
        started = time.monotonic()
        for i, (src, _, size) in enumerate(items):
            if src is None:
                continue
            try:
                with open(src, "rb") as f:
                    sent = 0
                    while sent < size:
                        data = f.read(min(CHUNK, size - sent))
                        if not data:
                            raise OSError("the file got shorter while it was being sent")
                        if not self._put({"t": "chunk", "id": xid, "i": i,
                                          "b": base64.b64encode(data).decode("ascii")}):
                            return self._stopped()
                        sent += len(data)
            except OSError as e:
                _log(f"sending stopped: {os.path.basename(src)}: {e}")
                self._put({"t": "files_end", "id": xid, "error": str(e)})
                return False
        if not self._put({"t": "files_end", "id": xid}):
            return self._stopped()
        seconds = max(0.001, time.monotonic() - started)
        _log(f"sent {files} file{'s' * (files != 1)} ({human(total)}) in {seconds:.1f} s")
        return True

    def _stopped(self):
        if not self.cancelled.is_set() and not self._newer_waiting():
            _log("sending files stopped: the connection dropped. They go again next time "
                 "you move across.")
        return False


class Incoming:
    """Receives copies into `folder`; finished ones go on the clipboard as files."""

    def __init__(self, folder, clipboard):
        self.folder, self.clip = Path(folder), clipboard
        self.xid = self.out = self.out_index = None
        self.tops, self.paths, self.renamed = [], [], {}
        # Disk work happens on its own thread so the connection keeps reading input.
        self._work = queue.Queue(maxsize=256)
        self._closed = False
        threading.Thread(target=self._worker, daemon=True, name="files-in").start()

    def _worker(self):
        while True:
            msg = self._work.get()
            if msg is None:
                self._abort_now()
                return
            try:
                self.handle(msg)
            except Exception as e:      # one bad copy never stops this thread
                _log("receiving files failed:", e)
                try:
                    self._abort_now()
                except Exception:
                    pass

    def close(self):
        """The connection ended: remove a half-received copy and stop the worker."""
        if not self._closed:
            self._closed = True
            while True:                 # never blocks: pieces still waiting are dropped
                try:
                    self._work.put_nowait(None)
                    return
                except queue.Full:
                    try:
                        self._work.get_nowait()
                    except queue.Empty:
                        pass

    def safe_handle(self, msg):
        """Queues a message for the disk thread. A problem with one copy (disk full, a bad
        name) never drops the connection."""
        if not self._closed:
            if msg.get("t") == "files":     # what was copied here before this copy arrived
                msg = dict(msg, _stamp=self.clip.stamp())
            self._work.put(msg)

    def handle(self, msg):
        t = msg["t"]
        if t == "files":
            self._abort_now()
            self._start(msg)
        elif msg.get("id") != self.xid or self.xid is None:
            return                      # pieces of a copy that was cancelled
        elif t == "files_list":
            self._add(msg["items"])
        elif t == "chunk":
            self._chunk(msg)
        elif t == "files_end":
            if msg.get("error"):
                _log(f"receiving stopped on the other computer: {msg['error']}")
                self._abort_now()
            else:
                self._finish()

    def _start(self, msg):
        count = int(msg.get("count", len(msg["items"])))
        if count > MAX_ITEMS + 1:
            raise ValueError("too many files")
        self.folder.mkdir(parents=True, exist_ok=True)
        self.renamed, self.tops, self.paths = {}, [], []
        self.xid = msg["id"]                # from here on, abort cleans up
        self.stamp = msg["_stamp"] if "_stamp" in msg else self.clip.stamp()
        self.total, self.got, self.count = int(msg.get("total", 0)), 0, count
        if self.total > MAX_TOTAL:
            raise ValueError("too big")
        self.out, self.out_index = None, None
        self.next_report = time.monotonic() + 5
        self._add(msg["items"])
        _log(f"receiving {count} item{'s' * (count != 1)} ({human(self.total)}) into {self.folder}")

    def _add(self, items):
        if not isinstance(items, list) or len(self.paths) + len(items) > self.count:
            raise ValueError("bad file list")
        for item in items:
            parts = safe_parts(item["p"])
            if parts[0] not in self.renamed:     # never overwrite: "report (2).pdf"
                self.renamed[parts[0]] = unique(self.folder, parts[0])
                self.tops.append(self.folder / self.renamed[parts[0]])
            parts[0] = self.renamed[parts[0]]
            path, size, is_dir = self.folder.joinpath(*parts), int(item["s"]), bool(item["d"])
            self.paths.append((path, size, is_dir))
            if is_dir:
                path.mkdir(parents=True, exist_ok=True)
            elif size == 0:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"")

    def _chunk(self, msg):
        i = int(msg["i"])
        if i != self.out_index:
            if self.out:
                self.out.close()
            path, _, is_dir = self.paths[i]
            if is_dir:
                raise ValueError("data for a folder")
            path.parent.mkdir(parents=True, exist_ok=True)
            self.out, self.out_index = open(path, "wb"), i
        data = base64.b64decode(msg["b"], validate=True)
        self.out.write(data)
        self.got += len(data)
        if self.got > self.total:
            raise ValueError("more data than announced")
        if time.monotonic() > self.next_report and self.total:
            self.next_report = time.monotonic() + 5
            _log(f"receiving... {100 * self.got // self.total}%")

    def _finish(self):
        if self.out:
            self.out.close()
            self.out = None
        bad = [p.name for p, size, d in self.paths if not d and
               (not p.exists() or p.stat().st_size != size)]
        if bad or len(self.paths) != self.count:
            _log(f"received files are incomplete ({', '.join(bad[:3])}); removed")
            self._abort_now()
            return
        tops = [str(p) for p in self.tops]
        self.xid = None
        files = sum(1 for _, _, d in self.paths if not d)
        _log(f"received {files} file{'s' * (files != 1)} ({human(self.total)}): "
             f"paste them anywhere, or find them in {self.folder}")
        self.clip.incoming_files(tops, self.stamp)

    def _abort_now(self):
        """Removes a half-received copy (link dropped, or a newer copy started)."""
        if self.xid is None:
            return
        if self.out:
            self.out.close()
            self.out = None
        for top in self.tops:
            try:
                if top.is_dir():
                    shutil.rmtree(top, ignore_errors=True)
                elif top.exists():
                    top.unlink()
            except OSError:
                pass
        self.xid = None
