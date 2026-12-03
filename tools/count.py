#!/usr/bin/env python3
"""Count your AI coding-agent tokens per month from the logs on this machine.

Reads, when present (nothing leaves your machine):
  claude-code  ~/.claude/projects/**/*.jsonl          ($CLAUDE_CONFIG_DIR)
  codex        ~/.codex/sessions/**/*.jsonl           ($CODEX_HOME)
  gemini-cli   ~/.gemini/tmp/*/chats/*.json
  agy          ~/.gemini/antigravity{-cli,}/brain/*/.system_generated/logs/**/*.jsonl
  opencode     ~/.local/share/opencode/opencode.db and storage/message/**/*.json

Every tool's numbers are mapped to the same four fields: fresh input,
output (reasoning included), cache writes and cache reads.

    python3 tools/count.py            # table of every month
    python3 tools/count.py --json     # same, as JSON
"""
import argparse
import datetime as dt
import json
import os
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

FIELDS = ("input_tokens", "output_tokens",
          "cache_creation_input_tokens", "cache_read_input_tokens")
SOURCES = ("claude-code", "codex", "gemini-cli", "agy", "opencode")


def _int(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 0


def _jsonl(path):
    try:
        with path.open(encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    yield json.loads(line)
                except ValueError:
                    continue
    except OSError:
        return


def _ms_to_iso(ms):
    return dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc).isoformat()


# Each reader yields (timestamp, model, input, output, cache_write, cache_read).

def claude_code(home):
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude") / "projects"
    seen = set()
    for path in base.rglob("*.jsonl"):
        for d in _jsonl(path):
            msg = d.get("message") if isinstance(d, dict) else None
            usage = msg.get("usage") if isinstance(msg, dict) else None
            if not isinstance(usage, dict):
                continue
            # One API message is logged once per content block: count it once.
            key = (msg.get("id"), d.get("requestId"))
            if key != (None, None):
                if key in seen:
                    continue
                seen.add(key)
            yield (d.get("timestamp") or "", msg.get("model"),
                   _int(usage.get("input_tokens")), _int(usage.get("output_tokens")),
                   _int(usage.get("cache_creation_input_tokens")), _int(usage.get("cache_read_input_tokens")))


def codex(home):
    base = Path(os.environ.get("CODEX_HOME") or home / ".codex")
    for sub in ("sessions", "archived_sessions"):
        for path in (base / sub).rglob("*.jsonl"):
            prev = {}
            model = None
            for d in _jsonl(path):
                if not isinstance(d, dict):
                    continue
                p = d.get("payload") if isinstance(d.get("payload"), dict) else {}
                if d.get("type") == "turn_context" and p.get("model"):
                    model = p["model"]
                if p.get("type") != "token_count" or not isinstance(p.get("info"), dict):
                    continue
                tot = p["info"].get("total_token_usage")
                if not isinstance(tot, dict):
                    continue
                # Codex repeats token_count events; count only growth of the running total.
                if _int(tot.get("total_tokens")) <= _int(prev.get("total_tokens")):
                    continue
                delta = {k: max(0, _int(tot.get(k)) - _int(prev.get(k)))
                         for k in ("input_tokens", "cached_input_tokens", "output_tokens")}
                prev = tot
                cached = min(delta["cached_input_tokens"], delta["input_tokens"])
                # OpenAI input_tokens includes the cached part; output includes reasoning.
                yield (d.get("timestamp") or "", model,
                       delta["input_tokens"] - cached, delta["output_tokens"], 0, cached)


def gemini_cli(home):
    seen = set()
    for path in (home / ".gemini" / "tmp").glob("*/chats/*.json"):
        try:
            chat = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            continue
        if not isinstance(chat, dict):
            continue
        sid = chat.get("sessionId") or str(path)
        for m in chat.get("messages") or []:
            t = m.get("tokens") if isinstance(m, dict) else None
            if not isinstance(t, dict):
                continue
            key = (sid, m.get("id"))
            if key in seen:
                continue
            seen.add(key)
            cached = min(_int(t.get("cached")), _int(t.get("input")))
            yield (m.get("timestamp") or "", m.get("model"),
                   _int(t.get("input")) - cached, _int(t.get("output")) + _int(t.get("thoughts")), 0, cached)


def agy(home):
    """Antigravity CLI (agy) and the Antigravity app."""
    seen = set()
    for app in ("antigravity-cli", "antigravity"):
        brain = home / ".gemini" / app / "brain"
        for path in brain.glob("*/.system_generated/logs/**/*.jsonl"):
            conversation = path.relative_to(brain).parts[0]
            for d in _jsonl(path):
                if not isinstance(d, dict) or "input_tokens" not in d:
                    continue
                # One step is logged in transcript, transcript_full and their chunks: count it once.
                key = (conversation, d.get("step_index"), d.get("created_at"))
                if key in seen:
                    continue
                seen.add(key)
                # input_tokens does not include the cached part.
                yield (d.get("created_at") or "", d.get("model"),
                       _int(d.get("input_tokens")), _int(d.get("output_tokens")),
                       0, _int(d.get("cache_read_tokens")))


def _opencode_row(data, created):
    if not isinstance(data, dict) or data.get("role") != "assistant":
        return None
    t = data.get("tokens")
    if not isinstance(t, dict):
        return None
    cache = t.get("cache") if isinstance(t.get("cache"), dict) else {}
    ms = (data.get("time") or {}).get("created") or created
    if not isinstance(ms, (int, float)):
        return None
    return (_ms_to_iso(ms), data.get("modelID"),
            _int(t.get("input")), _int(t.get("output")) + _int(t.get("reasoning")),
            _int(cache.get("write")), _int(cache.get("read")))


def opencode(home):
    base = Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share") / "opencode"
    seen = set()
    db = base / "opencode.db"
    if db.exists():
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            for mid, created, raw in con.execute("select id, time_created, data from message"):
                try:
                    row = _opencode_row(json.loads(raw), created)
                except ValueError:
                    continue
                if row:
                    seen.add(mid)
                    yield row
            con.close()
        except sqlite3.Error as e:
            print(f"opencode: could not read {db}: {e}", file=sys.stderr)
    for path in (base / "storage" / "message").glob("*/*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or data.get("id", path.stem) in seen:
            continue
        seen.add(data.get("id", path.stem))
        row = _opencode_row(data, None)
        if row:
            yield row


READERS = {"claude-code": claude_code, "codex": codex, "gemini-cli": gemini_cli,
           "agy": agy, "opencode": opencode}


def count(home=None):
    home = Path(home) if home else Path.home()
    months = defaultdict(lambda: {**{f: 0 for f in FIELDS}, "messages": 0,
                                  "models": set(), "sources": defaultdict(int)})
    for name, reader in READERS.items():
        for ts, model, inp, out, cw, cr in reader(home):
            if not isinstance(ts, str) or len(ts) < 7 or ts[4] != "-":
                continue
            m = months[ts[:7]]
            for f, v in zip(FIELDS, (inp, out, cw, cr)):
                m[f] += v
            m["messages"] += 1
            m["sources"][name] += inp + out + cw + cr
            if isinstance(model, str) and model and not model.startswith("<"):
                m["models"].add(model)
    result = {}
    for month in sorted(months):
        m = months[month]
        m["total_tokens"] = sum(m[f] for f in FIELDS)
        m["models"] = sorted(m["models"])
        m["sources"] = {k: v for k, v in sorted(m["sources"].items()) if v}
        result[month] = m
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--home", type=Path, default=Path.home(), help=argparse.SUPPRESS)
    a = ap.parse_args()
    data = count(a.home)
    if a.json:
        json.dump(data, sys.stdout, indent=2)
        print()
        return
    if not data:
        sys.exit("No usage found. Looked for Claude Code, Codex, Gemini CLI, Antigravity and OpenCode logs.")
    print(f"{'month':8} {'total':>16} {'output':>14} {'messages':>9}  sources")
    for month, m in data.items():
        src = ", ".join(m["sources"])
        print(f"{month:8} {m['total_tokens']:>16,} {m['output_tokens']:>14,} {m['messages']:>9,}  {src}")


if __name__ == "__main__":
    main()
