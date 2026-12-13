# Networks-Project

## How to Run
Run these in the project folder (Windows PowerShell). `YOUR-IP` is the IPv4 address shown by `ipconfig`.

First time on a computer:

```powershell
python -m venv venv
Set-ExecutionPolicy -Scope Process Bypass
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt trustme
python -m trustme -i YOUR-IP localhost
python run.py
```

After that:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\venv\Scripts\Activate.ps1
python run.py
```

- Open the app on a phone (same network): `https://YOUR-IP:8000`, or scan the QR code on the page.
- Open the metrics dashboard: `https://YOUR-IP:8000/dashboard`
- The certificate is self-made, so the browser shows a warning. In Safari tap **Show Details**, then **visit this website**.
- If your IP changes, run the `trustme` command again and restart the server.
- If the phone cannot connect, allow inbound TCP port 8000 in Windows Firewall.
- Never commit `server.key`.

## Message format (Person B)

Every message in both protocols is one JSON object. Code: `server/message_format.py`.

| Field | Type | Notes |
|---|---|---|
| type | string | msg, ack, hello, sync, error, ping, pong |
| id | string | created by the sender; the server drops duplicates by id |
| to | string | the recipient's username |
| body | string | text, or ciphertext when enc is true |
| enc | boolean | true when body is encrypted |

Error codes: 1001 bad JSON, 1002 missing field, 1003 unknown type, 1004 bad field value, 1005 body too long.
Use `make_msg()` to build messages and `parse()` to validate them.