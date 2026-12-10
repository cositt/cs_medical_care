from datetime import datetime, time, timedelta

import pytz

DEFAULT_TZ = 'Europe/Madrid'

def format_float_time(value: float) -> str:
    """8.5 -> '08:30'."""
    hours, minutes = divmod(round(value * 60), 60)
    return '%02d:%02d' % (hours % 24, minutes)


def local_to_utc(day, hour_float: float, tz_name: str) -> datetime:
    """Local wall-clock (date + float hour) -> naive UTC datetime, as Odoo stores it."""
    tz = pytz.timezone(tz_name)
    minutes = round(hour_float * 60)
    naive = datetime.combine(day, time(0, 0)) + timedelta(minutes=minutes)
    return tz.localize(naive).astimezone(pytz.utc).replace(tzinfo=None)


def utc_to_local(value: datetime, tz_name: str) -> datetime:
    return pytz.utc.localize(value).astimezone(pytz.timezone(tz_name)).replace(tzinfo=None)
