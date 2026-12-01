# ==========================================
# VEHICLE OPERATIONS v1.0
# Common vehicle service operations
# ==========================================

from vehicle.navigation import return_to_base
from vehicle.delivery import unload_cargo
from vehicle.power import swap_batteries


def return_and_service(pioneer, outpost_id):

    outpost = get_component(outpost_id)

    if outpost is None:
        print("Outpost unavailable:", outpost_id)
        return False

    coords = outpost.coords()

    return_to_base(
        pioneer,
        coords[0],
        coords[1]
    )

    delivery_ok = unload_cargo(
        pioneer,
        outpost_id
    )

    if not delivery_ok:
        return False

    power_ok = swap_batteries(
        pioneer,
        outpost_id
    )

    return power_ok
