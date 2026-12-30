# call "C:\ProgramData\anaconda3\condabin\conda.bat" activate pypsa-isolated

from pathlib import Path
import inspect
import pandas as pd
import xarray as xr
import argparse
import numpy as np
import math
import re
from datetime import datetime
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
parser.add_argument("--scenario", default="BAU_base")
parser.add_argument("--solo-principal", action="store_true", help="No ejecutar diagnosticos ni frontera si 2050 es infactible.")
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

OUTPUT_DIR = Path(__file__).resolve().parent / "output_v4"
RUN_DIR = OUTPUT_DIR / SCENARIO / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
if not re.fullmatch(r"(?:BAU|EV|IND|ACS|ALL)_(?:base|00|50|100)", SCENARIO):
    raise ValueError(f"Escenario invalido: {SCENARIO}")

# No activar restricciones adicionales por accidente.
if (INPUT_FOLDER / "fuel_limits.csv").exists():
    raise ValueError("Existe fuel_limits.csv. Revisar antes de ejecutar V4.")

# Copia derivada, exclusiva de esta corrida: no modificar inputs V3.
RUN_DIR.mkdir(parents=True, exist_ok=False)
storage = pd.read_csv(paths["csv_storage"], dtype=str, keep_default_na=False)
mask = (storage["technology"].str.lower().str.strip().eq("bess")
        & storage["commissioning_type"].str.lower().str.strip().eq("flexible")
        & storage["enabled"].str.lower().str.strip().isin(["true", "1", "yes", "y"]))
if int(mask.sum()) != 8:
    raise ValueError(f"Se esperaban ocho BESS candidatos; encontrados {int(mask.sum())}.")
bounds = [c for c in ["max_power_mw", "p_nom_max_mw", "installed_power_max_mw"] if c in storage]
if not bounds:
    raise ValueError("No se encontraron cotas BESS.")
storage.loc[mask, bounds] = ""
storage_file = RUN_DIR / "storage_capacity_v4.csv"
storage.to_csv(storage_file, index=False)
paths["csv_storage"] = str(storage_file)
print("CARPETA DE RESULTADOS:", RUN_DIR)
print("BESS candidatos sin cota maxima; BESS comprometido intacto.")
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

# Referencia 2025 confirmada en pruebas B y C: 12815.470950 tCO2.
# Se conserva el redondeo de V2 y la aplicacion del limite solo en 2050.
EMISIONES_BASE = 12815.471
if SCENARIO.endswith("_50"):
    CO2_CAP = {2050: EMISIONES_BASE * 0.5}
elif SCENARIO.endswith("_100"):
    CO2_CAP = {2050: 0.0}
elif SCENARIO.endswith(("_base", "_00")) and seleccion["cap_mode"] == "none":
    CO2_CAP = None
else:
    raise ValueError(f"Restriccion de emisiones no reconocida: {SCENARIO}")

print("\nRESTRICCIONES DE EMISIONES [tCO2]:")
print(CO2_CAP)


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

