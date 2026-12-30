from pathlib import Path
import pandas as pd

INPUT = Path("input_rapa_nui_tendencial")

timestamps = pd.date_range(
    start="2025-01-01 00:00:00",
    periods=8760,
    freq="h"
)

perfil = pd.DataFrame({
    "timestamp": timestamps
})

hora = perfil["timestamp"].dt.hour

perfil["dhw_hp"] = (
    (hora >= 11) & (hora < 16)
).astype(float)

perfil.to_csv(
    INPUT / "profiles_acs.csv",
    index=False
)

print("Perfil ACS creado correctamente")
print("Horas totales:", len(perfil))
print("Horas de funcionamiento:", perfil["dhw_hp"].sum())
