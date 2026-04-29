"""
FMCSA HOS calculator for property-carrying CMV drivers.
Rules implemented (70-hour/8-day cycle):
  - 11-hour driving limit per duty window
  - 14-hour duty window from first on-duty activity
  - 30-minute mandatory break after 8 cumulative driving hours
  - 10-hour consecutive rest required to reset daily clocks
  - Fuel stop every 1,000 miles (30 min, on-duty)
  - 1-hour on-duty stop per pickup / delivery
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Optional
import math


# ── Status constants ────────────────────────────────────────────────────────
OFF_DUTY  = 'off_duty'
SLEEPER   = 'sleeper'
DRIVING   = 'driving'
ON_DUTY   = 'on_duty_not_driving'


@dataclass
class LogEvent:
    status:     str
    start_hour: float   # hours from trip epoch (start of day 1)
    duration:   float   # hours
    location:   str
    remarks:    str = ''

    @property
    def end_hour(self) -> float:
        return self.start_hour + self.duration

    def to_dict(self) -> dict:
        return {
            'status':     self.status,
            'start_hour': round(self.start_hour, 4),
            'end_hour':   round(self.end_hour,   4),
            'duration':   round(self.duration,   4),
            'location':   self.location,
            'remarks':    self.remarks,
        }


class HOSCalculator:
    """
    Simulates a driver's day on a timeline, inserting mandatory stops
    whenever an HOS constraint is hit, then returns per-day log buckets.
    """

    # ── HOS limits ──────────────────────────────────────────────────────────
    DRIVING_LIMIT    = 11.0    # h  max driving per duty window
    WINDOW_LIMIT     = 14.0    # h  max on-duty window (resets with 10-hr rest)
    REST_REQUIRED    = 10.0    # h  consecutive rest to reset daily clocks
    BREAK_THRESHOLD  = 8.0     # h  cumulative driving before break needed
    BREAK_DURATION   = 0.5     # h  30-minute break
    FUEL_INTERVAL    = 1000.0  # mi miles between fuel stops
    FUEL_DURATION    = 0.5     # h  30-minute fuel stop
    STOP_DURATION    = 1.0     # h  1-hour pickup / delivery
    SPEED            = 65.0    # mph average road speed

    def __init__(self, current_cycle_hours: float = 0.0):
        self.events: List[LogEvent] = []

        # ── Wall-clock state ─────────────────────────────────────────────
        self.clock          = 0.0   # hours from trip epoch
        self.odometer       = 0.0   # total miles driven
        self.miles_since_fuel = 0.0

        # ── Daily HOS state (reset after REST_REQUIRED hours off) ────────
        self.window_open_at: Optional[float] = None   # clock time window began
        self.driving_today  = 0.0   # driving hours in current window
        self.driving_since_break = 0.0   # driving hours since last 30-min break

        # ── Rolling 70-hr cycle (does NOT reset with daily rest) ─────────
        self.cycle_hours = current_cycle_hours

    # ── Private helpers ──────────────────────────────────────────────────────

    def _open_window(self):
        """Mark start of duty window if not already open."""
        if self.window_open_at is None:
            self.window_open_at = self.clock

    def _h_drive_remain(self) -> float:
        return max(0.0, self.DRIVING_LIMIT - self.driving_today)

    def _h_window_remain(self) -> float:
        if self.window_open_at is None:
            return self.WINDOW_LIMIT
        return max(0.0, self.WINDOW_LIMIT - (self.clock - self.window_open_at))

    def _h_break_remain(self) -> float:
        return max(0.0, self.BREAK_THRESHOLD - self.driving_since_break)

    def _emit(self, status: str, duration: float, location: str, remarks: str = ''):
        if duration < 0.001:
            return
        self.events.append(LogEvent(
            status=status,
            start_hour=self.clock,
            duration=duration,
            location=location,
            remarks=remarks,
        ))
        self.clock += duration

    def _take_rest(self, location: str):
        """10-hour mandatory sleeper rest. Resets daily HOS clocks."""
        self._emit(SLEEPER, self.REST_REQUIRED, location,
                   'Mandatory 10-hr sleeper rest (§ 395.3(a)(1))')
        self.window_open_at      = None
        self.driving_today       = 0.0
        self.driving_since_break = 0.0
        # cycle_hours intentionally NOT reset (only 34-hr restart does that)

    def _take_break(self, location: str):
        """30-minute mandatory break. Resets driving-since-break clock."""
        self._emit(ON_DUTY, self.BREAK_DURATION, location,
                   '30-min mandatory break (§ 395.3(a)(3)(ii))')
        self.cycle_hours        += self.BREAK_DURATION
        self.driving_since_break = 0.0

    def _take_fuel(self, location: str):
        """30-minute fuel stop. Resets miles-since-fuel counter."""
        self._emit(ON_DUTY, self.FUEL_DURATION, location,
                   f'Fuel stop — {round(self.odometer)} mi elapsed')
        self.cycle_hours      += self.FUEL_DURATION
        self.miles_since_fuel  = 0.0

    # ── Core drive engine ────────────────────────────────────────────────────

    def _drive_segment(self, total_miles: float, from_loc: str, to_loc: str):
        """
        Drive `total_miles` from `from_loc` to `to_loc`, obeying all HOS
        constraints. Inserts breaks/fuel/rest stops as needed.
        """
        remaining = total_miles

        while remaining > 0.05:
            self._open_window()

            h_drive  = self._h_drive_remain()
            h_window = self._h_window_remain()
            h_break  = self._h_break_remain()

            # Can't drive at all?
            if h_drive < 0.01 or h_window < 0.01:
                self._take_rest(f'Truck stop near {to_loc}')
                continue

            if h_break < 0.01:
                self._take_break(f'Rest area near {to_loc}')
                continue

            # Miles until each constraint
            m_drive  = h_drive  * self.SPEED
            m_window = h_window * self.SPEED
            m_break  = h_break  * self.SPEED
            m_fuel   = self.FUEL_INTERVAL - self.miles_since_fuel

            # Safe distance this iteration
            drive_miles = min(m_drive, m_window, m_break, m_fuel, remaining)
            drive_hours = drive_miles / self.SPEED

            # Location label based on progress
            progress = (total_miles - remaining + drive_miles) / total_miles
            if progress < 0.35:
                loc = f'Departing {from_loc}'
            elif progress < 0.75:
                loc = f'En route to {to_loc}'
            else:
                loc = f'Approaching {to_loc}'

            self._emit(DRIVING, drive_hours, loc, f'Driving toward {to_loc}')
            self.driving_today        += drive_hours
            self.driving_since_break  += drive_hours
            self.odometer             += drive_miles
            self.miles_since_fuel     += drive_miles
            self.cycle_hours          += drive_hours
            remaining                 -= drive_miles

            if remaining < 0.05:
                break   # segment complete

            # Determine which constraint was reached and handle it
            eps = 0.05
            if self.driving_since_break >= self.BREAK_THRESHOLD - eps:
                self._take_break(f'Rest area near {to_loc}')
            elif self.miles_since_fuel >= self.FUEL_INTERVAL - eps:
                self._take_fuel(f'Fuel station near {to_loc}')
            else:
                # Driving limit or window limit hit → full rest
                self._take_rest(f'Truck stop near {to_loc}')

    def _do_stop(self, location: str, stop_type: str):
        """1-hour on-duty (not driving) stop for pickup or delivery."""
        self._open_window()
        label = 'Pickup' if stop_type == 'pickup' else 'Delivery'
        self._emit(ON_DUTY, self.STOP_DURATION, location,
                   f'{label} at {location}')
        self.cycle_hours += self.STOP_DURATION

    # ── Public API ───────────────────────────────────────────────────────────

    def plan_trip(
        self,
        origin: str,
        pickup: str,
        dropoff: str,
        dist_origin_pickup: float,
        dist_pickup_dropoff: float,
    ) -> 'HOSCalculator':
        """
        Build the full timeline:
          Origin ──drive──► Pickup (1 hr) ──drive──► Dropoff (1 hr) → Off-duty
        """
        self._drive_segment(dist_origin_pickup, origin, pickup)
        self._do_stop(pickup, 'pickup')
        self._drive_segment(dist_pickup_dropoff, pickup, dropoff)
        self._do_stop(dropoff, 'delivery')
        self._emit(OFF_DUTY, 1.0, dropoff, 'Trip complete — off duty')
        return self

    def get_daily_logs(self) -> list:
        """
        Slice the event timeline into 24-hour day buckets.
        Events that span midnight are split across both days.
        """
        if not self.events:
            return []

        num_days = math.ceil(self.events[-1].end_hour / 24) + 1
        logs = []

        for day_idx in range(num_days):
            day_start = day_idx * 24.0
            day_end   = day_start + 24.0
            entries   = []

            for ev in self.events:
                clip_s = max(ev.start_hour, day_start)
                clip_e = min(ev.end_hour,   day_end)
                if clip_s >= clip_e:
                    continue
                entries.append({
                    'status':         ev.status,
                    'start_minutes':  round((clip_s - day_start) * 60, 1),
                    'end_minutes':    round((clip_e - day_start) * 60, 1),
                    'duration_hours': round(clip_e - clip_s, 2),
                    'location':       ev.location,
                    'remarks':        ev.remarks,
                })

            if not entries:
                continue

            totals = {OFF_DUTY: 0.0, SLEEPER: 0.0,
                      DRIVING: 0.0,  ON_DUTY: 0.0}
            for e in entries:
                totals[e['status']] = round(
                    totals.get(e['status'], 0) + e['duration_hours'], 2)

            logs.append({
                'day':     day_idx + 1,
                'entries': entries,
                'totals':  totals,
                'total_hours_accounted': round(sum(totals.values()), 2),
            })

        return logs

    def get_summary(self) -> dict:
        total_driving  = sum(e.duration for e in self.events if e.status == DRIVING)
        total_on_duty  = sum(e.duration for e in self.events if e.status == ON_DUTY)
        rest_stops     = sum(1         for e in self.events if e.status == SLEEPER)

        return {
            'total_trip_hours':    round(self.clock,         2),
            'total_driving_hours': round(total_driving,      2),
            'total_on_duty_hours': round(total_on_duty,      2),
            'total_miles':         round(self.odometer,      1),
            'rest_stops':          rest_stops,
            'days':                math.ceil(self.clock / 24),
            'cycle_hours_used':    round(self.cycle_hours,   2),
            'cycle_hours_remaining': round(max(0, 70 - self.cycle_hours), 2),
            'cycle_warning':       self.cycle_hours > 60,
        }
