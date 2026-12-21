# ==========================================
# BIO CASTER
# VOLCANIC BIO EXCHANGE PROCESSING
#
# - Use the recipe selected by Bio Lab.
# - Expose the selected recipe's raw fragment
#   through required_fragment().
# - Load raw fragments from Bio Lab input.
# - Load exact recipe materials from local
#   warehouses.
# - Automatically connect local steam and
#   water tanks.
# - Cast and deliver forged fragments to
#   Bio Exchange.
# ==========================================

from storage.core.query import get_outposts_snapshot


# ==========================================
# HELPERS
# ==========================================

def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


def get_fragment_count(stacks, fragment_id):

    total = 0

    for stack in stacks:

        if (
            stack.id == fragment_id
            and stack.count > 0
        ):
            total += stack.count

    return total


def get_local_warehouses(caster):

    outpost_id = caster.outpost.id

    try:

        snapshot = get_outposts_snapshot([
            outpost_id
        ])

    except Exception as error:

        print(
            "WAREHOUSE QUERY FAILED:",
            str(error)
        )

        return []

    if not snapshot.get("success", False):

        print(
            "WAREHOUSE QUERY FAILED:",
            snapshot.get("errors", [])
        )

        return []

    if outpost_id not in snapshot.get(
        "scanned_outposts",
        []
    ):

        print(
            "WAREHOUSE OUTPOST NOT SCANNED:",
            outpost_id
        )

        return []

    warehouses = []

    for equipment in snapshot.get(
        "equipment",
        []
    ):

        if equipment.get("outpost_id") != outpost_id:
            continue

        if equipment.get("type") not in (
            "warehouse",
            "large_warehouse",
        ):
            continue

        warehouse_id = equipment.get("id")

        if not warehouse_id:
            continue

        warehouse = get_component(warehouse_id)

        if warehouse is None:
            continue

        warehouses.append(warehouse)

    return warehouses


def get_warehouse_item_count(
    warehouses,
    item_id
):

    total = 0

    for warehouse in warehouses:

        try:
            stacks = warehouse.stacks()
        except Exception:
            continue

        total += get_fragment_count(
            stacks,
            item_id
        )

    return total


def get_input_item_count(caster, item_id):

    try:

        return get_fragment_count(
            caster.input.stacks(),
            item_id
        )

    except Exception:
        return 0


def get_material_count(caster, item_id):

    try:

        materials = caster.materials()

        if not isinstance(materials, dict):
            return 0

        return materials.get(
            item_id,
            0
        )

    except Exception:
        return 0


# ==========================================
# COMPONENT RESOLUTION
# ==========================================

def resolve_exchange(caster):

    refs = caster.outpost.buildings(
        "bio_exchange"
    )

    if len(refs) != 1:

        print(
            "BIO EXCHANGE COUNT:",
            len(refs)
        )

        return None

    exchange = get_component(
        refs[0].id
    )

    if exchange is None:

        print(
            "BIO EXCHANGE COMPONENT UNAVAILABLE:",
            refs[0].id
        )

        return None

    return exchange


# ==========================================
# FLUID CONNECTIONS
# ==========================================

def connect_steam(caster):

    try:

        connected_id = caster.steam_in.connected_id()

        if connected_id:
            return "connected"

    except Exception:
        pass

    refs = caster.outpost.buildings(
        "gas_tank"
    )

    for ref in refs:

        tank = get_component(ref.id)

        if tank is None:
            continue

        try:

            if tank.fluid() != "steam":
                continue

        except Exception:
            continue

        result = caster.steam_in.connect(
            tank.id
        )

        if (
            result.status == "ok"
            and caster.steam_in.connected_id() == tank.id
        ):

            print(
                "STEAM SOURCE CONNECTED:",
                tank.id
            )

            return "connected"

    return "steam_source_unavailable"


def connect_water(caster):

    try:

        connected_id = caster.water_in.connected_id()

        if connected_id:
            return "connected"

    except Exception:
        pass

    refs = caster.outpost.buildings(
        "liquid_tank"
    )

    for ref in refs:

        tank = get_component(ref.id)

        if tank is None:
            continue

        try:

            if tank.fluid() != "water":
                continue

        except Exception:
            continue

        result = caster.water_in.connect(
            tank.id
        )

        if (
            result.status == "ok"
            and caster.water_in.connected_id() == tank.id
        ):

            print(
                "WATER SOURCE CONNECTED:",
                tank.id
            )

            return "connected"

    return "water_source_unavailable"


# ==========================================
# OUTPUT TRANSFER
# ==========================================

def transfer_output(caster, exchange):

    try:

        stacks = caster.output.stacks()

    except Exception as error:

        print(
            "CASTER OUTPUT READ FAILED:",
            str(error)
        )

        return "output_read_error"

    for stack in stacks:

        if stack.count <= 0:
            continue

        connection = caster.output.connect(
            exchange.id
        )

        if connection.status != "ok":
            return "connection_" + str(connection.status)

        if caster.output.connected_id() != exchange.id:
            return "connection_mismatch"

        result = caster.output.send(
            stack.id,
            1,
            stack.properties,
            "exact"
        )

        print("------------------------------------------")
        print("FORGED FRAGMENT:", stack.id)
        print("PROPERTIES:", stack.properties)
        print("DESTINATION:", exchange.id)
        print("TRANSFER RESULT:", result.status)

        return result.status

    return "no_pending_output"


