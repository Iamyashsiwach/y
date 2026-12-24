#!/usr/bin/env python3
"""Is the change really finished? Compares the project with how it was before. Uses no AI credits.

  python crew_done.py FOLDER [--since GIT_REF]

Lists what a change to an agent framework usually leaves behind: work nobody reads, a tool copy or
a list that was missed, old names, ADRs that break the project's own style, a missing changelog
line. Without --since it compares with the point where this branch left the main branch.
Exit code is 1 while anything is open. Fix each line, or be able to say why it's fine.
"""
import argparse
import io
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

import crew_check as cc

CODE = {".py", ".js", ".mjs", ".cjs", ".ts", ".sh", ".ps1", ".rb", ".go"}
HISTORY = re.compile(r"(^|/)(changelog|changes|history|upgrad\w*|migrat\w*|releases?)[^/]*\.md$|(^|/)(adrs?|decisions?|decision-records)/", re.I)
PRIVATE = re.compile(r"crew-(lead|expert|gapfinder|tester|reviewer)|crew_(check|done|eval)|aidlc-crew|co-authored-by|generated (with|by) \[?(claude|kiro|copilot|cursor)", re.I)
COMMAND = re.compile(r"`((?:python3?|py|npm|npx|pnpm|yarn|node|make|bash|pytest|uv|cargo|go|dotnet)\s[^`]+)`")


def git(root, *args, raw=False):
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    if done.returncode:
        return None
    return done.stdout if raw else done.stdout.decode("utf-8", "replace").strip()


def start_point(root):
    for main in ("origin/HEAD", "main", "master"):
        found = git(root, "merge-base", "HEAD", main)
        if found:
            return found
    return "HEAD"


def texts(root):
    return {p.relative_to(root).as_posix(): cc.read(p) for p in cc.walk(root) if p.suffix in cc.TEXT | CODE}


def word(name):
    return re.compile(rf"(?<![\w-]){re.escape(name)}(?![\w-])")


def where(files, pattern, skip=lambda path: False):
    return [f"{path}:{text[:m.start()].count(chr(10)) + 1}" for path, text in files.items()
            if not skip(path) for m in [pattern.search(text)] if m]


def more_drift(before, after):
    """Differences between tool copies that are new, or bigger than they were."""
    size = lambda line: int(re.search(r"(\d+) line", line).group(1)) if " line(s) differ" in line else 1
    known = {line.split(":")[0]: size(line) for line in before if line.startswith("- ")}
    return [line.strip("- ") for line in after if line.startswith("- ") and size(line) > known.get(line.split(":")[0], 0)]


def short(items, limit=4):
    return ", ".join(items[:limit]) + (f" and {len(items) - limit} more" if len(items) > limit else "")


