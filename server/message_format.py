import json
import time
import uuid

MSG = "msg"
ACK = "ack"
HELLO = "hello"
HISTORY = "history"
ERROR = "error"
PING = "ping"
PONG = "pong"

TYPES = {MSG, ACK, HELLO, HISTORY, ERROR, PING, PONG}

ERR_BAD_JSON = 1001
ERR_MISSING_FIELD = 1002
ERR_BAD_TYPE = 1003
ERR_BAD_FIELD_VALUE = 1004
ERR_TOO_LARGE = 1005

MAX_BODY_CHARS = 4000

MSG_FIELDS = {
    "type": str,
    "id": str,
    "conversation": str,
    "sender": str,
    "timestamp": (int, float),
    "body": str,
    "encrypted": bool,
}


def new_id():
    return uuid.uuid4().hex


def make_msg(sender, conversation, body, encrypted=False):
    return {
        "type": MSG,
        "id": new_id(),
        "conversation": conversation,
        "sender": sender,
        "timestamp": time.time(),
        "body": body,
        "encrypted": encrypted,
    }


def make_error(code, text, ref_id=None):
    return {"type": ERROR, "code": code, "text": text, "ref": ref_id}


def parse(raw):
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return None, make_error(ERR_BAD_JSON, "Message is not valid JSON.")
    if not isinstance(data, dict):
        return None, make_error(ERR_BAD_JSON, "Message must be a JSON object.")
    if data.get("type") not in TYPES:
        return None, make_error(ERR_BAD_TYPE, "Unknown message type.", data.get("id"))
    if data["type"] == MSG:
        for field, kind in MSG_FIELDS.items():
            if field not in data:
                return None, make_error(ERR_MISSING_FIELD, f"Missing field: {field}.", data.get("id"))
            if not isinstance(data[field], kind) or (kind is str and not data[field]):
                return None, make_error(ERR_BAD_FIELD_VALUE, f"Bad value for: {field}.", data.get("id"))
        if len(data["body"]) > MAX_BODY_CHARS:
                        return None, make_error(ERR_TOO_LARGE, "Message body is too long.", data["id"])
    return data, None