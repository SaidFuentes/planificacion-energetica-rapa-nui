
from pathlib import Path
import argparse
import numpy as np
import pandas as pd

from build_demand_scenarios import build_synthetic_component

# 1. Seleccion de medida
parser = argparse.ArgumentParser()
parser.add_argument(
    "--measure",
    required=True,
    choices=["EV", "IND", "ACS"]
)
args = parser.parse_args()

MEASURE = args.measure
YEARS = [2025, 2030, 2040, 2050]

ROOT = Path(__file__).resolve().parent
INPUT = ROOT / "input_rapa_nui_tendencial"
PROFILES = INPUT / "demand_profiles_scenarios"

# 2. Cargar demanda tendencial validada
bau = pd.read_csv(
    PROFILES / "demand_profiles_BAU_base.csv"
)
bau["timestamp"] = pd.to_datetime(bau["timestamp"])

keys = ["timestamp", "zone", "demand_type"]

if bau.duplicated(keys).any():
    raise ValueError("Existen registros duplicados en BAU.")

# 3. Cargar datos de mitigacion
mit = pd.read_csv(INPUT / "medidas_mitigacion.csv")

mit = mit[mit["measure"] == MEASURE].copy()
mit["delta_mwh"] = pd.to_numeric(
    mit["delta_mwh"], errors="raise"
)

if mit["delta_mwh"].isna().any():
    raise ValueError(
        "Faltan valores MWh en medidas_mitigacion.csv"
    )

if sorted(mit["year"].tolist()) != YEARS:
    raise ValueError("Revisar los anos de mitigacion.")

if mit.loc[mit["year"] == 2025, "delta_mwh"].iloc[0] != 0:
    raise ValueError("El incremento de 2025 debe ser cero.")

# 4. Seleccionar perfil horario
components = {
    "EV": "ev",
    "IND": "cooking",
    "ACS": "process_electrification"
}

profile_types = {
    "EV": "ev",
    "IND": "cooking",
    "ACS": "dhw_hp"
}

profile_library = {}

# ACS requiere perfil personalizado
if MEASURE == "ACS":
    custom = pd.read_csv(INPUT / "profiles_acs.csv")
    custom["timestamp"] = pd.to_datetime(
        custom["timestamp"]
    )
    custom = custom.set_index("timestamp").sort_index()
    profile_library["dhw_hp"] = custom["dhw_hp"]

# 5. Generar demanda adicional por ano
result = bau.copy()
incrementos = []

for _, item in mit.iterrows():

    year = int(item["year"])
    delta = float(item["delta_mwh"])
    zone = item["zone"]

    mask = (
        (result["timestamp"].dt.year == year)
        & (result["zone"] == zone)
        & (result["demand_type"] == "electricity")
    )

    base = result.loc[mask].sort_values("timestamp")

    snapshots = pd.DatetimeIndex(base["timestamp"])

    expected = pd.date_range(
        f"{year}-01-01",
        f"{year}-12-31 23:00",
        freq="h"
    )

    if not snapshots.equals(expected):
        raise ValueError(f"Perfil BAU incompleto: {year}")

    row = pd.Series({
        "scenario": MEASURE,
        "year": year,
        "zone": zone,
        "component": components[MEASURE],
        "profile_type": profile_types[MEASURE],
        "demand_type": "electricity",
        "annual_energy_mwh": abs(delta),
        "unit_count": np.nan,
        "energy_per_unit_kwh_per_year": np.nan
    })

    extra = build_synthetic_component(
        row=row,
        snapshots=snapshots,
        profile_library=profile_library,
        base_demand_df=bau
    ).sort_values("timestamp")

    if not pd.DatetimeIndex(
        extra["timestamp"]
    ).equals(snapshots):
        raise ValueError("Error de alineacion horaria.")

    # Permitir incrementos positivos o negativos
    extra["demand_mw"] *= np.sign(delta)

    result.loc[base.index, "demand_mw"] = (
        base["demand_mw"].to_numpy()
        + extra["demand_mw"].to_numpy()
    )

    incrementos.append(extra)

    if not np.isclose(extra["demand_mw"].sum(), delta):
        raise ValueError("No cierra la energia anual.")

# 6. Validar demanda resultante
if (result["demand_mw"] < 0).any():
    raise ValueError("Se obtuvo demanda negativa.")

# 7. Exportar nuevo perfil
output = PROFILES / f"demand_profiles_{MEASURE}.csv"

result.to_csv(output, index=False)

pd.concat(incrementos).to_csv(
    PROFILES / f"demand_increment_{MEASURE}.csv",
    index=False
)

# 8. Comparar demanda anual
summary = pd.DataFrame({
    "BAU_MWh": bau.groupby(
        bau["timestamp"].dt.year
    )["demand_mw"].sum(),

    "MITIGACION_MWh": result.groupby(
        result["timestamp"].dt.year
    )["demand_mw"].sum()
})

summary["DELTA_MWh"] = (
    summary["MITIGACION_MWh"] - summary["BAU_MWh"]
)

summary.to_csv(
    PROFILES / f"resumen_demanda_{MEASURE}.csv"
)

print("\nVALIDACION DE DEMANDA ANUAL")
print(summary.round(3))
print("\nArchivo generado:", output)
