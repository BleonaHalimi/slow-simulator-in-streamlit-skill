"""Keeps one engine process open and gives it one job at a time. Safe to share between threads and sessions."""

import json
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from cache import Cache

MARK = "@engine "  # the same as in engine.py


class JobError(RuntimeError):
    """`retry` is True when the process failed rather than the job, so that trying again may help."""

    def __init__(self, message: str, retry: bool = False) -> None:
        super().__init__(message)
        self.retry = retry


class Worker:
    def __init__(
        self,
        engine: Path,
        extra: Sequence[Path] = (),
        packages: Sequence[str] = (),
        output: Path = Path("output"),
        timeout: float = 1800,
    ) -> None:
        """Edits to the engine file and the modules beside it are noticed. `extra` lists data files, and `packages`
        installed packages, that can change a result as well."""
        self._engine = Path(engine).resolve()
        self._cache = Cache(Path(output) / "results", engine, extra, packages)
        self._logs = Path(output).resolve() / "logs"
        self._timeout = timeout
        self._lock = threading.Lock()
        self._process: subprocess.Popen | None = None
        self._code: list[str] = []  # the code the process started with
        self._log = None

    def find(self, job: dict) -> Path | None:
        """The result for this job made with today's code, or None. Never waits."""
        path = self._cache.path(job)
        return path if path.exists() else None

    def start(self) -> None:
        """Start the process if needed. Every page run calls this, so it never waits for a job under way."""
        if self._lock.acquire(blocking=False):
            try:
                self._start()
            finally:
                self._lock.release()

    def simulate(self, job: dict, on_start: Callable[[], None] | None = None) -> Path:
        """Run the job, or return its earlier result. `on_start` is called when its turn comes."""
        with self._lock:
            if on_start:
                on_start()
            for attempt in (1, 2):
                self._start()
                # The name comes from the code this process runs, and is not worked out again afterwards.
                path = self._cache.path(job, self._code)
                if path.exists():
                    return path
                try:
                    self._ask({"job": job, "target": str(path)})
                    if not path.exists():
                        raise JobError("The simulation finished without saving a result.", retry=True)
                    return path
                except JobError as failure:
                    if not failure.retry:
                        raise
                    self._keep_log(job, failure)
                    self._stop()
                    if attempt == 2:
                        raise
        raise AssertionError("unreachable")

    def close(self) -> None:
        with self._lock:
            self._stop()

    def _start(self) -> None:
        code = self._cache.code_now()
        if self._process and (self._process.poll() is not None or self._code != code):
            self._stop()  # it ended, or it runs old code
        if self._process is None:
            self._logs.mkdir(parents=True, exist_ok=True)
            self._log = (self._logs / "worker.log").open("a", encoding="utf8")
            self._code = code
            self._process = subprocess.Popen(
                [sys.executable, "-u", str(self._engine)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=self._log,  # a file, because an unread pipe fills up and blocks the engine
                text=True,
                encoding="utf8",
                errors="replace",
            )

    def _ask(self, request: dict) -> None:
        process = self._process
        assert process and process.stdin and process.stdout
        timed_out = threading.Event()

        def give_up() -> None:
            timed_out.set()
            process.kill()

        timer = threading.Timer(self._timeout, give_up)
        timer.start()
        try:
            process.stdin.write(json.dumps(request) + "\n")
            process.stdin.flush()
            for line in process.stdout:
                if line.startswith(MARK):
                    if error := json.loads(line[len(MARK) :])["error"]:
                        raise JobError(error)
                    return
                if line.strip() and self._log:
                    self._log.write(line)
                    self._log.flush()
        except OSError as exc:
            raise JobError("The simulation stopped unexpectedly.", retry=True) from exc
        finally:
            timer.cancel()
        if timed_out.is_set():
            raise JobError(f"The simulation took longer than {self._timeout:g} s and was stopped.")
        raise JobError(f"The simulation stopped before finishing (exit code {process.wait()}).", retry=True)

    def _keep_log(self, job: dict, failure: JobError) -> None:
        """The job, the error and the engine's last lines, for whoever runs the app."""
        try:
            recent = (self._logs / "worker.log").read_text(encoding="utf8", errors="replace").splitlines()[-300:]
            name = f"failed-{time.strftime('%Y%m%d-%H%M%S')}-{time.perf_counter_ns()}.log"
            (self._logs / name).write_text("\n".join([str(failure), json.dumps(job), "", *recent]), encoding="utf8")
        except OSError:
            pass  # a log that cannot be written must not hide the failure itself

    def _stop(self) -> None:
        process, self._process = self._process, None
        if process is None:
            return
        assert process.stdin and process.stdout
        try:
            process.stdin.close()  # the engine leaves its loop at the end of its input
        except OSError:
            pass
        try:
            process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        process.stdout.close()
        if self._log:
            self._log.close()
            self._log = None
