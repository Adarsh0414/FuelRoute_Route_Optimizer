# Deploy FuelRoute to Railway Free

This guide targets Railway's current Free plan. The Free plan is $0/month, includes $5 of monthly resource usage, does not require a payment card, and puts idle container services to sleep after roughly 5–10 minutes without outbound traffic. A sleeping app wakes when a request arrives, so the first visit can be slower. If the monthly usage credit is exhausted, the service stops until the next billing cycle or an upgrade. See https://docs.railway.com/pricing/free-plan.

## 1. Apply this deployment patch

Overlay these files onto the root of the existing repository:

- `requirements.txt`
- `config/settings.py`
- `.python-version`
- `scripts/railway_start.sh`

Keep your existing `.env`, `.venv`, local `db.sqlite3`, and CSV. Do not commit `.env` or the local database.

## 2. Push the deployment changes to GitHub

From the project root in PowerShell:

```powershell
git add requirements.txt config/settings.py .python-version scripts/railway_start.sh RAILWAY_DEPLOYMENT.md
git commit -m "Prepare FuelRoute for Railway deployment"
git push
```

## 3. Create the Railway service

1. Sign in at https://railway.com/ using GitHub.
2. Create a new project and choose **Deploy from GitHub repo**.
3. Select `Adarsh0414/FuelRoute_Route_Optimizer`.
4. Select the `main` branch.
5. Ensure the service root directory is the repository root (leave Root Directory blank or `/`).
6. Choose the Free plan. It does not have a subscription fee; resource usage is drawn from the included $5 monthly credit.

If Railway reports a Limited Trial/network restriction, connect and verify the GitHub account from Railway's verification page before testing external API calls: https://railway.com/verify.

## 4. Attach persistent SQLite storage

In the Railway project canvas:

1. Open the Django service.
2. Add a Volume.
3. Set its mount path to `/data`.
4. Save the volume.

On the Free plan, Railway currently allows one volume of up to 0.5 GB. This is ample for this project's SQLite database and imported station records. Volume data persists across deployments; the app's in-memory cache does not.

## 5. Add service variables

Under the Django service's Variables tab, add:

```text
DJANGO_DEBUG=false
DJANGO_SECRET_KEY=<a newly generated random Django secret>
DJANGO_ALLOWED_HOSTS=.up.railway.app,localhost,127.0.0.1
DJANGO_CSRF_TRUSTED_ORIGINS=https://*.up.railway.app
DJANGO_BEHIND_PROXY=true
DJANGO_SECURE_SSL_REDIRECT=true
DATABASE_PATH=/data/db.sqlite3
GEOAPIFY_API_KEY=<your Geoapify key>
ORS_API_KEY=<your HeiGIT routing key>
FUEL_PRICE_POLICY=min
DJANGO_LOG_LEVEL=INFO
```

Generate a new secret locally (do not paste it into GitHub or chat):

```powershell
python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"
```

After the app is live and Railway has generated its domain, tighten these two settings to the exact host/origin, for example `DJANGO_ALLOWED_HOSTS=fuelroute-production.up.railway.app` and `DJANGO_CSRF_TRUSTED_ORIGINS=https://fuelroute-production.up.railway.app`, then redeploy. Railway injects `PORT` automatically; do not set it manually.

## 6. Configure build and start commands

In the service Settings > Deploy:

- Build Command: leave blank (Railpack installs `requirements.txt`).
- Start Command:

```sh
sh scripts/railway_start.sh
```

The startup script:

1. Runs database migrations.
2. Collects static files for WhiteNoise.
3. Imports the supplied fuel CSV only when the persistent database has no stations.
4. Starts Gunicorn on Railway's injected `$PORT`.

The import is deliberately skipped on subsequent restarts/cold wakes after the data exists.

## 7. Configure health check and domain

- Healthcheck Path: `/api/v1/health/`
- Generate a Railway domain under Settings > Networking > Public Networking.
- Add that exact host to `DJANGO_ALLOWED_HOSTS` and its HTTPS origin to `DJANGO_CSRF_TRUSTED_ORIGINS`.

Railway uses a 2xx response from the health endpoint to confirm a deployment is ready. Health checks run during deployment, not as continuous monitoring.

## 8. Verify after deployment

Open the generated `https://...up.railway.app/` domain. Then verify:

- Dashboard and CSS load correctly.
- `GET /api/v1/health/` returns HTTP 200.
- A short US route returns a route and geometry.
- A longer route returns valid fuel-stop/cost results or a clear no-feasible-plan error.
- Railway logs show migrations and the first CSV import completed.

Do not expose the API keys in browser JavaScript, GitHub, Postman exports, screenshots, or Loom.

## 9. Cost and reliability notes

- Railway Free: $0/month subscription, $5 usage credit each month, no credit card required.
- Free container services sleep after around 5–10 minutes idle and cold-start on the next request.
- When the $5 monthly resource credit is exhausted, services stop until the next billing cycle or an upgrade.
- Free/Trial volumes are limited to 0.5 GB. Do not delete the volume or use the volume wipe action; that would delete the SQLite database.
- The trial's separate $5 grant lasts 30 days; it is not the same as the recurring Free-plan monthly credit.
- Hobby is not free: it has a $5/month minimum usage charge, with $5 of usage included.

For a low-traffic assessment demo, the Free plan is a reasonable starting point, but it is not an always-on production SLA.
