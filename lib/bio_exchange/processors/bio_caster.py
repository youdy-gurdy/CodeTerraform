# ==========================================
# BIO CASTER
# VOLCANIC BIO EXCHANGE PROCESSING
#
# - Use the recipe selected by Bio Lab.
# - Load one raw fragment from Bio Lab input.
# - Load exact recipe materials through
#   Storage Manager.
# - Automatically connect local steam and
#   water tanks.
# - Cast and deliver forged fragments to
#   Bio Exchange.
# ==========================================

from storage.core.query import get_outposts_snapshot
from storage.logistics.transfer import execute_transfer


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


# ==========================================
# SIGNAL BUS RECIPE COMMAND
# ==========================================

def process_recipe_command(caster, comms, command):

    if not isinstance(command, dict):
        return

    request_id = command.get("request_id")
    recipe_id = command.get("recipe_id")
    reply_channel = command.get("reply_channel")

    if not request_id or not recipe_id or not reply_channel:
        print("INVALID CASTER RECIPE REQUEST")
        return

    print(
        "CASTER RECIPE REQUEST:",
        recipe_id,
        "REQUEST ID:",
        request_id
    )

    status = "ok"

    if caster.fragment() is not None:

        status = "chamber_busy"

    elif caster.recipe() != recipe_id:

        result = caster.set_recipe(recipe_id)
        status = result.status

    if (
        status == "ok"
        and caster.recipe() != recipe_id
    ):
        status = "recipe_verification_failed"

    response = {
        "request_id": request_id,
        "caster_id": caster.id,
        "recipe_id": recipe_id,
        "status": status,
    }

    sent = comms.send(
        reply_channel,
        response
    )

    if get_value(sent, "status") != "ok":

        print(
            "CASTER RECIPE RESULT SEND FAILED:",
            get_value(sent, "message", "")
        )

    else:

        print(
            "CASTER RECIPE RESULT:",
            recipe_id,
            status
        )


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

def connect_fluid(
    caster,
    input_port,
    building_types,
    fluid_id,
    label
):

    valid_tank_ids = []

    for building_type in building_types:

        try:

            refs = caster.outpost.buildings(
                building_type
            )

        except Exception:
            continue

        for ref in refs:

            tank = get_component(ref.id)

            if tank is None:
                continue

            try:

                if tank.fluid() != fluid_id:
                    continue

            except Exception:
                continue

            if tank.id not in valid_tank_ids:
                valid_tank_ids.append(tank.id)

    try:

        connected_id = input_port.connected_id()

        if connected_id in valid_tank_ids:
            return "connected"

    except Exception:
        pass

    for tank_id in valid_tank_ids:

        try:

            result = input_port.connect(
                tank_id
            )

        except Exception:
            continue

        if get_value(result, "status") != "ok":
            continue

        try:

            if input_port.connected_id() != tank_id:
                continue

        except Exception:
            continue

        print(
            label + " SOURCE CONNECTED:",
            tank_id
        )

        return "connected"

    return label.lower() + "_source_unavailable"


def connect_steam(caster):

    return connect_fluid(
        caster,
        caster.steam_in,
        ("gas_tank",),
        "steam",
        "STEAM"
    )


def connect_water(caster):

    return connect_fluid(
        caster,
        caster.water_in,
        (
            "liquid_tank",
            "bulk_liquid_reservoir",
        ),
        "water",
        "WATER"
    )


def maintain_fluid_connections(caster):

    steam_status = connect_steam(caster)
    water_status = connect_water(caster)

    return (
        steam_status,
        water_status
    )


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

        properties = stack.properties

        if (
            properties is not None
            and properties.get("forged", False)
        ):
            continue

        print("------------------------------------------")
        print("RAW FRAGMENT:", stack.id)
        print("RAW PROPERTIES:", properties)

        # load() pulls the raw fragment directly from input.
        # Do not call input.take() before this operation.
        load_result = caster.load(
            stack.id,
            properties,
            "exact"
        )

        print(
            "RAW FRAGMENT LOAD:",
            load_result.status
        )

        return load_result.status

    return "required_fragment_not_in_input"


# ==========================================
# MATERIAL LOADING
# STORAGE MANAGER
# ==========================================

