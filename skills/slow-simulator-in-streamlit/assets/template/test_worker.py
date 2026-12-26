"""Run in this folder with: pytest test_worker.py"""

import shutil
import threading
import time
from pathlib import Path

import numpy as np
import pytest
from cache import Cache, local_sources, save
from jobs import Batch
from worker import JobError, Worker

HERE = Path(__file__).parent

# An engine whose behaviour each job chooses. `flag` lets a job behave differently the second time.
ENGINE = """
import json, os, sys, time
from pathlib import Path
VERSION = "one"
for line in sys.stdin:
    request = json.loads(line)
    job, target, error = request["job"], Path(request["target"]), None
    print("chatter without a newline", end="")
    sys.stderr.write("x" * job.get("stderr", 0))
    sys.stderr.flush()
    time.sleep(job.get("sleep", 0))
    if job.get("do") == "crash" or (job.get("do") == "crash once" and not Path(job["flag"]).exists()):
        if "flag" in job:
            Path(job["flag"]).touch()
        os._exit(3)
    if job.get("do") == "refuse":
        error = "Not possible."
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(VERSION)
    print("\\n@engine " + json.dumps({"error": error}), flush=True)
"""


@pytest.fixture
def worker(tmp_path):
    engine = tmp_path / "engine.py"
    engine.write_text(ENGINE)
    made = Worker(engine, output=tmp_path / "output", timeout=20)
    yield made
    made.close()


def logs(tmp_path):
    return list((tmp_path / "output" / "logs").glob("failed-*.log"))


def test_result_is_saved_and_found(worker):
    assert worker.find({"n": 1}) is None
    path = worker.simulate({"n": 1})
    assert worker.find({"n": 1}) == path and worker.find({"n": 2}) is None


def test_crash_is_retried_once_in_a_new_process(worker, tmp_path):
    assert worker.simulate({"do": "crash once", "flag": str(tmp_path / "flag")}).exists()
    assert len(logs(tmp_path)) == 1


def test_crash_twice_is_reported_and_the_next_job_runs(worker, tmp_path):
    with pytest.raises(JobError, match="exit code 3") as failure:
        worker.simulate({"do": "crash"})
    assert failure.value.retry and len(logs(tmp_path)) == 2
    assert worker.simulate({"n": 1}).exists()


def test_refused_job_is_not_retried(worker, tmp_path):
    with pytest.raises(JobError, match="Not possible") as failure:
        worker.simulate({"do": "refuse"})
    assert not failure.value.retry and not logs(tmp_path)


def test_edited_code_replaces_the_process_and_the_result(worker, tmp_path):
    old = worker.simulate({"n": 1})
    (tmp_path / "engine.py").write_text(ENGINE.replace('"one"', '"two"'))
    assert worker.find({"n": 1}) is None
    new = worker.simulate({"n": 1})
    assert (old.read_text(), new.read_text()) == ("one", "two")


def test_code_edited_during_a_job_does_not_lose_or_mislabel_it(worker, tmp_path):
    found = []
    thread = threading.Thread(target=lambda: found.append(worker.simulate({"sleep": 1.5})))
    worker.simulate({"n": 1})
    thread.start()
    time.sleep(0.5)
    (tmp_path / "engine.py").write_text(ENGINE.replace('"one"', '"two"'))
    thread.join()
    assert found[0].read_text() == "one"  # saved, under the old code's name
    assert worker.find({"sleep": 1.5}) is None  # and not passed off as the new code's


def test_start_and_find_never_wait(worker):
    batch = Batch(worker, [{"sleep": 2}])
    time.sleep(0.5)
    began = time.perf_counter()
    worker.start()
    worker.find({"n": 1})
    assert time.perf_counter() - began < 0.5 and batch.running
    batch.wait()


def test_a_lot_of_stderr_does_not_block(worker):
    assert worker.simulate({"stderr": 1_000_000}).exists()


def test_hung_job_is_stopped(worker):
    worker._timeout = 1
    with pytest.raises(JobError, match="longer than 1 s") as failure:
        worker.simulate({"sleep": 60})
    assert not failure.value.retry


