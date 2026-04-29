from rest_framework.views    import APIView
from rest_framework.response import Response
from rest_framework          import status

from .hos_calculator import HOSCalculator
from .geo_service    import geocode, get_route
from .serializers    import TripInputSerializer
from .models         import TripRecord


class PlanTripView(APIView):

    def post(self, request):
        ser = TripInputSerializer(data=request.data)
        if not ser.is_valid():
            return Response(ser.errors, status=status.HTTP_400_BAD_REQUEST)

        d = ser.validated_data

        # 1. Geocode all three addresses ─────────────────────────────────────
        try:
            orig_c = geocode(d['origin'])
            pkup_c = geocode(d['pickup'])
            drop_c = geocode(d['dropoff'])
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            return Response(
                {'error': f'Geocoding service error: {exc}'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        # 2. Get road distances ───────────────────────────────────────────────
        try:
            route = get_route([orig_c, pkup_c, drop_c])
        except Exception as exc:
            return Response(
                {'error': f'Routing service error: {exc}'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        # 3. HOS calculation ─────────────────────────────────────────────────
        calc = HOSCalculator(current_cycle_hours=d['current_cycle_hours'])
        calc.plan_trip(
            origin=d['origin'],
            pickup=d['pickup'],
            dropoff=d['dropoff'],
            dist_origin_pickup=route['leg_distances_miles'][0],
            dist_pickup_dropoff=route['leg_distances_miles'][1],
        )

        summary    = calc.get_summary()
        daily_logs = calc.get_daily_logs()

        result = {
            'coordinates': {
                'origin':  {'lat': orig_c[0], 'lng': orig_c[1], 'label': d['origin']},
                'pickup':  {'lat': pkup_c[0], 'lng': pkup_c[1], 'label': d['pickup']},
                'dropoff': {'lat': drop_c[0], 'lng': drop_c[1], 'label': d['dropoff']},
            },
            'route_geometry':    route['geometry'],
            'distances': {
                'leg1_miles':  round(route['leg_distances_miles'][0], 1),
                'leg2_miles':  round(route['leg_distances_miles'][1], 1),
                'total_miles': round(route['total_distance_miles'],   1),
            },
            'summary':    summary,
            'daily_logs': daily_logs,
            'all_events': [e.to_dict() for e in calc.events],
        }

        # 4. Persist ─────────────────────────────────────────────────────────
        TripRecord.objects.create(
            origin=d['origin'], pickup=d['pickup'], dropoff=d['dropoff'],
            current_cycle_hours=d['current_cycle_hours'],
            total_miles=summary['total_miles'],
            total_trip_hours=summary['total_trip_hours'],
            days_required=summary['days'],
            result_data=result,
        )

        return Response(result, status=status.HTTP_200_OK)
