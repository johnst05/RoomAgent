# Contributing to RoomAgent

You can help by checking setup instructions on a new computer, reporting a keyboard or screen reader issue, improving wording, writing a test or fixing a bug.

## Try a change safely

Use Python 3.10 or newer. Open a terminal in the folder containing `app.py`. If your computer uses `python3` or `py`, substitute that command for `python` below.

On Windows, or if your system lacks time zone data, install the time zone database for the calendar tests with `python -m pip install tzdata`. Then start an isolated workspace.

```sh
python app.py --data data/contributor-test.json --port 8766
```

Open [the test workspace](http://127.0.0.1:8766/) and load fictional examples. Keep your own listings in a separate workspace. Stop the server with Ctrl+C. Use a different filename for a fresh start.

## Check your work

Run `python -m unittest -v`. For browser changes, run `node --check ui.js` if Node.js is available. This checks syntax only. The app itself runs without Node.js. GitHub Actions also runs the Python tests on Linux, Windows and macOS and checks the JavaScript on Linux.

For interface changes, try the affected task in a browser.

- Use Tab, Shift+Tab, Enter and Space without a mouse. Check that focus stays visible and moves somewhere useful after saving, closing a panel or removing a listing.
- Try a narrow window and 200% zoom. Make sure text wraps and you can still reach every control.
- Check that field labels, match decisions and error messages make sense without colour. If you use a screen reader, check whether it announces changes and identifies which listing a button affects.
- Try a blank cost and a cost of zero. Check that the results distinguish unknown costs from included bills.
- For calendar changes, try overlapping appointments and a cancellation. Keep test events out of personal calendars.

## Report a problem or propose a change

Use the [bug report template](.github/ISSUE_TEMPLATE/bug_report.md) to describe the smallest example that reproduces the issue. For a security concern, use a private reporting channel provided by the maintainer. Keep sensitive details out of public issues.

For a pull request, keep the change focused. Explain who it helps, what changed and what you tested. Add a regression test for a bug when possible. Use fictional data and temporary files in tests. Keep the main workflow usable offline and preserve explicit user confirmation for recording enquiries and viewings.

Review `git status` and `git diff --cached` before committing. Keep personal CSV files, calendar exports, workspace backups, private messages and credentials out of commits, screenshots and reports. The default `data/` directory is ignored by Git. Custom paths may still be tracked.
