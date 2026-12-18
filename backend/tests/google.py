"""A stand-in for Google: signs real tokens and serves the matching public key over HTTP.

The app's own checks run in full. Only the address it fetches Google's keys from is different.
Claims follow https://developers.google.com/identity/openid-connect/openid-connect#an-id-tokens-payload
"""

import json
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

CLIENT_ID = "proveit-test.apps.googleusercontent.com"


class FakeGoogle:
    def __init__(self) -> None:
        self._key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.keys_url = ""

    def token(self, *, signed_by: "FakeGoogle | None" = None, **claims: Any) -> str:
        now = int(time.time())
        payload = {
            "iss": "https://accounts.google.com",
            "aud": CLIENT_ID,
            "sub": uuid.uuid4().hex,
            "email": "asha@example.com",
            "email_verified": True,
            "name": "Asha Verma",
            "iat": now,
            "exp": now + 3600,
        } | claims
        key = (signed_by or self)._key
        return jwt.encode(payload, key, algorithm="RS256", headers={"kid": "key-1"})

    def public_keys(self) -> bytes:
        key = json.loads(RSAAlgorithm.to_jwk(self._key.public_key()))
        return json.dumps({"keys": [key | {"kid": "key-1", "alg": "RS256", "use": "sig"}]}).encode()


@contextmanager
def fake_google() -> Iterator[FakeGoogle]:
    google = FakeGoogle()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(google.public_keys())

        def log_message(self, *_: object) -> None: ...

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        google.keys_url = f"http://127.0.0.1:{server.server_port}/certs"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield google
        server.shutdown()
