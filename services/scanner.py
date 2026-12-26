"""ClamAV scan over clamd's INSTREAM protocol."""

import socket, struct
from flask import current_app


class ScanError(Exception):
    pass


def infected(content):
    """True when clamd reports malware. Raises ScanError if no clear verdict is available."""
    host = current_app.config["CLAMD_HOST"]
    if not host:
        return False
    try:
        with socket.create_connection((host, current_app.config["CLAMD_PORT"]), timeout=20) as sock:
            sock.sendall(b"zINSTREAM\0")
            for i in range(0, len(content), 65536):
                chunk = content[i : i + 65536]
                sock.sendall(struct.pack("!I", len(chunk)) + chunk)
            sock.sendall(struct.pack("!I", 0))
            reply = b""
            while b"\0" not in reply and len(reply) < 4096:
                part = sock.recv(1024)
                if not part:
                    break
                reply += part
    except OSError as error:
        raise ScanError("Scanner unreachable") from error
    verdict = reply.rstrip(b"\0\n")
    if verdict.endswith(b" FOUND"):
        return True
    if verdict == b"stream: OK":
        return False
    raise ScanError("Unexpected scanner reply")
