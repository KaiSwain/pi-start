# ============================================================
# core/logger.py — Colored Console + File Logging
# ============================================================
# Provides a single function:  get_logger(name)
#
# Every module creates its own named logger:
#   logger = get_logger("alarm")
#   logger.info("Alarm fired!")
#
# Output goes to TWO places:
#   1. The terminal (with ANSI colors so INFO is green, etc.)
#   2. A log file at  start/logs/pispace.log  (plain text)
#
# This makes it easy to watch live output AND review history.
# ============================================================
from __future__ import annotations

import logging            # Python's built-in logging framework
from pathlib import Path  # cross-platform file paths

# Import LOGS_DIR so we know where to write the log file
from config.settings import LOGS_DIR


class ColoredFormatter(logging.Formatter):
    """
    A log formatter that wraps each message in ANSI color codes
    so different severity levels stand out in the terminal.

    Colors:
      DEBUG    → cyan
      INFO     → green
      WARNING  → yellow
      ERROR    → red
      CRITICAL → magenta
    """

    # Map each log level to its ANSI escape code
    _COLORS: dict[int, str] = {
        logging.DEBUG:    "\033[36m",   # cyan
        logging.INFO:     "\033[32m",   # green
        logging.WARNING:  "\033[33m",   # yellow
        logging.ERROR:    "\033[31m",   # red
        logging.CRITICAL: "\033[35m",   # magenta
    }
    _RESET: str = "\033[0m"  # resets terminal back to default color

    def format(self, record: logging.LogRecord) -> str:
        """
        Format a log record with color.

        Parameters
        ----------
        record : logging.LogRecord
            The log event to format (contains level, message, etc.).

        Returns
        -------
        str
            The formatted string wrapped in ANSI color codes.
        """
        # First, format the message using the parent class (adds timestamp, etc.)
        base: str = super().format(record)

        # Look up the color for this level; if none found, return plain text
        color: str = self._COLORS.get(record.levelno, "")
        if not color:
            return base

        # Wrap the whole line:  <color>message<reset>
        return f"{color}{base}{self._RESET}"


def get_logger(name: str) -> logging.Logger:
    """
    Create (or retrieve) a named logger with console + file handlers.

    Parameters
    ----------
    name : str
        A short label for the logger, e.g. "alarm", "voice", "lights".
        This appears in log lines as [alarm], [voice], etc.

    Returns
    -------
    logging.Logger
        A configured logger instance ready to use.

    Example
    -------
    >>> logger = get_logger("alarm")
    >>> logger.info("Alarm triggered at 07:00")
    2026-03-24 07:00:00,123 INFO [alarm] Alarm triggered at 07:00
    """
    # Make sure the logs/ directory exists (create it if not)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)

    # Get the logger by name.  If this name was already used,
    # Python returns the SAME logger (avoiding duplicate handlers).
    logger: logging.Logger = logging.getLogger(name)

    # If handlers are already attached, we've set this logger up before — skip.
    if logger.handlers:
        return logger

    # Set the minimum level to DEBUG so all messages are captured.
    # Individual handlers can filter further if needed.
    logger.setLevel(logging.DEBUG)

    # The format string every log line uses:
    # "2026-03-24 07:00:00,123 INFO [alarm] Alarm triggered"
    log_format: str = "%(asctime)s %(levelname)s [%(name)s] %(message)s"

    # --- Console handler (colored output to terminal) ---
    console_handler = logging.StreamHandler()          # writes to sys.stderr
    console_handler.setLevel(logging.INFO)             # only INFO+ in terminal
    console_handler.setFormatter(ColoredFormatter(log_format))
    logger.addHandler(console_handler)

    # --- File handler (plain text to logs/pispace.log) ---
    log_file: Path = LOGS_DIR / "pispace.log"
    file_handler = logging.FileHandler(log_file)       # appends to the file
    file_handler.setLevel(logging.DEBUG)               # capture everything
    file_handler.setFormatter(logging.Formatter(log_format))
    logger.addHandler(file_handler)

    return logger
