# call "C:\ProgramData\anaconda3\condabin\conda.bat" activate pypsa-isolated

from pathlib import Path
import inspect
import pandas as pd
import xarray as xr
import argparse
import math
import numpy as np
import config_vicente as cv

from config_vicente import (
    get_case_paths,
    validate_inputs,
    run_case_multiple_years,
    export_results_to_csv
)

# =====================================
# 1. CONFIGURACION GENERAL
# =====================================

YEARS = [2025, 2030, 2040, 2050]

CASE = "rapa_nui"

parser = argparse.ArgumentParser()
parser.add_argument("--scenario", default="BAU_base", choices=["BAU_base", "EV_00", "IND_00", "ACS_00", "ALL_base"])
parser.add_argument("--solo-validar", action="store_true")
args = parser.parse_args()

SCENARIO = args.scenario


INPUT_FOLDER = Path(
    Path(__file__).resolve().parent / "input_rapa_nui_v3"
).resolve()

# =====================================
# 2. CARGAR ARCHIVOS CSV
# =====================================

paths = get_case_paths(str(INPUT_FOLDER))

# V3 definitiva: conservar la configuracion Pacific/Easter.
general = pd.read_csv(paths["csv_general"])
tz_rows = general["parameter"].eq("vre_time_zone")
assert tz_rows.sum() == 1, "Se esperaba una fila vre_time_zone."
assert general.loc[tz_rows, "value"].iloc[0] == "Pacific/Easter"
assert str(general.loc[tz_rows, "enabled"].iloc[0]).strip().lower() in {"true", "1", "yes", "y"}
assert not general["parameter"].eq("vre_utc_offset_hours").any(), "Revisar configuracion horaria duplicada."

OUTPUT_DIR = Path(__file__).resolve().parent / "output_frontera_co2_bess_libre"

# No activar restricciones adicionales por accidente.
if (INPUT_FOLDER / "fuel_limits.csv").exists():
    raise ValueError("Existe fuel_limits.csv. Revisar antes de ejecutar V3.")

# Sensibilidad: cambiar exclusivamente las cotas BESS flexibles.
# El CSV original y el resto de los inputs V3 se mantienen intactos.
storage_original = Path(paths["csv_storage"])
storage = pd.read_csv(storage_original, dtype=str, keep_default_na=False)
mask = (storage["technology"].str.strip().str.lower().eq("bess")
        & storage["commissioning_type"].str.strip().str.lower().eq("flexible")
        & storage["enabled"].str.strip().str.lower().isin(["true", "1", "yes", "y"]))
if int(mask.sum()) != 8:
    raise ValueError(f"Se esperaban 8 BESS flexibles habilitados; encontrados {int(mask.sum())}.")
bound_cols = [c for c in ["max_power_mw", "p_nom_max_mw", "installed_power_max_mw"] if c in storage.columns]
if not bound_cols:
    raise ValueError("No se encontraron columnas de cota de expansion BESS.")
print("\nCOTAS BESS ANTERIORES:")
print(storage.loc[mask, ["asset_id", *bound_cols]].to_string(index=False))
storage.loc[mask, bound_cols] = ""
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
storage_sensitivity = OUTPUT_DIR / "storage_capacity_bess_libre.csv"
storage.to_csv(storage_sensitivity, index=False)
paths["csv_storage"] = str(storage_sensitivity)
print("CSV DE SENSIBILIDAD:", storage_sensitivity)
print("BESS flexibles: sin cota maxima explicita; comprometido intacto.")

print("CARPETA DE RESULTADOS:", OUTPUT_DIR)
print("GENERAL UTILIZADO:", paths["csv_general"])

print("\nARCHIVO DE GENERADORES UTILIZADO:")
print(paths["csv_capacity"])

print("\nCAPACIDADES DE GENERACION CARGADAS:")
print(pd.read_csv(paths["csv_capacity"]).to_string(index=False))

