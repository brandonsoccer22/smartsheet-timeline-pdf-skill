# Compare tasks by person or team

Use [the workload renderer](../scripts/render_workload.py) to generate an interactive HTML file from saved Smartsheet schedules. Open it in a browser, select a person or team and print the selected view if desired. Each file is a dated snapshot. Refresh it by reading the source sheets again. No sheet edits or new reports in Smartsheet are required.

## Start in chat

- Ask which projects to include if unclear. Use verified current schedules, one per project. Show the selected names and flag missing access, stale sources, duplicate versions and test sheets. Never assume a search found every project.
- **A team or a section** uses the agreed heading and its activities. Use the [group instructions](#choose-sources-and-rows) below. For a single team use `--group`. If the user wants a picker, map all requested groups and omit that switch.
- **A person** uses explicit assignments. Ask for clarification if a name might mean either a person or the whole team they lead. Never assign every activity in a section to its lead. If assignment data is missing, name the affected sheets and offer the section view. Never infer an empty workload or add columns on a read-only request.
- **Practice** uses `python scripts/demo_workload.py people.html`. It supplies fictional assignments across three projects without contacting Smartsheet. Choose Alex Morgan to see three projects overlap on February 15–19, 2027. Check that West Park row 5, “Final inspection,” needs an owner. Add `--person "Alex Morgan"` to generate a single-person file. Keep practice and live data separate.

## Check assignments

For each new live schedule and before filtering any workload report, use complete, unfiltered snapshots and the private profile described below. Run the check yourself. The HTML lists gaps without listing assignee names.

```sh
python scripts/render_workload.py people.json check.html north.json south.json --as-of 2027-01-15 --check-assignments
```

- Check each task, including milestones, named tasks without dates and dated rows without titles. Skip confirmed summary rows and blank spacers. A parent’s owner does not carry over to its children. Count shared work as covered if at least one person is assigned. Treat blanks, “TBD” and “Unassigned” as gaps. Confirm that free text identifies a person before counting it. A department alone is insufficient.
- If a sheet has no assignment column, keep its task and date snapshot and omit `assignee_column` in the check profile only. Report ownership as **unverified** and ask once where assignments are tracked. Exclude that source with a reason from person reports. Offer a team comparison.
- Report missing owners by project, parent block when available, row number and task. Ask in small batches, for example “Who should handle Final inspection at West Park? Are any of these rows intentionally unassigned, such as holidays?” Distinguish confirmed exceptions from open questions. Deliver the PDF regardless. Get explicit approval before editing and recheck after any approved changes.
- The full picker shows gap details. A single-person file shows only warnings and counts for unassigned work. Keep the detailed check private.

## Find one person's tasks or build a picker

1. Check the assignment column for each project, usually an Assigned To contact column. Ask before relying on a free-text field. Obtain a complete, unfiltered snapshot with the task title, native start and finish, and assignment field. Follow the [version and completeness checks](../SKILL.md#read-and-verify-the-target). For the [local API](api.md#other-reports), request the assignment field explicitly. With the connected app, pass the four exact titles to `get_sheet_summary`. If any rows are missing, resolve them or exclude the sheet with a reason. Preserve row IDs, row numbers and available parent IDs.
2. Prepare the profile privately. Match each snapshot by numeric sheet ID. Use the optional `columns` mapping shown in the group example for different scheduling headers. Keep a neutral report title and note. Do not include unrelated people's names in them.

```json
{
  "title": "Project assignments",
  "projects": [
    {"project": "North", "sheet_id": 1001, "assignee_column": "Assigned To"},
    {"project": "South", "sheet_id": 1002, "assignee_column": "Lead"},
    {"project": "West", "excluded_reason": "No assignment column."}
  ]
}
```

3. Preserve structured contacts when available. For text, use one full name per value. Semicolons and newlines separate multiple names. Use `"assignee_separator": ","` only for a verified comma-separated list where names do not themselves contain commas. Ask which contact is intended if two people have the same name. Use an exact name or an unambiguous contact address. Do not match a substring.
4. For a request about one person, use `--person` to include only their tasks. For a team-wide file with a person selector, use `--people`. The picker includes **all** people and their tasks in the downloaded file even when a single person is visible. Keep reports and snapshots private. Use a fresh filename.

```sh
python scripts/render_workload.py people.json selected.html north.json south.json --as-of 2027-01-15 --person "Alex Morgan"
python scripts/render_workload.py people.json picker.html north.json south.json --as-of 2027-01-15 --people
```

5. Check the scope and show any gaps. A shared task appears under each assigned person. Known parent summaries are skipped. If the connector omits hierarchy, check for assignments on summary rows before interpreting the totals. Tasks missing either date appear separately. Overlaps count distinct projects, preserve gaps and include both endpoints. They measure calendar concurrency. Hours, availability and effort are needed to assess capacity.

## Native Smartsheet option

A [Row Report](https://help.smartsheet.com/articles/529454-view-your-assigned-tasks) shows current source data. Use it for a live view. Use the HTML picker for private switching without changing a shared report. Only create or modify a saved report on request. Editing a task in the report can edit its source sheet.

1. Check existing reports, confirm the destination and list the exact source sheets. Include one current sheet per project. Avoid whole workspaces containing masters or old copies. For a test, select only the approved dummy sheets. New projects need to be added to an explicit source list.
2. Check each schedule for a matching **Assigned To** Contact List column. For shared work, allow multiple contacts. Perform the [assignment check](#check-assignments) on complete source schedules first. An assigned-only report hides gaps. If the connector omits parent IDs, recover them from a verified snapshot of the same sheet version by row ID or confirm summary rows separately. Never assume a blank assignment means a row is a heading.
3. Show the primary task, Sheet Name, Assigned To, Start and Finish. Include Duration and progress when useful. Sort by Start. In Grid view open **Filter** (or **1 Filter**), choose **Assigned To → has any of** for multiple contacts, clear the old selection, select the desired person, then choose **OK**. Choose **Current User** for each viewer's own tasks when their signed-in contact matches and they have source access. A saved person filter affects other report viewers.
4. With the Smartsheet connector, use `list_reports` before `create_report`. For a row report, use a sheet-only scope and set exactly one primary column. Map native Gantt start and finish fields (`ABSTRACT_DATETIME`) to report columns of type `DATE`. For a multi-contact field use `MULTI_CONTACT_LIST` and `HAS_ANY_OF` with the verified contact address. Prefer structured contacts. The renderer also recognizes complete connector entries written as `Name <address>, Name <address>`. Keep the default separator for this format.
5. Use `get_report` with scope, source sheets and object values. Page through all results. Reconcile the source sheet IDs, row IDs, task names, contacts and dates against the schedules. Count a shared task once per person and once in the combined total. Verify a second selection on an authorized test report and restore the requested view. Replacing a report definition clears omitted criteria, so preserve existing filters, grouping, sorting and summaries. If you cannot read them reliably, use the native filter menu.

## Choose sources and rows

1. Verify each project's sheet ID, path and project heading. Use one source per project. Check for older copies and combined production schedules. When a project lacks a current source, replace its `groups` with a short `excluded_reason` and omit its snapshot. The report shows that explanation and leaves the project out of all counts. Keep the project excluded until a current source is confirmed.
2. For each included source, capture a [direct API snapshot](api.md#other-reports) or use the SKILL.md version checks and capture an unfiltered, unsampled `get_sheet_summary` structured result with task names and native start and finish dates. Check every selected row by ID, title and displayed row number. Use sheet order even when the connector returns a sorted result.
3. Give the same group the same key across projects. Match the full section, including work packages that use the same team. Compare only the relevant people or groups. Keep external reviews separate unless the user includes them. Assign a person only when their responsibility is confirmed.
4. For an included project missing a group, omit only that group. The report identifies the coverage gap. Keep other caveats in the optional `note`. Check the note again at each refresh.

## Full sections and individual activities

For a full section, place `"summary": true` on its first row and list every dated child immediately after it, in consecutive sheet order. Check the hierarchy and last row against the next heading or sheet end at every refresh. The renderer flags internal gaps, reordered rows and dates outside the parent span. It cannot infer the boundary when a new activity is appended. Resolve any omitted blank rows or undated tasks before claiming complete coverage.

The summary bar determines the project's continuous date span, including any gaps between activities. Expand the activity count to inspect its rows. Expand before printing to include the details. For a group without a summary flag, each selected row contributes its own dates and gaps stay free.

## Example using fictional sheet and row IDs

```json
{
  "title": "Project schedule review",
  "projects": [
    {
      "project": "North",
      "sheet_id": 1001,
      "groups": {
        "Engineering": [
          {"id": 101, "name": "Engineering", "summary": true},
          {"id": 102, "name": "Site layout"},
          {"id": 105, "name": "Design drawings"}
        ],
        "Fabrication": [{"id": 103, "name": "Build"}, {"id": 104, "name": "Assembly"}]
      }
    },
    {
      "project": "South",
      "sheet_id": 1002,
      "columns": {"name": "Task", "start": "Start Date", "finish": "End Date"},
      "groups": {
        "Engineering": [{"id": 202, "name": "Design engineering"}]
      }
    },
    {
      "project": "West",
      "sheet_id": 1003,
      "excluded_reason": "Dates are out of date. Awaiting a revised schedule."
    }
  ]
}
```

The default columns are `Task Name`, `Start` and `Finish`. Project and activity order follow the profile. Row names must match sheet text. Use a fresh output filename.

```bash
python scripts/render_workload.py review.json review.html north.json south.json --as-of 2026-01-15
python scripts/render_workload.py review.json design.html north.json south.json --as-of 2026-01-15 --group Engineering
```

The full HTML includes every configured group, even when hidden. The optional `--group` includes only that group's chart and overlap list. Both modes include the profile note and available source links. Keep the file private.

## Interpret and check

Dates are inclusive. Each project counts once per day regardless of how many selected rows overlap. Each window lists a fixed set of simultaneous projects. Cross-check an overlap against the source rows and confirm that switching groups changes both the chart and the list. Check print preview before exporting.

Dates alone cannot establish overload. Confirm the packages that use the same crew or shop, any shipping or storage constraints, and the team's capacity before making that judgment.
