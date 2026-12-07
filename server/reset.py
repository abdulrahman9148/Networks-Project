import os
import sys

from .db import Storage

path = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("CHAT_DB", "chat.db")
for suffix in ("", "-wal", "-shm"):
    if os.path.exists(path + suffix):
        os.remove(path + suffix)
Storage(path).close()
print(f"database reset: {path}")
