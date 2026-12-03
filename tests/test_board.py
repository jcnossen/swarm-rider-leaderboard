import json
import os
import sqlite3
import sys
import tempfile
import unittest
import datetime as dt
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import build  # noqa: E402
from count import count  # noqa: E402
from levels import level  # noqa: E402


def entry(handle="octocat", month="2026-12", **kw):
    e = {"handle": handle, "month": month, "input_tokens": 10, "output_tokens": 20,
         "cache_creation_input_tokens": 30, "cache_read_input_tokens": 40, "messages": 3}
    e.update(kw)
    e.setdefault("total_tokens", 100)
    return e


class Board(unittest.TestCase):
    def write(self, root, e, name=None):
        p = root / e["handle"] / f"{name or e['month']}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(e))
        return p

    def test_good_entry(self):
        with tempfile.TemporaryDirectory() as d:
            p = self.write(Path(d), entry())
            _, errs = build.check_entry(p, dt.date(2027, 1, 2))
            self.assertEqual(errs, [])

    def test_bad_sum_handle_month(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            p = self.write(root, entry(total_tokens=999))
            _, errs = build.check_entry(p, dt.date(2027, 1, 2))
            self.assertTrue(any("sum" in e for e in errs))
            p = root / "someone" / "2026-12.json"
            p.parent.mkdir()
            p.write_text(json.dumps(entry()))
            _, errs = build.check_entry(p, dt.date(2027, 1, 2))
            self.assertTrue(any("handle" in e for e in errs))
            p = self.write(root, entry(month="2027-02"))
            _, errs = build.check_entry(p, dt.date(2027, 1, 2))
            self.assertTrue(any("future" in e for e in errs))
            p = self.write(root, entry(month="2026-11"))
            _, errs = build.check_entry(p, dt.date(2027, 1, 2))
            self.assertTrue(any("starts" in e for e in errs))
            p = self.write(root, entry(output_tokens="20"))
            _, errs = build.check_entry(p, dt.date(2027, 1, 2))
            self.assertTrue(errs)

    def test_ranking(self):
        es = [entry("a", "2026-12", input_tokens=0, output_tokens=0, cache_creation_input_tokens=0,
                    cache_read_input_tokens=5, total_tokens=5),
              entry("b", "2026-12"), entry("c", "2027-01", cache_read_input_tokens=1000, total_tokens=1060)]
        month, board, _ = build.boards(es)
        self.assertEqual(month, "2026-12")
        self.assertEqual([e["handle"] for e in board], ["b", "a"])
        self.assertIn("December 2026", build.page_html(es))

    def test_html_escapes_note(self):
        html = build.page_html([entry(note="<script>x</script>")])
        self.assertNotIn("<script>x", html)

    def test_levels(self):
        self.assertEqual(level(10_000_000_000), "Swarm Rider")
        self.assertEqual(level(9_999_999_999), "Squad Rider")
        self.assertEqual(level(100_000_000), "Rider")
        self.assertEqual(level(0), "Tadpole Rider")


class PullRequest(unittest.TestCase):
    def test_own_folder_only(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            f = root / "entries" / "octocat" / "2026-12.json"
            f.parent.mkdir(parents=True)
            f.write_text(json.dumps(entry()))
            day = dt.date(2027, 1, 2)
            self.assertEqual(build.check_pr("octocat", ["entries/octocat/2026-12.json"], root, day), [])
            self.assertEqual(build.check_pr("OctoCat", ["entries/octocat/2026-12.json"], root, day), [])
            self.assertTrue(build.check_pr("mallory", ["entries/octocat/2026-12.json"], root, day))
            self.assertTrue(build.check_pr("octocat", ["README.md"], root, day))
            self.assertTrue(build.check_pr("octocat", ["entries/octocat/x/2026-11.json"], root, day))
            self.assertTrue(build.check_pr("octocat", [], root, day))
            f.write_text(json.dumps(entry(total_tokens=5)))
            self.assertTrue(build.check_pr("octocat", ["entries/octocat/2026-12.json"], root, day))


class Count(unittest.TestCase):
    def setUp(self):
        self.env = {k: os.environ.pop(k) for k in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_DATA_HOME")
                    if k in os.environ}

    def tearDown(self):
        os.environ.update(self.env)

    def test_claude_code_dedup_and_months(self):
        rows = [
            {"timestamp": "2026-11-05T00:00:00Z", "requestId": "r1",
             "message": {"id": "m1", "model": "claude-x", "usage": {"input_tokens": 1, "output_tokens": 2}}},
            {"timestamp": "2026-11-05T00:00:01Z", "requestId": "r1",
             "message": {"id": "m1", "model": "claude-x", "usage": {"input_tokens": 1, "output_tokens": 2}}},
            {"timestamp": "2026-12-01T00:00:00Z", "requestId": "r2",
             "message": {"id": "m2", "model": "<synthetic>", "usage": {"cache_read_input_tokens": 7}}},
        ]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / ".claude" / "projects" / "proj" / "sess" / "subagents" / "a.jsonl"
            p.parent.mkdir(parents=True)
            p.write_text("\n".join(json.dumps(r) for r in rows) + "\nnot json with \"usage\"\n")
            out = count(Path(d))
        self.assertEqual(out["2026-11"]["total_tokens"], 3)
        self.assertEqual(out["2026-11"]["messages"], 1)
        self.assertEqual(out["2026-11"]["models"], ["claude-x"])
        self.assertEqual(out["2026-11"]["sources"], {"claude-code": 3})
        self.assertEqual(out["2026-12"]["total_tokens"], 7)
        self.assertEqual(out["2026-12"]["models"], [])

    def test_codex_counts_growth_only(self):
        def tc(ts, inp, cached, outp):
            return {"timestamp": ts, "type": "event_msg", "payload": {"type": "token_count", "info": {
                "total_token_usage": {"input_tokens": inp, "cached_input_tokens": cached,
                                      "output_tokens": outp, "total_tokens": inp + outp}}}}
        rows = [{"type": "turn_context", "payload": {"model": "gpt-x"}},
                tc("2026-12-01T00:00:00Z", 100, 40, 10),
                tc("2026-12-01T00:00:01Z", 100, 40, 10),          # repeat: ignored
                {"type": "event_msg", "payload": {"type": "token_count", "info": None}},
                tc("2026-12-01T00:00:02Z", 300, 140, 30)]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / ".codex" / "sessions" / "2026" / "12" / "01" / "rollout-1.jsonl"
            p.parent.mkdir(parents=True)
            p.write_text("\n".join(json.dumps(r) for r in rows))
            m = count(Path(d))["2026-12"]
        self.assertEqual(m["cache_read_input_tokens"], 140)
        self.assertEqual(m["input_tokens"], 160)
        self.assertEqual(m["output_tokens"], 30)
        self.assertEqual(m["sources"], {"codex": 330})
        self.assertEqual(m["models"], ["gpt-x"])

    def test_gemini_cli(self):
        chat = {"sessionId": "s", "messages": [
            {"id": "1", "type": "user", "timestamp": "2026-12-02T00:00:00Z"},
            {"id": "2", "type": "gemini", "timestamp": "2026-12-02T00:00:01Z", "model": "gemini-x",
             "tokens": {"input": 100, "output": 5, "cached": 60, "thoughts": 7, "tool": 0, "total": 112}}]}
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / ".gemini" / "tmp" / "abc" / "chats" / "session-1.json"
            p.parent.mkdir(parents=True)
            p.write_text(json.dumps(chat))
            m = count(Path(d))["2026-12"]
        self.assertEqual((m["input_tokens"], m["output_tokens"], m["cache_read_input_tokens"]), (40, 12, 60))
        self.assertEqual(m["sources"], {"gemini-cli": 112})

    def test_agy_counts_each_step_once(self):
        step = {"step_index": 1, "created_at": "2026-12-02T00:00:00Z", "model": "gemini-x",
                "input_tokens": 100, "cache_read_tokens": 600, "output_tokens": 5}
        rows = [{"step_index": 0, "created_at": "2026-12-02T00:00:00Z", "type": "USER_INPUT"},
                step, {**step, "step_index": 2, "created_at": "2026-12-02T00:00:01Z"}]
        with tempfile.TemporaryDirectory() as d:
            logs = Path(d) / ".gemini" / "antigravity-cli" / "brain" / "conv" / ".system_generated" / "logs"
            for name in ("transcript.jsonl", "transcript_full.jsonl", "chunks/transcript/00000000.jsonl"):
                p = logs / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("\n".join(json.dumps(r) for r in rows))
            m = count(Path(d))["2026-12"]
        self.assertEqual((m["input_tokens"], m["output_tokens"], m["cache_read_input_tokens"]), (200, 10, 1200))
        self.assertEqual(m["messages"], 2)
        self.assertEqual(m["sources"], {"agy": 1410})

    def test_opencode_db_and_files(self):
        ms = int(dt.datetime(2026, 12, 3, tzinfo=dt.timezone.utc).timestamp() * 1000)
        msg = {"role": "assistant", "modelID": "oc-x", "time": {"created": ms},
               "tokens": {"input": 10, "output": 3, "reasoning": 2, "cache": {"read": 50, "write": 5}}}
        with tempfile.TemporaryDirectory() as d:
            base = Path(d) / ".local" / "share" / "opencode"
            (base / "storage" / "message" / "ses").mkdir(parents=True)
            con = sqlite3.connect(base / "opencode.db")
            con.execute("create table message (id text, session_id text, time_created int, time_updated int, data text)")
            con.execute("insert into message values ('a','s',?,?,?)", (ms, ms, json.dumps(msg)))
            con.execute("insert into message values ('u','s',?,?,?)", (ms, ms, json.dumps({"role": "user"})))
            con.commit()
            con.close()
            (base / "storage" / "message" / "ses" / "a.json").write_text(json.dumps({**msg, "id": "a"}))  # same: skip
            (base / "storage" / "message" / "ses" / "b.json").write_text(json.dumps({**msg, "id": "b"}))
            m = count(Path(d))["2026-12"]
        self.assertEqual(m["total_tokens"], 140)
        self.assertEqual(m["output_tokens"], 10)
        self.assertEqual(m["sources"], {"opencode": 140})


if __name__ == "__main__":
    unittest.main()
