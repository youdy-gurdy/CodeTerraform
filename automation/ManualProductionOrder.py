# ==========================================
# MANUAL PRODUCTION ORDER v1.0
#
# DESIGN:
# - Submit or cancel a manual production order.
# ==========================================

ACTION = "produce"

ITEM_ID = "glass"
QUANTITY = 10

ORDER_ID = ""


#ACTION = "cancel"
#ORDER_ID = 

comms = get_component("comms")
clock = get_component("clock")

if comms is None:
    raise RuntimeError("Comms component unavailable")

if ACTION == "produce":

    if clock is None:
        raise RuntimeError("Clock component unavailable")

    ORDER_ID = (
        "manual_"
        + str(clock.get_day())
        + "_"
        + str(clock.tick())
    )

    message = {
        "action": "produce",
        "order_id": ORDER_ID,
        "item": ITEM_ID,
        "quantity": QUANTITY,
    }

elif ACTION == "cancel":

    if not ORDER_ID:
        raise RuntimeError("ORDER_ID is required")

    message = {
        "action": "cancel",
        "order_id": ORDER_ID,
    }

else:

    raise RuntimeError("Invalid manual production action")


result = comms.send(
    "production.manual",
    message
)

print(
    "MANUAL ORDER SENT:",
    "ACTION =", ACTION,
    "ORDER =", ORDER_ID,
    "RESULT =", result
)