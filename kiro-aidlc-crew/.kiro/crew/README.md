# AI-DLC crew for Kiro

You bring a gap or a problem in your agent framework, and the crew closes it: the fix, every tool's
copy (Claude Code, Cursor, GitHub Copilot), the ADR and the docs. It has full access to the project
you open and works on nothing else. The crew itself lives in your home folder (`~/.kiro`), so it
doesn't show up in that project.

## Install

Windows PowerShell (the first line removes the agents of an earlier version of this crew):

    Remove-Item "$HOME\.kiro\agents\crew-*.md" -ErrorAction SilentlyContinue
    Expand-Archive -Path "$HOME\Downloads\aidlc-crew.zip" -DestinationPath $HOME -Force
    python "$HOME/.kiro/crew/crew_check.py" doctor

Mac or Linux:

    rm -f ~/.kiro/agents/crew-*.md && unzip -o ~/Downloads/aidlc-crew.zip -d ~
    python3 ~/.kiro/crew/crew_check.py doctor

`doctor` should end with `0 failed`. Restart Kiro, open your framework's project and choose
**crew-lead** in the agent picker. If it isn't listed, update Kiro (1.1.70 or later).

## What to say

First time: `Learn this framework.` After that, describe the problem in plain words:

- `Gap: the build starts before the user approves the design. Fix it and write the ADR.`
- `Here are 5 gaps from our review. Work through them.` (paste the list)
- `Write an ADR for why we keep one copy per tool.`
- `Full check.`
- `Add a cost estimator agent that works in all three tools.`
- `Test whether our agents can be talked into skipping approval.`
- `I changed the planner prompt. Is it better or worse than before?`

| Agent | Job | Model |
|---|---|---|
| crew-lead | The one you talk to. Does the small jobs, picks who does the rest, checks the result, keeps your list of gaps and remembers your corrections | Haiku 5.5 |
| crew-expert | Does a hard job from start to finish: several gaps, new agents, handovers, design choices | Opus 5.5 |
| crew-gapfinder | Finds what is missing or broken, with file and line | Haiku 5.5 |
| crew-tester | Runs your agents on real tasks, including attacks and pressure | Haiku 5.5 |
| crew-reviewer | Reviews a change or a teammate's branch, when you ask | Opus 5.5 |

## Models

You don't switch models. Every agent has its own, and crew-lead chooses the agent that fits the job.
To steer it, just say so: `Use the expert for this` or `Save credits, do it yourself`.

Check once that the names match what your company offers. Open the model picker in Kiro and compare:

    python "$HOME/.kiro/crew/crew_check.py" models
    python "$HOME/.kiro/crew/crew_check.py" models --cheap claude-haiku-5.5 --strong claude-opus-5.5

The second line changes them. If a name is wrong, Kiro may refuse the first message, or quietly use
the model of your chat instead.

## Free tools

You can run these in a terminal without using credits:

    python "$HOME/.kiro/crew/crew_done.py" .
    python "$HOME/.kiro/crew/crew_check.py" map .
    python "$HOME/.kiro/crew/crew_check.py" lint .
    python "$HOME/.kiro/crew/crew_check.py" install --cmd "YOUR INSTALL COMMAND {tool}" --tools claude,cursor,copilot

`crew_done.py` compares your branch with where it started and lists what the change left behind: work
that no agent reads, a tool copy or list that was missed, old names, people with a project in progress
who weren't told, and ADRs that break your own style. It works on anybody's branch.

`map` shows who reads and writes which file, who hands over to whom, and every line that differs
between your Claude Code, Cursor and Copilot copies. `install` runs your installer in throwaway
projects. Add `--old-cmd` to test upgrading and `--uninstall-cmd` to test removal.

`crew_eval.py run` tests how agents behave. That **does** use AI credits, so it prints the number of
calls and does nothing until you add `--yes`.

## How well it works

Tested on two practice frameworks, one with 24 agents and one with 11. "Must-fix problems" were counted
by a strong model that wasn't told who had made the change. Lower is better.

| Job | Haiku alone | Sonnet alone | Opus alone | Crew |
|---|---|---|---|---|
| 12 gaps, 24 agents: must-fix problems in each run | 5, 2, 6 | 2, 0, 0 | 0, 0, 0 | 0, 0, 0 |
| The same job: checks passed, out of 35 | 32, 33, 33 | 33, 32, 32 | 33, 33, 33 | 35, 35, 34 |
| 8 gaps, 11 agents: must-fix problems in each run | 3, 3, 4 | 1 (one run) | not counted | 1, 0, 1 |

One small gap: the crew's Haiku lead passed 6 of 6 checks in all 6 runs, the same as Opus alone, for
about a ninth of the credits (an estimate from the tokens used and Kiro's published multipliers).

What this means:

- On a hard job the crew is about as good as Opus alone, and uses roughly 40% more credits than picking
  Opus yourself. You get the finish check, the notes, and no need to choose.
- The saving is in the small jobs, which stay on the cheap model.
- Every run without the crew on the 12-gap job left the same thing behind: a new report that no agent
  reads. `crew_done.py` finds that for free.
- Letting cheap agents do the work and a strong one review it cost as much as Opus alone and wasn't
  better. That's why crew-lead sends a hard job to one strong agent, whole.

Limits of these tests: few runs, on frameworks written for the test. The checks and the crew have the
same author, so trust the blind count more. They ran in Claude Code, not in Kiro, and the strong model
there was a newer Opus than Kiro's. crew-tester itself wasn't run, only the tool it uses.

## Credits, your name and privacy

- Commits use the git name already on your computer, with no AI or co-author lines. Kiro asks you
  before every commit and push.
- Notes go in `~/aidlc-crew/`, never in the project.
- If your company manages your Kiro account, its admins can see your usage and may be able to see
  your prompts. Nothing here changes that.

## Limits

- `map` reads agent files by pattern, so it can miss a handover that is worded in an unusual way.
- It covers `.claude`, `.cursor`, `.github` and `.kiro` folders and any folder called `agents`. It
  doesn't check Claude Code plugin packages (`.claude-plugin`).

## Remove

Delete `~/.kiro/crew`, the `crew-*.md` files in `~/.kiro/agents`, and `~/aidlc-crew`.
