#!/usr/bin/env python3
"""Measure how long each app takes to start under a CPU and memory limit.

Usage:  python3 bench/local.py [--rounds 30] [--cpus 0.1] [--solo]

Build the images first (see README). Every round starts a new container per app.
All times come from the clock of the Docker host, so the Mac's clock and port
forwarding are not part of any number.
"""

import argparse
import csv
import datetime
import http.client
import json
import math
import os
import pathlib
import queue
import random
import shutil
import socket
import statistics
import subprocess
import threading
import uuid

ROOT = pathlib.Path(__file__).resolve().parent.parent
APPS = ["go", "rust", "nestjs", "python"]
NETWORK = "coldstart"
PROBE_IMAGE = "python:3.14-slim"
DATABASE_URL = "postgresql://lab:lab@db:5432/lab"  # local placeholder, see compose
LABEL = "coldstart.bench"

FIELDS = [
    "round",
    "warmup",
    "app",
    "boot_id",
    "startup_ms",  # container start -> port open (main result)
    "first_200_ms",  # container start -> first successful /health
    "boot_ms",  # process start -> starting to connect to the DB
    "db_ms",  # connecting and the first query
    "listen_ms",  # DB ready -> port open
    "first_request_ms",  # port open -> first response received
    "cpu_ms",  # CPU time used up to the first response
    "throttled_ms",  # time the CPU limit held the container back
    "memory_mb",
]


def docker_socket():
    host = os.environ.get("DOCKER_HOST") or subprocess.check_output(
        ["docker", "context", "inspect", "-f", "{{.Endpoints.docker.Host}}"], text=True
    ).strip()
    if not host.startswith("unix://"):
        raise SystemExit(f"need a local Docker socket, got {host}")
    return host.removeprefix("unix://")


