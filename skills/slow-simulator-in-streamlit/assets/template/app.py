"""Run with: streamlit run app.py"""

import atexit
from pathlib import Path

import numpy as np
import streamlit as st
from jobs import Batch
from worker import Worker

HERE = Path(__file__).parent
DATA: list[Path] = []  # data files that can change a result; edits to the code are noticed by themselves
PACKAGES = ["numpy"]  # every package that can change a result
PREVIEW, FULL = 60, 400


@st.cache_resource
def get_worker() -> Worker:
    worker = Worker(HERE / "engine.py", DATA, PACKAGES, HERE / "output")
    atexit.register(worker.close)
    return worker


worker = get_worker()
worker.start()  # returns at once; the engine warms up while the user reads the page

st.title("Rings")
frequency = st.slider("Frequency", 0.0, 40.0, 10.0, key="frequency")
jobs = [{"frequency": frequency, "size": size} for size in (PREVIEW, FULL)]
batch: Batch | None = st.session_state.get("batch")
busy = batch is not None and batch.running

if st.button("Simulate", key="simulate", type="primary", disabled=busy):
    st.session_state["batch"] = Batch(worker, [j for j in jobs if worker.find(j) is None])
    st.rerun()


@st.fragment(run_every=1)
def progress(batch: Batch, drawn: int) -> None:
    if not batch.running or batch.done > drawn:
        st.rerun()  # the whole page, which was drawn before this result was ready
    st.progress(batch.done / max(len(batch.jobs), 1), "Waiting for another session" if batch.queued else "Simulating")
    if st.button("Cancel", key="cancel", disabled=batch.cancelled):
        batch.cancel()


if batch is not None and busy:
    progress(batch, batch.done)
elif batch is not None and batch.failures:
    for message in dict.fromkeys(message for _, message, _ in batch.failures):
        st.error(message)
    again = [job for job, _, retry in batch.failures if retry]
    if again and st.button("Try again", key="again"):
        st.session_state["batch"] = Batch(worker, again)
        st.rerun()

# The best result for these inputs. Or else the last batch's, because the user may have moved the slider before it came,
# and would otherwise never see it. Or else the last one shown.
for job in [*reversed(jobs), *reversed(batch.jobs if batch is not None else [])]:
    if path := worker.find(job):
        st.session_state["shown"] = {"path": str(path), **job}
        break
if shown := st.session_state.get("shown"):
    if shown["frequency"] != frequency:
        st.badge("Out of date", color="orange")
    elif shown["size"] == PREVIEW:
        st.badge("Preview", color="blue")
    with np.load(shown["path"]) as data:
        st.image((data["image"] + 1) / 2, width=400, caption=f"Simulated at frequency {shown['frequency']:g}")
else:
    st.caption("Press Simulate to see the image.")
