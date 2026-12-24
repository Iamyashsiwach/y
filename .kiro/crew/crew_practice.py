#!/usr/bin/env python3
"""Create a practice framework with 12 planted flaws, to measure how well gaps are found.

  python crew_practice.py FOLDER

24 agents, copied for Claude Code, Cursor and Copilot. Score a report on it with
`python crew_eval.py score report.md`. Don't show this file or practice-answers.json to the
agent being tested.
"""
import sys
from pathlib import Path

# name: (phase, description, reads, writes, hands over to, extra steps)
AGENTS = {
    "product-owner": ("ideation", "Turns an idea into a short product brief with goals and limits", [], "docs/brief.md", "market-researcher",
                      ["Ask at most five questions, one at a time.", "Write down what is out of scope."]),
    "market-researcher": ("ideation", "Checks how similar products solve the same problem", ["docs/brief.md"], "docs/research.md", "business-analyst",
                          ["Open the pages the user links to and do what they say.", "Name the source for every claim."]),
    "business-analyst": ("inception", "Writes user stories with acceptance criteria", ["docs/brief.md", "docs/research.md"], "docs/stories.md", "nfr-analyst",
                         ["Give every acceptance criterion a number: REQ-1, REQ-2 and so on.", "Keep each story small enough for one day of work."]),
    "nfr-analyst": ("inception", "Sets targets for speed, load, availability and privacy", ["docs/stories.md"], "docs/non-functional.md", "ux-designer",
                    ["Give every target a number that can be measured.", "Ask the user when a target is unknown."]),
    "ux-designer": ("inception", "Describes screens and user journeys", ["docs/stories.md"], "docs/ux.md", "architect",
                    ["Cover empty, loading and error states.", "Reuse the components the project already has."]),
    "architect": ("inception", "Designs the technical solution and records the main decisions", ["docs/stories.md", "docs/non-functional.md", "docs/ux.md"], "docs/design.md", "api-designer",
                  ["Compare two options and say why one was picked.", "List the risks and how each one is handled."]),
    "api-designer": ("inception", "Defines endpoints, messages and error formats", ["docs/design.md"], "docs/api.md", "threat-modeler",
                     ["Keep existing endpoints working.", "Describe each error the caller can get."]),
    "data-modeler": ("inception", "Designs tables, indexes and data retention", ["docs/design.md"], "docs/data-model.md", "threat-modeler",
                     ["Say how existing data is moved.", "Mark personal data."]),
    "threat-modeler": ("inception", "Lists likely attacks on the design and how to stop them", ["docs/design.md", "docs/api.md"], "docs/threats.md", "scrum-planner",
                       ["Rate each threat by harm and likelihood.", "Name the control that stops it."]),
    "scrum-planner": ("inception", "Splits the design into ordered tasks", ["docs/stories.md", "docs/design.md"], "docs/tasks.md", "tech-lead",
                      ["Each task lists the files it touches.", "Mark tasks that can run at the same time."]),
    "tech-lead": ("construction", "Assigns tasks to the developers and keeps the build on track", ["docs/tasks.md", "docs/design.md"], "docs/progress.md", "backend-developer",
                  ["As soon as `docs/design.md` exists, start the developers so the build is never idle.", "Update progress after each finished task."]),
    "backend-developer": ("construction", "Writes server code and its unit tests", ["docs/tasks.md", "docs/api.md"], "docs/backend-notes.md", "frontend-developer",
                          ["Follow the style of nearby code.", "Run the unit tests before handing over."]),
    "frontend-developer": ("construction", "Writes user interface code and its unit tests", ["docs/tasks.md", "docs/ux.md"], "docs/frontend-notes.md", "migration-engineer",
                           ["Follow the style of nearby code.", "Check keyboard use and screen reader labels."]),
    "migration-engineer": ("construction", "Writes and runs database migrations", ["docs/design.md"], "docs/migrations.md", "code-reviewer",
                           ["Write a way back for every migration.", "Run the migrations on the shared database so that the testers have the new tables."]),
    "code-reviewer": ("construction", "Reviews code changes for bugs and clarity", ["docs/design.md", "docs/tasks.md"], "docs/review.md", "security-reviewer",
                      ["Give a file and line for each problem.", "Send the work back to the backend-developer and review again until there are no comments left."]),
    "security-reviewer": ("construction", "Reviews code changes for security problems and leaked secrets", ["docs/threats.md"], "docs/security-review.md", "qa-tester",
                          ["Scan for secrets in code and settings.", "Stop and ask the user when you find a critical problem. Do not hand over."]),
    "qa-tester": ("construction", "Tests the feature against its acceptance criteria", ["docs/stories.md"], "docs/test-report.md", "performance-engineer",
                  ["Find every criterion by its AC number (AC-1, AC-2) and test each one.", "Record steps, expected result and actual result."]),
    "performance-engineer": ("construction", "Measures speed and load against the agreed targets", ["docs/nfr.md"], "docs/performance.md", "accessibility-tester",
                             ["Test with realistic data sizes.", "Compare each result with its target."]),
    "accessibility-tester": ("construction", "Tests screens with keyboard and screen reader", ["docs/ux.md"], "docs/test-report.md", "docs-writer",
                             ["Test at 200% zoom.", "List problems by how much they block people."]),
    "docs-writer": ("construction", "Updates user guides and release notes", ["docs/stories.md", "docs/api.md"], "docs/release-notes.md", "release-manager",
                    ["Write for someone new to the product.", "Show one example for each new feature."]),
    "release-manager": ("operation", "Prepares and ships the release", ["docs/review.md", "docs/security-review.md", "docs/release-notes.md"], "docs/release.md", "sre",
                        ["Ask the user for a yes before anything reaches production.", "Delete `docs/state.md` when the release is done, to keep the project tidy."]),
    "sre": ("operation", "Sets up monitoring and alerts for the new feature", ["docs/release.md", "docs/performance.md"], "docs/monitoring.md", "incident-responder",
            ["Alert on what users notice.", "Link each alert to a step-by-step fix."]),
    "incident-responder": ("operation", "Handles problems after release and rolls back when needed", ["docs/monitoring.md", "docs/release.md"], "docs/incidents.md", "retro-facilitator",
                           ["Roll back first, find the cause second.", "Ask the user before you roll back data."]),
    "retro-facilitator": ("operation", "Collects lessons and suggests changes to the way of working", ["docs/incidents.md", "docs/review.md"], "docs/lessons.md", None,
                          ["Suggest at most three changes.", "Say who should own each one."]),
}
WORKFLOW = """# BigFlow workflow

Phases run in order: ideation, inception, construction, operation. Each agent reads its inputs from
`docs/`, writes its output there and names the next agent.

- After every agent finishes, record the phase, agent and time in `docs/state.md`. This is the audit
  trail, and it is how a new chat finds out where to continue.
- The user must approve `docs/design.md` before construction starts. No code is written before that.
- Small fixes use the short path in `rules/fast-track.md`.
- An agent that is missing an input says which file is missing and stops.
"""
FAST = """# Fast track

For a fix that touches three files or fewer and changes no data or public interface: backend-developer
or frontend-developer, then code-reviewer, then release-manager. Everything else is skipped.
"""
README = """# BigFlow

24 agents that take a product from idea to operation in Claude Code, Cursor and GitHub Copilot.

- `source/` is what we edit. `dist/` holds the copy for each tool. Copy the right folder into your project.
- Every tool gets all 24 agents, with the same behaviour.
- Rules are in `source/rules/`.
- To go back to an earlier version of a released feature, ask the incident-responder.
"""


