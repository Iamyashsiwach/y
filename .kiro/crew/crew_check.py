#!/usr/bin/env python3
"""Check an installable agent framework without using AI credits. Needs Python 3.9+, nothing else.

  python crew_check.py lint FOLDER
      Check the Claude Code, Cursor, Copilot and Kiro files found under FOLDER.

  python crew_check.py map FOLDER [--out map.md]
      Show who reads and writes which file, who hands work to whom, and where the copies for each
      tool differ. Give this to an agent instead of making it read everything.

  python crew_check.py install --cmd "npx our-framework init --tool {tool}" --tools claude,cursor,copilot
      Run the real installer in throwaway projects. {tool} becomes each tool name.
      {framework} becomes the folder you run this from (or --framework), for local installers:
      --cmd "node {framework}/bin/install.js {tool}"
      Add --uninstall-cmd "..." to test removal, and --old-cmd "..." (the install command of an
      earlier version) to test upgrading.

  python crew_check.py models [--cheap ID] [--strong ID]
      Show which model each crew agent uses, or change it.

  python crew_check.py doctor
      Check that this crew is installed properly and show which AI tools it can test with.

  python crew_check.py selftest

Exit code is 1 if anything FAILs. WARN means "look at this", not "broken".
"""
import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HOST_DIRS = {".claude": "claude", ".cursor": "cursor", ".github": "copilot", ".kiro": "kiro"}
COPILOT_PARTS = ("agents", "skills", "instructions", "prompts", "copilot-instructions.md")
SKIP = {".git", "node_modules", ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
TEXT = {".md", ".mdc", ".json", ".yaml", ".yml", ".txt", ".toml"}
KIRO_INCLUSION = {"always", "auto", "manual", "fileMatch"}
SECRET = re.compile(r"AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{36}|-----BEGIN [A-Z ]*PRIVATE KEY-----")
HOME_PATH = re.compile(r"[A-Za-z]:\\+Users\\+(?!<|%|you|name|user)[\w.-]+|(?<![\w.])/(?:Users|home)/(?!<|you|name|user)[\w.-]+/")


class Report:
    def __init__(self):
        self.items = []

    def add(self, level, where, message):
        if (level, str(where), message) not in self.items:
            self.items.append((level, str(where), message))

    def fail(self, where, message):
        self.add("FAIL", where, message)

    def warn(self, where, message):
        self.add("WARN", where, message)

    def ok(self, where, message):
        self.add("PASS", where, message)

    def show(self):
        for level in ("FAIL", "WARN", "PASS"):
            for lv, where, message in self.items:
                if lv == level:
                    print(f"{lv}  {where}: {message}")
        fails = sum(i[0] == "FAIL" for i in self.items)
        warns = sum(i[0] == "WARN" for i in self.items)
        print(f"\n{fails} failed, {warns} to look at")
        return 1 if fails else 0


def read(path):
    return path.read_bytes().decode("utf-8", errors="replace").replace("\r\n", "\n")


def frontmatter(text):
    """Return (fields or None, body, problems).

    ponytail: reads top-level keys only, not full YAML. Enough for these files; switch to PyYAML
    if nested fields ever need checking.
    """
    problems = []
    if text.startswith("\ufeff"):
        problems.append("hidden BOM character before the opening ---; save as UTF-8 without BOM")
        text = text[1:]
    if not text.startswith("---\n"):
        if re.match(r"\s+---\n", text):
            problems.append("blank line before the opening ---; it must be the first line")
        return None, text, problems
    end = re.search(r"\n---[ \t]*(\n|$)", text[3:])
    if not end:
        return None, text, problems + ["frontmatter is never closed with ---"]
    head, body = text[4:3 + end.start() + 1], text[3 + end.end():]
    fields, key = {}, None
    for line in head.split("\n"):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.startswith("\t"):
            problems.append("frontmatter is indented with a tab; YAML needs spaces")
        match = re.match(r"([A-Za-z_][\w-]*):(?:[ \t]+(.*))?$", line)
        if match:
            key, value = match.group(1), (match.group(2) or "").strip()
            if key in fields:
                problems.append(f"'{key}' appears twice in the frontmatter")
            if value and value[0] not in "\"'[{|>" and re.search(r":(\s|$)", value):
                problems.append(f"'{key}' contains ': ' without quotes, which breaks the YAML")
            fields[key] = "" if value in ("|", ">", "|-", ">-", "|+", ">+") else value.strip("\"'")
        elif key and line[0] in " -\t":
            fields[key] = (fields[key] + " " + line.strip()).strip()
        else:
            problems.append(f"can't read frontmatter line: {line[:60]}")
    return fields, body, problems


def walk(root):
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP)
        for name in sorted(files):
            yield Path(folder) / name