def test_one_failure_does_not_stop_the_batch(worker):
    batch = Batch(worker, [{"do": "refuse"}, {"n": 1}])
    batch.wait(20)
    assert batch.done == 2 and len(batch.failures) == 1 and worker.find({"n": 1})


def test_cancel_keeps_the_job_under_way_and_starts_no_other(worker):
    batch = Batch(worker, [{"sleep": 1}, {"n": 2}])
    time.sleep(0.4)
    batch.cancel()
    batch.wait(20)
    assert worker.find({"sleep": 1}) and worker.find({"n": 2}) is None


def test_an_edit_of_any_imported_module_gives_new_results(tmp_path):
    (tmp_path / "engine.py").write_text("import numpy\nfrom physics import run\nfrom parts import coil\n")
    (tmp_path / "physics.py").write_text("from constants import GAIN\n")
    (tmp_path / "constants.py").write_text("GAIN = 1\n")
    (tmp_path / "unrelated.py").write_text("")
    (tmp_path / "parts").mkdir()
    (tmp_path / "parts/__init__.py").write_text("")
    (tmp_path / "parts/coil.py").write_text("from parts.wire import turns\nfrom .shield import can\n")
    (tmp_path / "parts/wire.py").write_text("")
    (tmp_path / "parts/shield.py").write_text("")
    names = {p.relative_to(tmp_path.resolve()).as_posix() for p in local_sources(tmp_path / "engine.py")}
    assert names == {
        "engine.py",
        "physics.py",
        "constants.py",
        "parts/__init__.py",
        "parts/coil.py",
        "parts/wire.py",
        "parts/shield.py",
    }
    cache = Cache(tmp_path / "results", tmp_path / "engine.py")
    before = cache.path({"a": 1, "b": 2})
    assert before == cache.path({"b": 2, "a": 1})
    (tmp_path / "constants.py").write_text("GAIN = 2\n")
    assert before != cache.path({"a": 1, "b": 2})


def test_many_writers_and_readers_of_one_result(tmp_path):
    path, wrong = tmp_path / "result.npz", []

    def work():
        try:
            for _ in range(15):
                save(path, x=np.arange(20000))
                with np.load(path) as data:
                    assert data["x"][-1] == 19999
        except Exception as exc:
            wrong.append(exc)

    threads = [threading.Thread(target=work) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not wrong and [p.name for p in tmp_path.iterdir()] == ["result.npz"]


def test_the_template_engine_and_page(tmp_path, monkeypatch):
    testing = pytest.importorskip("streamlit.testing.v1")
    real = Worker(HERE / "engine.py", output=tmp_path)
    try:
        with np.load(real.simulate({"frequency": 5.0, "size": 8})) as data:
            assert data["image"].shape == (8, 8)
        with pytest.raises(JobError, match="above 0"):
            real.simulate({"frequency": 0, "size": 8})
    finally:
        real.close()
    monkeypatch.setenv("ENGINE_WARM_UP", "0")
    for name in ("app.py", "engine.py", "cache.py"):
        shutil.copy(HERE / name, tmp_path / name)
    page = testing.AppTest.from_file(str(tmp_path / "app.py"), default_timeout=30).run()
    page.button(key="simulate").click().run()
    page.session_state["batch"].wait(30)
    page.run()
    assert not page.exception and page.session_state["shown"]["size"] == 400
    page.slider(key="frequency").set_value(20.0).run()
    assert not page.exception and page.session_state["shown"]["frequency"] == 10  # kept, and marked out of date
    page.slider(key="frequency").set_value(30.0).run()
    page.button(key="simulate").click().run()
    page.slider(key="frequency").set_value(35.0).run()  # moved before the result came
    page.session_state["batch"].wait(30)
    page.run()
    assert not page.exception and page.session_state["shown"]["frequency"] == 30  # not lost
    page.slider(key="frequency").set_value(0.0).run()
    page.button(key="simulate").click().run()
    page.session_state["batch"].wait(30)
    page.run()
    assert "above 0" in page.error[0].value and len(page.error) == 1
