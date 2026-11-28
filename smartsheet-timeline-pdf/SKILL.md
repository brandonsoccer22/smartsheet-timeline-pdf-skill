---
name: smartsheet-timeline-pdf
description: Create or update an explicitly authorized Smartsheet schedule and regenerate its one-page landscape timeline PDF with two-month headers and consistent calendar-year colors. Prefer Smartsheet US and local rendering without Chrome.
---

# Smartsheet timeline PDF

Use Smartsheet US for live sheet operations and [the bundled renderer](scripts/render_timeline.py) for the custom PDF. The PDF is a snapshot. Regenerate it after edits when requested. Keep the existing year palette and January 1 dividers.

## Read and verify the target

- Load the connector's resource guide first. Resolve the exact sheet ID and permalink with `get_sheet_path`. Search ambiguous names and use workspace context.
- Read `get_sheet_version` and `get_columns`. Use the native scheduled date columns, usually tagged `GANTT_START_DATE` and `GANTT_END_DATE`, plus the task title. Read with `get_sheet_summary`, selecting those exact columns, and capture its full structured result. Capture the version again and repeat the read if it changed mid-snapshot. A connector can omit blank rows. A sampled result is incomplete. Narrow the read or use full API data when needed.
- Read-only requests need no sheet edits. Before an authorized edit, save a dated local snapshot of the relevant rows, schema, and version. Call it a data snapshot. It cannot restore the sheet's full configuration. Use versioned filenames so earlier files remain available.

## Create or update a sheet

- The connector can create a blank schedule and add or update authorized columns and rows. Use the installed connector's current preflight and write guidance. For an existing schedule, work on the explicitly approved sandbox. Verify its ID separately from the master before editing. Keep the master read-only and, if applicable, verify its version again afterward.
- When an exact duplicate is required, the connector's create-and-populate workflow is a data rebuild. It can lose native hierarchy, dependencies, formatting, and other configuration. If the connector has gained native copy support, use it. Otherwise use the direct Smartsheet API with separately authorized credentials, or ask the user to make the private copy in Smartsheet and provide its link. Prefer a private destination and omit sharing, workflows, recipients, cross-sheet references, cell links, and sheet hyperlinks. Verify the new ID, access, dates, predecessors, and automation state before writing to it.
- When grouping is requested, add or reuse a Text/Number column named `Start Period`. Keep the original Start and Finish columns and predecessor data. Adjust `[Start]` to the verified schedule column name. Use this column formula and verify sample dates at calendar boundaries and blank dates:

```text
=IF(ISDATE([Start]@row), YEAR([Start]@row) + " · 0" + (INT((MONTH([Start]@row) - 1) / 2) + 1) + " " + MID("Jan-FebMar-AprMay-JunJul-AugSep-OctNov-Dec", 7 * INT((MONTH([Start]@row) - 1) / 2) + 1, 7), "")
```

- Timeline view grouping is a view setting. If the connector has no setting for it, give the user **Timeline → Group → First by → Start Period**. The PDF generation does not rely on that setting.

## Generate and verify the PDF

1. Read the current saved sheet via the connector after any authorized writes. Save only the selected columns in a temporary JSON file containing the tool's `structuredContent` object. Treat row IDs as integers and preserve the supplied values. Keep this scratch file private.
2. Create a profile using [the synthetic example](profiles/example.json) as a template with the verified sheet ID, title, mapped columns, and selected phase and milestone row IDs in display order. Levels 0, 1, and 2 control emphasis and indentation. Keep `palette_start_year` fixed across refreshes. With a palette start year of 2023, 2023 is deep blue, 2024 amber-orange, 2025 dark green, 2026 light purple, and 2027 brick red. The five colors repeat. Verify the selection after major schedule changes. The renderer requires a single unambiguous row for every configured ID and reports missing or invalid dates.
3. Run the renderer with Python 3.9 or later and ReportLab installed. Use a dated filename in the requested project folder or the user's dated backup folder.

```bash
python scripts/render_timeline.py sheet-summary.json profile.json "Timeline - YYYYMMDD.pdf" --as-of YYYY-MM-DD
```

4. Check that the PDF is one 17 × 11-inch landscape page. Render a preview and check that the year dividers align with January 1, row labels fit, and tasks crossing years remain continuous. Share the PDF and the source sheet link with the requesting user. For a requested native workbook export, keep its filename distinct from the PDF and any JSON snapshot.

## Connector and API boundary

The Smartsheet US connector and the local renderer are sufficient to refresh this custom PDF from the existing sheet. No separate token is needed. The connector can also perform supported sheet and row changes. Check the tools available in the current session before assuming native duplication or Excel download is exposed.

Use the official API only if the task needs operations the connector lacks, such as [native sheet duplication](https://developers.smartsheet.com/api/smartsheet/openapi/sheets/sheet) or [downloading the native Excel export](https://developers.smartsheet.com/api/smartsheet/openapi/sheets/getsheet), and the user has authorized API access. Use authorized OAuth or a securely supplied token. Keep credentials out of the project folder, tool output, and saved snapshots.