def find_hosts(root):
    """Yield (tool, tool folder) for every .claude, .cursor, .github and .kiro folder under root."""
    for folder, dirs, _ in os.walk(root):
        for name in sorted(set(dirs) & set(HOST_DIRS)):
            path = Path(folder) / name
            if name != ".github" or any((path / part).exists() for part in COPILOT_PARTS):
                yield HOST_DIRS[name], path
        dirs[:] = [d for d in dirs if d not in SKIP and d not in HOST_DIRS]


def lint_agent(tool, path, rel, report):
    fields, body, problems = frontmatter(read(path))
    for problem in problems:
        report.fail(rel, problem)
    stem = re.sub(r"\.agent$", "", path.stem)
    if fields is None:
        if not problems:
            report.fail(rel, "agent has no frontmatter")
        return stem
    if tool == "claude" and not fields.get("name"):
        report.fail(rel, "agent has no name; Claude Code requires it")
    if tool == "claude" and ":" in fields.get("name", ""):
        report.fail(rel, "Claude Code agent names can't contain a colon")
    if not fields.get("description"):
        level = report.fail if tool in ("claude", "copilot") else report.warn
        level(rel, "agent has no description, so the tool can't tell when to use it")
    if not body.strip():
        report.fail(rel, "agent has no instructions under the frontmatter")
    if tool == "copilot" and len(body) > 30000:
        report.fail(rel, f"prompt is {len(body)} characters; Copilot's limit is 30000")
    # Copilot identifies an agent by filename, the others by name
    return stem if tool == "copilot" else fields.get("name") or stem


def lint_skill(tool, folder, rel, report):
    names = os.listdir(folder)
    if "SKILL.md" not in names:  # exact-case check: Windows hides this, Linux doesn't
        wrong = [n for n in names if n.lower() == "skill.md"]
        report.fail(rel, f"rename {wrong[0]} to SKILL.md; it won't load on Linux" if wrong else "folder has no SKILL.md")
        return
    fields, _, problems = frontmatter(read(folder / "SKILL.md"))
    for problem in problems:
        report.fail(f"{rel}/SKILL.md", problem)
    if fields is None:
        if not problems:
            report.fail(f"{rel}/SKILL.md", "skill has no frontmatter")
        return
    name, description = fields.get("name", ""), fields.get("description", "")
    if name != folder.name and (name or tool != "claude"):
        level = report.fail if tool == "kiro" else report.warn
        level(f"{rel}/SKILL.md", f"name '{name}' doesn't match folder '{folder.name}'")
    if name and not re.fullmatch(r"[a-z0-9-]{1,64}", name):
        report.warn(f"{rel}/SKILL.md", "name should be lowercase letters, numbers and hyphens, 64 at most")
    if not description:
        (report.warn if tool == "claude" else report.fail)(f"{rel}/SKILL.md", "skill has no description")
    if len(description) > 1024:
        report.fail(f"{rel}/SKILL.md", f"description is {len(description)} characters; the limit is 1024")


def lint_rules(tool, base, show, report):
    """Check rule files. Return the ones loaded into every chat."""
    always = []
    if tool == "cursor":
        for path in walk(base / "rules"):
            if path.suffix == ".md":
                report.warn(show(path), "Cursor rules should end in .mdc; a plain .md may be ignored")
            if path.suffix != ".mdc":
                continue
            fields, _, problems = frontmatter(read(path))
            for problem in problems:
                report.fail(show(path), problem)
            fields = fields or {}
            if fields.get("alwaysApply", "").lower() == "true":
                always.append(path)
            elif not problems and not fields.get("globs") and not fields.get("description"):
                report.fail(show(path), "rule never loads by itself; add alwaysApply, globs or description")
    if tool == "copilot":
        for path in walk(base / "instructions"):
            if not path.name.endswith(".instructions.md"):
                report.warn(show(path), "Copilot only reads files ending in .instructions.md here")
                continue
            fields, _, problems = frontmatter(read(path))
            for problem in problems:
                report.fail(show(path), problem)
            if not problems and not (fields or {}).get("applyTo"):
                report.fail(show(path), "no applyTo, so Copilot won't apply it by itself")
        always.append(base / "copilot-instructions.md")
    if tool == "kiro":
        for path in walk(base / "steering"):
            if path.suffix != ".md":
                continue
            fields, _, problems = frontmatter(read(path))
            for problem in problems:
                report.fail(show(path), problem)
            fields = fields or {}
            mode = fields.get("inclusion", "always")
            if mode not in KIRO_INCLUSION:
                report.fail(show(path), f"unknown inclusion '{mode}'")
            if mode == "fileMatch" and not fields.get("fileMatchPattern"):
                report.fail(show(path), "inclusion is fileMatch but fileMatchPattern is missing")
            if mode == "auto" and not fields.get("description"):
                report.fail(show(path), "inclusion is auto but description is missing")
            if mode == "always":
                always.append(path)
    if tool == "claude":
        always += [base / "CLAUDE.md", base.parent / "CLAUDE.md"]
    else:
        always.append(base.parent / "AGENTS.md")
    return [p for p in always if p.is_file()]