# ==========================================
# INPUT SAMPLE
# ==========================================

def load_raw_fragment(caster):

    required_fragment = caster.required_fragment()

    if not required_fragment:
        return "no_required_fragment"

    try:

        stacks = caster.input.stacks()

    except Exception as error:

        print(
            "CASTER INPUT READ FAILED:",
            str(error)
        )

        return "input_read_error"

    for stack in stacks:

        if stack.id != required_fragment:
            continue

        if stack.count <= 0:
            continue

        properties = stack.properties or {}

        if properties.get("forged", False):
            continue

        print("------------------------------------------")
        print("RAW FRAGMENT:", stack.id)
        print("RAW PROPERTIES:", stack.properties)

        result = caster.load(
            stack.id,
            stack.properties,
            "exact"
        )

        print(
            "RAW FRAGMENT LOAD:",
            result.status
        )

        return result.status

    return "required_fragment_not_in_input"


# ==========================================
# MATERIAL LOADING
# ==========================================

def load_required_materials(caster):

    required = caster.required_materials()

    if not isinstance(required, dict):
        return "invalid_required_materials"

    warehouses = get_local_warehouses(
        caster
    )

    if not warehouses:
        return "warehouse_unavailable"

    current = caster.materials()

    if not isinstance(current, dict):
        return "invalid_material_state"

    # --------------------------------------
    # Check availability before transferring.
    # --------------------------------------

    for item_id, quantity in required.items():

        if (
            isinstance(quantity, bool)
            or not isinstance(quantity, int)
            or quantity < 0
        ):
            return "invalid_material_quantity"

        loaded = current.get(item_id, 0)

        needed = quantity - loaded

        if needed <= 0:
            continue

        available = get_warehouse_item_count(
            warehouses,
            item_id
        )

        if available < needed:

            print(
                "MATERIAL UNAVAILABLE:",
                item_id,
                "NEEDED:",
                needed,
                "AVAILABLE:",
                available
            )

            return "material_unavailable"

    # --------------------------------------
    # Load exact material quantities.
    # --------------------------------------

    for item_id, quantity in required.items():

        current = caster.materials()

        if not isinstance(current, dict):
            return "invalid_material_state"

        loaded = current.get(item_id, 0)
        needed = quantity - loaded

        if needed <= 0:
            continue

        remaining = needed

        for warehouse in warehouses:

            if remaining <= 0:
                break

            available = get_warehouse_item_count(
                [warehouse],
                item_id
            )

            if available <= 0:
                continue

            transfer_quantity = min(
                remaining,
                available
            )

            connection = caster.input.connect(
                warehouse.id
            )

            if connection.status != "ok":
                continue

            if caster.input.connected_id() != warehouse.id:
                continue

            result = caster.input.take(
                item_id,
                transfer_quantity
            )

            print(
                "MATERIAL TAKE:",
                item_id,
                "REQUESTED:",
                transfer_quantity,
                "MOVED:",
                result.moved,
                "STATUS:",
                result.status,
                "WAREHOUSE:",
                warehouse.id
            )

            moved = result.moved

            if (
                isinstance(moved, int)
                and not isinstance(moved, bool)
                and moved > 0
            ):
                remaining -= moved

            if result.status == "busy":
                return "busy"

            if result.status not in (
                "ok",
                "partial",
            ):
                return result.status

        if remaining > 0:
            return "material_transfer_incomplete"

    # --------------------------------------
    # Verify crucible material state.
    # --------------------------------------

    loaded_materials = caster.materials()

    if not isinstance(loaded_materials, dict):
        return "invalid_material_state"

    for item_id, quantity in required.items():

        if loaded_materials.get(item_id, 0) != quantity:

            print(
                "MATERIAL VERIFICATION FAILED:",
                item_id,
                "EXPECTED:",
                quantity,
                "ACTUAL:",
                loaded_materials.get(item_id, 0)
            )

            return "materials_incomplete"

    for item_id, quantity in loaded_materials.items():

        if quantity > 0 and item_id not in required:

            print(
                "UNEXPECTED MATERIAL:",
                item_id,
                quantity
            )

            return "unexpected_material"

    return "materials_ready"


# ==========================================
# CHAMBER PROCESSING
# ==========================================

def stop_temperature_controls(caster):

    heat_result = caster.set_heat(0)
    cool_result = caster.set_cool(0)

    print(
        "STOP HEAT:",
        heat_result.status
    )

    print(
        "STOP COOL:",
        cool_result.status
    )