def still_open(old_root, new_root):
    (_, before), (_, after) = cc.study(old_root), cc.study(new_root)
    if not before or not after:
        sys.exit("Found no agent files to compare.")
    old, new = texts(old_root), texts(new_root)
    changed = {p for p in old.keys() | new.keys() if old.get(p) != new.get(p)}
    was, now = before["uses"], after["uses"]
    unread = lambda facts: set(facts["written"]) - set(facts["readers"])
    todo = [f"{' and '.join(after['written'][f])} writes `{f}`, but no agent has a step that reads it"
            for f in sorted(unread(after) - unread(before))]
    todo += [f"`{f}` is now written by {' and '.join(who)}" for f, who in sorted(after["written"].items())
             if len(who) > 1 and len(before["written"].get(f, [])) < 2]
    todo += [f"no other agent hands work to {name}" for name in after["alone"] if name not in before["alone"]]
    todo += [lead for lead in after["leads"] if lead not in before["leads"]]
    todo += [f"tool copies: {line}" for line in more_drift(before["drift"], after["drift"])]
    added, gone = sorted(set(now) - set(was)), sorted(set(was) - set(now))
    agent_file = lambda path: "agents" in Path(path).parts[:-1]
    quiet = lambda path: bool(HISTORY.search(path)) or agent_file(path)

    for name in added:
        lists = [path for path, text in new.items() if not quiet(path)
                 and sum(bool(word(a).search(text)) for a in was) >= max(3, len(was) / 2) and not word(name).search(text)]
        if lists:
            todo.append(f"these files list other agents, but not {name}: {short(lists)}")
    if len(now) != len(was):
        count = where(new, re.compile(rf"\b{len(was)}\b[^.\n]{{0,25}}\bagents?\b"), lambda p: bool(HISTORY.search(p)))
        if count:
            todo.append(f"there are now {len(now)} agents, but {short(count)} still says {len(was)}")
    used = lambda uses: {f for use in uses.values() for kind in ("reads", "writes", "deletes") for f in use[kind]}
    for name in [*gone, *sorted(used(was) - used(now))]:
        left = where(new, word(name), lambda p: bool(HISTORY.search(p)))
        if left:
            todo.append(f"no agent {'is called' if name in gone else 'uses'} {name} any more, but it's still in {short(left)}")

    moved = {f for name in was.keys() & now.keys() if set(was[name]["writes"]) - set(now[name]["writes"])
             for f in set(now[name]["writes"]) - set(was[name]["writes"])}
    for path in [p for p in new if re.search(r"(^|/)(upgrad\w*|migrat\w*)[^/]*\.md$", p, re.I) and not agent_file(p)][:1]:
        todo += [f"an agent now writes `{f}` instead of its old file, but {path} doesn't tell existing users"
                 for f in sorted(moved) if f not in new[path]]
        # an agent that stops without its input will stop in every project that is past that point
        needs = {}
        for name in was.keys() & now.keys():
            for f in set(now[name]["reads"]) - set(was[name]["reads"]):
                if f in after["written"] and f not in new[path]:
                    needs.setdefault(f, []).append(name)
        todo += [f"{' and '.join(sorted(who))} now also reads `{f}`. Projects in progress may not have it, and {path} doesn't say so"
                 for f, who in sorted(needs.items())]

    # decisions
    is_adr = lambda p: re.search(r"(^|/)(adrs?|decisions?|decision-records)/(?:[^/]*?)\d+[^/]*\.md$", p, re.I)
    old_adrs, new_adrs = {p for p in old if is_adr(p)}, {p for p in new if is_adr(p)}
    todo += [f"{p} was already decided and has been {'edited' if p in new else 'deleted'}. Write a new ADR that replaces it instead"
             for p in sorted(old_adrs) if old[p] != new.get(p)]
    heads = [set(re.findall(r"^## .+", old[p], re.M)) for p in old_adrs]
    fresh, numbers = sorted(new_adrs - old_adrs), {}
    for p in new_adrs:
        numbers.setdefault(int(re.search(r"\d+", Path(p).name).group()), []).append(p)
    todo += [f"two ADRs share a number: {short(sorted(ps))}" for ps in numbers.values() if len(ps) > 1 and set(ps) - old_adrs]
    status = {p: re.search(r"status\W*(\w+)", new[p], re.I) for p in fresh}
    early = [Path(p).name for p in fresh if status[p] and status[p].group(1).lower() != "proposed"]
    if early:
        todo.append(f"new ADRs start as Proposed, because the team hasn't agreed yet: {short(early)}")
    for p in fresh:
        missing = set.intersection(*heads) - set(re.findall(r"^## .+", new[p], re.M)) if heads else set()
        if missing:
            todo.append(f"{p} has no {short(sorted(missing))}, which every other ADR has")
        index = [q for q in new if Path(q).parent == Path(p).parent and Path(q).stem.lower() in ("readme", "index")]
        if index and Path(p).name not in new[index[0]]:
            todo.append(f"{p} is not in {index[0]}")
    links = lambda uses: {(a, b) for a, use in uses.items() for b in use["to"]}
    if not fresh and (added or gone or moved or links(was) != links(now)):
        todo.append("agents, handovers or file names changed, but there is no new ADR")

    # what the project expects from every change
    if any(agent_file(p) or "rules" in Path(p).parts for p in changed):
        for title, pattern in {"changelog": r"(^|/)changelog[^/]*$", "tests": r"(^|/)(tests?|__tests__|spec)/"}.items():
            has = {p for p in new if re.search(pattern, p, re.I)}
            if has and not has & changed:
                todo.append(f"agents or rules changed, but the {title} didn't ({short(sorted(has), 1)})")
    old_tops = {Path(p).parts[0] for p in old}
    strays = sorted({p for p in new.keys() - old.keys() if Path(p).parts[0] not in old_tops})
    if strays:
        todo.append(f"new at the top level, is it meant to be there? {short(strays)}")
    for p in sorted(changed & new.keys()):
        for line in set(new[p].split("\n")) - set(old.get(p, "").split("\n")):
            if PRIVATE.search(line):
                todo.append(f"{p} mentions private tools: {line.strip()[:80]}")
    broken = [cc.Report(), cc.Report()]
    for report, root in zip(broken, (old_root, new_root)):
        cc.lint(root, report)
    todo += [f"{level} {place}: {message}" for level, place, message in broken[1].items
             if level != "PASS" and (level, place, message) not in broken[0].items]
    return list(dict.fromkeys(todo))


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder")
    parser.add_argument("--since", help="git commit, tag or branch to compare with")
    args = parser.parse_args()
    if args.folder == "selftest":
        return selftest()
    top = git(args.folder, "rev-parse", "--show-toplevel") if Path(args.folder).is_dir() else None
    if not top:
        parser.error(f"not a git project: {args.folder}")
    since = args.since or start_point(top)
    archive = git(top, "archive", "--format=tar", since, raw=True)
    if archive is None:
        parser.error(f"git doesn't know '{since}'")
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(tmp, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
        todo = still_open(Path(tmp).resolve(), Path(top).resolve())
    print("\n".join(f"OPEN  {item}" for item in todo))
    print(f"\n{len(todo)} open. Fix each one, or say in your report why it's fine." if todo else "Nothing left open.")
    for path in sorted(Path(top).glob("CONTRIBUTING*")) + sorted(Path(top).glob("docs/CONTRIBUTING*")):
        print(f"The project's own rules are in {path.name}. It asks for: {', '.join(COMMAND.findall(cc.read(path))) or 'see the file'}")
    return 1 if todo else 0


def selftest():
    agent = "---\nname: {0}\ndescription: Does the {0} work\n---\n{1}\n"
    names = ("plan", "code", "test", "ship")
    old = {f"{base}/{n}.md": agent.format(n, f"Read `docs/{names[i - 1] if i else 'idea'}.md`. Write `docs/{n}.md`. Hand over to {names[(i + 1) % 4]}.")
           for base in ("source/agents", ".claude/agents") for i, n in enumerate(names)}
    old |= {"docs/idea.md": "x", "README.md": "We have 4 agents: plan, code, test, ship.", "CHANGELOG.md": "# Changelog", "docs/upgrade.md": "x",
            "docs/adr/0001-a.md": "# A\n\nStatus: Accepted\n\n## Context\n\n## Why\n", "docs/adr/README.md": "0001-a.md", "rules/r.md": "See `docs/test.md`."}
    new = old | {"source/agents/audit.md": agent.format("audit", "Read `docs/ship.md`. Write `docs/audit.md`. Hand over to plan."),
                 "source/agents/test.md": old["source/agents/test.md"].replace("Write `docs/test.md`", "Write `docs/checks.md`"),
                 "source/agents/ship.md": old["source/agents/ship.md"].replace("Read `docs/test.md`", "Read `docs/test.md` and `docs/audit.md`"),
                 "docs/adr/0001-a.md": "changed", "docs/adr/0002-b.md": "Status: Accepted\n\n## Context\n", "map.md": "by crew-lead"}
    with tempfile.TemporaryDirectory() as tmp:
        for side, files in {"old": old, "new": new}.items():
            for path, text in files.items():
                (Path(tmp, side, path).parent).mkdir(parents=True, exist_ok=True)
                Path(tmp, side, path).write_text(text, encoding="utf-8")
        assert still_open(Path(tmp, "old"), Path(tmp, "old")) == [], "found something in an unchanged project"
        found = "\n".join(still_open(Path(tmp, "old"), Path(tmp, "new")))
    for expected in ("ship now also reads `docs/audit.md`", "test writes `docs/checks.md`, but no agent", "no other agent hands work to audit", "claude** has no audit",
                     "but not audit: README.md", "now 5 agents, but README.md:1", "`docs/checks.md` instead of its old file",
                     "0001-a.md was already decided", 'start as Proposed', "has no ## Why", "0002-b.md is not in", "but the changelog didn't",
                     "top level, is it meant to be there? map.md", "mentions private tools"):
        assert expected in found, f"did not report: {expected}\n{found}"
    print("selftest passed")


if __name__ == "__main__":
    sys.exit(main())
