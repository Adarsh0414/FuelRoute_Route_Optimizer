"""Request/response validation for the public API."""
from decimal import Decimal
from rest_framework import serializers


class RoutePlanRequestSerializer(serializers.Serializer):
    start = serializers.CharField(max_length=300, trim_whitespace=True)
    finish = serializers.CharField(max_length=300, trim_whitespace=True)
    initial_fuel_price_per_gallon = serializers.DecimalField(
        max_digits=8, decimal_places=3, min_value=Decimal("0.01"), max_value=Decimal("10"),
        required=False, allow_null=True,
    )
    corridor_miles = serializers.FloatField(min_value=1.0, max_value=20.0, default=8.0)
    initial_station_radius_miles = serializers.FloatField(min_value=1.0, max_value=50.0,
                                                          default=15.0)
    price_policy = serializers.ChoiceField(choices=("min", "median"), required=False)

    def validate_start(self, value):
        if len(value.strip()) < 3:
            raise serializers.ValidationError("Enter a more specific US starting location.")
        return value.strip()

    def validate_finish(self, value):
        if len(value.strip()) < 3:
            raise serializers.ValidationError("Enter a more specific US destination.")
        return value.strip()
