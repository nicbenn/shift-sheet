"""Start the shift sheet editor on this computer.

The window is a local page. Nothing is sent off the machine.
Close the window to stop the program.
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

from shift_sheet.server import create_app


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
    last_error = "the editor did not answer"
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=0.4) as response:
                if response.status == 200:
                    return
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            last_error = str(error)
            time.sleep(0.05)
    raise RuntimeError(last_error)


def _browser_fallback(url: str, server) -> None:
    import tkinter as tk
    from tkinter import font as tkfont

    opened = webbrowser.open(url)
    root = tk.Tk()
    root.title("Shift Sheet Generator")
    root.geometry("460x230")
    root.resizable(False, False)
    root.configure(bg="#12352c")

    heading = tkfont.Font(family="Segoe UI", size=14, weight="bold")
    body = tkfont.Font(family="Segoe UI", size=10)

    tk.Label(
        root,
        text="Shift Sheet Generator",
        font=heading,
        fg="white",
        bg="#12352c",
    ).pack(anchor="w", padx=22, pady=(22, 6))
    message = (
        "The editor is open in your browser.\nClose this window when you are finished."
        if opened
        else f"Open this address in your browser:\n{url}"
    )
    tk.Label(
        root,
        text=message,
        font=body,
        fg="#d7ebe4",
        bg="#12352c",
        justify="left",
    ).pack(anchor="w", padx=22)

    def open_again():
        webbrowser.open(url)

    def quit_app():
        root.destroy()

    buttons = tk.Frame(root, bg="#12352c")
    buttons.pack(anchor="w", padx=22, pady=18)
    tk.Button(buttons, text="Open editor", command=open_again, padx=10, pady=4).pack(side="left")
    tk.Button(buttons, text="Quit", command=quit_app, padx=10, pady=4).pack(side="left", padx=(8, 0))
    root.protocol("WM_DELETE_WINDOW", quit_app)
    root.mainloop()
    server.shutdown()


def _open_window(url: str, server) -> None:
    try:
        import webview
    except ImportError:
        _browser_fallback(url, server)
        return

    window = webview.create_window(
        "Shift Sheet Generator",
        url,
        width=1440,
        height=940,
        min_size=(1100, 720),
        text_select=True,
    )
    webview.start()
    del window
    server.shutdown()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Run the shift sheet generator locally.")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--serve-only",
        action="store_true",
        help="Serve the editor without opening a window. Used for checks.",
    )
    args = parser.parse_args(argv)

    port = _free_port(args.port)
    app = create_app()
    server = make_server("127.0.0.1", port, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}/"
    _wait_until_up(url)
    print(f"Shift Sheet Generator at {url}", flush=True)

    if args.serve_only:
        try:
            thread.join()
        except KeyboardInterrupt:
            server.shutdown()
        return

    _open_window(url, server)


if __name__ == "__main__":
    main()
