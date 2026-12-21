# ==========================================
# BIO EXCHANGE
# ORDER MANAGEMENT AND REQUIREMENTS
# ==========================================


def get_remaining_requirements(order):

    required = order.requires or {}
    delivered = order.delivered or {}
    in_transit = order.in_transit or {}

    remaining = {}

    for item_id, quantity in required.items():

        count = max(
            0,
            quantity
            - delivered.get(item_id, 0)
            - in_transit.get(item_id, 0)
        )

        if count > 0:
            remaining[item_id] = count

    return remaining


def get_required_fragments(exchange):

    order = exchange.active_order()

    if order is None:
        return {}

    return get_remaining_requirements(order)


def get_biome_orders(exchange):

    biome = exchange.outpost.biome

    orders = exchange.orders()

    return [
        order
        for order in orders
        if (
            order.biome == biome
            and order.status != "complete"
        )
    ]


def get_next_order(exchange):

    for order in get_biome_orders(exchange):

        if get_remaining_requirements(order):
            return order

    return None