paths["csv_demand_summary"] = str(
    RUN_DIR
    / f"demand_validation_{SCENARIO}.csv"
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


# V4: expansion diesel modular por callback, sin editar config_vicente.py.
# La capacidad existente (4.088 MW) no se discretiza.
DIESEL = "diesel_mataveri_candidate"
BASE_CO2 = EMISIONES_BASE
TOL_ENS = 1e-4
TOL_CO2 = 0.01
MODE = "principal"
ENS_CAP = None
original_callback = cv.add_custom_constraints


def factores(n):
    f = n.generators.carrier.map(n.carriers.co2_emissions).fillna(0.0)
    eff = n.generators.efficiency.astype(float)
    if not eff[f.ne(0)].gt(0).all():
        raise ValueError("Eficiencia invalida de generador emisor")
    return f / eff.where(eff.gt(0), 1.0)


def expresion_anual(n, snapshots, factores_por_activo):
    p = n.model.variables["Generator-p"]
    w = n.snapshot_weightings.generators.reindex(snapshots).astype(float)
    weights = xr.DataArray(w.to_numpy(), coords={"snapshot": snapshots}, dims=("snapshot",))
    expr = None
    for asset, factor in factores_por_activo.items():
        dispatch = cv._select_single_linopy_label(p, "Generator", asset)
        term = (dispatch * weights).sum() * float(factor)
        expr = term if expr is None else expr + term
    if expr is None:
        raise RuntimeError("No hay activos para la expresion anual")
    return expr


def restricciones_v4(n, snapshots):
    original_callback(n, snapshots)
    m = n.model
    year = int(pd.DatetimeIndex(snapshots).year[0])
    g = n.generators
    if year >= 2030:
        if DIESEL not in g.index or not bool(g.loc[DIESEL, "p_nom_extendable"]):
            raise RuntimeError("No se encontro el candidato diesel extensible")
        if not math.isclose(float(g.loc[DIESEL, "p_nom_max"]), 10.0, abs_tol=1e-5):
            raise RuntimeError("La cota diesel debe ser 10 MW")
        lower = float(g.loc[DIESEL, "p_nom_min"])
        if abs(lower-round(lower)) > 1e-5:
            raise RuntimeError(f"Capacidad heredada no modular: {lower}")
        # Mismo patron escalar que add_discrete_transmission_constraints.
        modules = m.add_variables(lower=round(lower), upper=10, integer=True,
                                  name="V4_diesel_n_modules")
        capacity = cv._select_single_linopy_label(m.variables["Generator-p_nom"], "Generator", DIESEL)
        m.add_constraints(capacity == modules * 1.0, name="V4_diesel_modular")
        print(f"V4 DIESEL MODULAR {year}: {round(lower)}..10 unidades de 1 MW", flush=True)
    elif DIESEL in g.index:
        raise RuntimeError("El candidato diesel no debe estar disponible en 2025")
    flexible = n.storage_units.loc[n.storage_units.carrier.eq("bess") & n.storage_units.p_nom_extendable.astype(bool)]
    if not np.isposinf(flexible.p_nom_max.astype(float)).all():
        raise RuntimeError("Quedan cotas BESS finitas")
    slack = g.index[g.carrier.eq("slack")]
    if len(slack) != 2:
        raise RuntimeError(f"Se esperaban dos generadores slack: {list(slack)}")
    if MODE in ("principal", "min_co2", "frontera"):
        for i, asset in enumerate(slack):
            p = cv._select_single_linopy_label(m.variables["Generator-p"], "Generator", asset)
            m.add_constraints(p == 0, name=f"V4_ENS_cero_{i}")
    if MODE in ("min_ens", "diagnostico"):
        expr = expresion_anual(n, snapshots, {a:1.0 for a in slack})
        if MODE == "min_ens":
            m.add_objective(expr, overwrite=True, sense="min")
        else:
            if ENS_CAP is None:
                raise RuntimeError("Falta cota ENS del diagnostico")
            m.add_constraints(expr <= ENS_CAP, name="V4_ENS_minima")
    if MODE == "min_co2":
        f = factores(n)
        m.add_objective(expresion_anual(n, snapshots, f[f.ne(0)]), overwrite=True, sense="min")


def indicadores(r, mode):
    n = r["network"]
    year = int(r["year"])
    if str(r["status"]).lower() != "ok" or str(r["condition"]).lower() != "optimal":
        raise RuntimeError(f"Solucion no optima: {year} {r['condition']}")
    if r.get("vre_time_zone") != "Pacific/Easter" or len(n.snapshots) != (8784 if year==2040 else 8760):
        raise RuntimeError("Calendario o zona horaria incorrectos")
    w = n.snapshot_weightings.generators
    if not w.eq(1.0).all():
        raise RuntimeError("Ponderacion horaria inesperada")
    g = n.generators
    p = n.generators_t.p.reindex(index=n.snapshots, columns=g.index)
    if p.isna().any().any():
        raise RuntimeError("Despacho incompleto")
    annual = p.mul(w, axis=0).sum()
    slack = g.index[g.carrier.eq("slack")]
    ens = float(p[slack].abs().mul(w,axis=0).sum().sum())
    if mode in ("principal", "min_co2", "frontera") and ens > TOL_ENS:
        raise RuntimeError(f"ENS no nula: {ens}")
    co2 = float((annual * factores(n)).sum())
    candidate = float(g.loc[DIESEL,"p_nom_opt"]) if DIESEL in g.index else 0.0
    if abs(candidate-round(candidate)) > 1e-5 or not -1e-5 <= candidate <= 10+1e-5:
        raise RuntimeError(f"Inversion diesel no modular: {candidate}")
    diesel = float(g.loc[g.carrier.eq("diesel"),"p_nom_opt"].sum())
    if not math.isclose(diesel,4.088+candidate,abs_tol=1e-5):
        raise RuntimeError("Capacidad diesel existente alterada")
    bess = n.storage_units.loc[n.storage_units.carrier.eq("bess")]
    load = n.loads_t.p.sum(axis=1)
    charge = n.storage_units_t.p_store.sum(axis=1).reindex(n.snapshots,fill_value=0)
    discharge = n.storage_units_t.p_dispatch.sum(axis=1).reindex(n.snapshots,fill_value=0)
    losses = (n.links_t.p0.sum(axis=1)+n.links_t.p1.sum(axis=1)).reindex(n.snapshots,fill_value=0)
    err = float((p.sum(axis=1)+discharge-load-charge-losses).abs().max())
    if not np.isfinite(err) or err > 1e-5:
        raise RuntimeError(f"Error balance horario: {err}")
    cap = r.get("co2_cap_tons")
    if cap is not None and co2 > cap + TOL_CO2:
        raise RuntimeError(f"Emisiones exceden cota: {co2} > {cap}")
    objective = float(r["objective"]) if mode not in ("min_ens", "min_co2") else np.nan
    penalty = float((annual[slack]*g.loc[slack,"marginal_cost"]).sum())
    return dict(scenario=SCENARIO, etapa=mode, year=year, status="optimal",
                demand_mwh=float((load*w).sum()), peak_mw=float(load.max()),
                co2_tons=co2, reduction_pct=100*(1-co2/BASE_CO2), co2_cap_tons=cap,
                ens_mwh=ens, supplied_pct=100*(1-ens/float((load*w).sum())),
                diesel_new_modules=round(candidate), diesel_new_mw=candidate, diesel_mw=diesel,
                diesel_mwh=float(annual[g.carrier.eq("diesel")].sum()),
                pv_mw=float(g.loc[g.carrier.isin(["solar","rooftop_pv"]),"p_nom_opt"].sum()),
                bess_mw=float(bess.p_nom_opt.sum()), bess_mwh=float((bess.p_nom_opt*bess.max_hours).sum()),
                objective_usd_year=objective, ens_penalty_usd_year=penalty,
                objective_without_ens_penalty=objective-penalty, error_balance_max_mw=err)


options = dict(weather_year=WEATHER_YEAR, case_name=CASE, solver_name="gurobi",
               fallback_to_highs=False, solver_options={"DualReductions":0,"MIPGap":0.0,"MIPGapAbs":1e-6},
               cutout_file=str(cutout), prepare_cutout=False, vre_profile_method="atlite_technology",
               enable_hydrogen=False, enable_heat=False, enable_ptx=False, **paths)


def resolver(year, prev=None, cap=None, mode="principal"):
    global MODE
    MODE = mode
    print(f"\nV4 {SCENARIO} / {year} / {mode} / CO2 cap={cap}",flush=True)
    r = cv.run_case(year=year, previous_year_network=prev, co2_cap_tons=cap, **options)
    metrics = indicadores(r,mode)
    print("RESUMEN V4:",metrics,flush=True)
    return r,metrics


def es_infactible(exc):
    # No confundir errores numericos, interrupciones o problemas de codigo con infactibilidad.
    return bool(re.search(r"\bcondition=infeasible(?:,|\s|$)", str(exc)))


def main():
    global ENS_CAP
    results, rows = {}, []
    cv.add_custom_constraints = restricciones_v4
    try:
        prev = None
        for year in YEARS:
            cap = None if CO2_CAP is None else CO2_CAP.get(year)
            try:
                r, row = resolver(year, prev, cap)
            except RuntimeError as exc:
                if not es_infactible(exc) or year != 2050:
                    raise
                rows.append(dict(scenario=SCENARIO, etapa="principal", year=year,
                                 status="infeasible", co2_cap_tons=cap))
                print("INFACTIBLE 2050: no existe solucion principal con ENS cero.",flush=True)
                break
            results[year] = r
            rows.append(row)
            prev = r["network"]
            if year == 2025 and abs(row["co2_tons"]-BASE_CO2)>TOL_CO2:
                raise RuntimeError("Referencia de emisiones 2025 alterada")
        if 2050 in results:
            output = exportar(results,"principal")
            for row in rows: row["result_folder"] = output
        else:
            output = exportar(results,"principal_parcial_2025_2040")
            for row in rows:
                if row["status"] == "optimal": row["result_folder"] = output
            pd.DataFrame(rows).to_csv(RUN_DIR/"resumen_v4.csv",index=False)
            if not args.solo_principal:
                # Dos niveles: minimo deficit, luego minimo costo con ese deficit.
                min_r, min_row = resolver(2050,prev,cap,"min_ens")
                if not math.isclose(min_row["ens_mwh"],float(min_r["objective"]),abs_tol=TOL_ENS,rel_tol=0):
                    raise RuntimeError("Objetivo ENS no coincide con despacho")
                ENS_CAP = min_row["ens_mwh"]+TOL_ENS
                del min_r
                diag, diag_row = resolver(2050,prev,cap,"diagnostico")
                if diag_row["ens_mwh"] > ENS_CAP+TOL_ENS:
                    raise RuntimeError("ENS fuera de tolerancia diagnostica")
                diag_row["ens_min_mwh"] = min_row["ens_mwh"]
                diag_row["result_folder"] = exportar({**results,2050:diag},"diagnostico_ENS")
                rows.extend([min_row,diag_row]); del diag
                pd.DataFrame(rows).to_csv(RUN_DIR/"resumen_v4.csv",index=False)
                # Misma trayectoria 2025-2040; minimizar CO2 con ENS cero.
                min_r, min_row = resolver(2050,prev,None,"min_co2")
                e_min = min_row["co2_tons"]
                if not math.isclose(e_min,float(min_r["objective"]),abs_tol=TOL_CO2,rel_tol=0):
                    raise RuntimeError("Objetivo CO2 no coincide con despacho")
                del min_r
                frontier_cap = 0.0 if abs(e_min)<1e-7 else max(0,e_min)+TOL_CO2
                frontier, frontier_row = resolver(2050,prev,frontier_cap,"frontera")
                frontier_row["co2_min_tons"] = e_min
                frontier_row["reduction_max_pct"] = min_row["reduction_pct"]
                frontier_row["result_folder"] = exportar({**results,2050:frontier},"frontera_CO2")
                rows.extend([min_row,frontier_row])
        df = pd.DataFrame(rows)
        df.to_csv(RUN_DIR/"resumen_v4.csv",index=False)
        print("\nRESUMEN FINAL V4\n",df.drop(columns=["result_folder"],errors="ignore").to_string(index=False),flush=True)
        print("CSV PARA COMPARTIR:",RUN_DIR/"resumen_v4.csv",flush=True)
    finally:
        cv.add_custom_constraints = original_callback


def exportar(results, etiqueta):
    output = cv.export_results_to_csv(results, case_name=CASE,
                scenario_name=SCENARIO + "_" + etiqueta, output_base_dir=str(RUN_DIR))

    for year, result in results.items():
        solar = result["solar_cf"]
        wind = result["wind_cf"]
        assert solar.index.equals(result["network"].snapshots)
        assert wind.index.equals(solar.index)
        assert not solar.isna().any().any()
        assert not wind.isna().any().any()
        solar.to_csv(Path(output) / f"solar_cf_{year}.csv", index_label="snapshot")
        wind.to_csv(Path(output) / f"wind_cf_{year}.csv", index_label="snapshot")
        print("PERFIL SOLAR", year, "horas", len(solar),
              "peak promedio por nodo",
              solar.groupby(solar.index.hour).mean().idxmax().to_dict(),
              "horas equivalentes", solar.sum().round(4).to_dict())
        print("ZONA HORARIA:", result.get("vre_time_zone"))



    if 2050 in results:
        exportar_horario(results, output)
    return str(output)

def exportar_horario(results, output):
    import shutil

    YEAR_ANALYSIS = 2050

    n = results[YEAR_ANALYSIS]["network"]

    folder = Path(output)

    hourly_folder = (
        folder / f"diagnostico_horario_{YEAR_ANALYSIS}"
    )

    hourly_folder.mkdir(
        parents=True,
        exist_ok=True
    )

    print("\n" + "=" * 70)
    print(f"EXPORTACION HORARIA - {YEAR_ANALYSIS}")
    print("=" * 70)


    def export_hourly(df, filename):

        path = hourly_folder / filename

        df.to_csv(
            path,
            index_label="snapshot"
        )

        print(
            f"Exportado: {filename} | "
            f"{df.shape[0]} filas"
        )


    # -------------------------------------
    # 1. DEMANDA ELECTRICA
    # -------------------------------------

    export_hourly(
        n.loads_t.p,
        "demanda_horaria.csv"
    )


    # -------------------------------------
    # 2. GENERACION POR ACTIVO
    # -------------------------------------

    export_hourly(
        n.generators_t.p,
        "generacion_horaria.csv"
    )


    # -------------------------------------
    # 3. GENERACION FOTOVOLTAICA POTENCIAL
    # -------------------------------------

    pv = n.generators.index[
        n.generators["carrier"].isin(
            ["solar", "rooftop_pv"]
        )
    ]

    pv_pu = (
        n.generators_t.p_max_pu
        .reindex(
            index=n.snapshots,
            columns=pv
        )
        .fillna(
            n.generators.loc[pv, "p_max_pu"]
        )
    )

    pv_available = pv_pu.mul(
        n.generators.loc[pv, "p_nom_opt"],
        axis=1
    )

    export_hourly(
        pv_available,
        "fv_potencial_horaria.csv"
    )

    pv_dispatched = n.generators_t.p[pv]

    export_hourly(
        pv_dispatched,
        "fv_despachada_horaria.csv"
    )

    pv_curtailment = (
        pv_available - pv_dispatched
    ).clip(lower=0)

    export_hourly(
        pv_curtailment,
        "fv_vertimiento_horario.csv"
    )


    # -------------------------------------
    # 4. CARGA Y DESCARGA BESS
    # -------------------------------------

    export_hourly(
        n.storage_units_t.p_store,
        "bess_carga_horaria.csv"
    )

    export_hourly(
        n.storage_units_t.p_dispatch,
        "bess_descarga_horaria.csv"
    )


    # -------------------------------------
    # 5. ESTADO DE CARGA BESS
    # -------------------------------------

    export_hourly(
        n.storage_units_t.state_of_charge,
        "bess_soc_horario.csv"
    )

    bess_capacity_mwh = (
        n.storage_units["p_nom_opt"]
        * n.storage_units["max_hours"]
    )

    soc_pct = (
        n.storage_units_t.state_of_charge
        .div(
            bess_capacity_mwh.replace(0, float("nan")),
            axis=1
        )
        * 100
    )

    export_hourly(
        soc_pct,
        "bess_soc_porcentaje.csv"
    )


    # -------------------------------------
    # 6. ENERGIA NO SUMINISTRADA
    # -------------------------------------

    slack = n.generators.index[
        n.generators["carrier"] == "slack"
    ]

    export_hourly(
        n.generators_t.p[slack],
        "ens_horaria.csv"
    )


    # -------------------------------------
    # 7. FLUJOS Y PERDIDAS DE RED
    # -------------------------------------

    export_hourly(
        n.links_t.p0,
        "red_flujos_p0.csv"
    )

    export_hourly(
        n.links_t.p1,
        "red_flujos_p1.csv"
    )

    link_losses = (
        n.links_t.p0 + n.links_t.p1
    )

    export_hourly(
        link_losses,
        "red_perdidas_horarias.csv"
    )


    # -------------------------------------
    # 8. PARAMETROS DE LOS ACTIVOS
    # -------------------------------------

    n.generators.to_csv(
        hourly_folder / "generadores.csv"
    )

    n.storage_units.to_csv(
        hourly_folder / "almacenamiento.csv"
    )

    n.links.to_csv(
        hourly_folder / "red.csv"
    )

    n.loads.to_csv(
        hourly_folder / "cargas.csv"
    )

    n.global_constraints.to_csv(
        hourly_folder / "restricciones_globales.csv"
    )

    n.snapshot_weightings.to_csv(
        hourly_folder / "ponderaciones_horarias.csv"
    )


    # -------------------------------------
    # 9. RESUMEN HORARIO DEL SISTEMA
    # -------------------------------------

    summary = pd.DataFrame(
        index=n.snapshots
    )

    summary["demanda_mw"] = (
        n.loads_t.p.sum(axis=1)
    )

    summary["fv_potencial_mw"] = (
        pv_available.sum(axis=1)
    )

    summary["fv_despachada_mw"] = (
        pv_dispatched.sum(axis=1)
    )

    summary["vertimiento_mw"] = (
        pv_curtailment.sum(axis=1)
    )

    summary["demanda_residual_mw"] = (
        summary["demanda_mw"]
        - summary["fv_potencial_mw"]
    )

    summary["bess_carga_mw"] = (
        n.storage_units_t.p_store.sum(axis=1)
    )

    summary["bess_descarga_mw"] = (
        n.storage_units_t.p_dispatch.sum(axis=1)
    )

    summary["bess_soc_mwh"] = (
        n.storage_units_t.state_of_charge.sum(axis=1)
    )

    summary["ens_mw"] = (
        n.generators_t.p[slack].sum(axis=1)
    )

    summary["perdidas_red_mw"] = (
        link_losses.sum(axis=1)
    )

    export_hourly(
        summary,
        "resumen_horario.csv"
    )


    # -------------------------------------
    # 10. COMPRIMIR RESULTADOS
    # -------------------------------------

    zip_path = shutil.make_archive(
        str(folder / f"diagnostico_horario_{YEAR_ANALYSIS}"),
        "zip",
        root_dir=hourly_folder
    )

    print("\nEXPORTACION HORARIA FINALIZADA")

    print("\nCantidad de horas:", len(n.snapshots))

    print("\nArchivo comprimido:")
    print(zip_path)


if __name__ == "__main__":
    main()
