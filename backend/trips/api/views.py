from rest_framework.decorators import api_view, throttle_classes
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from ..services.geocoding import search_places
from ..services.heatmap import HOURS, build_heatmap
from ..services.risk import rules_as_dict
from ..services.scenario import StormScenario
from ..services.sampling import ALLOWED_INTERVALS_MI
from ..services.trip_planner import TRACTOR_TRAILER_TARE_LB, TripPlanner, TripRequest
from .serializers import MAX_LOAD_LB, HeatmapSerializer, TripPlanSerializer


class PlanThrottle(AnonRateThrottle):
    """Planning fans out to several upstream APIs, so it gets a tighter budget."""

    scope = "plan"
    rate = "20/min"


@api_view(["GET"])
def health(request):
    return Response({"status": "ok"})


@api_view(["GET"])
def meta(request):
    """Everything the UI needs to render forms and legends from a single source of truth."""
    return Response(
        {
            "risk_rules": rules_as_dict(),
            "intervals_mi": list(ALLOWED_INTERVALS_MI),
            "max_load_lb": MAX_LOAD_LB,
            "tare_lb": TRACTOR_TRAILER_TARE_LB,
            "heatmap_hours": HOURS,
        }
    )


@api_view(["GET"])
def geocode(request):
    query = request.query_params.get("q", "")
    near = None
    try:
        if "lat" in request.query_params and "lon" in request.query_params:
            near = (float(request.query_params["lat"]), float(request.query_params["lon"]))
    except ValueError:
        near = None
    return Response({"results": search_places(query, near=near)})


@api_view(["POST"])
@throttle_classes([PlanThrottle])
def plan_trip(request):
    s = TripPlanSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    d = s.validated_data
    trip = TripRequest(
        origin=(d["origin"]["lat"], d["origin"]["lon"]),
        destination=(d["destination"]["lat"], d["destination"]["lon"]),
        departure=d["departure"],
        load_lb=d["load_lb"],
        interval_mi=int(d["interval_mi"]),
        apply_hos=d["apply_hos"],
        simulate_storm=d["simulate_storm"],
        origin_name=d["origin"]["name"],
        destination_name=d["destination"]["name"],
    )
    return Response(TripPlanner().plan(trip))


@api_view(["POST"])
@throttle_classes([PlanThrottle])
def heatmap(request):
    s = HeatmapSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    d = s.validated_data
    scenario = d.get("scenario")
    overlay = StormScenario(scenario["lat"], scenario["lon"], scenario["peak_time"]) if scenario else None
    return Response(build_heatmap(d["routes"], d["departure"], d["load_lb"], overlay=overlay))