def process_chamber(caster):

    fragment_id = caster.fragment()

    if fragment_id is None:
        return "chamber_empty"

    required_fragment = caster.required_fragment()

    if fragment_id != required_fragment:

        print(
            "CHAMBER RECIPE MISMATCH:",
            "CHAMBER:",
            fragment_id,
            "REQUIRED:",
            required_fragment
        )

        return "recipe_fragment_mismatch"

    material_status = load_required_materials(
        caster
    )

    if material_status != "materials_ready":
        return material_status

    temperature_range = caster.required_range()

    if (
        not isinstance(temperature_range, list)
        or len(temperature_range) != 2
    ):
        return "invalid_temperature_range"

    low = temperature_range[0]
    high = temperature_range[1]
    temperature = caster.temperature()

    print("------------------------------------------")
    print("CHAMBER FRAGMENT:", fragment_id)
    print("TEMPERATURE:", temperature)
    print("TARGET RANGE:", temperature_range)
    print("TEMPERATURE RATE:", caster.temp_rate())

    # --------------------------------------
    # Heat to the target range.
    # --------------------------------------

    if temperature < low:

        steam_status = connect_steam(caster)

        if steam_status != "connected":
            return steam_status

        caster.set_cool(0)

        result = caster.set_heat(100)

        print(
            "HEATING:",
            result.status
        )

        return "heating"

    # --------------------------------------
    # Cool to the target range.
    # --------------------------------------

    if temperature > high:

        water_status = connect_water(caster)

        if water_status != "connected":
            return water_status

        caster.set_heat(0)

        result = caster.set_cool(100)

        print(
            "COOLING:",
            result.status
        )

        return "cooling"

    # --------------------------------------
    # Temperature is in range.
    # Stop both controls before casting.
    # --------------------------------------

    stop_temperature_controls(caster)

    temperature = caster.temperature()

    if not (
        low <= temperature <= high
    ):
        return "temperature_changed"

    # Verify materials once more immediately
    # before casting.
    material_status = load_required_materials(
        caster
    )

    if material_status != "materials_ready":
        return material_status

    result = caster.cast()

    print(
        "CAST RESULT:",
        result.status
    )

    if result.status == "ok":

        print(
            "CAST COMPLETE:",
            caster.recipe()
        )

        return "cast_complete"

    if result.status == "out_of_range":

        print(
            "CAST FAILED: TEMPERATURE OUT OF RANGE"
        )

        return "cast_out_of_range"

    if result.status == "wrong_materials":

        print(
            "CAST FAILED: WRONG MATERIALS"
        )

        return "cast_wrong_materials"

    if result.status == "wrong_fragment":

        print(
            "CAST FAILED: WRONG FRAGMENT"
        )

        return "cast_wrong_fragment"

    return result.status


# ==========================================
# MAIN
# ==========================================

def run(caster, poll_interval=5):

    print("=== VOLCANIC BIO CASTER v1.0 ===")
    print("BIO CASTER:", caster.id)
    print("OUTPOST:", caster.outpost.id)
    print("BIOME:", caster.outpost.biome)

    if caster.outpost.biome != "volcanic":

        caster.set_status(
            "Volcanic outpost required",
            "error"
        )

        return

    exchange = resolve_exchange(
        caster
    )

    if exchange is None:

        caster.set_status(
            "Bio Exchange unavailable",
            "error"
        )

        return

    if exchange.outpost.id != caster.outpost.id:

        caster.set_status(
            "Bio Exchange outpost mismatch",
            "error"
        )

        return

    print("BIO EXCHANGE:", exchange.id)

    while True:

        # ----------------------------------
        # Deliver completed cast output.
        # ----------------------------------

        output_status = transfer_output(
            caster,
            exchange
        )

        if output_status not in (
            "no_pending_output",
            "ok",
        ):

            caster.set_status(
                "Output transfer: " + str(output_status),
                "warn"
            )

            sleep(poll_interval)
            continue

        # ----------------------------------
        # The recipe is selected by Bio Lab.
        # Wait until Lab selects a recipe.
        # ----------------------------------

        # ----------------------------------
        # Process an existing chamber sample.
        # ----------------------------------

        if caster.fragment() is not None:

            status = process_chamber(
                caster
            )

            print(
                "BIO CASTER PROCESS:",
                status
            )

            if status == "cast_complete":

                caster.set_status(
                    "Cast complete; delivering to Bio Exchange"
                )

                continue

            if status in (
                "heating",
                "cooling",
                "busy",
            ):

                sleep(poll_interval)
                continue

            caster.set_status(
                "Caster: " + str(status),
                "warn"
            )

            sleep(poll_interval)
            continue

        # ----------------------------------
        # Load the raw fragment required by
        # the currently selected recipe.
        # ----------------------------------

        status = load_raw_fragment(
            caster
        )

        if status == "ok":

            caster.set_status(
                "Raw fragment loaded"
            )

            continue

        if status == "busy":

            sleep(poll_interval)
            continue

        if status == "required_fragment_not_in_input":

            caster.set_status(
                "Waiting for required volcanic fragment"
            )

        elif status == "no_required_fragment":

            caster.set_status(
                "Waiting for cast recipe"
            )

        else:

            caster.set_status(
                "Caster input: " + str(status),
                "warn"
            )

        sleep(poll_interval)