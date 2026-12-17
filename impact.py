from datetime import timedelta
from time_utils import now_ist


def compute_impact_stats(db, current_time=None):
    """Compute impact totals, weekly donations, and top donors strictly from Collected listings."""
    now = current_time or now_ist()

    with db.cursor() as cur:
        cur.execute(
            "SELECT l.id, l.donor_id, l.meals_count, "
            "COALESCE(c.collected_at, l.created_at) AS completed_at, "
            "u.name AS donor_name, u.organization_name AS donor_org, u.area AS donor_area "
            "FROM listings l "
            "JOIN users u ON u.id = l.donor_id "
            "LEFT JOIN claims c ON c.listing_id = l.id "
            "WHERE l.status = 'Collected'"
        )
        collected_rows = cur.fetchall()

        cur.execute(
            "SELECT "
            "SUM(CASE WHEN role = 'donor' AND is_active = TRUE THEN 1 ELSE 0 END) AS active_donors, "
            "SUM(CASE WHEN role = 'receiver' AND is_verified = TRUE AND is_active = TRUE THEN 1 ELSE 0 END) AS verified_ngos "
            "FROM users"
        )
        user_counts = cur.fetchone() or {}

    total_meals_saved = sum(int(r["meals_count"] or 0) for r in collected_rows)
    total_donations = len(collected_rows)
    active_donors = int(user_counts.get("active_donors") or 0)
    verified_ngos = int(user_counts.get("verified_ngos") or 0)

    # Weekly donations over the last 6 weeks (Monday-based buckets)
    today = now.date()
    current_monday = today - timedelta(days=today.weekday())
    week_starts = [current_monday - timedelta(weeks=offset) for offset in range(5, -1, -1)]
    buckets = {ws: {"label": ws.strftime("%b %d"), "pickups": 0, "meals": 0} for ws in week_starts}

    donor_totals = {}
    for row in collected_rows:
        completed_dt = row["completed_at"]
        if hasattr(completed_dt, "date"):
            d = completed_dt.date()
            monday = d - timedelta(days=d.weekday())
            if monday in buckets:
                buckets[monday]["pickups"] += 1
                buckets[monday]["meals"] += int(row["meals_count"] or 0)

        did = row["donor_id"]
        if did not in donor_totals:
            donor_totals[did] = {
                "donor_label": row["donor_org"] or row["donor_name"],
                "area": row["donor_area"],
                "pickups": 0,
                "meals_saved": 0,
            }
        donor_totals[did]["pickups"] += 1
        donor_totals[did]["meals_saved"] += int(row["meals_count"] or 0)

    weekly_donations = [buckets[ws] for ws in week_starts]
    max_meals = max((w["meals"] for w in weekly_donations), default=0)
    for w in weekly_donations:
        w["pct"] = round((w["meals"] / max_meals) * 100) if max_meals > 0 else 0

    top_donors = sorted(
        donor_totals.values(),
        key=lambda x: (-x["meals_saved"], -x["pickups"], x["donor_label"]),
    )[:5]

    return {
        "total_meals_saved": total_meals_saved,
        "total_donations": total_donations,
        "active_donors": active_donors,
        "verified_ngos": verified_ngos,
        "weekly_donations": weekly_donations,
        "max_weekly_meals": max_meals,
        "top_donors": top_donors,
    }
