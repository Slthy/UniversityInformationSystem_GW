import logging
from collections import deque
from datetime import datetime


class AdminLogHandler(logging.Handler):
    """In-memory log handler that stores recent records for admin UI display."""

    def __init__(self, max_entries):
        """Initialize the ring buffer used to retain recent log entries."""
        super().__init__()
        self.records = deque(maxlen=max_entries)

    def emit(self, record):
        """Append a normalized log record to the in-memory collection."""
        self.records.append({
            'time':    datetime.fromtimestamp(record.created).strftime('%Y-%m-%d %H:%M:%S'),
            'level':   record.levelname,
            'module':  record.module,
            'message': record.getMessage(),
        })

    def get_records(self):
        """Return a list snapshot of the currently buffered log records."""
        return list(self.records)

    def clear(self):
        """Remove all buffered log records."""
        self.records.clear()


admin_log_handler = AdminLogHandler(500)
