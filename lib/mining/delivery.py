# ==========================================
# MINING DELIVERY v1.0
# Storage Manager cargo delivery
# ==========================================

from storage.integrations.pioneer import deliver_cargo

RETRY_INTERVAL = 10


def unload_cargo(pioneer, outpost_id):
    """
    Deliver all vehicle cargo to the specified outpost.

    Returns:
        True when cargo is empty.
    """

    print("Starting Storage Manager delivery")

    while pioneer.cargo.count() > 0:

        result = deliver_cargo(
            outpost_id,
            pioneer_id=pioneer.id
        )

        print(
            "Delivery:",
            result.get("status"),
            result.get("message")
        )

        if result.get("success"):

            if pioneer.cargo.count() == 0:
                print("Cargo delivery completed")
                return True

        else:

            print("Delivery failed:", result.get("status"))
            print("Retrying in", RETRY_INTERVAL, "seconds")
            sleep(RETRY_INTERVAL)

    return True