def load_required_materials(caster):

    required = caster.required_materials()

    if not isinstance(required, dict):
        return "invalid_required_materials"

    for item_id, quantity in required.items():

        if (
            isinstance(quantity, bool)
            or not isinstance(quantity, int)
            or quantity < 0
        ):
            return "invalid_material_quantity"

    try:
        chamber_materials = caster.materials()
        input_stacks = caster.input.stacks()
    except Exception as error:

        print(
            "CASTER MATERIAL STATE READ FAILED:",
            str(error)
        )

        return "material_state_read_error"

    if not isinstance(chamber_materials, dict):
        return "invalid_material_state"

    # Transfer only the amount not already represented by the
    # crucible state plus the input buffer.
    buffer_requirements = {}

    for item_id, quantity in required.items():

        loaded = chamber_materials.get(item_id, 0)

        if (
            isinstance(loaded, bool)
            or not isinstance(loaded, int)
            or loaded < 0
        ):
            return "invalid_material_state"

        buffered = get_fragment_count(
            input_stacks,
            item_id
        )

        missing = max(
            0,
            quantity - loaded - buffered
        )

        buffer_requirements[item_id] = missing

        print(
            "MATERIAL INPUT CHECK:",
            item_id,
            "REQUIRED:",
            quantity,
            "CRUCIBLE:",
            loaded,
            "INPUT:",
            buffered,
            "TRANSFER NEEDED:",
            missing
        )

    needs_transfer = any(
        missing > 0
        for missing in buffer_requirements.values()
    )

    warehouses = []

    if needs_transfer:

        warehouses = get_local_warehouses(caster)

        if not warehouses:
            return "warehouse_unavailable"

        for item_id, missing in buffer_requirements.items():

            if missing <= 0:
                continue

            available = get_warehouse_item_count(
                warehouses,
                item_id
            )

            if available < missing:

                print(
                    "MATERIAL UNAVAILABLE:",
                    item_id,
                    "NEEDED:",
                    missing,
                    "AVAILABLE:",
                    available
                )

                return "material_unavailable"

        for item_id, missing in buffer_requirements.items():

            remaining = missing

            if remaining <= 0:
                continue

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

                result = execute_transfer(
                    warehouse.id,
                    caster.id,
                    item_id,
                    transfer_quantity
                )

                status = result.get(
                    "status",
                    "unknown"
                )

                print(
                    "MATERIAL TRANSFER:",
                    item_id,
                    "REQUESTED:",
                    transfer_quantity,
                    "STATUS:",
                    status,
                    "WAREHOUSE:",
                    warehouse.id
                )

                if not result.get("success", False):

                    print(
                        "MATERIAL TRANSFER FAILED:",
                        result.get("message", "")
                    )

                    if status == "busy":
                        return "busy"

                    return "material_transfer_failed"

                remaining -= transfer_quantity

            if remaining > 0:
                return "material_transfer_incomplete"

    # Read the input buffer again after any Storage Manager transfer.
    try:
        input_stacks = caster.input.stacks()
        chamber_materials = caster.materials()
    except Exception as error:

        print(
            "CASTER MATERIAL STATE READ FAILED:",
            str(error)
        )

        return "material_state_read_error"

    if not isinstance(chamber_materials, dict):
        return "invalid_material_state"

    # Already-loaded recipe materials must never be taken again.
    for item_id, quantity in required.items():

        if quantity <= 0:
            continue

        loaded = chamber_materials.get(
            item_id,
            0
        )

        buffered = get_fragment_count(
            input_stacks,
            item_id
        )

        if loaded == quantity:

            print(
                "MATERIAL ALREADY LOADED:",
                item_id,
                "CRUCIBLE:",
                loaded,
                "INPUT:",
                buffered
            )

            continue

        # Take only the amount still missing from the crucible.
        # Any excess already in the input buffer remains there.
        take_quantity = max(
            0,
            quantity - loaded
        )

        print(
            "MATERIAL BEFORE TAKE:",
            item_id,
            "REQUIRED:",
            quantity,
            "CRUCIBLE:",
            loaded,
            "INPUT:",
            buffered,
            "TAKE:",
            take_quantity
        )

        if take_quantity <= 0:
            continue

        if buffered < take_quantity:

            print(
                "MATERIAL INPUT INCOMPLETE:",
                item_id,
                "NEEDED:",
                take_quantity,
                "BUFFERED:",
                buffered
            )

            return "material_input_incomplete"

        take_result = caster.input.take(
            item_id,
            take_quantity
        )

        take_status = get_value(
            take_result,
            "status",
            "unknown"
        )

        print(
            "MATERIAL TAKE:",
            item_id,
            "QUANTITY:",
            take_quantity,
            "STATUS:",
            take_status
        )

        if take_status != "ok":

            if take_status == "busy":
                return "busy"

            return "material_take_" + str(take_status)

        # Verify that input.take actually removed the requested
        # quantity from the input buffer.
        try:
            after_stacks = caster.input.stacks()
            after_materials = caster.materials()
        except Exception as error:

            print(
                "MATERIAL TAKE VERIFY READ FAILED:",
                str(error)
            )

            return "material_verification_read_error"

        after_buffered = get_fragment_count(
            after_stacks,
            item_id
        )

        moved = buffered - after_buffered

        print(
            "MATERIAL TAKE VERIFY:",
            item_id,
            "REQUESTED:",
            take_quantity,
            "MOVED FROM INPUT:",
            moved,
            "INPUT AFTER:",
            after_buffered,
            "CRUCIBLE AFTER:",
            after_materials
        )

        if moved != take_quantity:

            print(
                "MATERIAL TAKE VERIFICATION FAILED:",
                item_id,
                "EXPECTED INPUT DECREASE:",
                take_quantity,
                "ACTUAL INPUT DECREASE:",
                moved
            )

            return "material_take_verification_failed"

        chamber_materials = after_materials
        input_stacks = after_stacks

        if not isinstance(chamber_materials, dict):
            return "invalid_material_state"

    # Verify exact recipe quantities in the crucible.
    try:
        loaded_materials = caster.materials()
    except Exception as error:

        print(
            "FINAL MATERIAL READ FAILED:",
            str(error)
        )

        return "material_verification_read_error"

    if not isinstance(loaded_materials, dict):
        return "invalid_material_state"

    for item_id, quantity in required.items():

        actual = loaded_materials.get(
            item_id,
            0
        )

        if actual != quantity:

            print(
                "MATERIAL VERIFICATION FAILED:",
                item_id,
                "EXPECTED:",
                quantity,
                "ACTUAL:",
                actual
            )

            return "materials_incomplete"

    raw_fragment_id = caster.fragment()

    for item_id, quantity in loaded_materials.items():

        if quantity <= 0:
            continue

        if item_id == raw_fragment_id:
            continue

        if item_id not in required:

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

    if temperature < low:

        steam_status = connect_steam(caster)

        if steam_status != "connected":
            return steam_status

        caster.set_cool(0)

        result = caster.set_heat(30)

        print(
            "HEATING:",
            result.status,
            "POWER: 30"
        )

        return "heating"

    if temperature > high:

        water_status = connect_water(caster)

        if water_status != "connected":
            return water_status

        caster.set_heat(0)

        result = caster.set_cool(30)

        print(
            "COOLING:",
            result.status,
            "POWER: 30"
        )

        return "cooling"

    stop_temperature_controls(caster)

    temperature = caster.temperature()

    if not (
        low <= temperature <= high
    ):
        return "temperature_changed"

    material_status = load_required_materials(
        caster
    )

    if material_status != "materials_ready":
        return material_status

    # Final temperature and material verification
    # immediately before casting.

    temperature = caster.temperature()

    if not (
        low <= temperature <= high
    ):
        return "temperature_changed"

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

    print("=== VOLCANIC BIO CASTER v1.3 ===")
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

    comms = get_component("comms")

    if comms is None:

        caster.set_status(
            "Signal Bus unavailable",
            "error"
        )

        return

    command_channel = (
        "bio.caster.command."
        + caster.outpost.id
        + "."
        + caster.id
    )

    print("COMMAND CHANNEL:", command_channel)

    while True:

        maintain_fluid_connections(caster)

        received = comms.receive(
            command_channel
        )

        if received is not None:

            packet = get_value(
                received,
                "packet"
            )

            if packet is not None:

                command = get_value(
                    packet,
                    "value"
                )

                process_recipe_command(
                    caster,
                    comms,
                    command
                )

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
            ):

                sleep(0.5)
                continue

            if status == "busy":

                sleep(poll_interval)
                continue

            caster.set_status(
                "Caster: " + str(status),
                "warn"
            )

            sleep(poll_interval)
            continue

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
