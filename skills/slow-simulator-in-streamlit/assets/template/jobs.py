"""A session's jobs, one after another, in a background thread. Nothing here calls Streamlit."""

import threading

from worker import JobError, Worker


class Batch:
    def __init__(self, worker: Worker, jobs: list[dict]) -> None:
        self.jobs = jobs
        self.done = 0  # failed ones included
        self.failures: list[tuple[dict, str, bool]] = []  # job, message, whether trying again may help
        self.cancelled = False
        self.queued = True  # waiting for another session's job
        self._worker = worker
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        for job in self.jobs:
            if self.cancelled:
                return
            self.queued = True
            try:
                self._worker.simulate(job, on_start=self._begin)
            except JobError as failure:
                self.failures.append((job, str(failure), failure.retry))
            except Exception:  # a bug here must show as a failure, not end the thread in silence
                self.failures.append((job, "Something went wrong. Try again.", True))
                raise
            finally:
                self.done += 1

    def _begin(self) -> None:
        self.queued = False

    @property
    def running(self) -> bool:
        return self._thread.is_alive()

    def cancel(self) -> None:
        """Start no further job. The one under way finishes, because restarting the engine costs more."""
        self.cancelled = True

    def wait(self, timeout: float | None = None) -> None:
        """For tests."""
        self._thread.join(timeout)
