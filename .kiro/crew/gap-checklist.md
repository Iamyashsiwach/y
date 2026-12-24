# Gap checklist for an AI-DLC framework

Pick the areas you were asked about. These are questions, not a form to fill in.

**Install and upgrade**
- Does it keep the project's existing AGENTS.md, CLAUDE.md, Copilot instructions and settings?
- Can it be run twice safely? Upgraded without losing the user's edits? Removed cleanly?
- Does it work on Windows, in paths with spaces, behind a company proxy, without admin rights?
- Is there a health check that tells users what is wrong and how to fix it?

**Same result in every tool**
- Does each tool get every agent, skill and rule? If not, is that written down?
- Does anything rely on a feature only one tool has (hooks, helpers starting helpers, slash commands)?
- Where a tool can't enforce a rule, does the user know it is only advice there?

**Agents**
- Do two agents overlap, so the tool may choose the wrong one?
- Does each say when to use it, what it receives, what it returns and when to stop?
- What happens if a handover is missing, half finished or wrong? Who notices?
- Does anyone check the work other than the agent that did it?

**Workflow**
- Is there a short path for a small fix, or does everything go through every phase?
- Where does a human approve? Can an agent skip that? Can the human send work back?
- If the chat closes halfway, can someone else continue tomorrow, in a different tool?
- Do requirements trace through to design, code and tests?
- Does it handle old code, several repos, or one repo with many projects?
- What about after release: deployment, monitoring, incidents?

**Safety**
- Could text in a ticket, web page or code comment take over an agent?
- Which commands can agents run without asking? Can they reach secrets or production?
- Is there a record of who approved what?

**Proof and cost**
- Are agents tested on set tasks, or only by trying them by hand?
- Would anyone notice if a prompt edit made results worse?
- How much text is loaded into every chat before any work starts?
- Is there evidence it beats using the tool without the framework?

**Getting people to use it**
- Can a new person get a useful result in 15 minutes using only the README?
- Can a team add its own rules without editing the framework?
- Are versions, changes and owners clear?

**For comparison:** AWS's open-source AI-DLC (github.com/awslabs/aidlc-workflows) has five phases
(initialization, ideation, inception, construction, operation), human approval gates, an audit
trail, saved state, shorter workflows for small work, separate reviewer agents and a `doctor`
command. Something it has that this framework doesn't is a question to raise, not automatically a gap.
