# Reusable project PDF style

The [muted palette](../templates/muted.json) is a design sample. Confirm the final engineering exhibit against the selected PDF before calling it approved. A Smartsheet schedule alone does not establish the PDF colors, logos or exhibit markings.

```bash
python scripts/render_timeline.py summary.json profile.json timeline.pdf --as-of 2026-01-15 --period quarterly --style templates/muted.json
```

Copy the template to a private folder for a client. Keep it separate from sheet IDs and row selections so other projects can reuse the same style. Each field is optional. Omit `--style` for the original appearance.

| Field | Meaning |
| --- | --- |
| `year_colors` | A repeating list of `["#RRGGBB", "#RRGGBB"]` pairs for the background and year text, anchored to the profile's `palette_start_year`. Choose contrasting pairs. |
| `bar_colors` | Three `#RRGGBB` colors for level 0, 1 and 2 bars and milestones, in that order. |
| `logo` | A PNG or JPEG file such as `assets/mark.png` relative to and inside the template folder. The renderer fits it in the upper right and preserves its proportions. |
| `exhibit` | A short, single-line label such as `Exhibit A-2`. It replaces the page-size text at bottom right. Verify the identifier for each report. |

Use only supplied assets. Render the page and check the title, mark, year lettering and footer at print size. If the reference has additional drawings or pages, identify those separately.
