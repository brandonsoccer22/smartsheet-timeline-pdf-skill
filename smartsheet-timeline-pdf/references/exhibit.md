# Reusable schedule exhibit

Use a native sheet for the working schedule and this local template for the engineering report. The exhibit uses 17 × 11-inch landscape paper, five colored sections and separate subtasks with a numbered key for each section. It reads dates from a saved sheet snapshot. Keep the source PDF as a visual reference.

For a configured project, [refresh directly from the API](api.md#bind-and-refresh-a-job). For a job with no personal token, use the connector workflow below or a saved workbook. Generated PDFs use an interim notice with the snapshot or export date. Keep the original engineer, license and professional review date specific to the document they came from.

## Prepare a schedule standard

A review or PDF request is read-only. The following native steps apply only after the user authorizes the corresponding changes.

1. Use [Save as New](https://help.smartsheet.com/articles/803778-copying-a-sheet) on the verified example to make a private working copy with rows and formatting. Exclude sharing, automations, notifications, attachments, comments, forms and links unless specifically needed. Check destination workspace access.
2. Clear project-specific names, actual progress and assignments in the copy. Replace project dates with reviewed starting inputs, preserving task order, hierarchy, durations, lags and the working calendar. Run the schedule input check. In a test copy, verify that changing an input shifts the expected dependent rows and leaves independent dates alone. Check calculated summary ranges.
3. Once reviewed, use [Save as Template](https://help.smartsheet.com/articles/522123-creating-using-templates) with sheet data and formatting. Keep the clean source for revisions. For a new job, use [private API creation](api.md#create-a-private-project) or **Use Template**. Verify each new ID and its dependencies before updating any dates. Large or unusual projects may need their own baseline.
4. A live [row report](https://help.smartsheet.com/learning-track/level-1-foundations/reports) can consolidate sheets with consistent columns. For a full group view, agree on a group value for every relevant task, including child rows. Filtering on titles alone misses activities. Report edits can change source sheets. Keep the [local comparison](workload.md) for read-only analysis.

### Revise a private template

After authorization, back up the maintenance sheet and record its ID and version. For individual reporting, append a blank **Assigned To** Contact List column to the maintenance sheet. Allow multiple contacts for shared tasks. Keep sample people out of the template. Verify existing values, formulas and dependency links before saving a new native template version with sheet data and formatting. Disable copied workflows, recipients and external links. Keep the previous version available for rollback. Existing projects stay separate.

Test a new private sheet from that version. Verify the column type, hierarchy and dependencies. Compare the rendered PDF with the same title, dates, layout and report date before and after assigning fictional contacts. The exhibit reads the mapped task and date columns. Keep assignments out of the PDF. After verification, select the new template with `uv run scripts/setup.py --change-template` and update private handoff notes separately.

### Verify a native template

- Check both direct and inherited workspace access. Before changing a new source, capture its version, columns, rows and structured predecessor links. For a downloadable backup, export Excel and Microsoft Project XML from Gantt. Verify the exports against the saved rows. Retain the original sheet. These exports do not capture every Smartsheet setting.
- Find the template in **Browse → Go to classic browse → Workspaces**, open its workspace and choose **Use Template**. A sheet-style link can fail for a template. For a connector operation, browse the workspace for sheets and templates together and check `resourceType: template`. Use `create_sheet` with `operation: from_template`, the template's `fromId`, a verified destination and `include: ["data"]`. A portfolio project template is a different asset.
- Test a new private instance. Match all task names, durations, dates and predecessor row numbers, types and lags against the template source. Resolve every link to a row in the new sheet. Shift independent inputs by different whole weeks. Check multi-predecessor tasks against the latest constraint, milestones against their timestamps, and parent spans against their children. Restore the inputs and compare all rows. Recheck the original version. Record any actual edits separately from the test.

## Render from an Excel export

For a standard grid and Gantt, Smartsheet's [native PDF export](https://help.smartsheet.com/articles/770623-exporting-sheets-reports-from-smartsheet) offers paper size, scale, logo, a header note and column selection. [Document Builder](https://help.smartsheet.com/articles/2481985-document-builder-map-columns-to-your-fillable-pdf) fills fields from rows. Use the Python renderer for grouped bars on shared lanes, numbered keys and the separate title block.

1. In Smartsheet, save and verify the job schedule. Choose **File → Export → Export to Microsoft Excel**. Keep the entire sheet in order, with the task, start and finish headers on the first line. The workbook contains the exported dates. The script does not recalculate dependencies or contact Smartsheet.
2. Use a private copy of the unbound layout and a separate project JSON as described below. For this offline command, set `sheet_id` to `null` and set `export_stem` to the workbook filename without `.xlsx`. For a variable project heading, the first task must match `project` ignoring case, or set `export_heading` to the exact first task after checking the source. Use a distinct filename and heading per project. This check cannot verify live sheet IDs.
3. With Python 3.10 or newer, install the libraries once in a virtual environment. Run from the skill directory. Substitute the export date, job files and a fresh output path.

```bash
python -m pip install openpyxl Pillow reportlab
python scripts/exhibit_from_export.py "North Plant.xlsx" layout.json project.json exhibit.pdf --as-of 2026-01-15
```

The output identifies the Excel export date. Verify the plot, labels and milestones as for a connected render. Re-export after any date change. Keep the workbook private.

## Prepare a numbered exhibit

Use Python 3.10+ with ReportLab and Pillow. Check `profiles/LOCAL.md` for the site-specific starting files. Otherwise adapt the fictional [layout](../templates/exhibit-layout.json) and [project fields](../templates/exhibit-project.json) to the actual project in a private folder. The [color file](../templates/exhibit-colors.json) stores year, quarter and month colors and the five section fills in display order.

1. Read task name and native start and finish columns for the entire sheet, following the version checks in SKILL.md. Use the connector's structured JSON with no filter or sampling. For this layout every row must be present. If the connector skips blank rows, obtain a complete authorized snapshot or resolve the discrepancy before binding.
2. The layout is independent of IDs and dates. Include every sheet row in order. Use exact `name` values except for an optional first `project_heading`. Leave `section` off headings and other rows intentionally omitted from the exhibit. Set `section` from 0 through 4 for plotted rows. Use `label` for a display-only correction. Mark confirmed milestones with `"milestone": true`. An ordinary one-day task remains a bar.
3. For each new copy, bind the layout once with its verified sheet ID. Reuse the resulting profile for date refreshes. The renderer checks IDs and names again. Review all structural differences before rebinding.
4. Create a private job JSON. Set `sheet_id` to the verified numeric ID to prevent using the wrong title block. Confirm the owner, project, location, exhibit number, two caption lines and title. Use a supplied PNG or JPEG via a local relative `logo` path under the job folder. Optional `firm_lines` allows four short lines. Keep the snapshot date separate from professional issuance or approval. The preview uses an interim-review notice.

```bash
python scripts/bind_exhibit.py summary.json layout.json rows.json --sheet-id 1001
python scripts/render_exhibit.py summary.json rows.json project.json exhibit.pdf --as-of 2026-01-15
```

Use fresh output names. Pass `--colors colors.json` to select a different palette. Confirm the print size and inspect one rendered page. Check section counts, names, numbering, milestones, short bars and the rightmost date. Each section numbers activities in sheet order. The renderer arranges them by date, places names inside bars only when they fit and uses numbers for shorter activities. The axis expands to complete calendar quarters, up to 36 months. If space runs out, review display labels or use another layout. Never silently remove activities to fit.
