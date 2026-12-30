"""Tells the background workers of this process that there is something to do."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager

_listeners: set[asyncio.Event] = set()


def wake_workers() -> None:
    for event in _listeners:
        event.set()


@contextmanager
def listen() -> Iterator[asyncio.Event]:
    event = asyncio.Event()
    _listeners.add(event)
    try:
        yield event
    finally:
        _listeners.discard(event)
