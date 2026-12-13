# Apply the Railway deployment patch

1. Stop the local Django server if it is running (`Ctrl+C`).
2. Extract this patch ZIP.
3. Copy the patch contents into the root of your existing `spotter-fuel-planner` project, keeping the same folders, and replace the matching `requirements.txt` and `config/settings.py`.
4. Do not replace `.env`, `.venv`, `db.sqlite3`, or the assessment CSV.
5. Install the new production dependencies locally:

   ```powershell
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements-dev.txt
   ```

   If `requirements-dev.txt` includes `-r requirements.txt`, this installs Gunicorn and WhiteNoise as well. Gunicorn is used by Railway on Linux; continue using `python manage.py runserver` locally on Windows.

6. Verify local development still works:

   ```powershell
   python manage.py check
   python manage.py test
   python manage.py runserver
   ```

7. Read `RAILWAY_DEPLOYMENT.md` before creating the Railway service.

This is a deployment patch, not a full source archive. It does not include secrets, the local database, or the CSV.