catalogo = pd.read_csv(
    INPUT_FOLDER / "escenarios.csv"
).set_index("scenario")

if SCENARIO not in catalogo.index:
    raise ValueError("Escenario no reconocido.")

seleccion = catalogo.loc[SCENARIO]

# No se impone un limite CO2 a priori: se calcula en 2050.
EMISIONES_BASE = 12815.470950
if seleccion["cap_mode"] != "none":
    raise ValueError("Usar el escenario base de la familia elegida.")

PROFILE = seleccion["demand_profile"]

demand_file = (
    INPUT_FOLDER
    / "demand_profiles_scenarios"
    / f"demand_profiles_{PROFILE}.csv"
)

print("\nESCENARIO ACTIVO:", SCENARIO)
print("PERFIL DE DEMANDA:", PROFILE)

if not demand_file.is_file():
    raise FileNotFoundError(demand_file)

paths["csv_demand"] = str(demand_file)

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
paths["csv_demand_summary"] = str(
    OUTPUT_DIR / f"demand_validation_{SCENARIO}.csv"
)

# Comprobar demanda anual
demand = pd.read_csv(demand_file)

demand["timestamp"] = pd.to_datetime(
    demand["timestamp"]
)

# Verificar que se conservaron las magnitudes anuales de V2.
base = [15944.0, 19752.665, 27859.799, 35658.846]
extra = {
    "BAU": [0.0, 0.0, 0.0, 0.0],
    "EV": [0.0, 177.20392029374986, 465.66538043929427, 783.1673111708545],
    "IND": [0.0, 12.31055, 36.93165, 73.8633],
    "ACS": [0.0, 31.035397248, 77.58849312, 155.17698624],
}
extra["ALL"] = [sum(v[i] for v in extra.values()) for i in range(4)]
family = SCENARIO.split("_")[0]
expected = pd.Series([b + e for b, e in zip(base, extra[family])], index=YEARS)
actual = demand.groupby(demand["timestamp"].dt.year)["demand_mw"].sum()
print("\nDemanda anual cargada [MWh]:")
print(actual)
if set(actual.index) != set(YEARS) or not (actual.reindex(YEARS).sub(expected).abs() <= 0.01).all():
    raise ValueError(f"Demanda anual distinta de V2 para {SCENARIO}: {actual.to_dict()}")


# =====================================
# 3. ARCHIVO METEOROLOGICO ERA5
# =====================================

cutout = Path(
    Path(__file__).resolve().parent / "data/rapa_nui_2025.nc"
).resolve()

if not cutout.is_file():
    raise FileNotFoundError(cutout)

with xr.open_dataset(cutout) as ds:
    WEATHER_YEAR = int(
        ds["time"].dt.year.values[0]
    )

if WEATHER_YEAR != 2025:
    raise ValueError(f"Ano meteorologico inesperado: {WEATHER_YEAR}")
print("\nAno meteorologico:", WEATHER_YEAR)

# =====================================
# 4. VALIDACION DE INPUTS
# =====================================

valid_args = inspect.signature(
    validate_inputs
).parameters

validation_options = {
    **paths,
    "enable_hydrogen": False,
    "enable_heat": False,
    "enable_ptx": False,
    "strict": True
}

validation_paths = {
    k: v for k, v in validation_options.items()
    if k in valid_args
}

validate_inputs(**validation_paths)

print("\nVALIDACION HUSOS HORARIOS")
for year in YEARS:
    utc = pd.DatetimeIndex([
        f"{year}-01-15 12:00", f"{year}-07-15 12:00"
    ], tz="UTC")
    local = utc.tz_convert("Pacific/Easter")
    offsets = [x.utcoffset().total_seconds()/3600 for x in local]
    print(year, offsets)
    if offsets != [-5.0, -6.0]:
        raise ValueError(
            f"Reglas horarias inesperadas en {year}: {offsets}. "
            "Revisar zona horaria antes de optimizar."
        )

