# ==========================================
# PUMP OPS DISCOVERY v1.0
# Automatic water pump discovery
# ==========================================

PLANET_ID = "nocturna"


def discover_water_pumps(planet_id=PLANET_ID):

    journal = get_component("journal")
    sites = journal.surveyed_sites(planet_id)

    pumps = []

    for site in sites:

        if site.kind() != "water":
            continue

        if not site.has_pump():
            continue

        pump_id = site.pump_id()

        if not pump_id:
            continue

        pumps.append({
            "pump_id": pump_id,
            "well_id": site.id,
            "x": site.x,
            "y": site.y,
            "yield_tier": site.yield_tier(),
            "flow_rate": site.flow_rate()
        })

    return pumps