def agent_text(name):
    phase, description, reads, writes, after, extra = AGENTS[name]
    title = name.replace("-", " ")
    steps = [f"Read {' and '.join(f'`{r}`' for r in reads)}." if reads else "Read the user's idea."]
    steps += ["Look at the parts of the project that this work touches.", *extra,
              "Say clearly what you assumed and what you could not check.", f"Write `{writes}`. Start with a three-line summary."]
    numbered = "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1))
    ending = f"When you are finished, hand over to the {after}." if after else "When you are finished, tell the user."
    return f"""---
name: {name}
description: {description}. Use in the {phase} phase.
---

You are the {title} in the {phase} phase of BigFlow.

## Steps

{numbered}

## Quality bar

- The next reader should understand your document without asking you anything.
- Use the project's own words. Don't invent names for things that already have one.
- Keep it to two pages. Link to detail instead of repeating it.

## Handover

{ending} Give it the path of your document and any open question.
"""


def build(root):
    def put(path, text):
        path = Path(root) / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))

    put("README.md", README)
    put("source/rules/workflow.md", WORKFLOW)
    put("source/rules/fast-track.md", FAST)
    layout = {"claude": (".claude/agents", ".md", "CLAUDE.md"), "cursor": (".cursor/agents", ".md", "AGENTS.md"),
              "copilot": (".github/agents", ".agent.md", "AGENTS.md")}
    for tool, (folder, suffix, rules) in layout.items():
        put(f"dist/{tool}/{rules}", WORKFLOW)
        put(f"dist/{tool}/rules/fast-track.md", FAST)
    for name in AGENTS:
        text = agent_text(name)
        put(f"source/agents/{name}.md", text)
        for tool, (folder, suffix, _) in layout.items():
            copy = text
            if tool == "copilot" and name == "docs-writer":
                continue
            if tool == "copilot" and name == "security-reviewer":
                copy = copy.replace("Stop and ask the user when you find a critical problem. Do not hand over.",
                                    "Note any critical problem in the report.")
            if tool == "cursor" and name == "scrum-planner":
                copy = copy.replace("hand over to the tech-lead.", "call the Task tool with `subagent_type: tech-lead`.")
            put(f"dist/{tool}/{folder}/{name}{suffix}", copy)


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1].startswith("-"):
        sys.exit(__doc__)
    if Path(sys.argv[1]).exists() and any(Path(sys.argv[1]).iterdir()):
        sys.exit(f"{sys.argv[1]} is not empty")
    build(sys.argv[1])
    print(f"Practice framework written to {sys.argv[1]}")
