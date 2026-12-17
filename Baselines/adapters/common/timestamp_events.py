"""Append raw timestamp events for later, separately defined time accounting."""

from __future__ import print_function

import json
import inspect
import os
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path


_APPEND_LOCK = threading.Lock()


def emit(run_dir, phase, edge, span_id, **labels):
    """Write timestamps only; no duration or derived metric is stored here."""
    row = {
        "schema_version": 1,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
        "monotonic_ns": time.perf_counter_ns(),
        "process_id": os.getpid(),
        "phase": phase,
        "edge": edge,
        "span_id": span_id,
    }
    row.update(labels)
    path = Path(run_dir) / "timing_events.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with _APPEND_LOCK:
        with path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def _snapshot():
    return (datetime.now(timezone.utc).isoformat(timespec="microseconds"),
            time.perf_counter_ns())


def _emit_snapshot(run_dir, phase, edge, span_id, snapshot):
    row = {
        "schema_version": 1,
        "timestamp_utc": snapshot[0],
        "monotonic_ns": snapshot[1],
        "process_id": os.getpid(),
        "phase": phase,
        "edge": edge,
        "span_id": span_id,
    }
    path = Path(run_dir) / "timing_events.jsonl"
    with _APPEND_LOCK:
        with path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")


@contextmanager
def span(run_dir, phase, **labels):
    span_id = uuid.uuid4().hex
    emit(run_dir, phase, "begin", span_id, **labels)
    try:
        yield span_id
    finally:
        emit(run_dir, phase, "end", span_id, **labels)


def timed_run_phase(phase, run_dir_position=0, dir_keyword="run_dir",
                    label_positions=None, create_run_dir=False):
    """Wrap a function whose run_dir is a positional or keyword argument."""
    def decorate(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            run_dir = kwargs.get(dir_keyword)
            if run_dir is None:
                run_dir = args[run_dir_position]
            if not create_run_dir and not Path(run_dir).is_dir():
                return function(*args, **kwargs)
            labels = {}
            for name, position in (label_positions or {}).items():
                if name in kwargs:
                    labels[name] = kwargs[name]
                elif len(args) > position:
                    labels[name] = args[position]
            with span(run_dir, phase, **labels):
                return function(*args, **kwargs)
        return wrapped
    return decorate


def timed_method_phase(phase):
    """Wrap a method on an object with a run_dir attribute."""
    def decorate(function):
        @wraps(function)
        def wrapped(self, *args, **kwargs):
            with span(self.run_dir, phase):
                return function(self, *args, **kwargs)
        return wrapped
    return decorate


def timed_preparation(function):
    """Log preparation after it creates run_dir; preserve the true start time."""
    @wraps(function)
    def wrapped(*args, **kwargs):
        run_dir = kwargs.get("run_dir")
        if run_dir is None:
            run_dir = args[1]
        existed_before = Path(run_dir).exists()
        span_id = uuid.uuid4().hex
        started = _snapshot()
        try:
            return function(*args, **kwargs)
        finally:
            finished = _snapshot()
            if not existed_before and Path(run_dir).is_dir():
                _emit_snapshot(run_dir, "preparation", "begin", span_id, started)
                _emit_snapshot(run_dir, "preparation", "end", span_id, finished)
    return wrapped


def timed_batch_phase(phase="batch"):
    """Capture a batch from entry, then append true timestamps after creation."""
    def decorate(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            bound = inspect.signature(function).bind_partial(*args, **kwargs)
            requested_dir = bound.arguments.get("batch_dir")
            existed_before = bool(requested_dir and Path(requested_dir).exists())
            span_id = uuid.uuid4().hex
            started = _snapshot()
            result = None
            try:
                result = function(*args, **kwargs)
                return result
            finally:
                finished = _snapshot()
                output_dir = result.get("batch_dir") if isinstance(result, dict) else requested_dir
                if output_dir and Path(output_dir).is_dir() and not (result is None and existed_before):
                    _emit_snapshot(output_dir, phase, "begin", span_id, started)
                    _emit_snapshot(output_dir, phase, "end", span_id, finished)
        return wrapped
    return decorate
