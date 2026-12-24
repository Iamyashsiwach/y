# ADRs and the other documents a change needs

## When to write an ADR

Write one when the change settles a question that people could reasonably answer differently, and that
others will build on: a new or removed agent or phase, a changed handover or approval, a new
supported tool, a new file layout, a security rule. Also whenever the user asks.

A typo, a broken path or a missing copy needs no ADR.

## How

1. **Use the project's own style.** Look in `docs/adr`, `docs/decisions`, `adr` or `decisions`. If ADRs
   exist, copy their folder, numbering, headings and file naming exactly, and update their index.
   If there are none, use `docs/adr/0001-short-title.md` and the format below.
2. **Status is `Proposed`.** Only people accept an ADR. Leave deciders empty unless the user names them.
3. **Say what else was considered**, inside the project's own headings if it has no section for it. Use
   real options that you looked at, and say why each lost.
4. **Never rewrite an accepted ADR.** Write a new one that names the one it replaces. Mark the old one
   as replaced only once the new one is accepted, and only if the project does that.
5. Keep it to one page. Write it for someone who joins the team next year.

```
# 0001. Title that states the decision

Date: YYYY-MM-DD
Status: Proposed

## Context
What is happening, with file paths, and why it needs a decision now.

## Decision
We will ...

## Options considered
- Option: why it was not chosen.

## Consequences
What gets better, what gets worse, and what people must do differently.
```

## Other documents

Update these only if they exist and the change makes them wrong or incomplete: README tables and
counts, workflow rules, the changelog, upgrade notes. Existing users need an upgrade note when they
must do something, or when behaviour they rely on changes.
