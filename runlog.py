"""Run traces (Day 8): one JSON line per step of an Optimize run, saved as runs/<id>/trace.jsonl."""

import json
import os
import time
import uuid

import providers
import versions

RUNS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "runs")


def optimize_events(code, r, replay_dir=""):
    """Turn optimize()'s result into events: versions, input, review, each sampled rewrite, each round, the decision."""
    model = r["review"]["model"] if r["review"] is not None else providers.OLLAMA_MODEL
    events = [{"step": "versions", **versions.collect(model, replay_dir)}, {"step": "input", "code": code}]
    if r["review"] is not None:
        rv = r["review"]
        events.append({"step": "review", "model": rv["model"], "attempts": rv["attempts"],
                       "status": rv["review"]["status"],
                       "findings": [{"pattern_id": f["pattern_id"], "line": f["line"], "source": f.get("source", "model")}
                                    for f in rv["review"]["findings"]],
                       "dropped": [{"pattern_id": f["pattern_id"], "line": f["line"], "why": f["dropped_because"]}
                                   for f in rv["dropped"]]})
    for n, x in enumerate(r.get("samples", []), start=1):
        events.append({"step": "sample", "sample": n, "verdict": x["check"]["verdict"],
                       "speedup": x["check"].get("speedup"), "message": x["check"]["message"], "rewrite": x["rewrite"]})
    for n, rnd in enumerate(r["rounds"], start=1):
        events.append({"step": "check", "round": n, "note": rnd["note"], "verdict": rnd["check"]["verdict"],
                       "speedup": rnd["check"].get("speedup"), "message": rnd["check"]["message"],
                       "failure": rnd["failure"], "rewrite": rnd["rewrite"]})
    events.append({"step": "decision", "decision": r["decision"], "reason": r["reason"],
                   "seconds": round(r["seconds"], 2), "tokens_in": r["tokens_in"], "tokens_out": r["tokens_out"]})
    return events


def write_trace(events, runs_dir=None):
    """Write events as JSON lines to <runs_dir>/<new id>/trace.jsonl; return the path, or "" if it couldn't be written."""
    run_id = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]  # sortable by time, unique within a second
    path = os.path.join(runs_dir or RUNS_DIR, run_id, "trace.jsonl")
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            for event in events:
                f.write(json.dumps(event, default=str) + "\n")
    except OSError:
        return ""  # a trace is a record, not the result: failing to save it must not fail the run
    return path
