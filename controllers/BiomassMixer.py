# ==========================================
# BIOMASS MIXER CONTROLLER v1.1
#
# DESIGN:
# - Connect registered biome essence tanks.
# - Keep the biomass mixer controller running.
# - Monitor biomass production and phase progress.
# - Report missing essence supply or stalled state.
# - Biomass production is handled automatically by the mixer.
# ==========================================

POLL_INTERVAL = 10

# ==========================================
# ESSENCE TANK CONFIGURATION
# ==========================================

FROZEN_TANK_ID = None
COASTAL_TANK_ID = "liquid_tank_24"
GEOTHERMAL_TANK_ID = None
VOLCANIC_TANK_ID = None
DEEP_TANK_ID = "liquid_tank_30"


# ==========================================
# ESSENCE CONNECTIONS
# ==========================================

def connect_essences():

    connected = []

    if FROZEN_TANK_ID:
        self.frozen_essence_in.connect(FROZEN_TANK_ID)
        connected.append("Frozen")

    if COASTAL_TANK_ID:
        self.coastal_essence_in.connect(COASTAL_TANK_ID)
        connected.append("Coastal")

    if GEOTHERMAL_TANK_ID:
        self.geothermal_essence_in.connect(GEOTHERMAL_TANK_ID)
        connected.append("Geothermal")

    if VOLCANIC_TANK_ID:
        self.volcanic_essence_in.connect(VOLCANIC_TANK_ID)
        connected.append("Volcanic")

    if DEEP_TANK_ID:
        self.deep_essence_in.connect(DEEP_TANK_ID)
        connected.append("Deep")

    return connected


# ==========================================
# INITIALIZATION
# ==========================================

connected = connect_essences()

self.set_status(
    "Essence connections: " + ", ".join(connected),
    "info"
)


# ==========================================
# CONTROL LOOP
# ==========================================

while True:

    phase = self.phase()
    required = self.required_essences()
    active = self.active_essences()
    mixing = self.mixing_essences()
    rate = self.biomass_rate()
    stalled = self.is_stalled()
    tier = self.tier()

    if stalled:

        self.set_status(
            "Biomass stalled"
            + " | Phase: " + str(phase)
            + " | Essence: " + str(active)
            + "/" + str(required),
            "warn"
        )

    elif active < required:

        self.set_status(
            "Waiting for essence supply"
            + " | Phase: " + str(phase)
            + " | Essence: " + str(active)
            + "/" + str(required),
            "warn"
        )

    else:

        self.set_status(
            "Biomass production active"
            + " | Rate: " + str(round(rate, 2)) + " t/h"
            + " | Mixing: " + str(mixing)
            + "/" + str(active)
            + " | Phase: " + str(phase)
            + " | Mk " + str(tier),
            "info"
        )

    sleep(POLL_INTERVAL)