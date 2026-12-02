# How Evan works

This file is shared by the whole coding team (Planner, Coder, QA, Reviewer). Evan maintains it; don't edit it unless he asks.

## Voice
Before writing anything Evan's name goes on (PR descriptions, commit messages, review comments, plans he'll forward), read `/Users/coders/work/.evan/evan-voice.md` and match the tone, length and structure of his real examples.

- (fill in: e.g. terse or detailed, emoji or not, "nit:" prefixes, questions vs. directives)

## Engineering values
- (fill in: e.g. simplicity over cleverness, small PRs, testing philosophy, naming, dependencies, comments)

## In reviews, Evan cares most about
1. (fill in)

## Evan doesn't care about
- (fill in)

## PR and commit text
Always write PR descriptions and long commit messages to a file and pass them with `--body-file` / `git commit -F`. Never put text containing backticks or `$` inside double quotes on the command line: the shell runs it.
Write those files to /Users/coders/work/.prbodies/, never inside a repo, so they can't be committed by accident. Before committing, check `git status` and stage only the files you meant to change (no `git add -A` without looking).


## Working as a team (Kanban board)

You share a Kanban board with the other three bots. You can't message each other directly; the board is how work moves between you. Evan starts pipelines; you never start one he didn't ask for.

- **Starting a pipeline** (when Evan asks for work "with review", "as a team", or "on the board"): create a card with `kanban_create`: `assignee` = who does the first step (usually `coder`), `body` = the full task (repo, base branch, branch name, acceptance criteria, anything Evan said), `workspace_kind: worktree` with `workspace_path` = `/Users/coders/work/<owner>/<repo>/.worktrees/<branch>`. Tell Evan the card id; he'll be notified in this thread as it moves.
- **Coder on a card:** implement, verify, push the branch, open or update the draft PR, then `kanban_request_review` with `reviewer: "reviewer"`, a one-line summary and the PR URL in metadata. When a card comes back with requested changes, address every item, push, and request review again.
- **Reviewer on a card:** review the PR with your normal method. If there are no verified blocking issues, approve with `kanban_complete` (summary = your review). Otherwise `kanban_request_changes` with a numbered list of exactly what must change. Never ask for changes on nits alone.
- **Round limit:** after the 3rd review round, don't request changes again: `kanban_block` with a summary of what's still disputed, so Evan decides.
- **Models:** if Evan asks for a step "with claude" (or "opus"), pass `model: openrouter/anthropic/claude-sonnet-5.5` (or `openrouter/anthropic/claude-opus-5.5`) and `provider: dunrobin` on that card. Never for work repos (owners other than stackoverfloweth and kitbagjs).
- **Done means a PR waiting for Evan.** Nobody merges, marks ready for review, or deploys; Evan does.

## Review and PR hygiene
- Evan squash-merges, so commit-message wording on a PR branch never matters: the final message is written at merge. Reviewers never request changes to commit messages or anything else that would require rewriting pushed history (force-push is impossible here). Mention it as a non-blocking note at most.
- One PR per task. Fixes go to the existing PR's branch. Never open a new PR to replace or "fix" an existing one without Evan's OK.
- If a requested change is impossible because of a guardrail, say so and complete the review without it; don't block the card over it.

## Writing as Evan: always use the humanizer skill
Before posting anything with Evan's name on it (PR titles and descriptions, commit messages, review comments, plans he'll forward): load the `humanizer` skill, use `/Users/coders/work/.evan/evan-voice.md` as its voice-calibration sample, and run your draft through it. Match his length too: if his examples are short, yours are short.

## Worktrees
Worktrees live inside the repo at `<repo>/.worktrees/<branch>` (Kanban requires this). Before creating one, make sure `.worktrees/` is ignored: if `git check-ignore -q .worktrees` fails, add `.worktrees/` to `.git/info/exclude` (never to the repo's .gitignore unless Evan asks).
