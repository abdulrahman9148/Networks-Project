# Networks-Project

## How to Run
1. Install dependencies: `pip install -r requirements.txt`
2. Start the server: `python run.py`
3. Open the app on a phone: `http://<laptop-ip>:8000`
4. Open the metrics dashboard: `http://<laptop-ip>:8000/dashboard`


## Message format (Person B)

Every message in both protocols is one JSON object. Code: `server/message_format.py`.

| Field | Type | Notes |
|---|---|---|
| type | string | msg, ack, hello, history, error, ping, pong |
| id | string | created by the sender; the server drops duplicates by id |
| conversation | string | which chat the message belongs to |
| sender | string | username |
| timestamp | number | seconds since 1970, set by the sender |
| body | string | text, or ciphertext when encrypted is true |
| encrypted | boolean | true when body is encrypted |
| seq | number | added by the server, per conversation |

Error codes: 1001 bad JSON, 1002 missing field, 1003 unknown type, 1004 bad field value, 1005 body too long.
Use `make_msg()` to build messages and `parse()` to validate them.