class UnixConnection(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost", timeout=120)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(self.path)


class Docker:
    """The few Engine API calls we need. The API is much faster than the CLI."""

    def __init__(self):
        self.path = docker_socket()

    def call(self, method, url, body=None):
        connection = UnixConnection(self.path)
        try:
            connection.request(
                method,
                url,
                body=json.dumps(body) if body else None,
                headers={"Content-Type": "application/json"},
            )
            response = connection.getresponse()
            data = response.read()
        finally:
            connection.close()
        if response.status >= 300:
            raise RuntimeError(f"{method} {url}: {response.status} {data.decode()}")
        is_json = response.headers.get("Content-Type", "").startswith("application/json")
        return json.loads(data) if data and is_json else data


class Probe:
    """One long-lived container that polls the apps from inside the network."""

    def __init__(self, run_id):
        self.waiting = {}
        self.process = subprocess.Popen(
            [
                "docker", "run", "-i", "--rm", "--name", f"coldstart-probe-{run_id}",
                "--network", NETWORK, "-v", f"{ROOT / 'bench'}:/bench:ro",
                PROBE_IMAGE, "python", "-u", "/bench/probe.py",
            ],  # fmt: skip
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.process.stdout:
            reply = json.loads(line)
            self.waiting.pop(reply["id"]).put(reply)

    def wait_for(self, key, ip):
        answer = self.waiting[key] = queue.Queue()
        self.process.stdin.write(json.dumps({"id": key, "ip": ip}) + "\n")
        self.process.stdin.flush()
        return answer.get(timeout=300)

    def close(self):
        self.process.stdin.close()
        self.process.wait(timeout=30)


def epoch_ms(docker_time):
    # Docker gives nanoseconds; datetime reads at most microseconds.
    whole, _, fraction = docker_time.rstrip("Z").partition(".")
    moment = datetime.datetime.fromisoformat(f"{whole}.{fraction[:6] or 0}+00:00")
    return moment.timestamp() * 1000


def create(docker, app, name, cpus):
    return docker.call(
        "POST",
        f"/containers/create?name={name}",
        {
            "Image": f"coldstart/{app}",
            "Env": ["PORT=8080", f"DATABASE_URL={DATABASE_URL}"],
            "Labels": {LABEL: "1"},
            "HostConfig": {
                "NetworkMode": NETWORK,
                "NanoCpus": int(cpus * 1e9),
                "Memory": 512 << 20,
                "MemorySwap": 512 << 20,  # same as Memory: no swap
            },
        },
    )["Id"]


def measure(docker, probe, app, container):
    docker.call("POST", f"/containers/{container}/start")
    info = docker.call("GET", f"/containers/{container}/json")
    ip = info["NetworkSettings"]["Networks"][NETWORK]["IPAddress"]
    if not ip:
        logs = docker.call("GET", f"/containers/{container}/logs?stdout=1&stderr=1")
        raise RuntimeError(f"{app} stopped at once: {logs[-2000:]!r}")
    reply = probe.wait_for(container, ip)
    if "error" in reply:
        logs = docker.call("GET", f"/containers/{container}/logs?stdout=1&stderr=1")
        raise RuntimeError(f"{app} never answered: {reply['error']} {logs[-2000:]!r}")
    stats = docker.call("GET", f"/containers/{container}/stats?stream=false&one-shot=true")
    body = reply["body"]
    if body["app"] != app or body["item"] != {"id": 1, "name": "cold-start"}:
        raise RuntimeError(f"{app} answered with the wrong data: {body}")
    if not body["processStartedAt"] <= body["dbStartAt"] <= body["dbReadyAt"] <= body["readyAt"]:
        raise RuntimeError(f"{app} timestamps are out of order: {body}")

    started = epoch_ms(info["State"]["StartedAt"])
    cpu = stats["cpu_stats"]
    memory = stats["memory_stats"]
    return {
        "app": app,
        "boot_id": body["bootId"],
        "startup_ms": round(body["readyAt"] - started),
        "first_200_ms": round(reply["seenAt"] - started),
        "boot_ms": body["dbStartAt"] - body["processStartedAt"],
        "db_ms": body["dbReadyAt"] - body["dbStartAt"],
        "listen_ms": body["readyAt"] - body["dbReadyAt"],
        "first_request_ms": round(reply["seenAt"] - body["readyAt"]),
        "cpu_ms": round(cpu["cpu_usage"]["total_usage"] / 1e6),
        "throttled_ms": round(cpu["throttling_data"]["throttled_time"] / 1e6),
        "memory_mb": round(
            (memory["usage"] - memory["stats"].get("inactive_file", 0)) / 2**20, 1
        ),
    }


def run_group(docker, probe, apps, run_id, number, cpus):
    """Start these apps at the same moment and measure each one."""
    containers, results, errors = {}, [], []
    try:
        for app in apps:
            name = f"coldstart-{run_id}-{number}-{app}"
            containers[app] = create(docker, app, name, cpus)

        def work(app):
            try:
                results.append(measure(docker, probe, app, containers[app]))
            except Exception as error:  # re-raised in the main thread
                errors.append(error)

        threads = [threading.Thread(target=work, args=(app,)) for app in apps]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    finally:
        for container in containers.values():
            docker.call("DELETE", f"/containers/{container}?force=true")
    if errors:
        raise errors[0]
    return results


def percentile(values, percent):
    """Nearest rank: the smallest value with `percent` of the values at or below it."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(percent / 100 * len(ordered)) - 1)]


def summarize(docker, rows):
    counted = [row for row in rows if not row["warmup"]]
    print("\nStartup, container start -> port open (ms)")
    print(f"{'app':8}{'median':>8}{'p95':>8}{'min':>8}{'max':>8}")
    for app in APPS:
        values = [row["startup_ms"] for row in counted if row["app"] == app]
        print(
            f"{app:8}{statistics.median(values):8.0f}{percentile(values, 95):8.0f}"
            f"{min(values):8.0f}{max(values):8.0f}"
        )
    columns = [
        "first_200_ms", "boot_ms", "db_ms", "first_request_ms",
        "cpu_ms", "throttled_ms", "memory_mb",
    ]  # fmt: skip
    print("\nMedians")
    print(f"{'app':8}" + "".join(f"{c:>18}" for c in columns) + f"{'image_mb':>10}")
    for app in APPS:
        cells = "".join(
            f"{statistics.median(r[c] for r in counted if r['app'] == app):18.0f}"
            for c in columns
        )
        size = docker.call("GET", f"/images/coldstart/{app}/json")["Size"] / 1e6
        print(f"{app:8}{cells}{size:10.0f}")


def compose():
    if subprocess.run(["docker", "compose", "version"], capture_output=True).returncode == 0:
        return ["docker", "compose"]
    if shutil.which("docker-compose"):
        return ["docker-compose"]
    raise SystemExit("Docker Compose is not installed")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rounds", type=int, default=30, help="counted rounds")
    parser.add_argument("--cpus", type=float, default=0.1, help="CPU limit per app")
    parser.add_argument("--solo", action="store_true", help="run one app at a time")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("--rounds must be at least 1")

    subprocess.run([*compose(), "up", "-d", "--wait"], cwd=ROOT, check=True)
    docker = Docker()
    for app in APPS:
        docker.call("GET", f"/images/coldstart/{app}/json")  # fail early if missing

    run_id = uuid.uuid4().hex[:6]
    mode = "solo" if args.solo else "parallel"
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    path = ROOT / "results" / "local" / f"{stamp}-cpu{args.cpus}-{mode}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)

    rows = []
    probe = Probe(run_id)
    try:
        with path.open("w", newline="") as file:
            writer = csv.DictWriter(file, FIELDS, lineterminator="\n")
            writer.writeheader()
            for number in range(args.rounds + 1):  # round 0 is the warm-up
                order = random.sample(APPS, len(APPS))
                groups = [[app] for app in order] if args.solo else [order]
                for group in groups:
                    for result in run_group(docker, probe, group, run_id, number, args.cpus):
                        row = {"round": number, "warmup": int(number == 0), **result}
                        rows.append(row)
                        writer.writerow(row)
                file.flush()
                times = " ".join(
                    f"{r['app']}={r['startup_ms']}" for r in rows if r["round"] == number
                )
                print(f"round {number}/{args.rounds} {times}", flush=True)
    finally:
        probe.close()
    summarize(docker, rows)
    print(f"\nSaved {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
