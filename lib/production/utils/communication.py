# ==========================================
# PRODUCTION
# COMMUNICATION v1.0
#
# DESIGN:
# - Handle shared production messaging.
# - Standardize machine result messages.
# ==========================================


def send_message(comms, channel, value):

    try:
        comms.send(channel, value)
        return True

    except Exception as error:
        print("MESSAGE ERROR:", str(error))
        return False


def send_result(
    comms,
    machine_id,
    outpost_id,
    result_channel,
    request_id,
    status,
    message,
    recipe_id=None,
    details=None
):

    data = {
        "machine_id": machine_id,
        "outpost_id": outpost_id,
        "request_id": request_id,
        "status": status,
        "message": message,
    }

    if recipe_id is not None:
        data["recipe_id"] = recipe_id

    if details:
        data.update(details)

    return send_message(
        comms,
        result_channel,
        data
    )