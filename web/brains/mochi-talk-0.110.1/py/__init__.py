"""Talking Mochi: a Cadence 0.110.1 bound-record brain that hears, speaks and remembers."""

from .brain import TalkBrain, compose
from .host import Host

__all__ = ["Host", "TalkBrain", "compose"]
