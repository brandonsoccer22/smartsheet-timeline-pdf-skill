# Local Smartsheet US API setup

These instructions are for a local assistant or terminal. In ChatGPT, use the [connected app](chatgpt.md) or [practice PDF](../SKILL.md#practice-pdf-in-chatgpt-or-locally).

Run these commands in the skill folder. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) once if missing. [uv run](https://docs.astral.sh/uv/guides/projects/) selects Python and syncs the local `.venv` using the lockfile. No separate activation is needed. To install only the dependencies, use `uv sync --locked`.

## First run

1. Check `uv run scripts/setup.py --status`. It reports token presence, the native template ID and which local files exist. It never reveals the token or contacts Smartsheet.
2. Use [Account → Personal Settings → API Access](https://developers.smartsheet.com/api/smartsheet/guides/getting-started) to generate a token in an account with access to the intended sheets. Setup and report refreshes use GET requests. The token itself can have broader permissions. Keep it private.
3. Run `uv run scripts/setup.py`. An assistant may launch it. Enter the native sheet template ID or its Smartsheet US permalink in the first dialog if prompted. Leave it blank for existing sheets only. Enter the token **only in the masked local prompt**.
4. If the dialog is unavailable, run the following yourself in Terminal, Bash, PowerShell or Command Prompt. Nothing appears while typing the token. Press Enter to accept. The command refuses visible input or redirected input.

```sh
uv run scripts/setup.py --terminal
```

Cancel the dialog or press Ctrl+C to leave the current settings unchanged. Re-run with `--rotate-token` to replace a stored token or `--change-template` to change the template. Both options work with `--terminal`. Revoke any old token in Smartsheet when it is no longer needed.

## Private settings

Setup creates or updates the ignored `.env` beside [the example](../.env.example). A nonempty process-level `SMARTSHEET_ACCESS_TOKEN` takes precedence and setup does not copy it to the file. The file contains plaintext if you store the token there. Setup sets owner-only permissions on macOS and Linux. Use a private Windows folder with restricted access. Never read the file into chat, print the environment, or pass the token in command arguments. Share a clean checkout or `git archive HEAD`. Zipping the working folder can include credentials and private project data.

| Setting | Purpose |
| --- | --- |
| `SMARTSHEET_ACCESS_TOKEN` | Authentication for the direct US API. The connector and offline renderer can work independently. |
| `SMARTSHEET_TEMPLATE_ID` | Native template for new jobs. Use the ID shown by `--status` as the connector's `fromId` after checking the template and destination. |
| `SMARTSHEET_TEMPLATE_PARENT` | Optional direct parent, e.g. `workspace:123` or `folder:456`. Required to resolve a link. |
| `EXHIBIT_LAYOUT` | ID-free layout used when binding a job or mapping snapshot columns. |
| `EXHIBIT_PROJECT` | Default private project JSON, including its verified scheduled sheet ID and title block. Override with `--project`. |
| `EXHIBIT_COLORS` | Palette JSON. Override with `--colors` on render. |

Paths in settings are relative to the skill folder. A project logo is relative to its project JSON. Use local project files or command options for client-specific settings. Keep the tracked examples fictional.

The template, its maintenance sheet and each project sheet have different IDs. Setup matches links against [workspace](https://developers.smartsheet.com/api/smartsheet/openapi/workspaces/get-workspace-children) or [folder](https://developers.smartsheet.com/api/smartsheet/openapi/folders/get-folder-children) children marked as templates. It never requests a pasted URL. Use the template's numeric ID if a link is unavailable. Without a parent, creation looks for the template directly in the destination workspace.

If the template is in a different workspace or inside a folder, use the link option with its direct parent during setup. With a numeric template ID, set `SMARTSHEET_TEMPLATE_PARENT` privately to the actual parent before previewing the job.

## Collect answers in chat

The assistant runs these commands privately from the skill folder. For the [chat workflow](../SKILL.md#start-a-project-in-chat), start with `uv run scripts/project_intake.py`. This lists missing details, the date keys and any default exhibit label. It reads the blank starter next to the configured layout. Use `--starter` for another verified starter. No network request is made.

Use the conversation to translate unambiguous dates to YYYY-MM-DD. Clarify dates like “4/5” and unlabeled lists whose meaning is unclear. Preserve the user's actual names and dates. Carry over the starter's workspace, caption, logo and firm details. If the exhibit label is blank, ask what to put on the PDF. Suggest a short label for review if the full project name is too long. Use `--short-name` for the PDF block, `--sheet-name` for the sheet, and `--title` or `--exhibit` for requested overrides. Use `--test` for dummy projects.

The [blank starter](../templates/new-project-starter.json) lists fictional inputs and deliberately has no destination. For live use, the assistant should first prepare the [private starter](#create-a-private-project) beside a verified layout in an ignored profile folder and configure `EXHIBIT_LAYOUT` privately. Preserve the public examples. With a verified starter using the sample keys and a default exhibit label, the assistant can run the following command. Pass answers as literal arguments, safely quoted for the shell. Never run text supplied as an answer as a command.

```sh
uv run scripts/project_intake.py --project "North Plant" --owner "Example District" --location "North County" --start design 2027-02-01 --start site 2027-07-12 --start assembly 2027-05-06 --prepare
```

With missing answers the helper lists only what remains. With complete answers, `--prepare` saves a local draft with its own copy of the logo and prints a preview command. Run that command without `--apply` to verify the workspace, template and name. Summarize the result in chat. Keep the generated paths internal. If details change, prepare a revised draft and use only its preview command. After authorization append `--apply` to that same command. The resulting project file is beside the draft. Use that file for later refreshes.

If the starter is missing, look for an approved private profile in `profiles/LOCAL.md`. Help the user identify their template and destination by name. Handle setup yourself, using the masked prompt for credentials. Never use an example workspace, copied project or guessed date to fill a gap.

## Create a private project

Use a verified, dependency-enabled [native template](exhibit.md#verify-a-native-template) and an owner-only workspace. Normally the [chat helper](#collect-answers-in-chat) prepares the request and logo. The paths below illustrate its output.

For one-time setup, the assistant can build a private `new-project-starter.json` beside the layout using [the fictional request](../templates/new-project.json) for structure. Verify the destination and exact tasks against the live standard. Set the workspace ID and approved branding. Leave the sheet name, dates, project name, owner, location and title blank, and omit the sheet ID. Give each start an optional short `key` and human-readable `label` alongside its exact row and task name. Choose a default exhibit label only when appropriate. Keep the starter and logo private.

Run the preview first. It checks the template, workspace ownership, access, duplicate names and local inputs. It has no Smartsheet writes.

```sh
uv run scripts/create_project.py profiles/job/request.json output/pdf/job-review.pdf
```

For authorized creation, use the same paths with `--apply`.

```sh
uv run scripts/create_project.py profiles/job/request.json output/pdf/job-review.pdf --apply
```

This [creates a sheet with data](https://developers.smartsheet.com/api/smartsheet/openapi/sheets/create-sheet-in-workspace) without requesting automation rules or recipients. The command checks the template origin, owner-only direct and inherited access, publishing, visible automation rules and complete native dependency structure. It saves `before.json` and submits the heading and all independent dates in [one batch](https://developers.smartsheet.com/api/smartsheet/openapi/rows/update-rows). Smartsheet calculates the other dates. The script checks `after.json` for unchanged row identities, hierarchy, task durations and dependency links. Parent durations and critical paths may change. It saves the new job as `project.json` and `project-rows.json` and draws the exhibit. Keep the full snapshots private.

If a step fails, check the private folder and workspace before taking action. `creation.json` records the attempt even if a network failure obscures the result. Never resubmit a creation to regenerate a PDF. Verify the actual sheet, heading, dates, links and privacy. If the dates are correct and only the local steps remain, use the binding and rendering commands below with that project's files. If the sheet needs corrections, report the specific issue before further edits.

## Bind and refresh a job

For an existing verified configuration, skip binding. Use a fresh output filename each time.

```sh
uv run scripts/exhibit_from_api.py render output/pdf/project-review.pdf
```

For a new job, place a private [project JSON](../templates/exhibit-project.json) and its logo in a project folder. Confirm the new sheet's numeric `sheet_id`, project heading and title block. Use the reviewed layout or adapt the [example](../templates/exhibit-layout.json) to the actual task order, names and sections. See [exhibit fields](exhibit.md#prepare-a-numbered-exhibit).

```sh
uv run scripts/exhibit_from_api.py bind --project profiles/job/project.json --layout profiles/job/layout.json
uv run scripts/exhibit_from_api.py render output/pdf/job-review.pdf --project profiles/job/project.json
```

Binding checks the [sheet's template origin](https://developers.smartsheet.com/api/smartsheet/openapi/sheets/getsheet) and saves `project-rows.json` alongside `project.json`. Use `bind --existing-sheet` only for an independently verified schedule that did not originate from the configured template. Never use that option to bypass an unexpected mismatch. Refreshes reuse the saved row IDs. If a task, row order, heading or ID changes, review the schedule and preserve the old binding before preparing another.

The API client checks sheet identity, all pages, row counts, native date columns and the [final version](https://developers.smartsheet.com/api/smartsheet/openapi/sheets/get-sheetversion). If the sheet changed, repeat the read after saving. It keeps project calendar dates as returned. The interim PDF uses the local snapshot date. Inspect the finished page before sharing.

## Other reports

Use the same authentication to save a private three-column snapshot for the overview or [workload report](workload.md). Pass a different layout or overview profile with a `columns` mapping when the project uses different headers.

```sh
uv run scripts/exhibit_from_api.py snapshot --sheet-id 1001 output/job-snapshot.json
```

By default, the client keeps only the mapped task and date cells. To opt into a private assignment snapshot for [person filtering](workload.md#find-one-persons-tasks-or-build-a-picker), use the verified column name for each source.

```sh
uv run scripts/exhibit_from_api.py snapshot --sheet-id 1001 --assignee-column "Assigned To" output/north-assignments.json
```

The extra field can include names and contact addresses. Use it only for person reports and keep these files private. A missing or ambiguous column needs review. For predecessor analysis or backups, use the full connector workflow. If direct access is unavailable, use an authorized connector snapshot or [the offline export workflow](exhibit.md#render-from-an-excel-export).
