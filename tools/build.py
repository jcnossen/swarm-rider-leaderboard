#!/usr/bin/env python3
"""Check every entry and rebuild the board.

    python3 tools/build.py            # check + write README board and docs/
    python3 tools/build.py --check    # check only; exit 1 on a bad entry or a stale board
    python3 tools/build.py --author octocat --changed entries/octocat/2026-11.json
                                      # PR check: you may only touch your own folder
"""
import argparse
import datetime as dt
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from levels import BOARD_LABEL, BOARD_MONTH, LEVELS, human, level  # noqa: E402
from howto import how_html, how_md  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
ENTRIES = REPO / "entries"
DOCS = REPO / "docs"
README = REPO / "README.md"
START, END = "<!-- board:start -->", "<!-- board:end -->"
TOKEN_FIELDS = ("input_tokens", "output_tokens",
                "cache_creation_input_tokens", "cache_read_input_tokens")
MAX_TOKENS = 10**13  # 10 trillion in a month: past this we assume a typo
HANDLE_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
REPO_URL = "https://github.com/swarm-rider/swarm-rider.github.io"
JOIN = "curl -fsSL https://raw.githubusercontent.com/swarm-rider/swarm-rider.github.io/main/tools/join.sh | sh"


def check_entry(path, today=None):
    """Return (entry, errors)."""
    today = today or dt.date.today()
    errs = []
    try:
        e = json.loads(path.read_text())
    except ValueError as x:
        return None, [f"{path}: not JSON ({x})"]
    if not isinstance(e, dict):
        return None, [f"{path}: must be a JSON object"]
    handle, month = path.parent.name, path.stem
    if e.get("handle") != handle:
        errs.append(f"{path}: handle must be {handle!r} (the folder name)")
    if not HANDLE_RE.match(handle):
        errs.append(f"{path}: folder name is not a GitHub handle")
    if e.get("month") != month:
        errs.append(f"{path}: month must be {month!r} (the file name)")
    if not re.match(r"^\d{4}-(0[1-9]|1[0-2])$", month):
        errs.append(f"{path}: file name must be YYYY-MM.json")
    elif month > today.strftime("%Y-%m"):
        errs.append(f"{path}: month is in the future")
    elif month < BOARD_MONTH:
        errs.append(f"{path}: the board starts at {BOARD_MONTH}")
    for f in TOKEN_FIELDS + ("total_tokens", "messages"):
        v = e.get(f)
        if not isinstance(v, int) or isinstance(v, bool) or v < 0:
            errs.append(f"{path}: {f} must be a whole number >= 0")
    if not errs:
        if e["total_tokens"] != sum(e[f] for f in TOKEN_FIELDS):
            errs.append(f"{path}: total_tokens must equal the sum of the four token fields")
        if e["total_tokens"] > MAX_TOKENS:
            errs.append(f"{path}: total_tokens above {MAX_TOKENS:,}; check for a typo")
    if "cost_usd" in e and (not isinstance(e["cost_usd"], (int, float)) or e["cost_usd"] < 0):
        errs.append(f"{path}: cost_usd must be a number >= 0")
    if "updated" in e and not (isinstance(e["updated"], str) and re.match(r"^\d{4}-\d{2}-\d{2}$", e["updated"])):
        errs.append(f"{path}: updated must be YYYY-MM-DD")
    if "note" in e and (not isinstance(e["note"], str) or len(e["note"]) > 140):
        errs.append(f"{path}: note must be text, 140 characters at most")
    src = e.get("sources")
    if src is not None:
        if not (isinstance(src, dict) and all(isinstance(k, str) and len(k) <= 40 and isinstance(v, int)
                                              and not isinstance(v, bool) and v >= 0 for k, v in src.items())):
            errs.append(f"{path}: sources must map a tool name to a whole number >= 0")
        elif isinstance(e.get("total_tokens"), int) and sum(src.values()) != e["total_tokens"]:
            errs.append(f"{path}: sources must add up to total_tokens")
    if "models" in e and not (isinstance(e["models"], list) and all(isinstance(m, str) for m in e["models"])):
        errs.append(f"{path}: models must be a list of strings")
    return e, errs


def check_pr(author, changed, root, today=None):
    """A submission PR may only add or change entries/<author>/<YYYY-MM>.json."""
    if not changed:
        return ["the pull request changes no files"]
    errs = []
    for f in changed:
        p = Path(f)
        if len(p.parts) != 3 or p.parts[0] != "entries" or p.suffix != ".json":
            errs.append(f"{f}: a submission may only change entries/{author}/<YYYY-MM>.json")
        elif p.parts[1].lower() != author.lower():
            errs.append(f"{f}: @{author} may only change entries/{author}/")
        else:
            errs += check_entry(root / p, today)[1]
    return errs


