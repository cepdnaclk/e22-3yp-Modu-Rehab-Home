"""Command-line options and helpers shared by every pose source."""

from __future__ import annotations

import argparse
import logging


def base_parser(description: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--server", default="ws://127.0.0.1:8000",
                        help="relay server address (default: %(default)s)")
    parser.add_argument("--session", default="practice",
                        help="session label used for recordings; never a patient's name")
    parser.add_argument("--side", choices=("right", "left"), default="right",
                        help="which arm is tracked (default: %(default)s)")
    parser.add_argument("-v", "--verbose", action="store_true")
    return parser


def setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


def status_message(source: str, state: str, detail: str = "") -> dict:
    return {"type": "status", "source": source, "state": state, "detail": detail}
