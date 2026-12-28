# Smartsheet Timeline PDF

Start with a conversation. Give the project name, owner, location and starting dates. The skill can make a practice PDF, build a private schedule from a verified Smartsheet template, refresh a one-page timeline, or compare a team’s or person’s tasks across projects.

## Update in ChatGPT

If [GitHub is connected to ChatGPT](https://help.openai.com/en/articles/11145903-connecting-github-to-chatgpt) and this repository is available, try asking in chat.

> Update my installed smartsheet-timeline-pdf skill from https://github.com/brandonsoccer22/smartsheet-timeline-pdf-skill. Use the entire smartsheet-timeline-pdf folder on main, including its scripts and templates. Preserve my private settings. Check the installed version and confirm that demo_workload.py is present. If you can't update the installed skill, give me the latest skill ZIP and upload instructions.

The current version is **2.1.1**. Reading GitHub alone does not confirm an installation. If the skill was shared by someone else, you may need the owner to update it.

**Manual installation or update** — [Download the skill ZIP](https://github.com/brandonsoccer22/smartsheet-timeline-pdf-skill/releases/latest/download/smartsheet-timeline-pdf.zip). In ChatGPT, open **Plugins → Skills → Add → Upload from your computer**. Choose the downloaded ZIP, follow any review or replacement prompts and check which version is active. Use the named skill ZIP. GitHub's automatic source archives include the whole repository. [ChatGPT Skills help](https://help.openai.com/en/articles/20001066-skills-in-chatgpt)

### Try it without an account connection

Start a new chat and say

> Use Smartsheet Timeline PDF to make a practice project. Ask me for the project details and three starting dates, then make the PDF. Don't change anything in Smartsheet.

Use fictional answers. For example, try North Plant, Example District, North County, with design starting February 1, site preparation July 12 and assembly May 6, all in 2027. The one-page **TEST ONLY** PDF should show an August 15, 2027 finish. This uses fictional calendar-day durations and requires Python file execution. It creates no live sheet.

## See tasks across projects

Try the person picker without a Smartsheet connection.

> Make a practice workload report with a person selector. Give me the HTML file, tell me when three projects overlap for Alex Morgan and ask me about any work without an owner.

Alex has three projects scheduled for February 15–19, 2027. The skill should ask who handles “Final inspection” at West Park. This practice run leaves Smartsheet untouched.

For a real review, use any of these requests and identify the current sheets to include.

- “Show only tasks assigned to Alex Morgan across these projects. Flag missing assignments and overlapping project dates.”
- “Let me switch between assignees in one report.”
- “Check every work block for a missing owner. Ask me about the gaps one block at a time. Leave the sheets unchanged.”
- “Compare the full Engineering sections and let me expand each project’s activities.”

The [workload guide](smartsheet-timeline-pdf/references/workload.md) covers the read-only report, its assignment requirements and a live Smartsheet Row Report. If a sheet only has team headings, the assistant can compare those sections. Individual reporting requires explicit assignments. Keep the full selector private because it contains every person's tasks.

For a live view in Smartsheet, try this request.

> Create a native Row Report using only the two test sheets I name. Show each task, project, assignee and dates. Check for missing owners, then filter for one person and verify their shared tasks.

Use [the native report instructions](smartsheet-timeline-pdf/references/workload.md#native-smartsheet-option) to change the selection. Adding a contact column to the schedule keeps the branded timeline PDF layout intact.

## Use a real schedule

- **Create a project.** Connect Smartsheet US with your own account. Identify a native sheet template, its verified start tasks and an owner-only destination workspace. Ask the assistant to review the details before creating anything. The [connector workflow](smartsheet-timeline-pdf/references/chatgpt.md) depends on the available read and write actions. Reuse the template from its original workspace when creating similar projects. Each project gets its own separate sheet with new row IDs. Check the baseline for larger or different jobs. The public examples contain no live template or workspace.
- **Refresh an existing PDF.** Give the assistant the sheet link and ask for a one-page overview or a numbered [five-section exhibit](smartsheet-timeline-pdf/references/exhibit.md). A refresh reads the saved schedule. You can also supply a matching Excel export. Use your own private layout, logo and palette for a custom exhibit.
- **Compare workloads.** Ask for [a group's timeline across projects](smartsheet-timeline-pdf/references/workload.md). The HTML report shows overlaps and lets you expand individual activities. Overlapping dates alone cannot establish how many hours someone has available.
- **Check dependencies.** Ask which independent dates drive the schedule. The skill checks the native predecessor links and flags missing information for review.

Keep credentials out of chat. Use the connected app for hosted access. Store private mappings separately from the installed skill so you can update it safely.

## Local use with Codex or Claude Code

Open this repository and ask the assistant to follow [SKILL.md](smartsheet-timeline-pdf/SKILL.md). For a standalone installation use the released skill folder. With Python 3.10+ and [uv](https://docs.astral.sh/uv/getting-started/installation/), try these commands from a clean checkout.

```sh
cd smartsheet-timeline-pdf
uv sync --locked
uv run scripts/demo_project.py practice.pdf --project "North Plant" --owner "Example District" --location "North County" --design 2027-02-01 --site 2027-07-12 --assembly 2027-05-06
uv run scripts/render_timeline.py ../examples/sheet-summary.json profiles/example.json overview.pdf --as-of 2026-01-15
uv run scripts/demo_workload.py people.html
uv run python -m unittest discover -s tests
```

The [original example](examples/sheet-summary.json) uses a fictional sheet and [overview profile](smartsheet-timeline-pdf/profiles/example.json). Select 1–24 dated rows and keep the palette anchor year consistent across refreshes. Choose `--period quarterly` or `--period two-month`.

For live local work, follow [direct API setup](smartsheet-timeline-pdf/references/api.md). The masked prompt and terminal fallback save settings locally. Let the assistant prepare the private project profile and verify the template. Keep private files in the ignored profiles directory and generated reports in output. Never distribute a working folder containing credentials or project data.
