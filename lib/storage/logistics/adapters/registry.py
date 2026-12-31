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
    FeedMakerSourceAdapter,
    InventorySourceAdapter,
    WarehouseSourceAdapter,
    StorageBinSourceAdapter,
    LeadCaskSourceAdapter,
    FuelAssemblerSourceAdapter,
    DroneCargoSourceAdapter,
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
    FeedMakerDestinationAdapter,
    InventoryDestinationAdapter,
    DroneStationDestinationAdapter,
    BioLabDestinationAdapter,
    BioExchangeDestinationAdapter,
    WarehouseDestinationAdapter,
    StorageBinDestinationAdapter,
    FuelAssemblerDestinationAdapter,
    ReactorDestinationAdapter,
    LeadCaskDestinationAdapter,
    DroneCargoDestinationAdapter,
    LightningRodDestinationAdapter,
)

from .bio_caster import BioCasterDestinationAdapter


SOURCE_ADAPTERS = [
    CropAutomatorSourceAdapter(),
    SeedMakerSourceAdapter(),
    BatteryChargerSourceAdapter(),
    DroneStationSourceAdapter(),
    DroneCargoSourceAdapter(),
    PioneerSourceAdapter(),
    SmelterSourceAdapter(),
    FabricatorSourceAdapter(),
    FeedMakerSourceAdapter(),
    InventorySourceAdapter(),
    WarehouseSourceAdapter(),
    StorageBinSourceAdapter(),
    LeadCaskSourceAdapter(),
    FuelAssemblerSourceAdapter(),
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
    DroneCargoDestinationAdapter(),
    PioneerDestinationAdapter(),
    SmelterDestinationAdapter(),
    FabricatorDestinationAdapter(),
    FeedMakerDestinationAdapter(),
    InventoryDestinationAdapter(),
    DroneStationDestinationAdapter(),
    BioLabDestinationAdapter(),
    BioExchangeDestinationAdapter(),
    BioCasterDestinationAdapter(),
    WarehouseDestinationAdapter(),
    StorageBinDestinationAdapter(),
    FuelAssemblerDestinationAdapter(),
    ReactorDestinationAdapter(),
    LeadCaskDestinationAdapter(),
    LightningRodDestinationAdapter(),
]


def get_destination_adapter(equipment):

    for adapter in DESTINATION_ADAPTERS:

        if adapter.supports(equipment):
            return adapter

    return None