"""Start the relay server and print the addresses to open.

Run from software/backend:   python -m app [--port 8000]
"""

from __future__ import annotations

import argparse
import logging
import socket

import uvicorn


def lan_addresses() -> list[str]:
    addresses = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # no packet is sent
            addresses.add(s.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            addresses.add(info[4][0])
    except OSError:
        pass
    return sorted(a for a in addresses if not a.startswith("127."))


def main() -> None:
    parser = argparse.ArgumentParser(description="ModuRehab motion relay server")
    parser.add_argument("--host", default="0.0.0.0",
                        help="0.0.0.0 = reachable from the local network; 127.0.0.1 = this computer only")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    print("\nModuRehab motion simulator")
    print(f"  This computer:   http://localhost:{args.port}/")
    if args.host == "0.0.0.0":
        for ip in lan_addresses():
            print(f"  Same Wi-Fi:      http://{ip}:{args.port}/")
    print("  Stop with Ctrl+C\n")
    uvicorn.run("app.main:app", host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
