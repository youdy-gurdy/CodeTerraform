# ==========================================
# STORAGE MANAGER
# BIO CASTER DESTINATION ADAPTER
# ==========================================

from .common import get_item_count


class BioCasterDestinationAdapter:

    name = "bio_caster"

    def supports(self, equipment):

        return (
            hasattr(equipment, "input")
            and callable(getattr(equipment, "required_materials", None))
            and callable(getattr(equipment, "materials", None))
            and callable(getattr(equipment, "required_fragment", None))
            and callable(getattr(equipment, "cast", None))
        )

    def count(self, equipment, item_id, properties=None):

        return get_item_count(
            equipment.input,
            item_id,
            properties
        )

    def validate(
        self,
        equipment,
        item_id,
        quantity,
        properties=None
    ):

        if properties is not None:

            return False, "unsupported_destination_properties", {
                "item_id": item_id,
                "properties": properties,
            }

        try:

            required = equipment.required_materials()
            materials = equipment.materials()

            input_count = equipment.input.count()
            input_capacity = equipment.input.capacity()

        except Exception as error:

            return False, "bio_caster_state_read_error", {
                "error": str(error),
                "item_id": item_id,
            }

        if not isinstance(required, dict):

            return False, "invalid_required_materials", {
                "required_materials": required,
            }

        if not isinstance(materials, dict):

            return False, "invalid_material_state", {
                "materials": materials,
            }

        required_count = required.get(item_id, 0)

        if (
            isinstance(required_count, bool)
            or not isinstance(required_count, int)
            or required_count < 0
        ):

            return False, "invalid_material_requirement", {
                "item_id": item_id,
                "required": required_count,
            }

        if required_count <= 0:

            return False, "material_not_required", {
                "item_id": item_id,
            }

        loaded_count = materials.get(item_id, 0)

        if (
            isinstance(loaded_count, bool)
            or not isinstance(loaded_count, int)
            or loaded_count < 0
        ):

            return False, "invalid_loaded_material_count", {
                "item_id": item_id,
                "loaded": loaded_count,
            }

        remaining = max(
            0,
            required_count - loaded_count
        )

        if remaining <= 0:

            return False, "material_requirement_fulfilled", {
                "item_id": item_id,
                "required": required_count,
                "loaded": loaded_count,
            }

        if quantity > remaining:

            return False, "quantity_exceeds_material_requirement", {
                "item_id": item_id,
                "required": required_count,
                "loaded": loaded_count,
                "remaining": remaining,
                "requested": quantity,
            }

        if (
            not isinstance(input_count, int)
            or isinstance(input_count, bool)
            or not isinstance(input_capacity, int)
            or isinstance(input_capacity, bool)
            or input_count < 0
            or input_capacity < input_count
        ):

            return False, "invalid_input_buffer_state", {
                "input_count": input_count,
                "input_capacity": input_capacity,
            }

        available_space = input_capacity - input_count

        if quantity > available_space:

            return False, "destination_insufficient_space", {
                "item_id": item_id,
                "input_count": input_count,
                "destination_capacity": input_capacity,
                "destination_space": available_space,
                "required": quantity,
            }

        return True, "ok", {
            "item_id": item_id,
            "required": required_count,
            "loaded": loaded_count,
            "remaining": remaining,
            "input_count": input_count,
            "destination_capacity": input_capacity,
            "destination_space": available_space,
        }