"""A stand-in for the email provider: a tiny real SMTP server that keeps what it receives."""

import socketserver
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from email import message_from_bytes, policy
from email.message import EmailMessage


@dataclass
class Inbox:
    port: int = 0
    messages: list[EmailMessage] = field(default_factory=list)

    @property
    def last_text(self) -> str:
        text: str = self.messages[-1].get_content()
        return text

    def link_token(self) -> str:
        """The secret part of the link in the newest email."""
        return self.last_text.split("/consent#")[1].split()[0]


@contextmanager
def open_inbox() -> Iterator[Inbox]:
    inbox = Inbox()

    class Handler(socketserver.StreamRequestHandler):
        def reply(self, line: str) -> None:
            self.wfile.write(line.encode() + b"\r\n")

        def handle(self) -> None:
            self.reply("220 ready")
            while line := self.rfile.readline():
                command = line.strip().upper()
                if command == b"DATA":
                    self.reply("354 go ahead")
                    lines = []
                    while (part := self.rfile.readline()) != b".\r\n":
                        lines.append(part.removeprefix(b".") if part.startswith(b"..") else part)
                    inbox.messages.append(
                        message_from_bytes(b"".join(lines), policy=policy.default)
                    )
                self.reply("221 bye" if command == b"QUIT" else "250 ok")
                if command == b"QUIT":
                    return

    class Server(socketserver.ThreadingTCPServer):
        daemon_threads = True

        def handle_error(self, *_: object) -> None: ...

    with Server(("127.0.0.1", 0), Handler) as server:
        inbox.port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield inbox
        server.shutdown()
