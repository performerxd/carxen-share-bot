"""Application-wide logger accessor (kept separate so services can import safely)."""
import logging


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
