"""Worker clearance and carbon estimates. Plain code, no database."""
from datetime import date
from math import asin, cos, radians, sin, sqrt

KIT_ITEMS = ("gloves", "mask", "boots", "gas_detector", "pump_and_hose")
CO2_PER_LITRE_DIESEL = 2.68  # kg, standard approximate factor
LITRES_PER_KM = 0.25  # assumed 4 km per litre; replace with the operator's real mileage


def blockers(w, today: date) -> list[str]:
    if w is None:
        return ["no worker record"]
    out = []
    if not w.training_valid_until or w.training_valid_until < today:
        out.append("safety training missing or expired")
    if not w.medical_fit or not w.fit_valid_until or w.fit_valid_until < today:
        out.append("medical fitness missing or expired")
    return out


def km(a, b) -> float:
    la1, lo1, la2, lo2 = map(radians, (*a, *b))
    h = sin((la2 - la1) / 2) ** 2 + cos(la1) * cos(la2) * sin((lo2 - lo1) / 2) ** 2
    return 12742 * asin(sqrt(h))


def compare_routes(route) -> dict | None:
    """route = depot, stops..., plant. Straight-line distances, both ending back at the depot."""
    if not route or len(route) < 3:
        return None
    depot, stops, plant = route[0], route[1:-1], route[-1]
    path = [*route, depot]
    batched = sum(km(a, b) for a, b in zip(path, path[1:]))
    separate = sum(km(depot, s) + km(s, plant) + km(plant, depot) for s in stops)
    row = {}
    for name, d in (("optimised", batched), ("unoptimised", separate)):
        litres = d * LITRES_PER_KM
        row[name] = {"km": round(d, 1), "litres": round(litres, 1), "co2_kg": round(litres * CO2_PER_LITRE_DIESEL, 1)}
    return row
