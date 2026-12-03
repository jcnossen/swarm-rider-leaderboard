# Rider Leaderboard

Who burns the most AI coding tokens in a month? Claude Code, Codex, Gemini CLI, Antigravity and OpenCode all count.

A **Swarm Rider** runs so many coding agents in parallel (rival builds, reviewers, verifiers) that one month passes **10 billion tokens**. This board counts who is getting there.

Page: https://swarm-rider.github.io · [Markdown](docs/index.md) · [JSON](docs/leaderboard.json)

## Levels

| Level | Tokens in one month |
|---|--:|
| Swarm Rider | 10B+ |
| Squad Rider | 1B+ |
| Rider | 100M+ |
| Tadpole Rider | 0+ |

"Tokens" means input + output (reasoning included) + cache writes + cache reads, added up over every tool you use. For Claude Code this is the same total that `ccusage` shows. Cache reads are most of it for heavy agent use.

## Board

<!-- board:start -->
### December 2026

_Updated 2026-12-02._

| # | Rider | Tokens | Level | Tools |
|--:|---|--:|---|---|
| 1 | [titojankowski](https://github.com/titojankowski) | 975.2M | Rider | claude-code |
<!-- board:end -->

## Join

Paste this in a terminal. You need `git`, `python3` and the [GitHub CLI](https://cli.github.com) logged in (`gh auth login`).

```sh
curl -fsSL https://raw.githubusercontent.com/swarm-rider/swarm-rider.github.io/main/tools/join.sh | sh
```

It forks this repo to your account and counts your tokens from every supported tool on your machine. Then it sends your entry as a pull request, and it schedules the same update **once a day** (launchd on macOS, cron on Linux). The board merges your pull request by itself when the check passes, then rebuilds.

Only numbers leave your machine: `entries/<you>/<YYYY-MM>.json` with token counts, message count and model names. [Read the script first](tools/join.sh) if you like; the daily job is [tools/daily.sh](tools/daily.sh).

To stop the daily update (your entries stay):

```sh
curl -fsSL https://raw.githubusercontent.com/swarm-rider/swarm-rider.github.io/main/tools/join.sh | sh -s -- --leave
```

### By hand

```sh
gh repo fork swarm-rider/swarm-rider.github.io --clone --fork-name swarm-rider-leaderboard && cd swarm-rider-leaderboard
python3 tools/count.py                          # see your months
python3 tools/submit.py --handle YOUR_GITHUB --month 2026-11
git checkout -b my-month && git add entries && git commit -m "Add my month"
gh pr create --fill
```

Options for `submit.py`: `--cost-usd 1234` shows the API-equivalent cost that [`ccusage monthly`](https://github.com/ryoppippi/ccusage) reports. `--note "8 parallel builders + referee"` adds one short line about your setup. Both stay on later daily updates.

### The check

Every pull request is checked by the code on `main`, never by code from the pull request. It accepts only files in `entries/<your handle>/`, and the token fields must add up to the total. Then it merges by itself.

Claude Code deletes its logs after about 30 days. So a month's number never goes down: the update keeps the bigger count.

## Rules

- One file per rider per month. The daily update rewrites it.
- Honor system. The numbers come from your own logs and cannot be proven. Do not inflate them.
- Count only your own use (all your subscriptions and API keys together is fine).

## How counting works

`tools/count.py` reads only token counts, model names and times from these logs:

| Tool | Logs |
|---|---|
| Claude Code | `~/.claude/projects/**/*.jsonl` (or `$CLAUDE_CONFIG_DIR`), subagents included |
| Codex CLI | `~/.codex/sessions/**/*.jsonl` (or `$CODEX_HOME`) |
| Gemini CLI | `~/.gemini/tmp/*/chats/*.json` |
| Antigravity (`agy`) | `~/.gemini/antigravity-cli/brain/` and `~/.gemini/antigravity/brain/` |
| OpenCode | `~/.local/share/opencode/opencode.db` and `storage/message/` |

Each tool's numbers go into the same four fields. Cached input becomes cache reads, and reasoning tokens count as output. Repeated log lines count once. Your entry also lists the tokens for each tool.

Want another tool? Add a reader to `tools/count.py` with a test, and open a pull request.
