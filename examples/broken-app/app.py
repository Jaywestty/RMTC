"""A sample app that needs an environment variable its README never mentions."""

import os
from http.server import BaseHTTPRequestHandler, HTTPServer

# The README does not mention this, so the app crashes on a clean machine.
DATABASE_URL = os.environ["DATABASE_URL"]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = f"connected to {DATABASE_URL}\n".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:
        pass


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
