# Third-party services and libraries

FuelRoute uses or calls the following third-party components. Review their current license, attribution and service terms before redistribution or deployment.

| Component | Use in FuelRoute | Reference / notice |
|---|---|---|
| Django | Backend framework | https://github.com/django/django (BSD 3-Clause) |
| Django REST Framework | JSON API | https://github.com/encode/django-rest-framework (BSD 3-Clause) |
| python-dotenv | Load local `.env` values | https://github.com/theskumar/python-dotenv |
| Leaflet 1.9.4 | Browser map renderer, loaded from jsDelivr with SRI | https://leafletjs.com/ ; https://cdn.jsdelivr.net/npm/leaflet@1.9.4/ |
| OpenStreetMap contributors | Public map tile data | https://www.openstreetmap.org/copyright ; visible attribution is shown in the map |
| Geoapify | Forward and batch geocoding | https://www.geoapify.com/ and https://apidocs.geoapify.com/docs/geocoding/batch/ |
| HeiGIT / ORS-compatible API | Driving-route geometry/distance/duration | https://api.heigit.org/ and https://openrouteservice.org/ |

The dashboard UI is project-authored HTML, CSS and JavaScript. It does not clone or redistribute a third-party dashboard template. Leaflet is an external dependency; its license should be retained in any bundled/distributed copy if the CDN dependency is vendored later.

OpenStreetMap's standard tile service is a community-operated service with a usage policy and no production SLA. The project uses the canonical tile URL and visible attribution. Do not use the tile server for bulk tile download, offline map packs, prefetching, or high-volume production traffic.
