from functools import wraps
from datetime import date, datetime
from flask import request, session, flash, redirect, url_for

def _fy_window_jul_to_jun(today=None):
    """Fiscal year: July 1 -> June 30"""
    today = today or date.today()
    if today.month >= 7:  # Jul..Dec
        fy_start = date(today.year, 7, 1)
        fy_end   = date(today.year + 1, 6, 30)
    else:                # Jan..Jun
        fy_start = date(today.year - 1, 7, 1)
        fy_end   = date(today.year, 6, 30)
    return fy_start, fy_end

def _parse_date_multi(s: str | None):
    """Supports HTML date (YYYY-MM-DD), DD/MM/YYYY, DD-MM-YYYY, DDMMYY, DDMMYYYY."""
    if not s:
        return None
    s = s.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d%m%y", "%d%m%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None

def fiscal_year_required(
    date_fields,
    *,
    redirect_endpoint=None,
    redirect_fallback_endpoint="dashboard",
    allow_future_dates=False,
):
    """
    date_fields:
      - list of form keys to try in order (first valid date is used)
        e.g. ["deliveryChallanDate", "invoiceDate"]

    Behavior:
      - Admin ('admin') bypasses the restriction
      - Non-admin must post within current FY (Jul 1 -> Jun 30)
    """
    if isinstance(date_fields, str):
        date_fields = [date_fields]

    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            # Only enforce on POST (writes)
            if request.method != "POST":
                return f(*args, **kwargs)

            role = (session.get("role") or "").lower()
            if role == "admin":
                return f(*args, **kwargs)

            chosen = None
            for key in date_fields:
                chosen = _parse_date_multi(request.form.get(key))
                if chosen:
                    break

            if not chosen:
                flash("Invalid or missing date for posting.", "error")
                target = redirect_endpoint or request.endpoint or redirect_fallback_endpoint
                return redirect(url_for(target))

            if not allow_future_dates and chosen > date.today():
                flash("Date cannot be in the future.", "error")
                target = redirect_endpoint or request.endpoint or redirect_fallback_endpoint
                return redirect(url_for(target))

            fy_start, fy_end = _fy_window_jul_to_jun(date.today())
            if not (fy_start <= chosen <= fy_end):
                flash(
                    f"Previous fiscal year entry is restricted. Allowed range: {fy_start} to {fy_end}.",
                    "error"
                )
                target = redirect_endpoint or request.endpoint or redirect_fallback_endpoint
                return redirect(url_for(target))

            return f(*args, **kwargs)
        return decorated
    return decorator