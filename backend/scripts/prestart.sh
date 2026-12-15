#! /usr/bin/env bash

set -e
set -x

# Let the DB start
python app/backend_pre_start.py

# Run migrations
alembic upgrade head

# Create initial data in DB
python app/initial_data.py

# Import the legacy order spreadsheets once (skipped when inventory exists
# or no workbook is in IMPORT_DATA_DIR)
python app/import_data.py
