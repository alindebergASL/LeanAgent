"""A small assistant: one loop, a memory it can use, and drafts it cannot send."""
from .desk import Desk, Refused
from .loop import Outcome, work

__all__ = ["Desk", "Outcome", "Refused", "work"]
