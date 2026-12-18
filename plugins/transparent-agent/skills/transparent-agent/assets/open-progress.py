#!/usr/bin/env python3
"""Opens progress.html, the page beside this script, in your browser, kept up to date.

Double-click this file, or run `python open-progress.py`. It serves only this
folder, only to this computer, until you close it or press Ctrl+C. Put here by
the Transparent Agent skill: https://github.com/an-dr/transparent-agent
Needs Python 3.9 or later and nothing else.
"""

import functools
import sys
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class Quiet(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *_):
        pass


def main(arguments):
    folder = Path(__file__).resolve().parent
    handler = functools.partial(Quiet, directory=str(folder))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        address = f"http://127.0.0.1:{server.server_address[1]}/progress.html"
        print(f"Showing the progress at {address}", flush=True)
        print("Close this window, or press Ctrl+C, to stop.", flush=True)
        if "--no-browser" not in arguments:
            webbrowser.open(address)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
