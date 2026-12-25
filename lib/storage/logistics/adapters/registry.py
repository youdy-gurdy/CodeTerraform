# ==========================================
# STORAGE MANAGER
# TRANSFER ADAPTER REGISTRY
# ==========================================

from .sources import (
    CropAutomatorSourceAdapter,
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
    CropAutomatorDestinationAdapter,
    TerraformerDestinationAdapter,
    SeedMakerDestinationAdapter,
    WasteDisposalDestinationAdapter,
    DispenserDestinationAdapter,
    EssenceLiquifierDestinationAdapter,
    SupplyDockDestinationAdapter,
    BatteryChargerDestinationAdapter,
    PioneerDestinationAdapter,
    SmelterDestinationAdapter,
    FabricatorDestinationAdapter,
    InventoryDestinationAdapter,
    DroneStationDestinationAdapter,
    BioLabDestinationAdapter,
    BioExchangeDestinationAdapter,
    WarehouseDestinationAdapter,
)
from .bio_caster import BioCasterDestinationAdapter


SOURCE_ADAPTERS = [
    CropAutomatorSourceAdapter(),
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
    CropAutomatorDestinationAdapter(),
    TerraformerDestinationAdapter(),
    SeedMakerDestinationAdapter(),
    WasteDisposalDestinationAdapter(),
    DispenserDestinationAdapter(),
    EssenceLiquifierDestinationAdapter(),
    SupplyDockDestinationAdapter(),
    BatteryChargerDestinationAdapter(),
    PioneerDestinationAdapter(),
    SmelterDestinationAdapter(),
    FabricatorDestinationAdapter(),
    InventoryDestinationAdapter(),
    DroneStationDestinationAdapter(),
    BioLabDestinationAdapter(),
    BioExchangeDestinationAdapter(),
    BioCasterDestinationAdapter(),
    WarehouseDestinationAdapter(),
]


def get_destination_adapter(equipment):

    for adapter in DESTINATION_ADAPTERS:

        if adapter.supports(equipment):
            return adapter

    return None