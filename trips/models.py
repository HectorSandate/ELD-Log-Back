from django.db import models


class TripRecord(models.Model):
    origin               = models.CharField(max_length=255)
    pickup               = models.CharField(max_length=255)
    dropoff              = models.CharField(max_length=255)
    current_cycle_hours  = models.FloatField(default=0)
    total_miles          = models.FloatField(null=True, blank=True)
    total_trip_hours     = models.FloatField(null=True, blank=True)
    days_required        = models.IntegerField(null=True, blank=True)
    result_data          = models.JSONField(null=True, blank=True)
    created_at           = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Trip {self.pk}: {self.origin} → {self.dropoff}"
