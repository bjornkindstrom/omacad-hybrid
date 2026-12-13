"""OpenCascade fillet/chamfer in a helper process, so a crash inside OpenCascade cannot take Omacad down.

BRepFilletAPI segfaults on some inputs instead of failing (crash 2026-12-13: a 50x50x25 box shelled 2 mm with the top
open, fillet on an outer rim edge with r = 2 mm = the wall). A segfault cannot be caught in Python, so the B-rep
fillet and chamfer run in one long-lived worker process (started once, ~1 s, warmed up with the rest of B-rep). If the
worker dies, the call raises `OcctCrashed` (a RuntimeError, so FilletFeature falls back to the mesh tools as for any
other OpenCascade failure) and a fresh worker is started for the next call.

Shapes travel as BinTools bytes; edges as their index in `rounding.edges` order, which a BinTools round trip keeps.
OMACAD_BREP_INPROCESS=1 runs everything in this process (the old way, for debugging with gdb)."""
from __future__ import annotations

import io
import multiprocessing
import os
import threading
from typing import Optional, Sequence

from omacad import applog

TIMEOUT = 120.0          # seconds one fillet may take before the worker is killed and the call fails
START_TIMEOUT = 60.0     # seconds the helper may take to start and import OpenCascade
_lock = threading.RLock()
_proc = None
_conn = None


class OcctCrashed(RuntimeError):
    """The helper process died (OpenCascade crashed) or hung on this input."""


class _NoHelper(Exception):
    """The helper process could not be started at all (then everything runs in this process, as before)."""


_no_helper = ""       # why the helper could not start; set once, then in-process from then on


def in_process() -> bool:
    return bool(_no_helper) or os.environ.get("OMACAD_BREP_INPROCESS", "").strip() not in ("", "0")


# ---- shape <-> bytes ------------------------------------------------------------------------------------------------

def shape_to_bytes(shape) -> bytes:
    from OCP.BinTools import BinTools
    buf = io.BytesIO()
    BinTools.Write_s(shape, buf)
    return buf.getvalue()


def shape_from_bytes(data: bytes):
    from OCP.BinTools import BinTools
    from OCP.TopoDS import TopoDS_Shape
    shape = TopoDS_Shape()
    BinTools.Read_s(shape, io.BytesIO(data))
    return shape


def edge_indices(shape, items: Sequence) -> list:
    """[(edge, size)] -> [(index in rounding.edges(shape), size)]; that order survives a BinTools round trip."""
    from omacad.model.brep import rounding
    all_edges = rounding.edges(shape)
    out = []
    for e, z in items:
        i = next((k for k, o in enumerate(all_edges) if o.IsSame(e)), -1)
        if i < 0:
            raise ValueError("edge is not on the B-rep shape")
        out.append((i, float(z)))
    return out


def _edges_back(shape, indexed) -> list:
    from omacad.model.brep import rounding
    all_edges = rounding.edges(shape)
    return [(all_edges[i], z) for i, z in indexed]


# ---- the worker -----------------------------------------------------------------------------------------------------

def _run_job(job: dict):
    """One fillet/chamfer from plain data; used in the worker (and in process with OMACAD_BREP_INPROCESS)."""
    from omacad.model.brep import rounding
    shape = shape_from_bytes(job["shape"])
    items = _edges_back(shape, job["items"])
    if job["op"] == "fillet":
        result = rounding.fillet_here(shape, items)
    else:
        result = rounding.chamfer_here(shape, items, job.get("ratio"), job.get("flip", False))
    return shape_to_bytes(result)


def _serve(conn) -> None:
    """Worker main loop: a job dict in, ("ok", bytes) or ("error", type name, message) out, until None or EOF."""
    while True:
        try:
            job = conn.recv()
        except (EOFError, OSError):
            return
        if job is None:
            return
        if job == "ping":
            try:
                import OCP.BRepFilletAPI  # noqa: F401  (load OpenCascade now, not on the first fillet)
            except Exception:
                pass                       # the real job reports it
            conn.send(("ok", b""))
            continue
        try:
            conn.send(("ok", _run_job(job)))
        except Exception as exc:
            conn.send(("error", type(exc).__name__, str(exc)))


def _start():
    global _proc, _conn
    ctx = multiprocessing.get_context("spawn")       # fork would copy Qt/GL threads; spawn is the only way on Windows
    parent, child = ctx.Pipe()
    proc = ctx.Process(target=_serve, args=(child,), name="omacad-occt", daemon=True)
    proc.start()
    child.close()
    _proc, _conn = proc, parent
    parent.send("ping")             # handshake: a helper that cannot even start (frozen build, ...) is not a crash
    if not parent.poll(START_TIMEOUT):
        raise TimeoutError(f"no answer within {START_TIMEOUT:.0f} s")
    parent.recv()


def _stop() -> None:
    global _proc, _conn
    proc, conn = _proc, _conn
    _proc = _conn = None
    if conn is not None:
        try:
            conn.close()
        except OSError:
            pass
    if proc is not None and proc.is_alive():
        proc.kill()
        proc.join(5)


def _ensure() -> None:
    if _proc is None or not _proc.is_alive():
        _stop()
        try:
            _start()
        except Exception as exc:
            _stop()
            raise _NoHelper(f"{type(exc).__name__}: {exc}") from exc


def _ask(job, timeout: float):
    """Send `job` to the worker and wait for its answer; OcctCrashed when it dies or hangs."""
    with _lock:
        _ensure()
        try:
            _conn.send(job)
            if not _conn.poll(timeout):
                _stop()
                raise OcctCrashed(f"OpenCascade did not finish within {timeout:.0f} s")
            return _conn.recv()
        except (EOFError, OSError, BrokenPipeError):
            code = _proc.exitcode if _proc is not None else None
            if _proc is not None:
                _proc.join(2)
                code = _proc.exitcode
            _stop()
            raise OcctCrashed(f"OpenCascade crashed (helper exit code {code})") from None


def _give_up(why: str) -> None:
    global _no_helper
    _no_helper = why or "unknown"
    applog.log("WARNING", f"B-rep helper process unavailable ({_no_helper}); fillet/chamfer run in the app process")


def warm_up() -> None:
    """Start the worker and let it import OpenCascade, so the first fillet preview does not wait for it."""
    if in_process():
        return
    try:
        _ask("ping", START_TIMEOUT)
    except _NoHelper as exc:
        _give_up(str(exc))
    except Exception as exc:
        applog.log("WARNING", f"B-rep helper process failed to answer: {type(exc).__name__}: {exc}")


def shutdown() -> None:
    with _lock:
        if _conn is not None:
            try:
                _conn.send(None)
            except OSError:
                pass
        _stop()


def run(op: str, shape, items: Sequence, ratio: Optional[float] = None, flip: bool = False):
    """Fillet ("fillet") or chamfer ("chamfer") `items` = [(edge of `shape`, size)] in the worker; the new shape."""
    job = {"op": op, "shape": shape_to_bytes(shape), "items": edge_indices(shape, items), "ratio": ratio,
           "flip": bool(flip)}
    if not in_process():
        try:
            answer = _ask(job, TIMEOUT)
        except _NoHelper as exc:
            _give_up(str(exc))
    if in_process():
        return shape_from_bytes(_run_job(job))
    if answer[0] == "ok":
        return shape_from_bytes(answer[1])
    _, kind, message = answer
    raise (ValueError if kind == "ValueError" else RuntimeError)(message)