def load(today=None):
    entries, errs = [], []
    for path in sorted(ENTRIES.glob("*/*.json")):
        e, bad = check_entry(path, today)
        errs += bad
        if e and not bad:
            entries.append(e)
    stray = [p for p in ENTRIES.rglob("*") if p.is_file() and p.suffix == ".json" and p.parent.parent != ENTRIES]
    errs += [f"{p}: entries go in entries/<handle>/<YYYY-MM>.json" for p in stray]
    return entries, errs


def boards(entries):
    """Latest month's board and the all-time board (each rider's best month)."""
    latest = BOARD_MONTH
    month_board = sorted((e for e in entries if e["month"] == latest),
                         key=lambda e: -e["total_tokens"])
    best = {}
    for e in entries:
        b = best.get(e["handle"])
        if b is None or e["total_tokens"] > b["total_tokens"]:
            best[e["handle"]] = e
    all_time = sorted(best.values(), key=lambda e: -e["total_tokens"])
    return latest, month_board, all_time


def last_update(entries):
    return max((e.get("updated", "") for e in entries), default="") or None


def board_md(entries):
    latest, month_board, _ = boards(entries)
    out = f"### {BOARD_LABEL}\n\n"
    if last_update(entries):
        out += f"_Updated {last_update(entries)}._\n\n"
    if not month_board:
        return out + "_No riders yet._\n"
    out += "| # | Rider | Tokens | Level | Tools |\n|--:|---|--:|---|---|\n"
    for i, e in enumerate(month_board, 1):
        out += (f"| {i} | [{e['handle']}](https://github.com/{e['handle']}) "
                f"| {human(e['total_tokens'])} | {level(e['total_tokens'])} | {tools(e)} |\n")
    return out


def page_md(entries):
    ladder = " · ".join(f"{n} {human(f)}+" if f else n for f, n in LEVELS)
    return (f"# Rider Leaderboard\n\nAI coding tokens burned in {BOARD_LABEL}: Claude Code, Codex, Gemini CLI, Antigravity, OpenCode.\n\n"
            f"```sh\n{JOIN}\n```\n\n" + board_md(entries) +
            f"\n{ladder} · [data](leaderboard.json)\n\n## How it works\n\n" + how_md())


def tools(e):
    """Short list of the tools a rider used, biggest first ('claude-code' only for old entries)."""
    src = e.get("sources") or {"claude-code": e["total_tokens"]}
    return " ".join(k for k, v in sorted(src.items(), key=lambda kv: -kv[1]) if v)


def page_html(entries):
    latest, month_board, _ = boards(entries)
    rows = "".join(
        f"<tr><td class=m style='width:2em'>{i}</td><td><a href='https://github.com/{html.escape(e['handle'])}'>"
        f"{html.escape(e['handle'])}</a> <span class=s>{html.escape(tools(e))}</span></td><td class=n>{human(e['total_tokens'])}</td>"
        f"<td class=m style='padding-left:20px'>{level(e['total_tokens'])}</td></tr>"
        for i, e in enumerate(month_board, 1)) or "<tr><td colspan=4 class=m>No riders yet.</td></tr>"
    ladder = " · ".join(f"{n} {human(f)}+" if f else n for f, n in LEVELS)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Rider Leaderboard</title>