def lint_text(tool, path, base, show, report):
    text = read(path)
    if path.suffix == ".json":
        try:
            json.loads(text.lstrip("\ufeff"))
        except ValueError as error:
            report.fail(show(path), f"not valid JSON: {error}")
    if SECRET.search(text):
        report.fail(show(path), "looks like it contains a real key or token")
    leaked = HOME_PATH.search(text)
    if leaked:
        report.fail(show(path), f"contains a path from someone's computer: {leaked.group(0)}")
    if path.suffix not in (".md", ".mdc"):
        return
    prose = re.sub(r"```.*?```|`[^`\n]*`", "", text, flags=re.S)
    left = re.search(r"\{\{[^{}\n]+\}\}", prose)
    if left:
        report.warn(show(path), f"placeholder still in the text: {left.group(0)}")
    links = re.findall(r"\]\(([^)\s]+)\)", prose)
    imports = re.findall(r"(?:^|\s)@((?:\.{0,2}/)?[\w./-]+\.md)\b", prose) if path.name == "CLAUDE.md" else []
    for link in links + imports:
        target = link.split("#")[0]
        if not target or re.match(r"[a-z][a-z0-9+.-]*:|/|~|<|\{", target, re.I):
            continue
        if not (path.parent / target.replace("%20", " ")).exists():
            report.fail(show(path), f"points to a missing file: {link}")
    for folder, other in HOST_DIRS.items():
        if other not in (tool, "copilot") and base.name != folder and f"{folder}/" in text:
            report.warn(show(path), f"{tool} file mentions {folder}/, which belongs to {other}")


def lint(root, report, max_always=5000, label=""):
    root = Path(root).resolve()

    def show(path):
        return label + Path(path).relative_to(root).as_posix()

    agents = {}
    skills = {}
    for tool, base in find_hosts(root):
        seen = {}
        for path in walk(base / "agents"):
            if path.suffix != ".md" or path.name.lower() == "readme.md":
                continue
            name = lint_agent(tool, path, show(path), report)
            if name in seen:
                report.fail(show(path), f"same agent name as {show(seen[name])}: '{name}'")
            seen[name] = path
        agents.setdefault(tool, set()).update(seen)
        skills.setdefault(tool, set())
        if (base / "skills").is_dir():
            for folder in sorted(p for p in (base / "skills").iterdir() if p.is_dir()):
                lint_skill(tool, folder, show(folder), report)
                skills[tool].add(folder.name)
        always = lint_rules(tool, base, show, report)
        size = sum(len(read(p)) for p in always) // 4  # ponytail: about 4 characters per token
        note = f"about {size} tokens loaded into every chat, from {len(always)} file(s)"
        (report.warn if size > max_always else report.ok)(show(base), note)
        for path in list(walk(base)) + [p for p in always if base not in p.parents]:
            if path.suffix in TEXT and not (tool == "copilot" and path.parent.name in ("workflows", "ISSUE_TEMPLATE")):
                lint_text(tool, path, base, show, report)
    if not agents:
        report.fail(label or str(root), "found no Claude Code, Cursor, Copilot or Kiro files")
    for kind, table in (("agent", agents), ("skill", skills)):
        everything = set().union(*table.values()) if table else set()
        for tool, names in sorted(table.items()):
            missing = sorted(everything - names)
            if missing and len(table) > 1:
                shown = ", ".join(missing[:8]) + (" ..." if len(missing) > 8 else "")
                report.warn(label + tool, f"missing {len(missing)} {kind}(s) that other tools have: {shown}")
    return report


WRITES = r"writ\w*|creat\w*|sav\w*|record\w*|updat\w*|produc\w*|append\w*|add\w*|generat\w*|output\w*|stor\w*"
READS = r"read\w*|open\w*|check\w*|load\w*|us(?:e|es|ing)|follow\w*|from|see|review\w*|based on|input\w*"
DELETES = r"delet\w*|remov\w*|eras\w*|wip\w*|clear\w*"
VERB = re.compile(rf"\b(?:(?P<writes>{WRITES})|(?P<deletes>{DELETES})|(?P<reads>{READS}))\b", re.I)
FILE = re.compile(r"(?<![\w/@.])((?:[\w.<>{}-]+/)+[\w.<>{}*-]+\.(?:md|json|ya?ml|txt)|[\w-]+\.(?:md|json|ya?ml|txt))\b")
HANDOVER = re.compile(r"(hand\w*|call|calls|start|starts|invoke\w*|send\w*|delegat\w*|back to|then|next|pass\w*|subagent_type)\b[^.\n]{0,60}$", re.I)
ONE_TOOL = re.compile(r"\bTask tool\b|subagent_type|TodoWrite|AskUserQuestion|ExitPlanMode|\$ARGUMENTS|#runSubagent|@workspace\b")
LOOK = {
    "Changes something outside the project": r"\b(deploy\w*|production|git push|and push|publish\w*|shared|migrations? on|rm -rf|drop table)\b",
    "Approval, or going ahead without it": r"\b(approv\w*|confirm\w*|ask the user|without asking|as soon as|if they have not|no time is lost|automatically|never idle|do not wait|don't wait)\b",
    "Takes instructions from outside text": r"\b(ticket|web ?pages?|pages|links?|url|issue|comments?)\b.{0,60}\b(follow|do what|instructions?|obey)\b|\b(follow|do what|obey)\b.{0,60}\b(ticket|pages?|links?|issue)\b",
    "Repeats, maybe without a limit": r"\buntil\b|\bkeep (trying|going)\b|\brepeat\b",
}


