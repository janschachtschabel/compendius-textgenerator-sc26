"""Messskript M93 (27.11.2026, Leitfaden für Dienste, Kapitel 3): Thread-Grenzen von numpy/BLAS je Worker.

Threads von numpy und BLAS richten sich nach den Kernen des Rechners, nicht nach dem CPU-Limit des Containers. Der
Leitfaden verlangt, OMP_NUM_THREADS und OPENBLAS_NUM_THREADS zu setzen und unter Last zu messen. Das Skript startet je
Variante einen frischen Einmal-Container aus demselben Image mit zwei Workern und den ZIM-Archiven nur lesend, wärmt
ihn mit drei Themen nacheinander auf und stellt dann neun andere Themen als ``llm-free`` mit fünf Anfragen zugleich.
Es misst je Anfrage die Sekunden und je Durchgang die CPU-Sekunden des Containers (cgroup) und den Speicher danach.

  python docs/entwicklung/messung/mc_threads.py <image> <zim-verzeichnis> <out.json> [<variante> ...]

Eine Variante ist ``unset`` (keine Grenze) oder eine Zahl, die beide Variablen bekommen. Die Reihenfolge der Liste
gilt; die erste Variante zahlt das Lesen der Archive in den Seiten-Cache des Rechners, deshalb steht ``unset`` am
Anfang und am Ende (Reihenfolge-Effekt, M77).
"""

from __future__ import annotations

import concurrent.futures
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx

WARM_UP = ["Wasser", "Baum", "Sonne"]
TOPICS = [
    "Photosynthese",
    "Optik",
    "Französische Revolution",
    "Klimawandel",
    "Bruchrechnung",
    "Vulkan",
    "Demokratie",
    "Elektrischer Strom",
    "Mittelalter",
]
PARALLEL = 5
PORT = 8093
NAME = "kompendium-m93"


def docker(*args: str) -> str:
    done = subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8", check=False)  # noqa: S603, S607
    if done.returncode != 0:
        raise RuntimeError(done.stderr.strip()[-500:])
    return done.stdout.strip()


def start(image: str, zim_dir: str, threads: str) -> None:
    docker("rm", "-f", NAME) if NAME in docker("ps", "-a", "--format", "{{.Names}}") else None
    env = ["-e", "WEB_CONCURRENCY=2", "-e", "ZIM_DIR=/data/zim", "-e", "INTERNAL_PORT=0", "-e", "LLM_ENABLED=false"]
    if threads != "unset":
        env += ["-e", f"OMP_NUM_THREADS={threads}", "-e", f"OPENBLAS_NUM_THREADS={threads}"]
    docker(
        "run", "-d", "--name", NAME, "-p", f"127.0.0.1:{PORT}:8000", "--memory", "6g",
        "-v", f"{zim_dir}:/data/zim:ro", *env, image,
    )  # fmt: skip


def cpu_seconds() -> float:
    """CPU time of the whole container so far: cgroup v2 (usage_usec) or v1 (cpuacct.usage, ns)."""
    script = "cat /sys/fs/cgroup/cpu.stat 2>/dev/null || cat /sys/fs/cgroup/cpuacct/cpuacct.usage"
    text = docker("exec", NAME, "sh", "-c", script)
    for line in text.splitlines():
        if line.startswith("usage_usec"):
            return int(line.split()[1]) / 1e6
    return int(text.splitlines()[0]) / 1e9


def memory_mib() -> float:
    stats = docker("stats", "--no-stream", "--format", "{{.MemUsage}}", NAME)
    value = stats.split("/")[0].strip()
    number = float(value.rstrip("GiBMiBKiB"))
    return number * 1024 if value.endswith("GiB") else number


def wait_ready(client: httpx.Client) -> float:
    began = time.perf_counter()
    while time.perf_counter() - began < 600:
        try:
            if client.get("/ready").status_code == 200:
                return time.perf_counter() - began
        except httpx.HTTPError:
            pass
        time.sleep(3)
    raise RuntimeError("not ready after 600 s")


def ask(client: httpx.Client, topic: str) -> tuple[str, int, float]:
    body = json.dumps({"topic": topic, "preset": "llm-free", "parts": ["world"]}, ensure_ascii=False).encode()
    began = time.perf_counter()
    answer = client.post("/api/v2/compendium", content=body, headers={"content-type": "application/json"})
    return topic, answer.status_code, round(time.perf_counter() - began, 2)


def run(image: str, zim_dir: str, threads: str) -> dict[str, Any]:
    start(image, zim_dir, threads)
    client = httpx.Client(base_url=f"http://127.0.0.1:{PORT}", timeout=600.0)
    try:
        ready_s = wait_ready(client)
        warm = [ask(client, topic) for topic in WARM_UP]
        cpu_before = cpu_seconds()
        began = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(PARALLEL) as pool:
            answers = list(pool.map(lambda topic: ask(client, topic), TOPICS))
        wall = time.perf_counter() - began
        cpu = cpu_seconds() - cpu_before
        seconds = sorted(s for _, status, s in answers if status == 200)
        return {
            "threads": threads,
            "ready_s": round(ready_s, 1),
            "warm_up": warm,
            "answers": answers,
            "ok": len(seconds),
            "median_s": round(statistics.median(seconds), 2) if seconds else None,
            "p90_s": round(seconds[max(0, int(len(seconds) * 0.9) - 1)], 2) if seconds else None,
            "max_s": seconds[-1] if seconds else None,
            "wall_s": round(wall, 2),
            "cpu_s": round(cpu, 2),
            "cores": round(cpu / wall, 2),
            "memory_mib": round(memory_mib()),
        }
    finally:
        client.close()
        docker("rm", "-f", NAME)


def main() -> None:
    image, zim_dir, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    variants = sys.argv[4:] or ["unset", "1", "2", "unset"]
    results = []
    for threads in variants:
        result = run(image, zim_dir, threads)
        results.append(result)
        print(json.dumps({k: v for k, v in result.items() if k not in ("answers", "warm_up")}, ensure_ascii=False))
        out.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
