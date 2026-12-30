
from pathlib import Path
import pandas as pd
import numpy as np

# ============================================================
# 1. RUTA DE LOS PERFILES DE DEMANDA
# ============================================================

ROOT = Path(__file__).resolve().parent

FOLDER = (
    ROOT
    / "input_rapa_nui_tendencial"
    / "demand_profiles_scenarios"
)

# ============================================================
# 2. CARGAR PERFILES EXISTENTES
# ============================================================

profiles = {}

for name in ["BAU_base", "EV", "IND", "ACS"]:

    path = FOLDER / f"demand_profiles_{name}.csv"

    profiles[name] = pd.read_csv(path)

    profiles[name]["timestamp"] = pd.to_datetime(
        profiles[name]["timestamp"]
    )

    profiles[name]["demand_mw"] = pd.to_numeric(
        profiles[name]["demand_mw"],
        errors="raise"
    )

    print(f"Perfil {name} cargado correctamente.")

# ============================================================
# 3. VALIDAR ESTRUCTURA Y ALINEACION HORARIA
# ============================================================

base = profiles["BAU_base"].copy()

columns = base.columns.tolist()

keys = [
    col for col in columns
    if col != "demand_mw"
]

indexed = {}

for name, df in profiles.items():

    if set(df.columns) != set(columns):
        raise ValueError(
            f"Columnas incompatibles: {name}"
        )

    if df.isna().any().any():
        raise ValueError(
            f"Datos faltantes: {name}"
        )

    if not np.isfinite(df["demand_mw"]).all():
        raise ValueError(
            f"Demanda no finita: {name}"
        )

    if df.duplicated(keys).any():
        raise ValueError(
            f"Registros duplicados: {name}"
        )

    indexed[name] = df.set_index(keys).sort_index()

    if not indexed[name].index.equals(
        indexed["BAU_base"].index
    ):
        raise ValueError(
            f"Perfil no alineado: {name}"
        )

# ============================================================
# 4. CALCULAR DEMANDAS ADICIONALES
# ============================================================

bau = indexed["BAU_base"]["demand_mw"]

delta_ev = indexed["EV"]["demand_mw"] - bau

delta_ind = indexed["IND"]["demand_mw"] - bau

delta_acs = indexed["ACS"]["demand_mw"] - bau

# ============================================================
# 5. CONSTRUIR DEMANDA CONJUNTA
# ============================================================

all_profile = indexed["BAU_base"].copy()

all_profile["demand_mw"] = (
    bau
    + delta_ev
    + delta_ind
    + delta_acs
)

all_profile = all_profile.reset_index()

# Mantener la estructura original del CSV

all_profile = all_profile[columns]

if (all_profile["demand_mw"] < 0).any():
    raise ValueError(
        "Se encontraron demandas negativas."
    )

# ============================================================
# 6. VALIDAR DEMANDA ANUAL
# ============================================================

annual = all_profile.groupby(
    all_profile["timestamp"].dt.year
)["demand_mw"].sum()

expected = pd.Series({
    2025: 15944.000,
    2030: 20234.525,
    2040: 29092.379,
    2050: 37631.286
})

if set(annual.index) != set(expected.index):
    raise ValueError("Años de demanda incorrectos.")

validation = pd.DataFrame({
    "Demanda_calculada_MWh": annual,
    "Demanda_esperada_MWh": expected
})

validation["Diferencia_MWh"] = (
    annual - expected
)

print("\nVALIDACION DE DEMANDA ANUAL")
print(validation.round(6))

if not np.allclose(
    annual.reindex(expected.index),
    expected,
    atol=0.01,
    rtol=0
):
    raise ValueError(
        "La demanda anual no coincide con la esperada."
    )

# ============================================================
# 7. CALCULAR DEMANDA MAXIMA DEL SISTEMA
# ============================================================

hourly = all_profile.groupby(
    "timestamp"
)["demand_mw"].sum()

peak = hourly.groupby(
    hourly.index.year
).max()

print("\nDEMANDA MAXIMA ANUAL [MW]")
print(peak.round(4))

# ============================================================
# 8. EXPORTAR PERFIL CONJUNTO
# ============================================================

output = FOLDER / "demand_profiles_ALL.csv"

all_profile.to_csv(
    output,
    index=False
)

print("\nPerfil conjunto creado correctamente:")
print(output)
