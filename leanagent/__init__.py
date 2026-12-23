"""A small assistant: one loop, a memory it can use, and drafts it cannot send."""
from .desk import AnswerFirst, Desk, Refused, ReviewFirst
from .loop import Outcome, work

__all__ = ["AnswerFirst", "Desk", "Outcome", "Refused", "ReviewFirst", "work"]
