"""Look up a stop in the terminal, or open the local page.

    python -m metro_stop
    python -m metro_stop 16490
    python -m metro_stop 80553 --stop-id 102452
"""

from __future__ import annotations

import argparse
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser

from werkzeug.serving import make_server

from metro_stop.feed import FeedError
from metro_stop.lookup import LookupError, format_report
from metro_stop.server import FeedStore, create_app


def _free_port(preferred: int) -> int:
    for port in range(preferred, preferred + 30):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise RuntimeError("No free local port was available.")


def _wait_until_up(url: str, timeout: float = 8) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=0.4) as response:
                if response.status == 200:
                    return
        except (urllib.error.URLError, TimeoutError, OSError):
            time.sleep(0.05)
    raise RuntimeError("The stop lookup page did not start.")


def _serve(port: int, update: bool, serve_only: bool) -> int:
    store = FeedStore(echo=print)
    threading.Thread(target=lambda: store.ensure(force=update), daemon=True).start()
    chosen = _free_port(port)
    app = create_app(store)
    server = make_server("127.0.0.1", chosen, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{chosen}/"
    _wait_until_up(url)
    print(f"Adelaide Metro stop lookup at {url}", flush=True)
    if serve_only:
        try:
            thread.join()
        except KeyboardInterrupt:
            server.shutdown()
        return 0
    webbrowser.open(url)
    try:
        thread.join()
    except KeyboardInterrupt:
        server.shutdown()
    return 0


def _report(code: str, stop_id: str | None, update: bool) -> int:
    store = FeedStore(echo=print)
    store.ensure(force=update)
    status = store.status()
    if status.get("error"):
        print(status["error"], file=sys.stderr)
        return 1
    try:
        result = store.lookup_code(code, stop_id)
    except LookupError as error:
        print(error, file=sys.stderr)
        return 1
    print(format_report(result))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Adelaide Metro services at a stop.")
    parser.add_argument("code", nargs="?", help="5-digit stop code")
    parser.add_argument("--stop-id", help="Pick one stop when the code is shared")
    parser.add_argument("--update", action="store_true", help="Download the timetable again")
    parser.add_argument("--port", type=int, default=8870)
    parser.add_argument("--serve-only", action="store_true", help="Serve the page without opening a browser")
    args = parser.parse_args(argv)
    try:
        if args.code:
            return _report(args.code, args.stop_id, args.update)
        return _serve(args.port, args.update, args.serve_only)
    except (FeedError, OSError, RuntimeError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
