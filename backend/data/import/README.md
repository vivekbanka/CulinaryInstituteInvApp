# Spreadsheet import folder

Put the legacy order workbooks here (any file names; they are recognised by content):

- the Cuisine order form ("Order Cuisine cell blocked.xlsx")
- the Pastry term planner ("OCTOBER 2023.xlsx")

`python app/import_data.py` (also run by `scripts/prestart.sh`) imports them once, only while
the database has no inventory items. `--dry-run` reports without saving. Rows that need a
human check are listed in `import-report.txt`.

The workbooks contain supplier prices: they are git-ignored and must not be committed.
