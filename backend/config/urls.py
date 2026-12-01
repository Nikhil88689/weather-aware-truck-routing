from django.conf import settings
from django.http import FileResponse, Http404
from django.urls import path, re_path

from trips.api import views


def spa_index(request):
    """Serve the React app for any non-API route (client-side routing)."""
    index = settings.FRONTEND_DIST / "index.html"
    if not index.exists():
        raise Http404("Frontend not built. Run `npm run build` in /frontend, or use the Vite dev server.")
    response = FileResponse(index.open("rb"), content_type="text/html")
    response["Cache-Control"] = "no-cache"
    return response


urlpatterns = [
    path("api/health", views.health),
    path("api/meta", views.meta),
    path("api/geocode", views.geocode),
    path("api/trips/plan", views.plan_trip),
    path("api/trips/heatmap", views.heatmap),
    re_path(r"^(?!api/).*$", spa_index),
]
