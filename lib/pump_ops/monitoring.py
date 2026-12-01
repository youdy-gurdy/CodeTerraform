# ==========================================
# PUMP OPS MONITORING v1.0
# Remote salt output monitoring and priority
# ==========================================

from pump_ops.discovery import discover_water_pumps


def monitor_water_pumps(planet_id="nocturna"):

    results = []

    for entry in discover_water_pumps(planet_id):

        pump = get_component(entry["pump_id"])
        output = pump.output

        count = output.count()
        capacity = output.capacity()

        ratio = count / capacity if capacity > 0 else 0.0

        if ratio >= 1.0:
            priority = 3
            status = "critical"

        elif ratio >= 0.80:
            priority = 2
            status = "priority"

        elif ratio >= 0.50:
            priority = 1
            status = "candidate"

        else:
            priority = 0
            status = "normal"

        result = dict(entry)
        result["salt_count"] = count
        result["salt_capacity"] = capacity
        result["fill_ratio"] = ratio
        result["priority"] = priority
        result["status"] = status

        results.append(result)

    return results
