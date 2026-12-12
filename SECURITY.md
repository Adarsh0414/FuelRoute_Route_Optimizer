# Security and privacy notes

## Secrets

- Store `DJANGO_SECRET_KEY`, `GEOAPIFY_API_KEY`, and `ORS_API_KEY` only in an untracked local `.env` file or a deployment secret manager.
- `.env` is gitignored. Before pushing, inspect `git status` and staged files. Never include `.env`, database files, logs, review exports, API response dumps, or screenshots that reveal credentials.
- Rotate any key that is accidentally committed or shown in a recording. Deleting the visible text does not revoke an exposed key.
- The frontend and Postman collection intentionally contain no provider keys.

## Location data

- Start and finish location text is sent to Geoapify for geocoding. Result coordinates are sent to HeiGIT for route calculation. The browser requests map tiles from OpenStreetMap for the displayed viewport.
- The application does not create a trip-history database table or log raw user addresses/coordinates in its own code.
- For performance, geocoding results and route geometries are held in Django's in-process memory cache (hashed keys; geocoding TTL up to 7 days; route TTL up to 12 hours). Cache values contain coordinates/geometry and should be treated as sensitive while resident in memory. Restarting the local process clears the cache.
- Do not enable persistent/shared caching or analytics that include locations without first reviewing the privacy impact and updating the user notice.

## Application controls

- API payloads use DRF serializers, a 64 KiB request-body limit, safe upstream error messages and anonymous throttling (30 requests/hour by default).
- No permissive CORS policy is enabled; the dashboard and REST API are same-origin.
- External HTTP calls use bounded timeouts and limited retries. Provider keys are attached server-side only.
- Production settings require a non-placeholder secret and enable HTTPS redirect, secure cookies, HSTS, content-type nosniff and frame denial.
- The UI uses `textContent` for dynamic user/provider text instead of rendering those values as HTML.

## Production checklist

- Set `DJANGO_DEBUG=false`, use a fresh secret, set exact `DJANGO_ALLOWED_HOSTS`, and configure HTTPS and trusted origins.
- Use a production WSGI/ASGI server and a properly configured cache/store if deploying beyond a single process.
- Set rate limits appropriate to the deployment and provider quotas; 30/hour is only an assessment default.
- Keep dependencies updated and review Django, DRF, Geoapify, HeiGIT and OpenStreetMap terms before public/commercial use.