if args.solo_validar:
    print("\nValidacion de inputs completada; no se ejecuto Gurobi.")
    raise SystemExit(0)

# =====================================
# 5. FRONTERA DE DESCARBONIZACION
# =====================================
# Se conservan las restricciones originales. El callback adicional solo
# modifica el modelo en memoria durante este proceso, no config_vicente.py.
original_callback = cv.add_custom_constraints
minimizar_co2 = False
TOL_CO2 = 0.01  # tCO2: tolerancia del segundo nivel (costos)
TOL_ENS = 1e-4  # MWh: comprobacion numerica, no permiso de ENS


def factores(n):
    """tCO2/MWh electrico; misma convencion que export_results_to_csv."""
    f = n.generators.carrier.map(n.carriers.co2_emissions).fillna(0.0)
    eff = n.generators.efficiency.astype(float)
    if (eff[f.ne(0)] <= 0).any() or not eff[f.ne(0)].notna().all():
        raise ValueError("Eficiencia invalida de generador emisor")
    return f / eff.where(eff.gt(0), 1.0)


def restricciones_frontera(n, snapshots):
    original_callback(n, snapshots)
    m = n.model
    p = m.variables["Generator-p"]
    slack = n.generators.index[n.generators.carrier.eq("slack")]
    if len(slack) != 2:
        raise ValueError(f"Se esperaban dos generadores slack: {list(slack)}")
    for i, asset in enumerate(slack):
        dispatch = cv._select_single_linopy_label(p, "Generator", asset)
        m.add_constraints(dispatch == 0, name=f"Frontera_ENS_cero_{i}")
    if minimizar_co2:
        if set(pd.DatetimeIndex(snapshots).year) != {2050}:
            raise ValueError("La minimizacion de CO2 se aplica solo a 2050")
        w = n.snapshot_weightings.generators.reindex(snapshots).astype(float)
        weights = xr.DataArray(w.to_numpy(), coords={"snapshot": snapshots}, dims=("snapshot",))
        f = factores(n)
        expr = None
        for asset, ef in f[f.ne(0)].items():
            dispatch = cv._select_single_linopy_label(p, "Generator", asset)
            term = (dispatch * weights).sum() * float(ef)
            expr = term if expr is None else expr + term
        if expr is None:
            raise ValueError("No se encontraron generadores emisores")
        m.add_objective(expr, overwrite=True, sense="min")


def indicadores(result):
    n = result["network"]
    if str(result["status"]).lower() != "ok" or str(result["condition"]).lower() != "optimal":
        raise RuntimeError("Se requiere una solucion optima")
    if result.get("vre_time_zone") != "Pacific/Easter":
        raise RuntimeError("Correccion horaria no aplicada")
    w = n.snapshot_weightings.generators
    if not w.eq(1.0).all():
        raise RuntimeError("Se esperaban snapshots horarios unitarios")
    p = n.generators_t.p.reindex(columns=n.generators.index)
    if p.isna().any().any():
        raise RuntimeError("Despacho incompleto")
    annual = p.mul(w, axis=0).sum()
    slack = n.generators.index[n.generators.carrier.eq("slack")]
    ens = float(p[slack].abs().mul(w, axis=0).sum().sum())
    if ens > TOL_ENS:
        raise RuntimeError(f"ENS distinta de cero: {ens} MWh")
    co2 = float((annual * factores(n)).sum())
    g = n.generators
    st = n.storage_units
    bess = st.loc[st.carrier.eq("bess")]
    flexible = bess.loc[bess.p_nom_extendable.astype(bool)]
    if not np.isposinf(flexible.p_nom_max.astype(float)).all():
        raise RuntimeError("Todavia existen cotas superiores finitas en BESS flexibles")
    return dict(year=result["year"], co2_tons=co2,
                reduction_pct=100*(1-co2/EMISIONES_BASE), ens_mwh=ens,
                diesel_mwh=float(annual[g.carrier.eq("diesel")].sum()),
                diesel_mw=float(g.loc[g.carrier.eq("diesel"), "p_nom_opt"].sum()),
                pv_mw=float(g.loc[g.carrier.isin(["solar", "rooftop_pv"]), "p_nom_opt"].sum()),
                bess_mw=float(bess.p_nom_opt.sum()),
                bess_mwh=float((bess.p_nom_opt*bess.max_hours).sum()))

