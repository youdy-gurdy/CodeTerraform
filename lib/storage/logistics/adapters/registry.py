# ==========================================
# STORAGE MANAGER
# TRANSFER ADAPTER REGISTRY
# ==========================================

from .sources import (
    SeedMakerSourceAdapter,
    BatteryChargerSourceAdapter,
    DroneStationSourceAdapter,
    PioneerSourceAdapter,
    SmelterSourceAdapter,
    FabricatorSourceAdapter,
    InventorySourceAdapter,
    WarehouseSourceAdapter,
)
from .destinations import (
    TerraformerDestinationAdapter,
    SeedMakerDestinationAdapter,
    WasteDisposalDestinationAdapter,
    EssenceLiquifierDestinationAdapter,
    SupplyDockDestinationAdapter,
    BatteryChargerDestinationAdapter,
    PioneerDestinationAdapter,
    SmelterDestinationAdapter,
    FabricatorDestinationAdapter,
    InventoryDestinationAdapter,
    DroneStationDestinationAdapter,
    WarehouseDestinationAdapter,
)


SOURCE_ADAPTERS = [
    SeedMakerSourceAdapter(),
    BatteryChargerSourceAdapter(),
    DroneStationSourceAdapter(),
    PioneerSourceAdapter(),
    SmelterSourceAdapter(),
    FabricatorSourceAdapter(),
    InventorySourceAdapter(),
    WarehouseSourceAdapter(),
]


def get_source_adapter(equipment):

    for adapter in SOURCE_ADAPTERS:

        if adapter.supports(equipment):
            return adapter

    return None


DESTINATION_ADAPTERS = [
    TerraformerDestinationAdapter(),
    SeedMakerDestinationAdapter(),
    WasteDisposalDestinationAdapter(),
    EssenceLiquifierDestinationAdapter(),
    SupplyDockDestinationAdapter(),
    BatteryChargerDestinationAdapter(),
    PioneerDestinationAdapter(),
    SmelterDestinationAdapter(),
    FabricatorDestinationAdapter(),
    InventoryDestinationAdapter(),
    DroneStationDestinationAdapter(),
    WarehouseDestinationAdapter(),
]


def get_destination_adapter(equipment):

    for adapter in DESTINATION_ADAPTERS:

        if adapter.supports(equipment):
            return adapter

    return None
