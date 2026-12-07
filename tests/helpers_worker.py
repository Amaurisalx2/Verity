"""Top-level targets for worker tests (spawned children must be able to import them)."""

import os
import time


def echo(text: str) -> str:
    return text.upper()


def sleeper(seconds: float) -> str:
    time.sleep(seconds)
    return "late"


def crasher() -> str:
    os._exit(3)


def raiser() -> str:
    raise ValueError("bad pdf")
