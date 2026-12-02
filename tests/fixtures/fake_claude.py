#!/usr/bin/env python3
"""A fake `claude -p` for the minimal agent step's plumbing tests (workflow v10, no usage).

`talk_metadata.py agent --claude <this file>` runs it exactly as it runs claude: the same
flags, the message on stdin, the cwd <work>/sessions. It answers in claude's stream-json
shapes (recorded from claude 2.1.332: init, rate_limit_event, assistant, user, result;
the usage-limit refusal as the CLI's SDK schema describes it: an assistant message with
error "rate_limit", api_error "usage_limit_reached" and api_error_params.rate_limit_info).

What it does for each talk comes from <work>/fake_claude.json:
  usage_until      epoch: every call before it is refused by the five-hour limit, resetting then
  usage_ids        only these talks hit usage_until (default: every talk)
  outage_ids       these calls fail with "API Error: Connection error." ...
  outage_until     ... until this epoch (default: always)
  overloaded_ids   these calls fail with a 529 overloaded error
  timeout_ids      these calls never end (the agent step's timeout stops them)
  nofit_ids        these calls end with error_max_structured_output_retries
  noresult_ids     these calls end with a success that has no structured output
  bad_ids          these talks' first tries answer search_terms ["faith"] (fails validate)
  delays           {"<id>": seconds} before answering
The answer is <work>/fake/<id>.json (testwork), checked against --json-schema's required
and allowed keys. Every call is logged to <work>/fake_calls.jsonl.
"""
import json
import re
import sys
import time
import uuid
from pathlib import Path

SESSION = str(uuid.uuid4())