options = dict(weather_year=WEATHER_YEAR, case_name=CASE,
               solver_name="gurobi", fallback_to_highs=False,
               cutout_file=str(cutout), prepare_cutout=False,
               vre_profile_method="atlite_technology", enable_hydrogen=False,
               enable_heat=False, enable_ptx=False, **paths)

try:
    cv.add_custom_constraints = restricciones_frontera
    print("\nETAPA 1: PLANIFICACION ECONOMICA 2025-2040 CON ENS CERO", flush=True)
    results = cv.run_case_multiple_years(years=[2025,2030,2040],
                    enable_year_linking=True, co2_cap_tons=None, **options)
    for r in results.values():
        print(indicadores(r))
    prev = results[2040]["network"]
    print("\nETAPA 2: MINIMIZAR EMISIONES 2050 CON ENS CERO", flush=True)
    minimizar_co2 = True
    minimum = cv.run_case(year=2050, previous_year_network=prev, co2_cap_tons=None, **options)
    min_metrics = indicadores(minimum)
    e_min = min_metrics["co2_tons"]
    if not math.isclose(e_min, float(minimum["objective"]), abs_tol=TOL_CO2, rel_tol=0):
        raise RuntimeError(f"Objetivo CO2 no coincide con despacho: {minimum['objective']} vs {e_min}")
    if e_min < -TOL_CO2:
        raise RuntimeError("Emisiones negativas inesperadas")
    e_ref = indicadores(results[2025])["co2_tons"]
    if abs(e_ref-EMISIONES_BASE)>TOL_CO2:
        raise RuntimeError(f"Referencia 2025 inesperada: {e_ref}")
    print("MINIMO CO2 [tCO2]:", e_min, flush=True)
    print("MAXIMA REDUCCION [%]:", min_metrics["reduction_pct"], flush=True)
    print("\nETAPA 3: MINIMIZAR COSTOS EN LA FRONTERA DE CO2", flush=True)
    minimizar_co2 = False
    cap = max(0.0,e_min)+TOL_CO2
    economical = cv.run_case(year=2050, previous_year_network=prev, co2_cap_tons=cap, **options)
    cost_metrics = indicadores(economical)
    if not e_min-TOL_CO2 <= cost_metrics["co2_tons"] <= cap+1e-4:
        raise RuntimeError("Emisiones fuera de la tolerancia de frontera")
    results[2050] = economical
    folder = Path(cv.export_results_to_csv(results, case_name=CASE,
               scenario_name=f"{SCENARIO}_max_descarbonizacion_bess_libre", output_base_dir=str(OUTPUT_DIR)))
    rows = [dict(etapa="minimo_emisiones", **min_metrics),
            dict(etapa="minimo_costo_en_frontera", **cost_metrics,
                 objective_usd_year=economical["objective"], co2_cap_tons=cap)]
    pd.DataFrame(rows).to_csv(folder/"frontera_co2_2050.csv", index=False)
    annual_rows = [dict(**indicadores(r), objective_usd_year=r["objective"]) for r in results.values()]
    pd.DataFrame(annual_rows).to_csv(folder/"frontera_co2_anual.csv", index=False)
    print("\nRESULTADO FRONTERA 2050")
    print(pd.DataFrame(rows).to_string(index=False))
    print("\nResultados guardados en:", folder)
finally:
    cv.add_custom_constraints = original_callback
