# Smartsheet Timeline PDF

A ChatGPT and Codex skill for turning selected Smartsheet phases, activities, and milestones into a single 17 × 11-inch landscape PDF. The timeline uses two-month headers, January 1 dividers, and a repeatable calendar-year palette.

## Refresh a timeline from Smartsheet

1. Find **Smartsheet US** in the plugin directory and connect an account with access to your schedule.
2. Install the skill using one of the options below.
3. Start a new chat, share the link to your sheet, and ask:

   > Use the smartsheet-timeline-pdf skill and Smartsheet US to create a one-page timeline PDF from this sheet. Set up a profile for this sheet and keep the same year colors on later refreshes.

The connected workflow reads the saved schedule without a separate Smartsheet API token. A PDF refresh is read-only. The skill can also help with separately requested sheet edits.

### Install in ChatGPT

Clone or download this repository and ZIP just the `smartsheet-timeline-pdf` folder. From the repository root on macOS or Linux:

```bash
zip -r smartsheet-timeline-pdf.zip smartsheet-timeline-pdf
```

In eligible ChatGPT workspaces, open **Plugins → Skills → Add → Upload from your computer** and select the ZIP. Upload availability depends on your workspace settings. [ChatGPT Skills documentation](https://help.openai.com/en/articles/20001066-skills-in-chatgpt)

### Install in Codex

From the repository root, copy the entire skill folder into your user skills directory:

```bash
mkdir -p ~/.agents/skills
cp -R smartsheet-timeline-pdf ~/.agents/skills/
```

Start a new Codex chat and invoke `$smartsheet-timeline-pdf`. The copy includes the renderer and profile template. [Codex skill installation paths](https://developers.openai.com/api/reference/cli)

## Try the renderer locally

This example uses a fictional schedule and works without a Smartsheet connection. Run from the repository root with Python 3.9 or later:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install reportlab
python smartsheet-timeline-pdf/scripts/render_timeline.py \
  examples/sheet-summary.json \
  smartsheet-timeline-pdf/profiles/example.json \
  example-timeline.pdf --as-of 2026-01-15
```

### Use your own schedule

- Save a complete, unsampled Smartsheet US `get_sheet_summary` result as JSON. Use its `structuredContent` object. The [synthetic summary](examples/sheet-summary.json) shows the expected fields.
- Copy the [example profile](smartsheet-timeline-pdf/profiles/example.json) and set the sheet ID, title, column titles, and row IDs. The profile order controls the PDF order. Levels 0, 1, and 2 control emphasis and indentation. Use an optional `label` to shorten a row title.
- Select 1–24 dated rows spanning at most six calendar years. A row with identical start and finish dates appears as a milestone. Keep `palette_start_year` fixed between runs to preserve the color assigned to each calendar year.
- Run the renderer with your summary, profile, output path, and snapshot date. Use a fresh output filename for each refresh.

The [skill instructions](smartsheet-timeline-pdf/SKILL.md) cover sheet lookup, date columns, and checking the finished PDF.
