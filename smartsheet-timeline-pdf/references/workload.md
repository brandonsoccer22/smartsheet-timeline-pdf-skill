# Compare one group across project schedules

Use [the workload renderer](../scripts/render_workload.py) for a separate, local HTML report. Switch groups in the file or print the selected view. It reads saved snapshots only. It creates no Smartsheet assets and needs no credentials.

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
