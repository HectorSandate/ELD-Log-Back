from rest_framework import serializers
from .models import TripRecord


class TripInputSerializer(serializers.Serializer):
    origin              = serializers.CharField(max_length=255)
    pickup              = serializers.CharField(max_length=255)
    dropoff             = serializers.CharField(max_length=255)
    current_cycle_hours = serializers.FloatField(min_value=0, max_value=69, default=0)


class TripRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model  = TripRecord
        fields = ['id', 'origin', 'pickup', 'dropoff',
                  'current_cycle_hours', 'total_miles',
                  'total_trip_hours', 'days_required', 'created_at']
