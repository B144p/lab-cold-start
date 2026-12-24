"""Runs inside a container on the lab network and polls the apps.

Polling from the host would measure Docker's port forwarding, which can take
seconds on a Mac. Reads one JSON request per line on stdin and writes one JSON
reply per line: {"id", "ip"} -> {"id", "seenAt", "body"} or {"id", "error"}.
"""

import json
import sys
import threading
import time
import urllib.request

INTERVAL = 0.02
DEADLINE = 180

lock = threading.Lock()


def poll(request):
    url = f"http://{request['ip']}:8080/health"
    end = time.monotonic() + DEADLINE
    reply = {"id": request["id"]}
    while True:
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                reply["body"] = json.load(response)
                reply["seenAt"] = time.time() * 1000
            break
        except (OSError, ValueError) as error:
            if time.monotonic() > end:
                reply["error"] = str(error)
                break
            time.sleep(INTERVAL)
    with lock:
        print(json.dumps(reply), flush=True)


for line in sys.stdin:
    threading.Thread(target=poll, args=(json.loads(line),), daemon=True).start()
