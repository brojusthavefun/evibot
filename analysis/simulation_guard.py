"""Host-local process lock for runs sharing one ROS master."""

import hashlib
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit


def master_identity(uri=None):
    value = urlsplit(uri or os.environ.get("ROS_MASTER_URI", "http://localhost:11311"))
    if value.scheme not in ("http", "https") or not value.hostname or value.username or value.password:
        raise ValueError("ROS_MASTER_URI must be an HTTP master address without credentials")
    host = value.hostname.lower()
    if host in ("127.0.0.1", "::1"):
        host = "localhost"
    return "{}://{}:{}{}".format(value.scheme, host, value.port or 11311, value.path.rstrip("/"))


@contextmanager
def simulation_guard(uri=None, directory=None):
    """OS locks release on process exit. Separate hosts still need coordination."""
    identity = master_identity(uri)
    key = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    directory = Path(directory) if directory is not None else Path(tempfile.gettempdir()) / "evibot-simulation-locks"
    directory.mkdir(parents=True, exist_ok=True)
    # Keep the inode/file after unlocking: deleting it can let a waiter lock a
    # different file while another process still holds the old one.
    stream = (directory / (key + ".lock")).open("a+b")
    acquired = False
    try:
        if os.name == "nt":
            import msvcrt
            if stream.seek(0, 2) == 0:
                stream.write(b"\0")
                stream.flush()
            stream.seek(0)
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise RuntimeError("Another local run holds this ROS master; run policies serially") from exc
        else:
            import fcntl
            try:
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise RuntimeError("Another local run holds this ROS master; run policies serially") from exc
        acquired = True
        yield {"master_identity": identity, "host_local_lock": True, "pid": os.getpid()}
    finally:
        if acquired:
            if os.name == "nt":
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        stream.close()