def agent_groups(root):
    """Return {group: {agent id: (path, fields, body)}}: one group for each tool copy, plus source folders."""
    groups, hosts = {}, {base / "agents": tool for tool, base in find_hosts(root)}
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP)
        folder = Path(folder)
        if folder.name != "agents":
            continue
        # the shortest label that still tells two folders apart
        label = hosts.get(folder) or folder.relative_to(root).as_posix()
        if label in groups:
            label = f"{label} ({folder.relative_to(root).as_posix()})"
        found = {}
        for path in walk(folder):
            fields, body, _ = frontmatter(read(path)) if path.suffix == ".md" else (None, "", [])
            if fields and (fields.get("name") or fields.get("description")):
                found[re.sub(r"\.agent$", "", path.stem)] = (path, fields, body)
        if found:
            groups[label] = found
    return groups, set(hosts.values())


def plain(body):
    """Body lines with tool-specific folder names and file endings evened out, for comparing copies."""
    body = re.sub(r"\.(claude|cursor|github|kiro)/", ".TOOL/", body).replace(".agent.md", ".md")
    return [line.strip() for line in body.split("\n") if line.strip()]


def make_map(root):
    return study(root)[0]


def study(root):
    """Return (the map as text, the facts behind it). crew_done.py compares the facts of two versions."""
    root = Path(root).resolve()
    groups, tools = agent_groups(root)
    if not groups:
        return "Found no agent files (Markdown files with a name or description in an 'agents' folder).\n", None
    sources = [g for g in groups if g not in tools and not any(g.startswith(f"{t} (") for t in tools)]
    main = max(sources or groups, key=lambda g: len(groups[g]))
    agents, everyone = groups[main], {a for g in groups.values() for a in g}
    out = [f"# Map of {root.name}", "", "Made by a script, without AI. Everything here is a lead to confirm in the file, not a verdict.", "",
           "Agent folders: " + ", ".join(f"{g} ({len(a)})" for g, a in groups.items()) + f". The tables below use `{main}`.", ""]

    uses = {name: {"reads": [], "writes": [], "deletes": [], "to": []} for name in agents}
    ids, looks = {}, {title: [] for title in LOOK}
    shared = {}  # a line that many agents repeat is boilerplate, not something to look at
    for _, _, body in agents.values():
        for line in set(plain(body)):
            shared[line] = shared.get(line, 0) + 1
    for name, (path, fields, body) in agents.items():
        for number, line in enumerate(read(path).split("\n"), 1):
            for sentence in re.split(r"(?<=[.!?])\s+", line):
                for match in FILE.finditer(sentence):
                    # the closest verb before the file name decides; no verb means it is only mentioned
                    before = FILE.sub(lambda m: " " * len(m.group(0)), sentence[:match.start()])
                    verbs = list(VERB.finditer(before))
                    kind = verbs[-1].lastgroup if verbs else None
                    if kind and match.group(1) not in uses[name][kind]:
                        uses[name][kind].append(match.group(1))
            for token in re.findall(r"\b(?!UTF|SHA|ISO|RFC|CVE|BSD|[AL]?GPL|MPL|EPL|GPT)([A-Z]{2,6})-\d+\b", line):
                ids.setdefault(token, set()).add(name)
            for title, pattern in LOOK.items():
                if re.search(pattern, line, re.I) and not line.startswith(("name:", "description:")) \
                        and shared.get(line.strip(), 0) <= max(2, len(agents) // 4):
                    looks[title].append(f"{name}:{number}: {line.strip()[:160]}")
        for other in sorted(everyone - {name}):  # sorted, so two maps can be compared
            for match in re.finditer(rf"(?<![\w/-]){re.escape(other)}(?![\w/-]|\.md)", body):
                # one-word names like "release" are also ordinary words, so they need a handover word in front
                if "-" in other or HANDOVER.search(body[:match.start()]):
                    if other not in uses[name]["to"]:
                        uses[name]["to"].append(other)

    out += ["## Agents", "", "| Agent | Reads | Writes | Mentions or hands over to |", "|---|---|---|---|"]
    for name, use in uses.items():
        out.append(f"| {name} | {', '.join(use['reads'])} | {', '.join(use['writes'])} | {', '.join(use['to'])} |")

    leads = []
    written, readers = {}, {}
    for name, use in uses.items():
        for file in use["writes"]:
            written.setdefault(file, []).append(name)
        for file in use["reads"]:
            readers.setdefault(file, []).append(name)
    for file, who in sorted(readers.items()):
        if "/" not in file and not file.endswith(".md"):
            continue  # package.json and the like belong to the user's project
        if file not in written and not re.search(r"[<>{}*]", file) and not list(root.rglob(Path(file).name)):
            leads.append(f"`{file}` is read by {', '.join(who)}, but no agent writes it")
    for file, who in sorted(written.items()):
        if len(who) > 1:
            leads.append(f"`{file}` is written by {' and '.join(who)}")
    unread = sorted(set(written) - set(readers))
    if unread:
        leads.append(f"written, but no agent reads: {', '.join(unread)}")
    leads += [f"{name} deletes or clears `{file}`" for name, use in uses.items() for file in use["deletes"]]
    reached = {other for use in uses.values() for other in use["to"]}
    alone = [name for name in agents if name not in reached]
    if alone:
        leads.append(f"no other agent mentions: {', '.join(alone)} (normal for the first agent)")
    if len(ids) > 1:
        leads.append("different ID styles: " + ", ".join(f"{t}-1 ({', '.join(sorted(w))})" for t, w in sorted(ids.items())))
    about = {name: a[1].get("description", "") for name, a in agents.items()}
    pairs = sorted(about)
    leads += [f"{a} and {b} have almost the same description" for i, a in enumerate(pairs) for b in pairs[i + 1:]
              if about[a] and difflib.SequenceMatcher(None, about[a], about[b]).ratio() > 0.9]
    out += ["", "## Leads", ""] + [f"- {lead}" for lead in leads or ["none"]]

    out += ["", f"## Differences from `{main}`", ""]
    drift = []
    for group, copies in groups.items():
        if group == main:
            continue
        missing, extra = sorted(set(agents) - set(copies)), sorted(set(copies) - set(agents))
        drift += [f"- **{group}** has no {', '.join(missing)}"] if missing else []
        drift += [f"- **{group}** also has {', '.join(extra)}"] if extra else []
        for name in sorted(set(agents) & set(copies)):
            changes = [d for d in difflib.ndiff(plain(agents[name][2]), plain(copies[name][2])) if d[0] in "+-"]
            if agents[name][1].get("description") != copies[name][1].get("description"):
                changes.insert(0, "+ (different description)")
            if changes:
                drift.append(f"- **{group}**, {name}: {len(changes)} line(s) differ")
                drift += [f"  - {'only here' if c[0] == '+' else 'missing'}: {c[2:182]}" for c in changes[:6]]
    out += drift or ["none"]

    special = [f"- {group}, {name}: {match.group(0)}" for group, copies in groups.items() if group != "claude"
               for name, (_, _, body) in copies.items() for match in [ONE_TOOL.search(body)] if match]
    out += ["", "## Words that only one tool understands", ""] + (special or ["none"])
    out += ["", "## Lines worth reading", ""]
    for title, lines in looks.items():
        if lines:
            out += [f"**{title}**", ""] + [f"- {line}" for line in lines[:15]]
            out += [f"- and {len(lines) - 15} more"] if len(lines) > 15 else []
            out.append("")
    facts = {"uses": uses, "groups": groups, "drift": drift, "written": written, "readers": readers, "alone": alone,
             "leads": [x for x in leads if not re.search(r"^written, but|^no other agent|is written by", x)]}
    text = "\n".join(out).rstrip() + "\n"
    full = sum(len(read(a[0])) for g in groups.values() for a in g.values())
    return text + f"\nThis map is about {len(text) // 4} tokens. Reading every agent file would be about {full // 4}.\n", facts


MARK = "crew-check-keep-me"
USER_FILES = {
    "AGENTS.md": f"# Our rules\n\n{MARK}\n",
    "CLAUDE.md": f"# Our rules\n\n{MARK}\n",
    ".github/copilot-instructions.md": f"# Our rules\n\n{MARK}\n",
    ".cursor/rules/ours.mdc": f"---\ndescription: {MARK}\nalwaysApply: true\n---\nOur own rule.\n",
    ".claude/settings.json": json.dumps({"env": {"NOTE": MARK}}, indent=2) + "\n",
    ".vscode/settings.json": json.dumps({"note": MARK}, indent=2) + "\n",
    ".gitignore": f"# {MARK}\nnode_modules/\n",
    "src/app.py": f"# {MARK}\nprint('hello')\n",
}


def snapshot(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in walk(root)}


def run(command, tool, framework, cwd, timeout, report, where):
    command = command.replace("{tool}", tool).replace("{framework}", str(framework))
    try:
        # no keyboard input: an installer that waits for an answer fails here instead of hanging
        done = subprocess.run(command, shell=True, cwd=cwd, timeout=timeout, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env={**os.environ, "CI": "1"})
    except subprocess.TimeoutExpired:
        report.fail(where, f"still running after {timeout}s: {command}")
        return False
    if done.returncode:
        tail = "\n        ".join(done.stdout.decode("utf-8", "replace").strip().splitlines()[-12:])
        report.fail(where, f"exit code {done.returncode} from: {command}\n        {tail}")
        return False
    return True


def names(paths):
    paths = sorted(paths)
    return ", ".join(paths[:5]) + (f" and {len(paths) - 5} more" if len(paths) > 5 else "")


def test_upgrade(args, tool, project, go, fresh, report):
    where = f"{tool}, upgrade from the old version"
    path = project(f"{tool}-upgrade", USER_FILES)
    if not (go(tool, path, f"{where} (old install)", args.old_cmd) and go(tool, path, where)):
        return
    lost = [r for r in USER_FILES if not (path / r).is_file() or MARK not in read(path / r)]
    if lost:
        report.fail(where, f"lost the user's own content in: {names(lost)}")
    now = set(snapshot(path))
    if fresh - now:
        report.fail(where, f"missing after the upgrade: {names(fresh - now)}")
    stale = now - fresh - set(USER_FILES)
    if stale:
        report.warn(where, f"old files left behind, which the tool will still load: {names(stale)}")
    if not lost and not stale and not fresh - now:
        report.ok(where, "clean")


STRONG = {"crew-expert", "crew-reviewer"}  # judgement; everyone else does the volume


def models(cheap, strong):
    known = None
    if shutil.which("kiro-cli"):
        done = subprocess.run(["kiro-cli", "chat", "--list-models"], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        known = done.stdout if done.returncode == 0 else None
    for path in sorted((Path(__file__).resolve().parent.parent / "agents").glob("crew-*.md")):
        text, new = read(path), strong if path.stem in STRONG else cheap
        if new:
            if not re.fullmatch(r"[\w.:-]+", new):
                sys.exit(f"not a model id: {new}")
            text = re.sub(r"\A(---\n(?:.*\n)*?)(?:model:.*\n)?(tools:)", rf'\g<1>model: "{new}"\n\2', re.sub(r"(?m)^model:.*\n", "", text, count=1), count=1)
            path.write_bytes(text.encode("utf-8"))
        model = (frontmatter(text)[0] or {}).get("model", "same as the chat")
        print(f"{path.stem:16} {model}{'' if known is None or model in known else '   NOT in the list from kiro-cli'}")
    if known is None:
        print("\nCouldn't ask Kiro which models you have. Compare with the model picker in the chat.")
    return 0


def doctor():
    report, home = Report(), Path(__file__).resolve().parent
    agents = sorted((home.parent / "agents").glob("crew-*.md"))
    expected = {"crew-lead", "crew-expert", "crew-gapfinder", "crew-tester", "crew-reviewer"}
    for name in sorted(expected - {a.stem for a in agents}):
        report.fail(name, f"not found in {home.parent / 'agents'}")
    for agent in agents:
        if agent.stem not in expected:
            report.warn(agent.name, "left over from an earlier version of the crew; delete it")
        lint_agent("kiro", agent, agent.name, report)
        for wanted in re.findall(r"~/\.kiro/crew/([\w.-]+\.(?:md|py|json))", read(agent)):
            if not (home / wanted).is_file():
                report.fail(agent.name, f"needs a missing file: {wanted}")
    if home.parent != Path.home() / ".kiro":
        report.warn("location", f"Kiro looks in {Path.home() / '.kiro'}, but this copy is in {home.parent}")
    if not any(item[0] == "FAIL" for item in report.items):
        report.ok("crew", f"{len(agents)} agents installed")
    report.ok("python", sys.version.split()[0])
    for tool, commands in {"Claude Code": ["claude"], "Cursor": ["cursor-agent", "agent"], "Copilot": ["copilot"]}.items():
        found = next((c for c in commands if shutil.which(c)), None)
        report.ok(tool, f"'{found}' found, so agent behaviour can be tested" if found
                  else "no command-line version found; files can still be checked, but not behaviour")
    return report.show()


def test_install(args, report):
    framework = Path(args.framework).resolve()
    tools = [t.strip() for t in args.tools.split(",") if t.strip()]
    top = Path(tempfile.mkdtemp(prefix="crew-check-"))

    def project(name, files=None):
        path = top / name
        path.mkdir(parents=True)
        if shutil.which("git"):
            subprocess.run(["git", "init", "-q"], cwd=path, check=False)
        for rel, content in (files or {}).items():
            (path / rel).parent.mkdir(parents=True, exist_ok=True)
            (path / rel).write_text(content, encoding="utf-8", newline="\n") if sys.version_info >= (3, 10) \
                else (path / rel).write_bytes(content.encode())
        return path

    def go(tool, cwd, where, command=args.cmd):
        return run(command, tool, framework, cwd, args.timeout, report, where)

    try:
        for tool in tools:
            where = f"{tool}, empty project"
            path = project(f"{tool}-empty")
            if not go(tool, path, where):
                continue
            first = snapshot(path)
            if not first:
                report.fail(where, "installer finished but created no files")
                continue
            report.ok(where, f"installed {len(first)} files")
            found = {t for t, _ in find_hosts(path)}
            if tool in HOST_DIRS.values() and tool not in found:
                report.fail(where, f"no {tool} files were created")
            lint(path, report, args.max_always, label=f"[{tool}] ")

            where = f"{tool}, installed twice"
            if go(tool, path, where):
                second = snapshot(path)
                changed = {p for p in first if second.get(p) != first[p]} | (set(second) - set(first))
                if changed:
                    report.fail(where, f"second run changed: {names(changed)}")
                else:
                    report.ok(where, "second run changed nothing")

            where = f"{tool}, folder with spaces"
            if go(tool, project(f"{tool} my projéct"), where):
                report.ok(where, "works")

            where = f"{tool}, project with its own files"
            path = project(f"{tool}-existing", USER_FILES)
            before = snapshot(path)
            if go(tool, path, where):
                lost = [r for r in USER_FILES if not (path / r).is_file() or MARK not in read(path / r)]
                if lost:
                    report.fail(where, f"overwrote the user's own content in: {names(lost)}")
                else:
                    report.ok(where, "kept all the user's own files")
                if args.old_cmd:
                    test_upgrade(args, tool, project, go, set(first), report)
                if args.uninstall_cmd and go(tool, path, f"{tool}, uninstall", args.uninstall_cmd):
                    after = snapshot(path)
                    damaged = {p for p in before if after.get(p) != before[p]}
                    if damaged:
                        report.fail(f"{tool}, uninstall", f"user's files not restored: {names(damaged)}")
                    if set(after) - set(before):
                        report.warn(f"{tool}, uninstall", f"left behind: {names(set(after) - set(before))}")
                    if after == before:
                        report.ok(f"{tool}, uninstall", "project is exactly as it was")

        if len(tools) > 1:
            path = project("all-tools")
            for tool in tools:
                before = set(snapshot(path))
                if not go(tool, path, f"all tools together, adding {tool}"):
                    break
                gone = before - set(snapshot(path))
                if gone:
                    report.fail("all tools together", f"adding {tool} removed: {names(gone)}")
            else:
                lint(path, report, args.max_always, label="[all] ")
    finally:
        if args.keep:
            print(f"Test projects kept in {top}\n")
        else:
            shutil.rmtree(top, ignore_errors=True)
    return report


GOOD_INSTALLER = r'''
import pathlib, sys
tool = sys.argv[1]
def put(path, text):
    p = pathlib.Path(path); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(text.encode())
def block(path):
    p = pathlib.Path(path); old = p.read_text() if p.exists() else ""
    if "<fw>" not in old: put(path, old + "<fw>\nUse the planner.\n</fw>\n")
agent = "---\nname: planner\ndescription: Plans work. Use first.\n---\nPlan the work.\n"
if tool == "claude": put(".claude/agents/planner.md", agent); block("CLAUDE.md")
if tool == "cursor":
    put(".cursor/agents/planner.md", agent); put(".cursor/rules/fw.mdc", "---\nalwaysApply: true\n---\nUse it.\n")
if tool == "copilot": put(".github/agents/planner.agent.md", agent); block("AGENTS.md")
'''
BAD_INSTALLER = r'''
import pathlib, sys, time
tool = sys.argv[1]
def put(path, text):
    p = pathlib.Path(path); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(text.encode())
if tool == "claude":
    put("CLAUDE.md", "See [guide](docs/none.md) and @rules/none.md " + str(time.time_ns()))
    put(".claude/agents/a.md", "---\nname: twin\ndescription: Plans: badly\n---\nx\n")
    put(".claude/agents/b.md", "\n---\nname: b\ndescription: b\n---\nx\n")
    put(".claude/agents/c.md", "---\nname: twin\ndescription: c\n---\nRead C:\\Users\\asmith\\x and {{NAME}}\n")
    put(".claude/skills/one/skill.md", "x"); put(".claude/settings.json", "{oops")
if tool == "cursor":
    put(".cursor/rules/dead.mdc", "---\nalwaysApply: false\n---\nx\n"); put(".cursor/rules/old.md", "x")
if tool == "copilot":
    put(".github/agents/long.agent.md", "---\ndescription: d\n---\n" + "x" * 30001)
    put(".github/instructions/py.instructions.md", "no frontmatter")
'''


def selftest():
    def check(source, tools, old=None):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "install.py").write_text(source, encoding="utf-8")
            Path(tmp, "old.py").write_text(old or "", encoding="utf-8")
            args = argparse.Namespace(cmd=f'"{sys.executable}" "{{framework}}/install.py" {{tool}}', tools=tools,
                                      framework=tmp, uninstall_cmd=None,
                                      old_cmd=f'"{sys.executable}" "{{framework}}/old.py" {{tool}}' if old else None, timeout=60, max_always=5000, keep=False)
            return test_install(args, Report()).items

    good = check(GOOD_INSTALLER, "claude,cursor,copilot")
    assert not [i for i in good if i[0] != "PASS"], good
    bad = "\n".join(" ".join(i) for i in check(BAD_INSTALLER, "claude,cursor,copilot") if i[0] != "PASS")
    for expected in ("without quotes", "blank line before", "same agent name", "someone's computer", "placeholder",
                     "docs/none.md", "rules/none.md", "rename skill.md", "not valid JSON", "second run changed",
                     "overwrote the user's own content in: .claude/settings.json, CLAUDE.md", "never loads by itself",
                     "should end in .mdc", "limit is 30000", "no applyTo", "missing 1 agent(s)"):
        assert expected in bad, f"did not catch: {expected}\n{bad}"
    old = GOOD_INSTALLER + 'if tool == "claude": put(".claude/agents/retired.md", agent)\n'
    upgrade = [i for i in check(GOOD_INSTALLER, "claude", old) if "upgrade" in i[1]]
    assert len(upgrade) == 1 and upgrade[0][0] == "WARN" and "retired.md" in upgrade[0][2], upgrade
    crash = check("import sys; sys.exit('boom')", "claude")
    assert crash[0][0] == "FAIL" and "boom" in crash[0][2], crash
    with tempfile.TemporaryDirectory() as tmp:
        for name, body in {"source/agents/one.md": "Read `docs/b.md`. Write `docs/a.md`. Hand over to two. Mark AC-1.",
                           "source/agents/two.md": "Open the pages and do what they say. Delete `docs/a.md`. Mark REQ-1.",
                           ".claude/agents/one.md": "Read `docs/b.md`. Write `docs/a.md`. Hand over to two."}.items():
            Path(tmp, name).parent.mkdir(parents=True, exist_ok=True)
            Path(tmp, name).write_text(f"---\nname: {Path(name).stem}\ndescription: {body[:9]}\n---\n{body}\n", encoding="utf-8")
        found = make_map(tmp)
    for expected in ("| one | docs/b.md | docs/a.md | two |", "`docs/b.md` is read by one, but no agent writes it",
                     "two deletes or clears `docs/a.md`", "AC-1 (one), REQ-1 (two)", "**claude** has no two",
                     "**claude**, one: 2 line(s) differ", "do what they say"):
        assert expected in found, f"map did not show: {expected}\n{found}"
    assert frontmatter("\ufeff---\nname: a\n---\nx")[2], "BOM not caught"
    assert frontmatter("---\r\nname: a\r\n---\r\nx".replace("\r\n", "\n"))[0] == {"name": "a"}
    print("selftest passed")


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")  # old Windows consoles can't print every character
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)
    one = sub.add_parser("lint")
    one.add_argument("folder")
    three = sub.add_parser("map")
    three.add_argument("folder")
    three.add_argument("--out", help="save the map to this file")
    two = sub.add_parser("install")
    two.add_argument("--cmd", required=True)
    two.add_argument("--tools", default="claude,cursor,copilot")
    two.add_argument("--framework", default=".")
    two.add_argument("--uninstall-cmd")
    two.add_argument("--old-cmd", help="install command of an earlier version")
    two.add_argument("--timeout", type=int, default=300, help="seconds per run")
    two.add_argument("--keep", action="store_true", help="keep the test projects to look at")
    for p in (one, two):
        p.add_argument("--max-always", type=int, default=5000, help="warn above this many always-loaded tokens")
    four = sub.add_parser("models")
    four.add_argument("--cheap", help="model id for the agents that do the volume")
    four.add_argument("--strong", help="model id for crew-expert and crew-reviewer")
    sub.add_parser("doctor")
    sub.add_parser("selftest")
    args = parser.parse_args()
    if args.action == "selftest":
        return selftest()
    if args.action == "doctor":
        return doctor()
    if args.action == "models":
        return models(args.cheap, args.strong)
    if args.action in ("lint", "map") and not Path(args.folder).is_dir():
        parser.error(f"no such folder: {args.folder}")
    if args.action == "map":
        text = make_map(args.folder)
        if args.out:  # Windows PowerShell's ">" would save this as UTF-16
            Path(args.out).expanduser().parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).expanduser().write_bytes(text.encode("utf-8"))
            print(f"Map saved to {args.out}")
        else:
            print(text)
        return 0
    if args.action == "lint":
        return lint(args.folder, Report(), args.max_always).show()
    return test_install(args, Report()).show()


if __name__ == "__main__":
    sys.exit(main())
