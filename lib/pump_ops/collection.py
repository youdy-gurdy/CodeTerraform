# ==========================================
# PUMP OPS COLLECTION v1.0
# Water pump salt collection
# ==========================================


def collect_salt(pioneer, pump_id):

    pump = get_component(pump_id)
    available = pump.output.count()

    if available <= 0:
        return {
            "success": True,
            "status": "empty",
            "moved": 0
        }

    connection = pioneer.input.connect(pump_id)

    if connection.status != "ok":
        return {
            "success": False,
            "status": connection.status,
            "moved": 0
        }

    try:
        result = pioneer.input.take("salt", available)
    finally:
        pioneer.input.disconnect()

    moved = result.moved

    return {
        "success": moved > 0,
        "status": result.status,
        "requested": result.requested,
        "moved": moved
    }
