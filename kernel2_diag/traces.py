"""K2 traces: llm_traces append helper (ARCH §7.6)."""
from __future__ import annotations
import sqlite3
import uuid

def write_trace(db_path: str, audit_id: str, slot: str, prompt_version: str,
                model: str, temp: float, input_refs: str, output_json: str,
                verifier_result: str) -> str:
    trace_id = "TR-" + uuid.uuid4().hex[:8].upper()
    con = sqlite3.connect(str(db_path))
    try:
        con.execute("INSERT INTO llm_traces(trace_id,audit_id,slot,prompt_version,model,temp,input_refs,output_json,verifier_result)"
                    " VALUES(?,?,?,?,?,?,?,?,?)",
                    (trace_id, audit_id, slot, prompt_version, model, temp,
                     input_refs, output_json, verifier_result))
        con.commit()
        return trace_id
    finally:
        con.close()