def emit(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def window(util, resets, status="allowed"):
    return {"utilization": util, "resetsAt": int(resets), "status": status}


def rate_info(now, until=None):
    if until:
        return {"status": "rejected", "resetsAt": int(until), "rateLimitType": "five_hour", "utilization": 1.0,
                "overageStatus": "rejected", "overageDisabledReason": "org_level_disabled", "isUsingOverage": False,
                "unifiedWindows": {"five_hour": window(1.0, until, "rejected"), "seven_day": window(0.5, now + 400000)},
                "overageEnabled": False}
    return {"status": "allowed", "resetsAt": int(now + 400000), "rateLimitType": "seven_day", "utilization": 0.5,
            "isUsingOverage": False, "unifiedWindows": {"five_hour": window(0.3, now + 9000),
                                                        "seven_day": window(0.5, now + 400000)},
            "overageEnabled": False}


def usage(out=40):
    return {"input_tokens": 2, "cache_creation_input_tokens": 9000, "cache_read_input_tokens": 4500,
            "output_tokens": out, "output_tokens_details": {"thinking_tokens": out // 2},
            "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 9000}}


def result(subtype="success", is_error=False, text="", structured=None, errors=None):
    r = {"type": "result", "subtype": subtype, "is_error": is_error, "duration_ms": 1200, "duration_api_ms": 1100,
         "num_turns": 2, "result": text, "stop_reason": "tool_use" if structured else "end_turn", "session_id": SESSION,
         "total_cost_usd": 0.0019, "usage": usage(), "terminal_reason": "completed", "uuid": str(uuid.uuid4())}
    if structured is not None:
        r["structured_output"] = structured
    if errors:
        r["errors"] = errors
    return r


def api_error(text, error, api=None, params=None):
    m = {"type": "assistant", "message": {"model": "claude-haiku-5-5", "id": f"msg_{uuid.uuid4().hex[:20]}",
                                          "type": "message", "role": "assistant",
                                          "content": [{"type": "text", "text": text}], "usage": usage(0)},
         "parent_tool_use_id": None, "session_id": SESSION, "uuid": str(uuid.uuid4()), "error": error,
         "is_api_error_message": True}
    if api:
        m["api_error"] = api
    if params:
        m["api_error_params"] = params
    return m


def fits(answer, schema):
    keys, allowed = set(answer), set(schema.get("properties") or {})
    missing = [k for k in schema.get("required") or [] if k not in keys]
    extra = sorted(keys - allowed) if schema.get("additionalProperties") is False else []
    return not missing and not extra, missing, extra


def main():
    args = sys.argv[1:]
    schema = json.loads(args[args.index("--json-schema") + 1])
    message = sys.stdin.read()
    work = Path.cwd().parent
    plan = json.loads((work / "fake_claude.json").read_text()) if (work / "fake_claude.json").exists() else {}
    tid = int(re.search(r"Your talk: talk_id (\d+)", message)[1])
    retry = "This is a retry." in message
    now = time.time()
    behaviour = "answer"
    emit({"type": "system", "subtype": "init", "cwd": str(Path.cwd()), "session_id": SESSION, "tools": ["StructuredOutput"],
          "mcp_servers": [], "model": "claude-haiku-5-5", "permissionMode": "default", "slash_commands": [],
          "apiKeySource": "none", "claude_code_version": "fake", "uuid": str(uuid.uuid4())})
    in_ids = lambda key: tid in (plan.get(key) or [])
    usage_until = plan.get("usage_until")
    if usage_until and now < usage_until and (plan.get("usage_ids") is None or in_ids("usage_ids")):
        behaviour = "usage"
        info = rate_info(now, usage_until)
        emit({"type": "rate_limit_event", "rate_limit_info": info, "uuid": str(uuid.uuid4()), "session_id": SESSION})
        text = "You've hit your session limit · resets 4:30pm (America/Denver)"
        emit(api_error(text, "rate_limit", "usage_limit_reached", {"rate_limit_info": info}))
        emit(result(is_error=True, text=text))
        code = 1
    else:
        emit({"type": "rate_limit_event", "rate_limit_info": rate_info(now), "uuid": str(uuid.uuid4()),
              "session_id": SESSION})
        code = 0
        if in_ids("timeout_ids"):
            behaviour = "timeout"
            log(work, tid, retry, behaviour)
            while True:
                time.sleep(3600)
        elif in_ids("outage_ids") and now < (plan.get("outage_until") or float("inf")):
            behaviour = "outage"
            emit(api_error("API Error: Connection error.", "unknown"))
            emit(result(is_error=True, text="API Error: Connection error."))
            code = 1
        elif in_ids("overloaded_ids"):
            behaviour = "overloaded"
            text = 'API Error: 529 {"type":"error","error":{"type":"overloaded_error","message":"Overloaded"}}'
            emit(api_error(text, "overloaded"))
            emit(result(is_error=True, text=text))
            code = 1
        elif in_ids("nofit_ids"):
            behaviour = "nofit"
            emit(result("error_max_structured_output_retries", True,
                        errors=["Failed to provide valid structured output after maximum retries"]))
            code = 1
        elif in_ids("noresult_ids"):
            behaviour = "noresult"
            emit(result(text="I could not finish."))
        else:
            time.sleep(float((plan.get("delays") or {}).get(str(tid), 0)))
            answer = json.loads((work / "fake" / f"{tid}.json").read_text())
            if in_ids("bad_ids") and not retry:
                behaviour = "bad"
                answer = dict(answer, search_terms=["faith"])
            ok, missing, extra = fits(answer, schema)
            if not ok:
                behaviour = f"nofit (missing {missing}, extra {extra})"
                emit(result("error_max_structured_output_retries", True,
                            errors=[f"schema: missing {missing}, not allowed {extra}"]))
                code = 1
            else:
                mid = f"msg_{uuid.uuid4().hex[:20]}"
                tool = f"toolu_{uuid.uuid4().hex[:20]}"
                emit({"type": "assistant", "message": {"model": "claude-haiku-5-5", "id": mid, "type": "message",
                                                       "role": "assistant", "content": [
                    {"type": "tool_use", "id": tool, "name": "StructuredOutput", "input": answer}],
                    "usage": usage()}, "parent_tool_use_id": None, "session_id": SESSION, "uuid": str(uuid.uuid4())})
                emit({"type": "user", "message": {"role": "user", "content": [
                    {"tool_use_id": tool, "type": "tool_result", "content": "Structured output provided successfully"}]},
                    "parent_tool_use_id": None, "session_id": SESSION, "uuid": str(uuid.uuid4())})
                emit(result(text=json.dumps(answer), structured=answer))
    log(work, tid, retry, behaviour)
    return code


def log(work, tid, retry, behaviour):
    with open(work / "fake_calls.jsonl", "a") as f:
        f.write(json.dumps({"t": time.time(), "talk_id": tid, "retry": retry, "behaviour": behaviour}) + "\n")


if __name__ == "__main__":
    sys.exit(main())