<link rel="alternate" type="text/markdown" href="index.md">
<style>
body{{margin:0;background:#000;color:#c8ffd4;font:15px/1.6 ui-monospace,"SF Mono",Menlo,Consolas,monospace}}
main{{max-width:640px;margin:0 auto;padding:64px 20px}}
h1{{color:#39ff6a;font-size:1.6rem;margin:0 0 8px}}
p,.m{{color:#4f8f5e}} a{{color:#39ff6a;text-decoration:none}}
pre{{border:1px solid #1c3a24;padding:12px;white-space:pre-wrap;word-break:break-all;color:#c8ffd4;margin:24px 0 40px}}
table{{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}}
td,th{{padding:8px 4px;border-bottom:1px solid #0f2a17;text-align:left}}
th{{color:#4f8f5e;font-weight:400}} .s{{color:#4f8f5e;font-size:.8rem}}
#how{{margin-top:32px;border-top:1px solid #1c3a24;padding-top:8px}}
#how h3{{color:#39ff6a;font-size:1rem;margin:28px 0 8px}} #how p,#how li{{color:#c8ffd4}}
#how li{{margin:6px 0}} #how ol,#how ul{{padding-left:1.4em}} #how b{{color:#39ff6a;font-weight:400}}
#how pre{{margin:12px 0;font-size:.82rem;color:#c8ffd4}} code{{color:#39ff6a}}
.how-t td,.how-t th{{font-size:.85rem;vertical-align:top}} .n{{text-align:right;color:#39ff6a}}
</style></head><body><main>
<h1>Rider Leaderboard</h1>
<p>AI coding tokens burned in <b style="color:#c8ffd4;font-weight:400">{BOARD_LABEL}</b>: Claude Code, Codex, Gemini CLI, Antigravity, OpenCode.</p>
<pre>{html.escape(JOIN)}</pre>
<table>{rows}</table>
<p style="margin-top:40px;font-size:.85rem">{ladder} · <a href="#how" id=howbtn>how it works</a></p>
<section id=how hidden>
{how_html()}
</section>
<script>
var how=document.getElementById("how");
function sync(){{how.hidden=location.hash!=="#how";if(!how.hidden)how.scrollIntoView()}}
document.getElementById("howbtn").onclick=function(e){{e.preventDefault();
  if(location.hash==="#how"){{history.replaceState(null,"",location.pathname);how.hidden=true}}else{{location.hash="how"}}}};
addEventListener("hashchange",sync);sync();
</script>
</main></body></html>
"""


def outputs(entries):
    latest, month_board, all_time = boards(entries)
    data = {"latest_month": latest, "levels": [{"name": n, "min_tokens": f} for f, n in LEVELS],
            "entries": sorted(entries, key=lambda e: (e["month"], -e["total_tokens"]), reverse=True)}
    llms = ("# Rider Leaderboard\n\n"
            "> Monthly AI coding-agent token use (Claude Code, Codex, Gemini CLI, Antigravity, OpenCode), self-reported from local logs.\n\n"
            "- [Leaderboard (markdown)](index.md)\n- [Raw data (JSON)](leaderboard.json)\n"
            f"- [Repository and how to join]({REPO_URL}#join)\n"
            f"\nJoin (run in a terminal): `{JOIN}`\n")
    readme = README.read_text()
    a, b = readme.index(START) + len(START), readme.index(END)
    new_readme = readme[:a] + "\n" + board_md(entries) + readme[b:]
    return {
        README: new_readme,
        DOCS / "index.html": page_html(entries),
        DOCS / "index.md": page_md(entries),
        DOCS / "llms.txt": llms,
        DOCS / "leaderboard.json": json.dumps(data, indent=2) + "\n",
        # The board first lived at /leaderboard/; send old links to the root.
        DOCS / "leaderboard" / "index.html": (
            '<!DOCTYPE html><meta charset="utf-8"><title>Rider Leaderboard</title>'
            '<link rel="canonical" href="https://swarm-rider.github.io/">'
            '<meta http-equiv="refresh" content="0; url=/">'
            '<script>location.replace("/"+location.hash)</script><a href="/">swarm-rider.github.io</a>\n'),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--author", help="PR check: the PR author's GitHub handle")
    ap.add_argument("--changed", nargs="*", default=[],
                    help="PR check: changed paths (entries/<handle>/<YYYY-MM>.json), read under --pr-root")
    ap.add_argument("--pr-root", type=Path, help="PR check: folder holding copies of the changed files")
    a = ap.parse_args()

    if a.author:
        errs = check_pr(a.author, a.changed, a.pr_root or REPO)
        if errs:
            print("\n".join(errs), file=sys.stderr)
            sys.exit(1)
        print(f"ok: {len(a.changed)} file(s) from @{a.author}")
        return

    entries, errs = load()
    if errs:
        print("\n".join(errs), file=sys.stderr)
        sys.exit(1)

    outs = outputs(entries)
    if a.check:
        stale = [str(p.relative_to(REPO)) for p, t in outs.items() if not p.exists() or p.read_text() != t]
        if stale:
            print("Board is stale; run python3 tools/build.py: " + ", ".join(stale), file=sys.stderr)
            sys.exit(1)
        print(f"ok: {len(entries)} entries")
        return
    for p, t in outs.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(t)
    print(f"built: {len(entries)} entries")


if __name__ == "__main__":
    main()
