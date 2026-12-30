
import pandas as pd

from build_demand_scenarios import (
    read_base_demand,
    make_snapshots_for_year,
    map_profile_to_year
)

# Archivos de entrada
archivo_base = "input_rapa_nui/demand_profiles.csv"

archivo_config = (
    "input_rapa_nui_tendencial/"
    "config_demand_scenarios.csv"
)

# Leer perfil original del profesor
base = read_base_demand(
    archivo_base,
    base_year=2025
)

perfil = base[
    (base["zone"] == "hanga_roa")
    & (base["demand_type"] == "electricity")
].sort_values("timestamp")

if perfil["timestamp"].duplicated().any():
    raise ValueError("El perfil contiene horas duplicadas")

perfil = perfil.set_index("timestamp")["demand_mw"]

# Leer configuracion de demanda
cfg = pd.read_csv(archivo_config)

# Permitir factores de crecimiento decimales
cfg["growth_factor"] = cfg["growth_factor"].astype(float)

# Calcular factores de crecimiento
for i, row in cfg.iterrows():

    year = int(row["year"])
    energia_objetivo = float(row["annual_energy_mwh"])

    snapshots = make_snapshots_for_year(year)

    perfil_adaptado = map_profile_to_year(
        perfil,
        snapshots
    )

    energia_original = perfil_adaptado.sum()

    if energia_original <= 0:
        raise ValueError("Energia base nula")

    factor = energia_objetivo / energia_original

    cfg.loc[i, "growth_factor"] = factor

    print(
        year,
        "Energia base:", round(energia_original, 2),
        "Factor:", round(factor, 8),
        "Objetivo:", energia_objetivo
    )

# Actualizar archivo de configuracion
cfg.to_csv(archivo_config, index=False)

print("Factores actualizados correctamente")
