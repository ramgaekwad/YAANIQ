import pandas as pd
import numpy as np

# Set seed for reproducibility
np.random.seed(42)

n_samples = 5000

# 1. Generate Base Features
vehicle_ids = [f"EV_{str(i).zfill(4)}" for i in range(1, n_samples + 1)]
chemistry = np.random.choice(["NMC", "LFP"], size=n_samples, p=[0.6, 0.4])
cycles = np.random.uniform(10, 2500, size=n_samples)
temp = np.random.normal(30, 8, size=n_samples) # Mean 30C, SD 8C
temp = np.clip(temp, 10, 55)
fast_charge = np.random.uniform(0.0, 1.0, size=n_samples)
dod = np.random.uniform(15.0, 95.0, size=n_samples)

# 2. Physics-Based Degradation Calculation
# Base SoH starts at 100%
soh = np.full(n_samples, 100.0)

# Factor A: Cycle count degradation (LFP degrades slower than NMC)
chem_multiplier = np.where(chemistry == "NMC", 0.012, 0.008)
soh -= cycles * chem_multiplier

# Factor B: Thermal stress (Accelerates exponentially above 35C)
thermal_penalty = np.where(temp > 35, (temp - 35) * 0.4, 0)
soh -= thermal_penalty * (cycles / 500)

# Factor C: Fast Charging stress (Compounded by heat)
fast_charge_penalty = fast_charge * 4.0 * (temp / 30)
soh -= fast_charge_penalty * (cycles / 500)

# Factor D: Deep discharges (DoD > 80% causes more wear)
dod_penalty = np.where(dod > 80, (dod - 80) * 0.2, 0)
soh -= dod_penalty * (cycles / 500)

# 3. Add realistic noise (sensor inaccuracies, manufacturing variance)
noise = np.random.normal(0, 1.5, size=n_samples)
soh += noise
soh = np.clip(soh, 50.0, 100.0) # Cap SoH bounds

# 4. Correlate Internal Resistance to SoH (Resistance goes up as SoH goes down)
# Base resistance ~12-15 mOhm, increases up to 25+ as SoH drops
internal_res = 14.0 + ((100 - soh) * 0.3) + np.random.normal(0, 0.5, size=n_samples)

# 5. Build DataFrame
df = pd.DataFrame({
    "Vehicle_ID": vehicle_ids,
    "Battery_Chemistry": chemistry,
    "Cycle_Count": np.round(cycles, 0),
    "Operating_Temperature": np.round(temp, 1),
    "Fast_Charge_Frequency": np.round(fast_charge, 2),
    "Depth_of_Discharge": np.round(dod, 1),
    "Internal_Resistance": np.round(internal_res, 2),
    "SoH_Target": np.round(soh, 2)
})

# Save to CSV
df.to_csv("ev_battery_telemetry.csv", index=False)
print("Data generated successfully: 'ev_battery_telemetry.csv'")