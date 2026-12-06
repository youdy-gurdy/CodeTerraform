# ==========================================
# SOLAR PANEL CONTROLLER v1.0
# Solar output: 0.468 kWh/day per panel
# Continuously tracks solar elevation to maximize power generation
# ==========================================

clock = get_component("clock")

while True:
    self.set_tilt(90 - clock.get_elevation())