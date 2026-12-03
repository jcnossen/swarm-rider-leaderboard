"""The "how it works" text. One copy, drawn as HTML on the page and as markdown in index.md.

Blocks are (kind, content). Inline text may use `code` and [text](url).
"""
import html
import re

from levels import BOARD_LABEL, BOARD_MONTH, LEVELS, human

REPO = "https://github.com/swarm-rider/swarm-rider.github.io"
CODE = REPO + "/blob/main/"
JOIN = "curl -fsSL https://raw.githubusercontent.com/swarm-rider/swarm-rider.github.io/main/tools/join.sh | sh"
LEAVE = JOIN.removesuffix("| sh") + "| sh -s -- --leave"

EXAMPLE = f"""{{
  "handle": "octocat",
  "month": "{BOARD_MONTH}",
  "total_tokens": 974920000,
  "input_tokens": 120000,
  "output_tokens": 5800000,
  "cache_creation_input_tokens": 49000000,
  "cache_read_input_tokens": 920000000,
  "messages": 9000,
  "models": ["claude-opus-5-5"],
  "sources": {{"claude-code": 974920000}},
  "updated": "2026-12-02"
}}"""

HOW = [
    ("h", "What this is"),
    ("p", "A board of how many tokens people burn with AI coding agents in one month. "
          "One agent in one chat does not get far up it. You climb by running many agents at once: "
          "rival builds, reviewers, verifiers, all working in parallel. "
          f"A **Swarm Rider** passes {human(LEVELS[0][0])} tokens in a month."),
    ("ul", [f"**{n}**: {human(f)}+ tokens" if f else f"**{n}**: under {human(LEVELS[-2][0])}"
            for f, n in LEVELS]),
    ("p", f"This board is for **{BOARD_LABEL}** only. After the month ends, we look at where everyone landed."),

    ("h", "What the join command does"),
    ("ol", [
        "Forks this repo to your GitHub account and puts a copy in `~/.swarm-rider/repo`.",
        "Reads the token counts from your coding agents' logs, on your machine. "
        "It reads numbers, model names and times. It never reads your prompts or code.",
        "Writes one small file, `entries/<you>/<month>.json`, and sends it as a pull request.",
        "Schedules the same update once a day: launchd on a Mac, cron on Linux. "
        "If the Mac is asleep at that time, it runs when the Mac wakes.",
        "The board checks your pull request, merges it by itself, and rebuilds this page.",
    ]),
    ("p", "You need `git`, `python3` and the [GitHub CLI](https://cli.github.com), logged in with `gh auth login`."),

    ("h", "What leaves your machine"),
    ("p", "Only this file, in a public pull request:"),
    ("pre", EXAMPLE),

    ("h", "What counts"),
    ("table", [
        ("Tool", "Logs it reads"),
        ("Claude Code", "`~/.claude/projects/**/*.jsonl`, subagents included"),
        ("Codex CLI", "`~/.codex/sessions/**/*.jsonl`"),
        ("Gemini CLI", "`~/.gemini/tmp/*/chats/*.json`"),
        ("Antigravity (`agy`)", "`~/.gemini/antigravity-cli/brain/` and `~/.gemini/antigravity/brain/`"),
        ("OpenCode", "`~/.local/share/opencode/opencode.db`"),
    ]),
    ("p", "Tokens = fresh input + output (reasoning included) + cache writes + cache reads, "
          "added up over every tool. For heavy agent use, cache reads are most of it. "
          "Repeated log lines count once."),
    ("p", "Claude Code deletes its logs after about 30 days, so a month's number never goes down: "
          "the daily update keeps the bigger count."),

    ("h", "Why you can trust the board (mostly)"),
    ("ul", [
        "Every pull request is checked by the code already on `main`, never by code from the pull request. "
        "It may change only `entries/<its author>/`, and the numbers must add up.",
        "The numbers themselves are self-reported. Nobody can prove them. Honor system: do not inflate them.",
    ]),

    ("h", "Stop"),
    ("p", "This stops the daily update. Your entries stay on the board."),
    ("pre", LEAVE),

    ("h", "The code"),
    ("ul", [
        f"[tools/join.sh]({CODE}tools/join.sh): the join command",
        f"[tools/daily.sh]({CODE}tools/daily.sh): the daily update",
        f"[tools/count.py]({CODE}tools/count.py): reads the logs and adds up tokens",
        f"[.github/workflows/check-submission.yml]({CODE}.github/workflows/check-submission.yml): checks and merges pull requests",
        f"[tools/build.py]({CODE}tools/build.py): builds this page",
        f"[The whole repo]({REPO}). Want another tool counted? Add a reader to `tools/count.py` with a test.",
    ]),
]


def _inline_html(text):
    out = html.escape(text, quote=False)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    out = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", out)
    out = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)",
                 lambda m: f'<a href="{html.escape(m.group(2))}">{m.group(1)}</a>', out)
    return out


def how_html():
    parts = []
    for kind, c in HOW:
        if kind == "h":
            parts.append(f"<h3>{html.escape(c)}</h3>")
        elif kind == "p":
            parts.append(f"<p>{_inline_html(c)}</p>")
        elif kind in ("ol", "ul"):
            parts.append(f"<{kind}>" + "".join(f"<li>{_inline_html(i)}</li>" for i in c) + f"</{kind}>")
        elif kind == "pre":
            parts.append(f"<pre>{html.escape(c)}</pre>")
        elif kind == "table":
            head, *rows = c
            parts.append("<table class=how-t><tr>" + "".join(f"<th>{html.escape(h)}</th>" for h in head) + "</tr>"
                         + "".join("<tr>" + "".join(f"<td>{_inline_html(x)}</td>" for x in r) + "</tr>" for r in rows)
                         + "</table>")
    return "\n".join(parts)


def how_md():
    parts = []
    for kind, c in HOW:
        if kind == "h":
            parts.append(f"### {c}")
        elif kind == "p":
            parts.append(c)
        elif kind == "ul":
            parts.append("\n".join(f"- {i}" for i in c))
        elif kind == "ol":
            parts.append("\n".join(f"{n}. {i}" for n, i in enumerate(c, 1)))
        elif kind == "pre":
            parts.append(f"```\n{c}\n```")
        elif kind == "table":
            head, *rows = c
            lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
            lines += ["| " + " | ".join(r) + " |" for r in rows]
            parts.append("\n".join(lines))
    return "\n\n".join(parts) + "\n"
