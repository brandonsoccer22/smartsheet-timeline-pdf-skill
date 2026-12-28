# ChatGPT with a connected Smartsheet account

Use only actions available in the current chat. The skill includes fictional examples. The user supplies access through their connected account. Handle technical details for them and keep private files out of shared skill content. Never request a personal token in ChatGPT or use the hosted Python runtime to contact Smartsheet.

## Choose the source

- For practice, skip all connector actions and follow [the offline demo](../SKILL.md#practice-pdf-in-chatgpt-or-locally).
- For an existing schedule, verify the exact name, path and owner. Read only the data needed for the requested report. No creation or edits are needed.
- For a live project, confirm that the connected app can read the complete schedule, verify sharing, create from a native sheet template and update rows. If a required step is unavailable, stop before creation and explain what access or information is missing. A local assistant can use the [direct API workflow](api.md) separately.
- Follow the connector's current resource guide and approval steps. With Smartsheet US, start with `get_resource_guide` using `intents=["smartsheet-intelligence"]`. Tool names below refer to that connector.

## Work across projects

At project handoff and before filtering, [check assignments](workload.md#check-assignments). Read the assignment column if available. Ask who should handle unassigned tasks and which exceptions are intentional. If an entire sheet lacks the field, ask where the team records assignments once for that sheet.

For a team, an individual or an assignment picker, follow the [workload guide](workload.md). Use the current job sheets as sources. A cross-project review does not require access to the original template or any new project sheets. Check every selected source before claiming coverage. If a connected app omits rows or contact details, do not invent them or silently omit that project.

## Create a private project

1. Resolve the template and destination by name. Verify the asset is a sheet template and the destination is an owner-only workspace. Check all pages of `list_shares`, including inherited access where applicable. The template can stay in a different workspace from the destination. Confirm access to both. Check the destination for a duplicate name. No guessed IDs or sample destinations.
2. Use an approved schedule mapping or inspect the matching source sheet read-only to identify its heading, hierarchy, independent start dates and native dependencies. Use [the input review](../SKILL.md#review-a-schedule-for-reuse). Never infer a live mapping from the sample's task names. If a source cannot be verified, ask which standard to use.
3. [Collect and confirm](../SKILL.md#start-a-project-in-chat) the details, destination and approved cell changes. Use `create_sheet` once, with the verified workspace as container, `sheet.operation="from_template"`, `sheet.fromId` set to the native template ID, the reviewed name and `include=["data"]`. Exclude rules, recipients, attachments and links. If the result is uncertain, look for the new sheet before taking any further action.
4. Verify the returned ID, name, workspace, owner and all direct and inherited sharing. Check for automation and publishing if available and disclose any checks you could not perform. Stop if access is unclear or unexpected. Save a private before snapshot. Compare tasks, durations, hierarchy and predecessor links with the reviewed schedule. Use only IDs from the new sheet.
5. After any required confirmation, use `update_rows` for the approved heading and independent starts only. Leave finish dates, rollups, durations and dependencies to Smartsheet. Re-read the saved rows. Check the input dates, resulting finish, task identities and predecessor links. Report any calendar adjustment or mismatch. If creation succeeded and a later step failed, link the existing sheet and explain what remains.

## Produce the file

Use [the snapshot checks](../SKILL.md#read-and-verify-the-target) before rendering. Use Python with access to the bundled scripts and a private working folder. Preserve full numeric IDs and the connector's structured data. If the response is partial, resolve coverage before reporting. Never fabricate rows to fill a gap.

For a five-section exhibit, derive a private layout from the verified row order and sections. Follow [the binding and rendering steps](exhibit.md#prepare-a-numbered-exhibit). For a shorter overview, use [the timeline renderer](../SKILL.md#generate-and-verify-the-overview-pdf). Return the actual file, date of the snapshot and verified sheet link. A PDF failure does not require another sheet.
