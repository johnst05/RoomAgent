<img src="street.svg" width="240" align="right" alt="">

# RoomAgent

Compare rooms you find, keep track of enquiries and plan viewings from one browser tab. RoomAgent runs on your computer. The core app works offline without accounts, paid APIs or an AI model.

**[Quick start](#quick-start) · [Try four rooms](#try-four-rooms) · [Import listings](#import-listings) · [Back up or upgrade](#back-up-or-upgrade) · [Contribute](CONTRIBUTING.md)**

## Quick start

You need [Python 3.10 or newer](https://www.python.org/downloads/) and a recent browser with JavaScript enabled. Extract the whole ZIP into a folder you can write to. Keep the files together.

**Windows** — Double-click **Start RoomAgent.cmd** inside the extracted folder. If you prefer a terminal, open one in the folder containing `app.py` and run `py -3 app.py --open`. If `py` is unavailable, try `python app.py --open`.

**macOS or Linux** — Open a terminal in the folder containing `app.py` and run `python3 app.py --open`.

Keep the terminal open while using RoomAgent. If the browser does not open, enter **http://127.0.0.1:8765/** in its address bar. Press **Ctrl+C** in the terminal to stop the app. Run the same command again to return to your saved rooms.

| If you see this | What to try |
| --- | --- |
| Python is missing or too old | Check `python --version` or `python3 --version`. Install Python 3.10+ and reopen the terminal. |
| Port 8765 is already in use | Check whether RoomAgent is already running. If another app uses that port, run `python app.py --port 0 --open` to choose a free one. |
| UTC instead of your local time | Choose your time zone in **Preferences**. If the time zone database is unavailable, run `python -m pip install tzdata`, restart and select your zone. UTC always works. |
| Workspace changed in another tab | Copy any unsaved text, reload and review the newer data before editing. |

Use the same Python command (`py -3`, `python3` or `python`) throughout.

## Try four rooms

1. On an empty shortlist, choose **Try 4 example rooms**. With the initial settings, one matches, one needs review and two are excluded. The furnished room costs £120 a week, or £520 a month. Adding £25 for bills brings it to £545.
2. Select **Prepare enquiry**. Edit and save a draft. Reopen it, tick the simulation box and choose **Record enquiry**. RoomAgent never sends a message.
3. Enter a fictional reply agreeing to a future time. Select **Record reply**, enter the agreed time and a fictional place, then confirm the simulation.
4. Check **Viewings**. Try adding busy time that overlaps the viewing. RoomAgent checks only the events you recorded here. It has no access to your calendar or travel times.
5. You can download an `.ics` calendar file. Example events are marked **DEMO**. Importing it is optional. Changes and cancellations stay local, so update any imported events yourself.

Examples are saved in this workspace and marked **Fictional**. Remove them individually when finished. To try a separate workspace, run `python app.py --data data/demo.json --open` after stopping the app.

## Make it yours

Open **Preferences** to change the monthly budget, commute limit, currency, time zone and optional name for drafts. The initial settings are £550 and 25 minutes. A fresh workspace has no preset area preferences. Area terms match whole words in the area or title and ignore case. Separate multiple areas with commas.

Choose one currency per workspace. The choices are GBP, EUR, USD, CAD, AUD, NZD, INR and ZAR. Changing the currency relabels every amount without converting it. Use a separate workspace for another currency.

| Decision | Meaning |
| --- | --- |
| Match | Known monthly rent and extras fit your budget, the area is present and the commute is within your limit. |
| Needs review | An area, commute or extra cost is unknown, with no known exclusion. |
| Excluded | The rent alone or total is over budget, the commute is too long or an excluded area matches. |

Weekly rent is multiplied by 52 and divided by 12, then rounded to two decimal places. Include recurring bills and any relevant taxes in extra costs. **Blank means unknown. Zero means included.** The deposit is shown separately. Preferred areas appear first within each decision, followed by lower monthly rent. These checks use what you enter. They cannot verify a listing or an advertiser.

Use **Edit listing** to correct a figure without losing a draft, reply or viewing. Changes to a room or your preferences leave existing messages intact. Review any draft before sending it yourself.

## Import listings

Select **Import** and choose a UTF-8 file or paste text. Review the text and format, then choose **Import listings**. A batch can contain 1–100 rooms and up to 60,000 characters. A validation error leaves the whole batch unsaved so you can correct it and retry.

CSV uses a header. Only `title` and `rent` are required. These examples illustrate the format. Imported rows are treated as ordinary listings, so use the built-in examples for a marked demo.

```csv
title,area,rent,period,bills,commute,deposit,url,notes
Garden room,North End,120,weekly,25,18,500,,"Desk, shared kitchen"
Attic room,West Park,510,monthly,,12,,,
```

JSON uses a list of objects with the same field names.

```json
[
  {"title": "Garden room", "area": "North End", "rent": 120, "period": "weekly", "bills": 25, "commute": 18},
  {"title": "Attic room", "rent": 510, "bills": null}
]
```

- Use plain numbers without currency symbols. Enter commute in minutes and bills per month.
- Use `weekly` or `monthly` for period. Omit the field or column for monthly rent by default.
- Use an HTTP or HTTPS listing link without credentials. The app does not fetch listing pages. Opening a link visits the external site.
- Imports skip duplicate links, ignoring fragments and trailing slashes. For rooms without a link, the app compares title, area, rent and period.
- Only import listings you have permission to use. A workspace backup has a different format.

## Back up or upgrade

RoomAgent saves changes to `data/workspace.json` unless you specify another path with `--data`. Choose **Data & privacy → Download backup** to save a copy of the current workspace, including your preferences, messages and appointments.

To restore a backup or try an existing v0.1 workspace, stop RoomAgent and keep the original safe. Create the `data` folder if needed. Put a **copy** of the JSON file there under a new name, such as `restored.json`. Start with that copy.

```sh
python app.py --data data/restored.json --open
```

Repeat that command to use the restored workspace. The Windows launcher opens the default `data/workspace.json`. Older workspaces retain their saved area filters. Review them in **Preferences**. If a file fails validation, RoomAgent leaves it unchanged. Only run one server per workspace file.

## Privacy and limits

RoomAgent is a single-user local application. Its server listens on `127.0.0.1` and has no account system. Use a trusted device. Do not expose it on a network or public server. Workspace files, downloads and backups are unencrypted. Keep them out of source control and shared folders. Avoid putting identity documents, payment details or secrets in the app.

There is no scraping, inbox access, automatic booking, payment handling or calendar synchronisation. A recorded reply reflects what you entered. Check details with the advertiser yourself.

### Optional alert extraction

If you already have Ollama and a suitable local model, run `python app.py --ollama-model YOUR_MODEL --open`. In **Import**, open **Extract from an alert with local AI**. Only the alert you submit is passed as source text to the Ollama service at `127.0.0.1:11434`. Check that your chosen model runs locally. Model configuration can affect where text is processed.

The result replaces the import text for editing. Review every field, especially the rent period and whether bills are included. You must separately choose **Import listings** to save it. The automated tests use simulated model responses.

## Accessibility and contributions

Use Tab and Shift+Tab to move through controls, Enter or Space to activate buttons, and Escape to close a dialog. Decisions have text labels. The interface supports narrow windows and announces updates. Feedback from people who use screen readers, keyboard navigation and browser zoom is welcome.

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup and test instructions and [CHANGELOG.md](CHANGELOG.md) for changes since v0.1. The Python rules live in `engine.py`, persistence and workflow in `workspace.py`, and the loopback server in `app.py`. The interface uses plain HTML, CSS, JavaScript and a local SVG illustration.

## Licence

[MIT](LICENSE) · Copyright © 2026 Johns Toms.
