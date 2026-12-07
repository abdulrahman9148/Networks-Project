import time

class Metrics:
    def __init__(self):
        self.active_connections = 0
        self.total_messages = 0
        self.total_bytes = 0
        self.protocol_counts = {"ws": 0, "sse": 0, "http": 0}
        
        self.window_start = time.time()
        self.window_messages = 0
        self.msgs_per_sec = 0.0

    def record_event(self, event, **info):
        if event == "open":
            self.active_connections += 1
            conn = info.get("conn")
            if conn:
                proto = conn.protocol
                self.protocol_counts[proto] = self.protocol_counts.get(proto, 0) + 1
        elif event == "close":
            self.active_connections -= 1
        elif event == "message":
            self.total_messages += 1
            self.total_bytes += info.get("size", 0)
            self.window_messages += 1

    def get_stats(self):
        now = time.time()
        elapsed = now - self.window_start
        
        if elapsed >= 1.0:
            self.msgs_per_sec = self.window_messages / elapsed
            self.window_messages = 0
            self.window_start = now

        return {
            "active_connections": self.active_connections,
            "total_messages": self.total_messages,
            "total_bytes": self.total_bytes,
            "protocol_counts": self.protocol_counts,
            "msgs_per_sec": round(self.msgs_per_sec, 2)
        }