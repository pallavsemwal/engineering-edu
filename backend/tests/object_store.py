"""A stand-in for a file storage service that speaks Amazon S3's format.

Like the real one, it refuses anything unsigned. It doesn't check that a signature is correct.
https://docs.aws.amazon.com/AmazonS3/latest/API/sigv4-query-string-auth.html
"""

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit


@dataclass
class ObjectStore:
    address: str = ""
    files: dict[str, tuple[str, bytes]] = field(default_factory=dict)  # path: type, contents


@contextmanager
def object_store() -> Iterator[ObjectStore]:
    store = ObjectStore()

    class Handler(BaseHTTPRequestHandler):
        def do_PUT(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            if "Authorization" not in self.headers:
                return self._reply(403)
            store.files[urlsplit(self.path).path] = (self.headers["Content-Type"], body)
            self._reply(200)

        def do_GET(self) -> None:
            address = urlsplit(self.path)
            if "X-Amz-Signature" not in parse_qs(address.query):
                return self._reply(403)
            if address.path not in store.files:
                return self._reply(404)
            self._reply(200, *store.files[address.path])

        def _reply(self, status: int, kind: str = "text/plain", body: bytes = b"") -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_: object) -> None: ...

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        store.address = f"http://127.0.0.1:{server.server_address[1]}"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield store
        finally:
            server.shutdown()
