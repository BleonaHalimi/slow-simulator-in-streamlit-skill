"""The engine process. Replace `run` and `warm_up` with your own; keep `serve`.

Started by `worker.py` as `python engine.py`. Reads one JSON request per line, and answers with one marked line.
"""

import json
import os
import sys
import threading
import time
import traceback
from pathlib import Path

import numpy as np

MARK = "@engine "  # separates answers from anything the engine prints itself


class CannotRun(ValueError):
    """The job cannot be done as asked. The message is shown to the user, and the job is not retried."""


def run(job: dict) -> dict[str, np.ndarray]:
    """A stand-in for a slow simulation: rings on a grid."""
    if job["frequency"] <= 0:
        raise CannotRun("The frequency must be above 0.")
    size = job["size"]
    if not 2 <= size <= 1000:  # checked here as well as in the page, to protect the memory everyone shares
        raise CannotRun("The size must be between 2 and 1000.")
    time.sleep(size / 100)
    y, x = np.mgrid[-1 : 1 : size * 1j, -1 : 1 : size * 1j]
    return {"image": np.cos(job["frequency"] * np.hypot(x, y))}


def warm_up() -> None:
    """Tiny jobs of every kind, so that everything is loaded and compiled before anyone waits."""
    run({"frequency": 1.0, "size": 4})


def save(arrays: dict[str, np.ndarray], target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f"{target.stem}.{os.getpid()}.{threading.get_ident()}.part")
    with partial.open("wb") as file:
        np.savez_compressed(file, **arrays)
    partial.replace(target)  # readers see the whole file or none


def serve() -> None:
    if os.environ.get("ENGINE_WARM_UP", "1") != "0":
        try:
            warm_up()
        except Exception:  # a failed warm-up only costs time; the first job reports the problem
            traceback.print_exc()
    for line in sys.stdin:
        error = None
        try:
            request = json.loads(line)
            save(run(request["job"]), Path(request["target"]))
        except CannotRun as exc:
            error = str(exc)
        except Exception:  # must not end the process; the details go to the log through stderr
            traceback.print_exc()
            error = "The simulation failed. Change a setting, or try again."
        print("\n" + MARK + json.dumps({"error": error}), flush=True)


if __name__ == "__main__":
    serve()
