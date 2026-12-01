"""Input validation for the trip endpoints."""

from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

from ..services.geo import haversine_mi
from ..services.sampling import ALLOWED_INTERVALS_MI

MAX_LOAD_LB = 80_000
MAX_TRIP_MILES = 3_200  # straight-line; longer trips exceed the useful forecast window
MAX_DEPARTURE_AHEAD = timedelta(days=7)
DEPARTURE_GRACE = timedelta(hours=2)  # allow "now" submitted from a slightly stale form


class PlaceSerializer(serializers.Serializer):
    lat = serializers.FloatField(min_value=-90, max_value=90)
    lon = serializers.FloatField(min_value=-180, max_value=180)
    name = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class TripPlanSerializer(serializers.Serializer):
    origin = PlaceSerializer()
    destination = PlaceSerializer()
    departure = serializers.DateTimeField(help_text="ISO-8601 with timezone offset")
    load_lb = serializers.FloatField(min_value=0, max_value=MAX_LOAD_LB)
    interval_mi = serializers.ChoiceField(choices=ALLOWED_INTERVALS_MI, default=25)
    apply_hos = serializers.BooleanField(default=True)
    simulate_storm = serializers.BooleanField(default=False)

    def validate_departure(self, value):
        now = timezone.now()
        if value < now - DEPARTURE_GRACE:
            raise serializers.ValidationError("Departure time is in the past.")
        if value > now + MAX_DEPARTURE_AHEAD:
            raise serializers.ValidationError("Departure must be within 7 days — forecasts beyond that are not reliable.")
        return value

    def validate(self, attrs):
        o, d = attrs["origin"], attrs["destination"]
        distance = haversine_mi((o["lat"], o["lon"]), (d["lat"], d["lon"]))
        if distance < 1:
            raise serializers.ValidationError({"destination": "Origin and destination are the same place."})
        if distance > MAX_TRIP_MILES:
            raise serializers.ValidationError({"destination": f"Trips are limited to {MAX_TRIP_MILES:,} miles straight-line."})
        return attrs


class LineField(serializers.ListField):
    child = serializers.ListField(child=serializers.FloatField(), min_length=2, max_length=2)


class ScenarioSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["storm"])
    lat = serializers.FloatField(min_value=-90, max_value=90)
    lon = serializers.FloatField(min_value=-180, max_value=180)
    peak_time = serializers.DateTimeField()


class HeatmapSerializer(serializers.Serializer):
    scenario = ScenarioSerializer(required=False, allow_null=True)
    routes = serializers.ListField(child=LineField(min_length=2, max_length=1500), min_length=1, max_length=3)
    departure = serializers.DateTimeField()
    load_lb = serializers.FloatField(min_value=0, max_value=MAX_LOAD_LB)

    def validate_departure(self, value):
        now = timezone.now()
        if not (now - DEPARTURE_GRACE <= value <= now + MAX_DEPARTURE_AHEAD):
            raise serializers.ValidationError("Departure must be between now and 7 days ahead.")
        return value

    def validate_routes(self, routes):
        # Frontend sends [lon, lat] (GeoJSON order); convert to (lat, lon).
        converted = []
        for line in routes:
            pts = []
            for lon, lat in line:
                if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                    raise serializers.ValidationError("Coordinates out of range.")
                pts.append((lat, lon))
            converted.append(pts)
        return converted
