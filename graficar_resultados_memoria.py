#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Figuras de metodologia y resultados de la memoria Rapa Nui.
Solo lectura de entradas, resultados V4, planillas y sensibilidades.
Ejecutar: python graficar_resultados_memoria.py
No importa PyPSA ni ejecuta optimizaciones.
"""
from pathlib import Path
import argparse
import sys
from functools import lru_cache
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager, ticker
from matplotlib.patches import Patch
from matplotlib.ticker import FuncFormatter

ROOT = Path(__file__).resolve().parent
# Rutas de las corridas V4 verificadas en output_v4.zip (no se selecciona
# una corrida por fecha de modificacion ni se mezclan etapas de optimizacion).
RUNS = {
    'BAU_base': ('20261211_234346_428451', 'output_rapa_nui_BAU_base_principal_2026_12_11_1'),
    'EV_00': ('20261212_002700_339403', 'output_rapa_nui_EV_00_principal_2026_12_12_1'),
    'IND_00': ('20261212_004330_472262', 'output_rapa_nui_IND_00_principal_2026_12_12_1'),
    'ACS_00': ('20261212_010142_713210', 'output_rapa_nui_ACS_00_principal_2026_12_12_1'),
}
ENERGIA_BAU = {2025: 15944., 2030: 19752.665, 2040: 27859.799, 2050: 35658.846}
ENERGIA_EXTRA = {'EV_00': 783.1673111708545, 'IND_00': 73.8633, 'ACS_00': 155.17698624}
TOL_ENERGIA = 0.01  # MWh; igual que la validacion de entrada V4
TOL_POTENCIA = 1e-7  # MW, o p.u. para perfiles normalizados
ANCHO_CM = 16.5  # Carta: 21.59 - 3 - 2 = 16.59 cm disponibles
COLORES = {'azul': '#294E70', 'ocre': '#A36724', 'verde': '#39766E', 'gris': '#444444'}
MESES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic']
DIAS = ['lun', 'mar', 'mié', 'jue', 'vie', 'sáb', 'dom']


def configurar_estilo(permitir_alternativa=False):
    """Configuracion reutilizable para las figuras del capitulo de resultados."""
    try:
        font_manager.findfont('Times New Roman', fallback_to_default=False)
        fuente = 'Times New Roman'
    except ValueError:
        if not permitir_alternativa:
            raise RuntimeError('Times New Roman no esta disponible para Matplotlib. '
                               'Comprueba la fuente en Windows. Para una prueba '
                               'sin Times New Roman: --permitir-fuente-alternativa')
        fuente = 'Liberation Serif'
        print('AVISO: se usa Liberation Serif solo como fuente alternativa.')
    plt.rcParams.update({
        'font.family': fuente, 'font.size': 12, 'axes.labelsize': 12,
        'axes.titlesize': 12, 'axes.titleweight': 'normal', 'figure.titlesize': 12, 'figure.titleweight': 'bold', 'axes.linewidth': 0.65, 'axes.labelcolor': '#222222',
        'xtick.labelsize': 12, 'ytick.labelsize': 12,
        'xtick.direction': 'out', 'ytick.direction': 'out',
        'xtick.major.size': 3, 'ytick.major.size': 3,
        'xtick.major.width': 0.65, 'ytick.major.width': 0.65,
        'legend.fontsize': 12, 'legend.frameon': False,
        'lines.linewidth': 1.35, 'figure.facecolor': 'white', 'axes.facecolor': 'white',
        'savefig.facecolor': 'white', 'savefig.dpi': 300,
        'axes.spines.top': False, 'axes.spines.right': False,
        'axes.grid': False, 'svg.fonttype': 'path', 'axes.unicode_minus': False,
    })
    print('Fuente:', fuente)


def formato_eje(ax):
    ax.set_axisbelow(True)
    ax.grid(axis='y', color='#D6D6D6', linewidth=0.45, alpha=0.8)
    ax.yaxis.set_major_formatter(ticker.FuncFormatter(lambda x, _: f'{x:g}'.replace('.', ',')))


def guardar(fig, carpeta, nombre):
    carpeta.mkdir(parents=True, exist_ok=True)
    for ext in ('png', 'svg'):
        destino = carpeta / f'{nombre}.{ext}'
        # No usar bbox_inches='tight': conserva las dimensiones fisicas fijadas.
        fig.savefig(destino, dpi=300, facecolor='white')
        print('Guardado:', destino)
    plt.close(fig)


def carpeta_principal(root, escenario):
    stamp, nombre = RUNS[escenario]
    run = root / 'output_v4' / escenario / stamp
    out = run / nombre
    if not out.is_dir():
        raise FileNotFoundError(f'No existe la corrida V4 verificada: {out}. '
                                'Revisa la ubicacion de output_v4; no se elegira otra corrida automaticamente.')
    resumen = pd.read_csv(run / 'resumen_v4.csv')
    principal = resumen[(resumen['scenario'] == escenario) & (resumen['etapa'] == 'principal')]
    if (len(principal) != 4 or set(principal['year']) != set(ENERGIA_BAU)
            or not principal['status'].eq('optimal').all()
            or not np.allclose(principal['ens_mwh'], 0, atol=1e-4, rtol=0)):
        raise ValueError(f'{escenario}: resumen principal incompleto, no optimo o ENS no nula.')
    return out


def calendario(year):
    return pd.date_range(f'{year}-01-01 00:00', f'{year}-12-31 23:00', freq='h')


def validar_indice(idx, year, origen):
    esperado = calendario(year)
    if not idx.equals(esperado):
        raise ValueError(f'{origen}: calendario incorrecto. Se requieren {len(esperado)} '
                         f'horas locales consecutivas, unicas y ordenadas de {year}; '
                         f'se recibieron {len(idx)}. No se interpolaran registros.')


def leer_horario(path, year, columnas=None):
    df = pd.read_csv(path, encoding='utf-8-sig')
    if 'snapshot' not in df.columns:
        raise ValueError(f'{path}: falta snapshot. Columnas: {list(df.columns)}')
    if columnas is not None and set(df.columns) != {'snapshot', *columnas}:
        raise ValueError(f'{path}: columnas distintas de las verificadas: {list(df.columns)}')
    idx = pd.DatetimeIndex(pd.to_datetime(df.pop('snapshot'), errors='raise'), name='snapshot')
    validar_indice(idx, year, path)
    df.index = idx
    df = df.apply(pd.to_numeric, errors='raise')
    if not np.isfinite(df.to_numpy()).all():
        raise ValueError(f'{path}: valores no finitos.')
    return df


def verificar_energia(serie, esperada, etiqueta):
    energia = float(serie.sum())  # MW * 1 h
    if abs(energia - esperada) > TOL_ENERGIA:
        raise ValueError(f'{etiqueta}: {energia:.9f} MWh != {esperada:.9f} MWh esperados.')
    print(f'{etiqueta.replace("BAU_base", "BAU_00")}: {len(serie)} h; {energia:.6f} MWh; '
          f'maximo {serie.max():.6f} MW')


def comprobar_ponderaciones(out):
    path = out / 'diagnostico_horario_2050' / 'ponderaciones_horarias.csv'
    w = leer_horario(path, 2050, ['objective', 'stores', 'generators'])
    if not np.allclose(w.to_numpy(), 1.0, atol=1e-12, rtol=0):
        raise ValueError(f'{path}: ponderaciones distintas de 1 h.')


def demanda_exportada(out, escenario):
    comprobar_ponderaciones(out)
    path = out / 'diagnostico_horario_2050' / 'demanda_horaria.csv'
    d = leer_horario(path, 2050, ['load_hanga_roa', 'load_mataveri'])
    if (d.to_numpy() < -TOL_POTENCIA).any():
        raise ValueError(f'{path}: demanda negativa.')
    total = d.sum(axis=1)
    verificar_energia(total, ENERGIA_BAU[2050] + ENERGIA_EXTRA.get(escenario, 0), escenario)
    print('Origen:', path)
    return d


def demanda_entrada_bau(root, out):
    folder = root / 'input_rapa_nui_v3'
    catalogo = pd.read_csv(folder / 'escenarios.csv', encoding='utf-8-sig')
    fila = catalogo.loc[catalogo['scenario'] == 'BAU_base', 'demand_profile']
    if len(fila) != 1 or fila.iloc[0] != 'BAU_base':
        raise ValueError('El catalogo V4 no identifica un unico perfil BAU_base esperado.')
    path = folder / 'demand_profiles_scenarios' / 'demand_profiles_BAU_base.csv'
    df = pd.read_csv(path, encoding='utf-8-sig')
    if not {'timestamp', 'demand_mw'}.issubset(df.columns):
        raise ValueError(f'{path}: columnas inesperadas: {list(df.columns)}')
    df['timestamp'] = pd.to_datetime(df['timestamp'], errors='raise')
    df['demand_mw'] = pd.to_numeric(df['demand_mw'], errors='raise')
    if df['timestamp'].isna().any() or not np.isfinite(df['demand_mw']).all() or (df['demand_mw'] < 0).any():
        raise ValueError('Entrada BAU con fechas o demandas invalidas.')
    claves = [c for c in df.columns if c != 'demand_mw']
    if df.duplicated(claves).any() or df[claves].isna().any().any():
        raise ValueError('Claves duplicadas o incompletas en la entrada BAU.')
    # Suma por instante: admite formato largo con varios nodos, sin contar
    # varias veces el mismo registro. Se contrasta con energia y pico V4.
    if set(df['timestamp'].dt.year) != set(ENERGIA_BAU):
        raise ValueError('La entrada BAU no contiene los cuatro anos de V4.')
    d = df.groupby('timestamp', sort=True)['demand_mw'].sum()
    anuales = pd.read_csv(out / 'rapa_nui_demand_by_year.csv')
    for y, energia in ENERGIA_BAU.items():
        s = d[d.index.year == y]
        validar_indice(s.index, y, path)
        verificar_energia(s, energia, f'BAU_00 entrada {y}')
        ref = anuales[anuales['year'] == y]
        if abs(ref['demand_mwh'].sum() - s.sum()) > TOL_ENERGIA:
            raise ValueError(f'BAU {y}: energia distinta de la exportacion V4.')
        # V4 BAU concentra demanda en Hanga Roa; el pico nodal es el sistemico.
        if abs(ref['peak_mw'].max() - s.max()) > 1e-5:
            raise ValueError(f'BAU {y}: pico distinto de la exportacion V4.')
    d50 = demanda_exportada(out, 'BAU_base').sum(axis=1)
    if not np.allclose(d[d.index.year == 2050].to_numpy(), d50.to_numpy(), atol=TOL_POTENCIA, rtol=0):
        raise ValueError('Entrada BAU y demanda V4 de 2050 no coinciden hora a hora.')
    d25 = d[d.index.year == 2025]
    # Contraste adicional del perfil 2025 con el balance del nodo Hanga Roa.
    # Los flujos p0 exportados tienen seis decimales: se usan SOLO para validar,
    # nunca para reconstruir el perfil que se grafica.
    links = pd.read_csv(out / 'rapa_nui_links_by_year.csv')
    links = links[links['year'] == 2025].set_index('name', verify_integrity=True)
    flujos = leer_horario(out / 'link_flows' / 'rapa_nui_link_flows_2025.csv', 2025)
    capacidad = pd.read_csv(out / 'rapa_nui_capacity_by_year.csv')
    despacho = pd.read_csv(out / 'rapa_nui_dispatch_by_year.csv')
    hr = capacidad[(capacidad['year']==2025) & (capacidad['bus']=='elec_hanga_roa')]
    gen_hr = despacho[(despacho['year']==2025) & (despacho['bus']=='elec_hanga_roa')
                       & despacho['name'].isin(hr['name'])]
    # En BAU 2025 no hay BESS ni generacion fisica en Hanga Roa; ENS=0.
    # Si cambia esa topologia, se omite este contraste en lugar de imponerla.
    if (set(flujos.columns) == set(links.index) and len(hr) > 0
            and hr['carrier'].eq('slack').all()
            and gen_hr['energy_mwh'].abs().sum() <= TOL_ENERGIA):
        balance = pd.Series(0., index=flujos.index)
        for nombre, enlace in links.iterrows():
            if enlace['bus1'] == 'elec_hanga_roa':
                balance += flujos[nombre] * enlace['efficiency']
            if enlace['bus0'] == 'elec_hanga_roa':
                balance -= flujos[nombre]
        error = float((d25-balance).abs().max())
        if error > 5e-6:
            raise ValueError(f'BAU 2025: entrada y balance de flujos V4 no coinciden: {error:.3e} MW.')
        print(f'Contraste horario BAU 2025 contra flujos V4: error maximo {error:.3e} MW (redondeo CSV).')
    print('Origen:', path, '| columnas:', list(df.columns))
    return d25


def semana_representativa(d):
    # Semana completa lunes-domingo con menor RMSE respecto al promedio
    # anual por dia de la semana y hora. No se construye una semana sintetica.
    media = d.groupby([d.index.dayofweek, d.index.hour]).mean()
    candidatos = []
    for inicio in d.index[(d.index.dayofweek == 0) & (d.index.hour == 0)]:
        fin = inicio + pd.Timedelta(hours=167)
        if fin > d.index[-1]:
            continue
        semana = d.loc[inicio:fin]
        ref = media.reindex(pd.MultiIndex.from_arrays([semana.index.dayofweek, semana.index.hour]))
        rmse = float(np.sqrt(np.mean((semana.to_numpy() - ref.to_numpy()) ** 2)))
        candidatos.append((rmse, inicio, semana))
    rmse, inicio, semana = min(candidatos, key=lambda t: (t[0], t[1]))
    print(f'Semana representativa: {inicio:%d/%m/%Y} al {semana.index[-1]:%d/%m/%Y}; '
          f'RMSE={rmse:.6f} MW; energia={semana.sum():.6f} MWh')
    return semana


def figura_03(root, destino):
    d = demanda_entrada_bau(root, carpeta_principal(root, 'BAU_base'))
    semana = semana_representativa(d)
    fig, axs = plt.subplots(2, 1, figsize=(ANCHO_CM/2.54, 14.5/2.54))
    fig.suptitle('Perfil horario de demanda eléctrica tendencial – 2025', y=0.985)
    fig.subplots_adjust(left=0.16, right=0.98, top=0.86, bottom=0.12, hspace=0.60)
    ax = axs[0]
    ax.plot(d.index, d, color=COLORES['azul'], lw=0.55, rasterized=False)
    ax.set_xlim(d.index[0], d.index[-1])
    ticks = pd.date_range('2025-01-01', '2025-12-01', freq='MS')
    ax.set_xticks(ticks, MESES)
    ax.set_xlabel('Mes de 2025')
    ax.set_ylabel('Demanda [MW]')
    ax.set_ylim(0, d.max()*1.08)
    formato_eje(ax); ax.set_title('(a) Perfil anual', loc='left', pad=7)
    ax = axs[1]
    ax.plot(semana.index, semana, color=COLORES['azul'])
    dias = pd.date_range(semana.index[0], periods=7, freq='D')
    ax.set_xticks(dias, [f'{DIAS[t.dayofweek]}\n{t:%d/%m}' for t in dias])
    ax.set_xlim(semana.index[0], semana.index[-1] + pd.Timedelta(hours=1))
    ax.set_xlabel('Día de la semana (hora local)')
    ax.set_ylabel('Demanda [MW]')
    ax.set_ylim(0, d.max()*1.08)
    formato_eje(ax); ax.set_title('(b) Semana representativa', loc='left', pad=7)
    guardar(fig, destino, 'Figura_03_demanda_tendencial')


def validar_solar(out):
    s25 = leer_horario(out / 'solar_cf_2025.csv', 2025, ['hanga_roa', 'mataveri'])
    s50 = leer_horario(out / 'solar_cf_2050.csv', 2050, ['hanga_roa', 'mataveri'])
    for s in (s25, s50):
        if (s.to_numpy() < -TOL_POTENCIA).any() or (s.to_numpy() > 1+TOL_POTENCIA).any():
            raise ValueError('Disponibilidad FV fuera de [0,1] p.u.')
        if not np.allclose(s['hanga_roa'], s['mataveri'], atol=TOL_POTENCIA, rtol=0):
            raise ValueError('Los nodos tienen perfiles FV distintos; no se graficara uno comun.')
    h = out / 'diagnostico_horario_2050'
    comprobar_ponderaciones(out)
    potencial = leer_horario(h / 'fv_potencial_horaria.csv', 2050)
    g = pd.read_csv(h / 'generadores.csv').set_index('name', verify_integrity=True)
    pv = g[g['carrier'].isin(['solar', 'rooftop_pv'])]
    if set(potencial.columns) != set(pv.index):
        raise ValueError('Activos FV del potencial y tabla de generadores no coinciden.')
    capacidad = pd.to_numeric(pv.loc[potencial.columns, 'p_nom_opt'], errors='raise')
    if not np.isfinite(capacidad).all() or (capacidad < 0).any():
        raise ValueError('Capacidades FV invalidas.')
    if abs(capacidad.sum() - 21.094) > 1e-6:
        raise ValueError(f'Capacidad FV BAU 2050 inesperada: {capacidad.sum()} MW.')
    error = 0.
    for activo in potencial.columns:
        zona = str(pv.loc[activo, 'bus']).removeprefix('elec_')
        if zona not in s50.columns:
            raise ValueError(f'Zona FV desconocida para {activo}: {zona}')
        esperado = s50[zona] * capacidad.loc[activo]
        if not np.allclose(potencial[activo], esperado, atol=TOL_POTENCIA, rtol=0):
            raise ValueError(f'{activo}: potencial != disponibilidad * potencia instalada.')
        if capacidad.loc[activo] > 0:
            error = max(error, float((potencial[activo]/capacidad.loc[activo] - s50[zona]).abs().max()))
    print(f'FV 2050: {capacidad.sum():.3f} MW; potencial {potencial.sum().sum():.6f} MWh; '
          f'error reconstruccion maximo {error:.3e} p.u.')
    # Contraste del activo existente en 2025 con exportaciones anuales.
    cap = pd.read_csv(out / 'rapa_nui_capacity_by_year.csv')
    disp = pd.read_csv(out / 'rapa_nui_dispatch_by_year.csv')
    c25 = cap[(cap['year']==2025) & (cap['carrier']=='solar')]
    if len(c25) != 1 or c25.iloc[0]['name'] != 'solar_mataveri_existing':
        raise ValueError('Activo solar existente 2025 distinto del esperado.')
    energia_potencial_25 = float(c25.iloc[0]['p_nom_opt_mw'] * s25['mataveri'].sum())
    despacho_25 = float(disp.loc[(disp['year']==2025) & (disp['name']=='solar_mataveri_existing'), 'energy_mwh'].sum())
    if despacho_25 > energia_potencial_25 + TOL_ENERGIA:
        raise ValueError('Despacho FV 2025 supera potencial reconstruido.')
    print(f'FV 2025: {s25.mataveri.sum():.6f} h equivalentes; maximo {s25.mataveri.max():.6f} p.u.; '
          f'potencial {energia_potencial_25:.6f} MWh; despacho {despacho_25:.6f} MWh')
    print('Origen:', out / 'solar_cf_2025.csv')
    return s25['mataveri']


def figura_04(root, destino):
    s = validar_solar(carpeta_principal(root, 'BAU_base'))
    verano = s[s.index.month.isin([12, 1, 2])]
    invierno = s[s.index.month.isin([6, 7, 8])]
    if len(verano) != 90*24 or len(invierno) != 92*24:
        raise ValueError('Numero de horas estacionales inesperado.')
    series = [(s, 'Promedio anual', COLORES['azul'], '-'),
              (verano, 'Verano (dic–feb)', COLORES['ocre'], '--'),
              (invierno, 'Invierno (jun–ago)', COLORES['verde'], '-.')]
    fig, ax = plt.subplots(figsize=(ANCHO_CM/2.54, 9.5/2.54))
    fig.suptitle('Disponibilidad fotovoltaica media horaria – 2025', y=0.98)
    fig.subplots_adjust(left=0.17, right=0.98, top=0.87, bottom=0.18)
    for datos, etiqueta, color, estilo in series:
        perfil = datos.groupby(datos.index.hour).mean().reindex(range(24))
        if perfil.isna().any():
            raise ValueError('Hora faltante en promedio FV.')
        print(f'{etiqueta}: {len(datos)} h, maximo medio {perfil.max():.6f} p.u. a las {perfil.idxmax():02d}:00')
        ax.plot(perfil.index, perfil, label=etiqueta, color=color, linestyle=estilo)
    ax.set_xlim(0, 23); ax.set_xticks([0,4,8,12,16,20,23])
    ax.set_ylim(0, 1); ax.set_yticks(np.arange(0, 1.01, .2))
    ax.set_xlabel('Hora local de Rapa Nui [h]'); ax.set_ylabel('Disponibilidad FV [p.u.]')
    ax.legend(loc='upper left'); formato_eje(ax)
    guardar(fig, destino, 'Figura_04_disponibilidad_fotovoltaica')


def figura_06(root, destino):
    bau = demanda_exportada(carpeta_principal(root, 'BAU_base'), 'BAU_base')
    perfiles = {}
    for escenario, energia in ENERGIA_EXTRA.items():
        otro = demanda_exportada(carpeta_principal(root, escenario), escenario)
        if not otro.index.equals(bau.index) or not otro.columns.equals(bau.columns):
            raise ValueError(f'{escenario}: fechas o nodos no coinciden con BAU.')
        delta_nodos = otro - bau
        if (delta_nodos.to_numpy() < -TOL_POTENCIA).any():
            raise ValueError(f'{escenario}: demanda adicional negativa por nodo.')
        delta = delta_nodos.sum(axis=1)
        verificar_energia(delta, energia, f'{escenario} adicional')
        conteo = delta.groupby(delta.index.hour).size().reindex(range(24))
        if not conteo.eq(365).all():
            raise ValueError(f'{escenario}: horas del dia incompletas.')
        perfil = delta.groupby(delta.index.hour).mean().reindex(range(24)) * 1000
        if abs(float(perfil.sum()*365/1000) - energia) > TOL_ENERGIA:
            raise ValueError(f'{escenario}: promedio horario no conserva energia anual.')
        perfiles[escenario] = perfil
        print(f'{escenario}: maximo promedio {perfil.max():.5f} kW; hora {perfil.idxmax():02d}:00')
    acs = perfiles['ACS_00']
    fuera = ~acs.index.isin(range(11,16))
    if (acs[fuera].abs() > TOL_POTENCIA*1000).any() or (acs[~fuera] <= 0).any():
        raise ValueError('ACS: perfil incompatible con ventana [11:00,16:00).')
    fig, axs = plt.subplots(3, 1, figsize=(ANCHO_CM/2.54, 18/2.54), sharex=True)
    fig.suptitle('Perfiles horarios de demanda adicional\npor electrificación – 2050', y=0.985)
    fig.subplots_adjust(left=0.19, right=0.98, top=0.86, bottom=0.09, hspace=0.57)
    fig.supylabel('Demanda adicional [kW]', x=0.035, fontsize=12)
    series = [('EV_00', 'Electromovilidad', COLORES['azul']),
              ('IND_00', 'Cocción por inducción', COLORES['ocre']),
              ('ACS_00', 'Agua caliente sanitaria', COLORES['verde'])]
    for i, (ax, (escenario, etiqueta, color)) in enumerate(zip(axs, series)):
        p = perfiles[escenario]
        if escenario == 'ACS_00':
            ax.step(np.arange(25), np.r_[p.to_numpy(), p.iloc[-1]], where='post', color=color)
        else:
            ax.plot(p.index, p, color=color)
        ax.set_title(f"({'abc'[i]}) {etiqueta}", loc='left', pad=7)
        formato_eje(ax)
        ax.set_ylim(0, p.max()*1.18)
        ax.yaxis.set_major_locator(ticker.MaxNLocator(nbins=4))
        ax.set_xlim(0,24); ax.set_xticks(np.arange(0,25,4))
        ax.tick_params(labelbottom=True)
    axs[-1].set_xlabel('Hora local de Rapa Nui [h]')
    guardar(fig, destino, 'Figura_06_perfiles_electrificacion')



# ============================================================
# FIGURAS DE RESULTADOS (V4)
# ============================================================
CONSOLIDADO = None
OUTPUT_DIR = ROOT / "output" / "figuras_resultados_memoria"
CSV_DIR = OUTPUT_DIR / "csv"

YEARS = [2025, 2030, 2040, 2050]
FAMILIES = ["BAU", "EV", "IND", "ACS", "ALL"]
BASE_SCENARIO_MAP = {
    "BAU": "BAU_00",
    "EV": "EV_00",
    "IND": "IND_00",
    "ACS": "ACS_00",
    "ALL": "ALL_00",
}
HALF_SCENARIO_MAP = {
    "BAU": "BAU_50",
    "EV": "EV_50",
    "IND": "IND_50",
    "ACS": "ACS_50",
    "ALL": "ALL_50",
}
HUNDRED_SCENARIO_MAP = {
    "BAU": "BAU_100",
    "EV": "EV_100",
    "IND": "IND_100",
    "ACS": "ACS_100",
    "ALL": "ALL_100",
}
# Nombres del informe: sufijo 00 = sin restriccion de emisiones.
DISPLAY_NAME = {f"{f}_base": f"{f}_00" for f in FAMILIES}


COLORS = {
    "EV": COLORES["azul"],
    "IND": COLORES["ocre"],
    "ACS": COLORES["verde"],
    "Diesel": "#555555",
    "FV centralizada": "#C49A42",
    "FV residencial": "#39766E",
    "00": "#294E70",
    "50%": "#A36724",
    "Mataveri": "#294E70",
    "Hanga Roa": "#78A8A1",
    "Emisiones evitadas": "#39766E",
    "Incremento eléctrico": "#A36724",
    "Reducción neta": "#294E70",
    "BAU": "#555555",
    "ALL": "#795B77",
}


def fmt_decimal_comma(decimals=1, thousands=False):
    def _formatter(x, pos=None):
        if pd.isna(x):
            return ""
        if abs(x) < 1e-12:
            x = 0.0
        if thousands:
            s = f"{x:,.{decimals}f}"
            s = s.replace(",", "X").replace(".", ",").replace("X", ".")
        else:
            s = f"{x:.{decimals}f}".replace(".", ",")
        return s
    return FuncFormatter(_formatter)




def set_subplot_title(ax, panel_label, title):
    full = f"{panel_label} {title}".strip()
    ax.set_title(full, loc="left", fontweight="bold")


def etiqueta_numero(value, decimals=1):
    return f"{value:,.{decimals}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def annotate_stacked_totals(ax, xs, totals, decimals=0, ypad_frac=0.02, fontsize=10):
    # Desplazamiento en puntos, no en unidades de datos. Los negativos se
    # etiquetan por debajo de la barra para no ocultar el signo ni el cero.
    for x, total in zip(xs, totals):
        if not np.isfinite(total):
            continue
        sign = -1 if total < 0 else 1
        ax.annotate(etiqueta_numero(total, decimals), (x, total),
                    xytext=(0, sign * 4), textcoords="offset points",
                    ha="center", va="bottom" if sign > 0 else "top",
                    fontsize=fontsize, annotation_clip=False)


def annotate_stack_segments(ax, decimals=1, min_ratio=0.085):
    # Solo segmentos suficientemente altos para que el texto sea legible.
    # Los totales y las etiquetas internas no sustituyen los CSV exactos.
    from matplotlib.colors import to_rgb
    top = max((r.get_y()+r.get_height() for r in ax.patches), default=1)
    if top <= 0:
        return
    for r in ax.patches:
        h = r.get_height()
        if not np.isfinite(h) or h/top < min_ratio:
            continue
        red, green, blue = to_rgb(r.get_facecolor())
        lum = .2126*red + .7152*green + .0722*blue
        ax.text(r.get_x()+r.get_width()/2, r.get_y()+h/2,
                etiqueta_numero(h, decimals), ha="center", va="center",
                fontsize=10, color="white" if lum < .53 else "#202020")


def annotate_line_points(ax, xs, ys, decimals=1, fontsize=10, dy_frac=0.02,
                         color="#111111", direction=1, guides=True):
    for x, y in zip(xs, ys):
        if not np.isfinite(y):
            continue
        if guides:
            ax.axvline(x, color="#D0D0D0", linestyle=":", linewidth=.65, zorder=0)
        ax.annotate(etiqueta_numero(y, decimals), (x,y),
                    xytext=(0, 5*direction), textcoords="offset points",
                    ha="center", va="bottom" if direction>0 else "top",
                    fontsize=fontsize, color=color, annotation_clip=False)


def annotate_pair(ax, df, column, decimals=1, suffix=""):
    # Una sola etiqueta si las dos familias coinciden; cuando no coinciden,
    # se ubica una etiqueta sobre el punto superior y otra bajo el inferior.
    for x, group in df.groupby("fv_max_mw", sort=True):
        group = group.sort_values(column)
        vals = group[column].to_numpy()
        if len(vals) != 2:
            raise ValueError("Se requieren dos familias en la sensibilidad FV.")
        if np.isclose(vals[0], vals[1], atol=10**(-decimals)/2, rtol=0):
            choices = [(vals[1], 1, "#222222")]
        else:
            choices = [(r[column], d, COLORS[r["familia"]])
                       for (_, r), d in zip(group.iterrows(), (-1,1))]
        for val, d, c in choices:
            ax.annotate(etiqueta_numero(val, decimals)+suffix, (x,val),
                        xytext=(0, 6*d), textcoords="offset points", ha="center",
                        va="bottom" if d>0 else "top", color=c, fontsize=10,
                        annotation_clip=False)


def annotate_horizontal_bars(ax, ys, xs, decimals=2, dx_frac=0.01, fontsize=10):
    finite = [float(v) for v in xs if pd.notna(v)]
    xmax = max(finite) if finite else 1.0
    offset = xmax * dx_frac
    for y, x in zip(ys, xs):
        if pd.isna(x):
            continue
        label = f"{float(x):.{decimals}f}".replace(".", ",") + " %"
        ax.text(float(x) + offset, y, label, va="center", ha="left", fontsize=fontsize)

def save_figure(fig, name_stem):
    # Conservar ancho fisico y titulos incorporados.
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for ext in ("png", "svg"):
        fig.savefig(OUTPUT_DIR / f"{name_stem}.{ext}", dpi=300, facecolor="white")
    print(f"Figura guardada: {name_stem} (.png y .svg)")


def export_csv(df, name_stem):
    CSV_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(CSV_DIR / f"{name_stem}.csv", index=False, encoding="utf-8-sig")
    print(f"CSV guardado: {name_stem}.csv")


def normalize_scenario(s):
    return DISPLAY_NAME.get(s, s)


def normalized(df):
    df = df.copy()
    if "scenario" in df:
        df["scenario_origen"] = df["scenario"]
        df["scenario"] = df["scenario"].map(normalize_scenario)
    return df


def find_consolidado(root, explicit=None):
    names = ("resultados_principales.csv", "resultados_todas_etapas.csv",
             "generacion_por_tecnologia.csv", "bess_por_activo_2050.csv",
             "indicadores_mensuales_2050.csv", "comparacion_2050.csv",
             "auditoria_horaria_2050.csv")
    options = [explicit] if explicit else [root / "consolidado_v4", root / "output_v4" / "consolidado_v4",
                                           root / "01_resultados_V4", root / "traspaso_memoria_resultados_V4" / "01_resultados_V4"]
    if not explicit:
        options += sorted({p.parent for p in root.glob("**/resultados_principales.csv")
                           if any(x.lower() in ("consolidado_v4", "01_resultados_v4", "output_v4") for x in p.relative_to(root).parts[:-1])})
    for folder in options:
        if folder is not None and all((folder / n).is_file() for n in names):
            print("Consolidado V4:", folder)
            return folder
    raise FileNotFoundError("No se encontro el consolidado V4 completo. Extrae consolidado_resultados_v4.zip en consolidado_v4 o indica --consolidado RUTA. No se usaran resultados V1-V3.")


@lru_cache(None)
def load_main_tables():
    folder = find_consolidado(ROOT, CONSOLIDADO)
    names = ("resultados_principales", "resultados_todas_etapas", "comparacion_2050",
             "generacion_por_tecnologia", "bess_por_activo_2050", "indicadores_mensuales_2050", "auditoria_horaria_2050")
    tables = {n: normalized(pd.read_csv(folder / (n + ".csv"))) for n in names}
    p = tables[names[0]]; t = tables[names[1]]
    expected = {f"{f}_{k}" for f in FAMILIES for k in ("00", "50", "100")}
    if len(p) != 60 or set(p.scenario) != expected or set(p.year) != set(YEARS) or p.duplicated(["scenario", "year"]).any() or not p.etapa.eq("principal").all():
        raise ValueError("Catalogo principal V4 incompleto o duplicado.")
    if not p.archivo_origen.astype(str).str.replace(chr(92), "/", regex=False).str.startswith("output_v4/").all():
        raise ValueError("El consolidado no acredita el origen V4.")
    infeasible = p[p.status.eq("infeasible")]
    if set(infeasible.scenario) != {"ALL_50", *HUNDRED_SCENARIO_MAP.values()} or not infeasible.year.eq(2050).all() or len(infeasible)!=6:
        raise ValueError("Factibilidad distinta de las corridas V4 verificadas.")
    ok = p[p.status.eq("optimal")]
    if len(ok)!=54 or not np.allclose(ok.ens_mwh, 0, atol=1e-4, rtol=0):
        raise ValueError("Soluciones principales no optimas o ENS positiva.")
    if len(t)!=84 or t.duplicated(["scenario","year","etapa"]).any():
        raise ValueError("Etapas V4 incompletas o duplicadas.")
    if len(tables[names[6]])!=21 or not tables[names[6]].horas.eq(8760).all():
        raise ValueError("Auditoria horaria incompleta.")
    pd.testing.assert_frame_equal(p.sort_values(["scenario","year"]).reset_index(drop=True),
        t[t.etapa.eq("principal")].sort_values(["scenario","year"]).reset_index(drop=True),check_dtype=False)
    return tuple(tables[n] for n in names)


def exact_files(names):
    # Rutas exactas o copias del paquete de traspaso, no comodines de versiones.
    for name in names:
        for p in (ROOT/name, *sorted(ROOT.glob("**/"+name))):
            if p.is_file():
                yield p


@lru_cache(None)
def load_sensitivity_tables():
    frames = {}
    for fam in ("BAU", "ALL"):
        original = f"{fam}_base"
        names = [f"{fam}_sensibilidad_fv_2050.csv", "sensibilidad_fv_2050.csv", "sensibilidad_fv_2050(1).csv"]
        paths = [ROOT/"output_sensibilidad_fv"/original/"sensibilidad_fv_2050.csv", *exact_files(names)]
        for path in dict.fromkeys(paths):
            if not path.is_file():
                continue
            d = normalized(pd.read_csv(path))
            if "scenario" not in d or not {"fv_max_mw","reduction_max_pct","co2_min_tons","ens_mwh","bess_mwh","objective_usd_year"}.issubset(d):
                continue
            d = d[d.scenario.eq(f"{fam}_00")].copy()
            d = d[d.fv_max_mw.isin([25,30,35])]
            if len(d)!=3 or set(d.fv_max_mw)!={25,30,35}:
                continue
            if not np.allclose(d.ens_mwh,0,atol=1e-4,rtol=0) or not d.year.eq(2050).all() or not np.isfinite(d[["reduction_max_pct","co2_min_tons","bess_mwh","objective_usd_year"]]).all().all():
                raise ValueError(f"Sensibilidad incompatible: {path}")
            if not np.allclose(d.diesel_mw,4.088,atol=1e-6,rtol=0):
                raise ValueError(f"Sensibilidad {fam} con expansion diesel distinta de la verificada.")
            d["archivo_sensibilidad"] = str(path)
            frames[fam] = d
            print("Sensibilidad",fam,":",path)
            break
        if fam not in frames:
            raise FileNotFoundError(f"No se encontro sensibilidad definitiva para {fam} con 25, 30 y 35 MW.")
    return frames


def load_measure_excels():
    names = {"EV": ["EV_CAR_Evaluacion_Escenarios_Rapa_Nui_ES_actualizado_tarifa2025.xlsx", "EV_CAR_Evaluacion_Escenarios_Rapa_Nui_ES_tasa_7.xlsx"],
             "IND": ["COOK_INDUCTION_Evaluacion_Escenarios_Rapa_Nui_actualizado.xlsx"],
             "ACS": ["DHW_HP_Evaluacion_Escenarios_Rapa_Nui_Opcion2_actualizado.xlsx"]}
    out = {}
    for m, n in names.items():
        path = next(exact_files(n), None)
        if path is None:
            raise FileNotFoundError(f"Planilla definitiva {m} ausente: {n}")
        out[m] = path
        print("Planilla",m,":",path)
    return out


def get_measure_timeseries(excels):
    out = {}
    definitions = {
        "EV": {
            "sheet": "Cálculo_Anual",
            "scenario": "MODERADO",
            "demand_col": "Demanda eléctrica de vehículos [MWh/año]",
            "co2_col": "CO₂ directo evitado [tCO₂/año]",
        },
        "IND": {
            "sheet": "Cálculo_Anual",
            "scenario": "MODERADO",
            "demand_col": "Demanda eléctrica [MWh/año]",
            "co2_col": "CO₂ directo evitado [tCO₂/año]",
        },
        "ACS": {
            "sheet": "Cálculo_Anual",
            "scenario": "MODERADO",
            "demand_col": "Demanda eléctrica adicional [MWh/año]",
            "co2_col": "CO₂ directo evitado [tCO₂/año]",
        },
    }
    for medida, info in definitions.items():
        df = pd.read_excel(excels[medida], sheet_name=info["sheet"], header=1)
        req_cols = ["Escenario", "Año", "Adopción", info["demand_col"], info["co2_col"]]
        for c in req_cols:
            if c not in df.columns:
                raise KeyError(f"No se encontró la columna '{c}' en {excels[medida].name}")
        df = df[df["Escenario"] == info["scenario"]].copy()
        df = df[df["Año"].isin(YEARS)].copy()
        if len(df) != 4 or set(df["Año"]) != set(YEARS):
            raise ValueError(f"Se esperaban 4 años en el Excel {medida} para escenario MODERADO")
        expected_adoption = {"EV":[0,.1,.25,.4], "IND":[0,.05,.15,.3], "ACS":[0,.04,.1,.2]}
        if not np.allclose(df.sort_values("Año")["Adopción"], expected_adoption[medida], atol=1e-10, rtol=0):
            raise ValueError(f"Trayectoria moderada distinta de V4: {medida}")
        df = df[["Año", info["demand_col"], info["co2_col"]]].rename(columns={
            "Año": "year",
            info["demand_col"]: "demanda_adicional_mwh",
            info["co2_col"]: "co2_directo_evitar_ton",
        })
        df["medida"] = medida
        out[medida] = df.sort_values("year").reset_index(drop=True)
    return out


# ============================================================
# GRAFICOS
# ============================================================


def fig_09(measure_data):
    rows = []
    for m, df in measure_data.items():
        tmp = df.copy()
        tmp["Medida"] = m
        rows.append(tmp)
    data = pd.concat(rows, ignore_index=True)

    fig, axes = plt.subplots(2, 1, figsize=(ANCHO_CM/2.54, 16/2.54), constrained_layout=True)

    # (a) Demanda adicional
    pivot_a = data.pivot(index="year", columns="Medida", values="demanda_adicional_mwh").reindex(YEARS)
    bottom = np.zeros(len(pivot_a))
    for medida in ["EV", "IND", "ACS"]:
        vals = pivot_a[medida].values
        axes[0].bar(pivot_a.index, vals, bottom=bottom, width=3.5, color=COLORS[medida], label=medida, edgecolor="white")
        bottom += vals
    axes[0].set_ylabel("Demanda adicional anual [MWh/año]")
    axes[0].set_xlabel("Año")
    axes[0].grid(axis="y", alpha=0.8)
    axes[0].set_axisbelow(True)
    set_subplot_title(axes[0], "(a)", "Demanda eléctrica adicional anual")
    axes[0].yaxis.set_major_formatter(fmt_decimal_comma(0, thousands=True))
    axes[0].legend(frameon=False, ncol=1, loc="upper left")

    # (b) Emisiones directas evitadas
    pivot_b = data.pivot(index="year", columns="Medida", values="co2_directo_evitar_ton").reindex(YEARS)
    bottom = np.zeros(len(pivot_b))
    for medida in ["EV", "IND", "ACS"]:
        vals = pivot_b[medida].values
        axes[1].bar(pivot_b.index, vals, bottom=bottom, width=3.5, color=COLORS[medida], label=medida, edgecolor="white")
        bottom += vals
    axes[1].set_ylabel("Emisiones directas evitadas [tCO₂/año]")
    axes[1].set_xlabel("Año")
    axes[1].grid(axis="y", alpha=0.8)
    axes[1].set_axisbelow(True)
    set_subplot_title(axes[1], "(b)", "Emisiones directas evitadas")
    axes[1].yaxis.set_major_formatter(fmt_decimal_comma(0, thousands=True))
    axes[1].legend(frameon=False, ncol=1, loc="upper left")

    for ax in axes:
        ax.set_xticks(YEARS)
    for ax in axes:
        ax.set_ylim(0, ax.get_ylim()[1]*1.12)
        annotate_stack_segments(ax, decimals=0)
    annotate_stacked_totals(axes[0], pivot_a.index, pivot_a.sum(axis=1).values, decimals=0)
    annotate_stacked_totals(axes[1], pivot_b.index, pivot_b.sum(axis=1).values, decimals=0)
    save_figure(fig, "Figura_09_efectos_energeticos_ambientales")
    export_csv(data[["year", "medida", "demanda_adicional_mwh", "co2_directo_evitar_ton"]].sort_values(["year", "medida"]),
               "Figura_09_efectos_energeticos_ambientales")
    plt.close(fig)


def fig_10(generacion_tecnologia):
    df = generacion_tecnologia[(generacion_tecnologia["scenario"] == "BAU_00") & (generacion_tecnologia["etapa"] == "principal")].copy()
    df = df[df["year"].isin(YEARS)].sort_values("year")
    if len(df) != 4:
        raise ValueError("No se encontraron los 4 años para BAU_00 en generacion_por_tecnologia.csv")

    plot_df = pd.DataFrame({
        "scenario": "BAU_00",
        "year": df["year"],
        "Diesel": df["diesel_mw"],
        "FV centralizada": df["solar_mw"],
        "FV residencial": df["rooftop_pv_mw"],
        "Diesel_GWh": df["diesel_mwh"] / 1000,
        "FV centralizada_GWh": df["solar_mwh"] / 1000,
        "FV residencial_GWh": df["rooftop_pv_mwh"] / 1000,
    })

    fig, axes = plt.subplots(2, 1, figsize=(ANCHO_CM/2.54, 16/2.54), constrained_layout=True)

    bottom = np.zeros(len(plot_df))
    for tech in ["Diesel", "FV centralizada", "FV residencial"]:
        vals = plot_df[tech].values
        axes[0].bar(plot_df["year"], vals, bottom=bottom, width=3.5, color=COLORS[tech], edgecolor="white", label=tech)
        bottom += vals
    axes[0].set_ylabel("Capacidad instalada [MW]")
    axes[0].set_xlabel("Año")
    axes[0].grid(axis="y")
    axes[0].set_axisbelow(True)
    set_subplot_title(axes[0], "(a)", "Capacidad instalada de generación en BAU_00")
    axes[0].yaxis.set_major_formatter(fmt_decimal_comma(1, thousands=False))
    axes[0].legend(frameon=False, loc="upper left")

    bottom = np.zeros(len(plot_df))
    for tech in ["Diesel", "FV centralizada", "FV residencial"]:
        vals = plot_df[f"{tech}_GWh"].values
        axes[1].bar(plot_df["year"], vals, bottom=bottom, width=3.5, color=COLORS[tech], edgecolor="white", label=tech)
        bottom += vals
    axes[1].set_ylabel("Generación eléctrica anual [GWh/año]")
    axes[1].set_xlabel("Año")
    axes[1].grid(axis="y")
    axes[1].set_axisbelow(True)
    set_subplot_title(axes[1], "(b)", "Generación eléctrica anual en BAU_00")
    axes[1].yaxis.set_major_formatter(fmt_decimal_comma(1, thousands=False))
    axes[1].legend(frameon=False, loc="upper left")

    for ax in axes:
        ax.set_xticks(YEARS)
    for ax in axes:
        ax.set_ylim(0, ax.get_ylim()[1]*1.12)
        annotate_stack_segments(ax, decimals=1)
    annotate_stacked_totals(axes[0], plot_df["year"].values, plot_df[["Diesel", "FV centralizada", "FV residencial"]].sum(axis=1).values, decimals=1)
    annotate_stacked_totals(axes[1], plot_df["year"].values, plot_df[["Diesel_GWh", "FV centralizada_GWh", "FV residencial_GWh"]].sum(axis=1).values, decimals=1)
    save_figure(fig, "Figura_10_matriz_electrica_BAU_00")
    export_csv(plot_df, "Figura_10_matriz_electrica_BAU_00")
    plt.close(fig)


def fig_11(resultados_principales):
    df = resultados_principales[(resultados_principales["scenario"] == "BAU_00") & (resultados_principales["etapa"] == "principal")].copy()
    df = df[df["year"].isin(YEARS)].sort_values("year")

    fig, axes = plt.subplots(2, 1, figsize=(ANCHO_CM/2.54, 16/2.54), constrained_layout=True)

    axes[0].plot(df["year"], df["co2_tons"], marker="o", linewidth=2.0, color=COLORS["BAU"])
    axes[0].set_xlabel("Año")
    axes[0].set_ylabel("Emisiones eléctricas anuales [tCO₂/año]")
    axes[0].grid(True)
    axes[0].set_axisbelow(True)
    set_subplot_title(axes[0], "(a)", "Emisiones eléctricas anuales en BAU_00")
    axes[0].yaxis.set_major_formatter(fmt_decimal_comma(0, thousands=True))

    axes[1].plot(df["year"], df["objective_usd_year"] / 1e6, marker="o", linewidth=2.0, color=COLORS["BAU"])
    axes[1].set_xlabel("Año")
    axes[1].set_ylabel("Función objetivo económica [MUSD/año]")
    axes[1].grid(True)
    axes[1].set_axisbelow(True)
    set_subplot_title(axes[1], "(b)", "Función objetivo económica en BAU_00")
    axes[1].yaxis.set_major_formatter(fmt_decimal_comma(2, thousands=False))

    for ax in axes:
        ax.set_xticks(YEARS)
    for ax in axes:
        ax.margins(x=.07, y=.16)
    annotate_line_points(axes[0], df["year"].values, df["co2_tons"].values, decimals=0)
    annotate_line_points(axes[1], df["year"].values, (df["objective_usd_year"] / 1e6).values, decimals=2)
    save_figure(fig, "Figura_11_emisiones_funcion_objetivo_BAU_00")
    export_csv(df[["scenario", "year", "co2_tons", "objective_usd_year"]].assign(objective_musd_year=lambda x: x["objective_usd_year"] / 1e6),
               "Figura_11_emisiones_funcion_objetivo_BAU_00")
    plt.close(fig)


def fig_12(resultados_todas_etapas, bess_por_activo):
    principal = resultados_todas_etapas[(resultados_todas_etapas["etapa"] == "principal") & (resultados_todas_etapas["year"] == 2050)].copy()
    principal = principal[["scenario", "status", "bess_mwh"]]

    bess = bess_por_activo[(bess_por_activo["etapa"] == "principal")].copy()
    bess["segmento"] = np.where(bess["nodo"].str.contains("mataveri", case=False, na=False), "Mataveri", "Hanga Roa")
    seg = bess.groupby(["scenario", "segmento"], as_index=False)["energia_mwh"].sum()

    rows = []
    for fam in FAMILIES:
        for grupo, scenmap in [("00", BASE_SCENARIO_MAP), ("50%", HALF_SCENARIO_MAP)]:
            scen = scenmap[fam]
            status_row = principal[principal["scenario"] == scen]
            status = status_row["status"].iloc[0] if not status_row.empty else "missing"
            total = status_row["bess_mwh"].iloc[0] if (not status_row.empty and pd.notna(status_row["bess_mwh"].iloc[0])) else np.nan
            mat = seg[(seg["scenario"] == scen) & (seg["segmento"] == "Mataveri")]["energia_mwh"]
            han = seg[(seg["scenario"] == scen) & (seg["segmento"] == "Hanga Roa")]["energia_mwh"]
            rows.append({
                "familia": fam,
                "grupo": grupo,
                "scenario": scen,
                "status": status,
                "Mataveri_mwh": np.nan if mat.empty else mat.iloc[0],
                "HangaRoa_mwh": np.nan if han.empty else han.iloc[0],
                "total_mwh": total,
            })
    df = pd.DataFrame(rows)

    feasible_rows = df.status.eq("optimal")
    if not np.allclose(df.loc[feasible_rows,"Mataveri_mwh"]+df.loc[feasible_rows,"HangaRoa_mwh"], df.loc[feasible_rows,"total_mwh"],atol=1e-4,rtol=0):
        raise ValueError("Capacidad BESS por nodo no coincide con el total V4.")
    fig, ax = plt.subplots(figsize=(ANCHO_CM/2.54, 10.5/2.54), constrained_layout=True)
    x = np.arange(len(FAMILIES))
    width = 0.34
    offsets = {"00": -width / 2, "50%": width / 2}

    for grupo in ["00", "50%"]:
        sub = df[df["grupo"] == grupo].set_index("familia").reindex(FAMILIES).reset_index()
        xpos = x + offsets[grupo]
        feasible = sub["status"].eq("optimal") & sub["total_mwh"].notna()
        # barras factibles segmentadas por nodo
        ax.bar(xpos[feasible], sub.loc[feasible, "Mataveri_mwh"], width=width, color=COLORS["Mataveri"],
               edgecolor="white", label=f"{grupo} – Mataveri" if grupo == "00" else None)
        ax.bar(xpos[feasible], sub.loc[feasible, "HangaRoa_mwh"], width=width,
               bottom=sub.loc[feasible, "Mataveri_mwh"], color=COLORS["Hanga Roa"],
               edgecolor="white", label=f"{grupo} – Hanga Roa" if grupo == "00" else None, alpha=0.95)
        # contorno para distinguir grupo 50%
        for xx, total in zip(xpos[feasible], sub.loc[feasible, "total_mwh"]):
            if grupo == "50%":
                ax.bar(xx, total, width=width, fill=False, edgecolor="#333333", linewidth=0.7, hatch="///")
        # marcar infactibles
        for xx, st in zip(xpos[~feasible], sub.loc[~feasible, "status"]):
            ax.text(xx, 0.02, "†", transform=ax.get_xaxis_transform(), ha="center", va="bottom", fontsize=14, color="#d62728")

    # leyenda de grupo
    from matplotlib.patches import Patch
    legend_items = [
        Patch(facecolor=COLORS["Mataveri"], label="Mataveri"),
        Patch(facecolor=COLORS["Hanga Roa"], label="Hanga Roa"),
        Patch(facecolor="white", edgecolor="#333333", label="00: sin restricción"),
        Patch(facecolor="white", edgecolor="#333333", hatch="///", label="50: meta 50 %"),
    ]
    ax.legend(handles=legend_items, frameon=False, loc="upper left", ncol=1)
    ax.set_xticks(x)
    ax.set_xticklabels(FAMILIES)
    ax.set_ylabel("Capacidad energética BESS [MWh]")
    ax.set_xlabel("Familia de escenarios")
    ax.grid(axis="y")
    ax.set_axisbelow(True)
    ax.yaxis.set_major_formatter(fmt_decimal_comma(0, thousands=True))
    ax.annotate("† ALL_50: infactible", xy=(1.0, 1.01), xycoords="axes fraction", ha="right", va="bottom", fontsize=10, color="#d62728")
    set_subplot_title(ax, "", "Capacidad energética de almacenamiento en 2050")
    ax.set_ylim(0, ax.get_ylim()[1]*1.12)
    totals = df.pivot(index="familia", columns="grupo", values="total_mwh").reindex(FAMILIES)
    for grupo in ["00", "50%"]:
        xpos = x + offsets[grupo]
        vals = totals[grupo].values if grupo in totals.columns else np.repeat(np.nan, len(x))
        annotate_stacked_totals(ax, xpos, vals, decimals=0, fontsize=9)

    save_figure(fig, "Figura_12_capacidad_energetica_almacenamiento_2050")
    export_csv(df, "Figura_12_capacidad_energetica_almacenamiento_2050")
    plt.close(fig)


def fig_13(generacion_tecnologia):
    scenarios = ["BAU_00", "EV_00", "IND_00", "ACS_00", "ALL_00"]
    df = generacion_tecnologia[(generacion_tecnologia["scenario"].isin(scenarios)) & (generacion_tecnologia["etapa"] == "principal") & (generacion_tecnologia["year"] == 2050)].copy()
    df["label"] = df["scenario"].map(normalize_scenario)
    df = df.set_index("label").loc[[normalize_scenario(s) for s in scenarios]].reset_index()

    plot_df = pd.DataFrame({
        "scenario": df["label"],
        "Diesel": df["diesel_mwh"] / 1000,
        "FV centralizada": df["solar_mwh"] / 1000,
        "FV residencial": df["rooftop_pv_mwh"] / 1000,
    })

    fig, ax = plt.subplots(figsize=(ANCHO_CM/2.54, 10.5/2.54), constrained_layout=True)
    x = np.arange(len(plot_df))
    bottom = np.zeros(len(plot_df))
    for tech in ["Diesel", "FV centralizada", "FV residencial"]:
        ax.bar(x, plot_df[tech], bottom=bottom, color=COLORS[tech], edgecolor="white", label=tech)
        bottom += plot_df[tech].values
    ax.set_xticks(x)
    ax.set_xticklabels(plot_df["scenario"])
    ax.set_ylabel("Generación eléctrica [GWh/año]")
    ax.set_xlabel("Escenario")
    ax.grid(axis="y")
    ax.set_axisbelow(True)
    ax.legend(frameon=False, loc="lower left", bbox_to_anchor=(0,1.01), ncol=3)
    ax.yaxis.set_major_formatter(fmt_decimal_comma(1, thousands=False))
    fig.suptitle("Generación eléctrica por tecnología en 2050", fontsize=12, fontweight="bold")
    ax.set_ylim(0, ax.get_ylim()[1]*1.18)
    annotate_stack_segments(ax, decimals=1)
    annotate_stacked_totals(ax, x, plot_df[["Diesel", "FV centralizada", "FV residencial"]].sum(axis=1).values, decimals=1)

    save_figure(fig, "Figura_13_generacion_electrica_tecnologia_2050")
    export_csv(plot_df, "Figura_13_generacion_electrica_tecnologia_2050")
    plt.close(fig)


def fig_14(resultados_todas_etapas):
    principal = resultados_todas_etapas[(resultados_todas_etapas["etapa"] == "principal") & (resultados_todas_etapas["year"] == 2050)].copy()

    rows = []
    for fam in FAMILIES:
        for grupo, scenmap in [("00", BASE_SCENARIO_MAP), ("50%", HALF_SCENARIO_MAP)]:
            scen = scenmap[fam]
            tmp = principal[principal["scenario"] == scen]
            rows.append({
                "familia": fam,
                "grupo": grupo,
                "scenario": scen,
                "status": tmp["status"].iloc[0] if not tmp.empty else "missing",
                "objective_musd_year": (tmp["objective_usd_year"].iloc[0] / 1e6) if (not tmp.empty and pd.notna(tmp["objective_usd_year"].iloc[0])) else np.nan,
            })
    df = pd.DataFrame(rows)

    fig, ax = plt.subplots(figsize=(ANCHO_CM/2.54, 10.5/2.54), constrained_layout=True)
    x = np.arange(len(FAMILIES))
    width = 0.34
    for grupo, offset, color in [("00", -width/2, COLORS["00"]), ("50%", width/2, COLORS["50%"] )]:
        sub = df[df["grupo"] == grupo].set_index("familia").reindex(FAMILIES).reset_index()
        xpos = x + offset
        feasible = sub["objective_musd_year"].notna() & sub["status"].eq("optimal")
        ax.bar(xpos[feasible], sub.loc[feasible, "objective_musd_year"], width=width, color=color, edgecolor="white", label="00: sin restricción" if grupo == "00" else "50: meta 50 %")
        for xx, yy in zip(xpos[~feasible], np.zeros((~feasible).sum())):
            ax.text(xx, 0.02, "†", transform=ax.get_xaxis_transform(), ha="center", va="bottom", fontsize=14, color="#d62728")

    ax.set_xticks(x)
    ax.set_xticklabels(FAMILIES)
    ax.set_ylabel("Función objetivo económica [MUSD/año]")
    ax.set_xlabel("Familia de escenarios")
    ax.grid(axis="y")
    ax.set_axisbelow(True)
    ax.legend(frameon=False, loc="upper left", title="Restricción de emisiones")
    ax.yaxis.set_major_formatter(fmt_decimal_comma(2, thousands=False))
    ax.annotate("† ALL_50: infactible", xy=(1.0, 1.01), xycoords="axes fraction", ha="right", va="bottom", fontsize=10, color="#d62728")
    set_subplot_title(ax, "", "Comparación de la función objetivo económica en 2050")
    ax.set_ylim(0, ax.get_ylim()[1]*1.12)
    for grupo, offset in [("00", -width/2), ("50%", width/2)]:
        sub = df[df["grupo"] == grupo].set_index("familia").reindex(FAMILIES).reset_index()
        xpos = x + offset
        annotate_stacked_totals(ax, xpos, sub["objective_musd_year"].values, decimals=2, fontsize=9)

    save_figure(fig, "Figura_14_funcion_objetivo_2050")
    export_csv(df, "Figura_14_funcion_objetivo_2050")
    plt.close(fig)


def fig_15(resultados_todas_etapas, indicadores_mensuales):
    diag = resultados_todas_etapas[(resultados_todas_etapas["etapa"] == "diagnostico") & (resultados_todas_etapas["year"] == 2050)].copy()
    scenarios_100 = [HUNDRED_SCENARIO_MAP[f] for f in FAMILIES]
    minimum = resultados_todas_etapas[(resultados_todas_etapas.etapa=="min_ens") & (resultados_todas_etapas.year==2050)]
    annual = minimum[minimum.scenario.isin(scenarios_100)][["scenario","ens_mwh"]].copy()
    if len(annual)!=5 or not minimum[minimum.scenario.isin(scenarios_100)].co2_tons.abs().le(1e-6).all():
        raise ValueError("Minimizacion ENS no corresponde a emisiones cero.")
    for scenario in scenarios_100:
        a=annual.loc[annual.scenario.eq(scenario),"ens_mwh"].item()
        b=diag.loc[diag.scenario.eq(scenario),"ens_mwh"].item()
        if abs(a-b)>1.1e-4:
            raise ValueError(f"Diagnostico ENS no conserva el minimo: {scenario}")
    annual["label"] = annual["scenario"].map(normalize_scenario)
    annual = annual.set_index("label").loc[[normalize_scenario(s) for s in scenarios_100]].reset_index()

    monthly = indicadores_mensuales[(indicadores_mensuales["etapa"] == "diagnostico") & (indicadores_mensuales["scenario"].isin(["BAU_100", "ALL_100"]))].copy()
    monthly["label"] = monthly["scenario"].map(normalize_scenario)
    for scenario in ["BAU_100","ALL_100"]:
        sub=monthly[monthly.scenario.eq(scenario)]
        if len(sub)!=12 or set(sub.mes)!=set(range(1,13)) or abs(sub.ens_mwh.sum()-annual.loc[annual.scenario.eq(scenario),"ens_mwh"].item())>1.1e-4:
            raise ValueError(f"ENS mensual no coincide con minimo anual: {scenario}")

    fig, axes = plt.subplots(2, 1, figsize=(ANCHO_CM/2.54, 16/2.54), constrained_layout=True)

    axes[0].bar(annual["label"], annual["ens_mwh"], color=[COLORS["BAU"], COLORS["EV"], COLORS["IND"], COLORS["ACS"], COLORS["ALL"]], edgecolor="white")
    axes[0].set_ylabel("Energía no suministrada anual [MWh]")
    axes[0].set_xlabel("Escenario")
    axes[0].grid(axis="y")
    axes[0].set_axisbelow(True)
    set_subplot_title(axes[0], "(a)", "Energía no suministrada anual")
    axes[0].yaxis.set_major_formatter(fmt_decimal_comma(0, thousands=True))
    axes[0].tick_params(axis='x', rotation=0)

    for label, gdf in monthly.groupby("label"):
        axes[1].plot(gdf["mes"], gdf["ens_mwh"], marker="o", linewidth=2.0, label=label,
                     color=COLORS["BAU"] if label == "BAU_100" else COLORS["ALL"])
    axes[1].set_xlabel("Mes")
    axes[1].set_ylabel("Energía no suministrada mensual [MWh]")
    axes[1].set_xticks(range(1, 13), MESES)
    axes[1].grid(True)
    axes[1].set_axisbelow(True)
    set_subplot_title(axes[1], "(b)", "Distribución mensual de la energía no suministrada")
    axes[1].yaxis.set_major_formatter(fmt_decimal_comma(0, thousands=True))
    axes[1].legend(frameon=False, loc="upper left")
    axes[0].set_ylim(0, axes[0].get_ylim()[1]*1.12)
    axes[1].margins(y=.18)
    annotate_stacked_totals(axes[0], np.arange(len(annual)), annual["ens_mwh"].values, decimals=0)
    for label, gdf in monthly.groupby("label"):
        peak = gdf.loc[gdf["ens_mwh"].idxmax()]
        axes[1].annotate(f"{peak['ens_mwh']:.1f}".replace('.', ','), xy=(peak["mes"], peak["ens_mwh"]), xytext=(0, 6 if label == "ALL_100" else -7), textcoords="offset points", ha="center", va="bottom" if label == "ALL_100" else "top", fontsize=10, color=COLORS["ALL"] if label == "ALL_100" else COLORS["BAU"])

    save_figure(fig, "Figura_15_deficit_minimo_abastecimiento_100")
    export_csv(
        pd.concat([
            annual.rename(columns={"label": "serie"}).assign(tipo="anual")[ ["tipo", "serie", "scenario", "ens_mwh"] ],
            monthly.rename(columns={"label": "serie"}).assign(tipo="mensual")[ ["tipo", "serie", "scenario", "mes", "ens_mwh"] ],
        ], ignore_index=True),
        "Figura_15_deficit_minimo_abastecimiento_100"
    )
    plt.close(fig)


def frontera_unica(f):
    if len(f)!=6 or not f.status.eq("optimal").all() or not np.allclose(f.ens_mwh,0,atol=1e-4,rtol=0):
        raise ValueError("Fronteras V4 incompletas o ENS positiva.")
    dup = f[f.familia.eq("ALL")]
    cols = ["reduction_max_pct", "co2_min_tons", "bess_mwh", "objective_usd_year"]
    if len(dup)!=2 or not np.allclose(dup[cols].iloc[0],dup[cols].iloc[1],atol=1e-3,rtol=1e-8):
        raise ValueError("ALL_50 y ALL_100 no comparten la misma frontera.")
    return f[f.meta_pct.eq(100)].copy()


def fig_16(resultados_todas_etapas):
    frontera = resultados_todas_etapas[(resultados_todas_etapas["etapa"] == "frontera") & (resultados_todas_etapas["year"] == 2050)].copy()
    # deduplicar por familia con la mayor reduccion factible
    frontera = frontera_unica(frontera)
    frontera = frontera.set_index("familia").loc[FAMILIES].reset_index()

    fig, ax = plt.subplots(figsize=(ANCHO_CM/2.54, 10.5/2.54), constrained_layout=True)
    y = np.arange(len(FAMILIES))
    vals = frontera["reduction_max_pct"].values
    colors = [COLORS.get(f, "#888888") for f in frontera["familia"]]
    ax.barh(y, vals, color=colors, edgecolor="white")
    ax.set_yticks(y)
    ax.set_yticklabels(frontera["familia"].tolist())
    ax.invert_yaxis()
    ax.set_xlim(0,105)
    ax.set_xlabel("Máxima reducción de emisiones eléctricas [%]")
    ax.set_ylabel("Familia de escenarios")
    ax.grid(axis="x")
    ax.set_axisbelow(True)
    ax.xaxis.set_major_formatter(fmt_decimal_comma(1, thousands=False))
    ax.axvline(50, color="#555555", linestyle="--", linewidth=1.2, label="Meta 50 %")
    ax.axvline(100, color="#999999", linestyle=":", linewidth=1.5, label="Meta 100 %")
    ax.legend(frameon=False, loc="lower right")
    set_subplot_title(ax, "", "Máxima descarbonización eléctrica factible en 2050")
    annotate_horizontal_bars(ax, y, vals, decimals=2, fontsize=10)

    save_figure(fig, "Figura_16_maxima_descarbonizacion_factible_2050")
    export_csv(frontera[["familia", "scenario", "reduction_max_pct", "co2_tons", "objective_usd_year", "bess_mwh"]],
               "Figura_16_maxima_descarbonizacion_factible_2050")
    plt.close(fig)


def fig_17(resultados_principales, measure_data):
    base = resultados_principales[(resultados_principales["etapa"] == "principal") & (resultados_principales["year"] == 2050)].copy()
    base = base.set_index("scenario")
    bau_co2 = base.loc["BAU_00", "co2_tons"]

    direct = {
        "EV": measure_data["EV"].set_index("year").loc[2050, "co2_directo_evitar_ton"],
        "IND": measure_data["IND"].set_index("year").loc[2050, "co2_directo_evitar_ton"],
        "ACS": measure_data["ACS"].set_index("year").loc[2050, "co2_directo_evitar_ton"],
    }
    direct["ALL"] = direct["EV"] + direct["IND"] + direct["ACS"]

    electric = {
        "EV": base.loc["EV_00", "co2_tons"] - bau_co2,
        "IND": base.loc["IND_00", "co2_tons"] - bau_co2,
        "ACS": base.loc["ACS_00", "co2_tons"] - bau_co2,
        "ALL": base.loc["ALL_00", "co2_tons"] - bau_co2,
    }

    rows = []
    for k in ["EV", "IND", "ACS", "ALL"]:
        rows.append({
            "medida": k,
            "scenario": BASE_SCENARIO_MAP[k],
            "emisiones_directas_evitadas_tco2": direct[k],
            "incremento_emisiones_electricas_tco2": electric[k],
            "reduccion_neta_tco2": direct[k] - electric[k],
        })
    df = pd.DataFrame(rows)

    fig, ax = plt.subplots(figsize=(ANCHO_CM/2.54, 10.5/2.54), constrained_layout=True)
    x = np.arange(len(df))
    width = 0.24
    ax.bar(x - width, df["emisiones_directas_evitadas_tco2"], width=width, color=COLORS["Emisiones evitadas"], label="Emisiones directas evitadas")
    ax.bar(x, df["incremento_emisiones_electricas_tco2"], width=width, color=COLORS["Incremento eléctrico"], label="Incremento de emisiones eléctricas")
    ax.bar(x + width, df["reduccion_neta_tco2"], width=width, color=COLORS["Reducción neta"], label="Reducción neta")
    ax.axhline(0, color="#333333", linewidth=1.2)
    ax.set_xticks(x)
    ax.set_xticklabels(df["scenario"])
    ax.set_ylabel("Balance ambiental [tCO₂/año]")
    ax.set_xlabel("Medida / escenario")
    ax.grid(axis="y")
    ax.set_axisbelow(True)
    ax.legend(frameon=False, loc="lower left", bbox_to_anchor=(0,1.01), ncol=1)
    ax.yaxis.set_major_formatter(fmt_decimal_comma(0, thousands=True))
    fig.suptitle("Balance ambiental de las medidas de mitigación en 2050", fontsize=12, fontweight="bold")
    ax.set_ylim(min(-55, ax.get_ylim()[0]), ax.get_ylim()[1]*1.10)
    annotate_stacked_totals(ax, x - width, df["emisiones_directas_evitadas_tco2"].values, decimals=0, fontsize=9)
    annotate_stacked_totals(ax, x, df["incremento_emisiones_electricas_tco2"].values, decimals=0, fontsize=9)
    annotate_stacked_totals(ax, x + width, df["reduccion_neta_tco2"].values, decimals=0, fontsize=9)

    save_figure(fig, "Figura_17_balance_ambiental_medidas_2050")
    export_csv(df, "Figura_17_balance_ambiental_medidas_2050")
    plt.close(fig)


def fig_18_19(resultados_todas_etapas, sensitivity, seleccion=(18,19)):
    # tomar referencia desde frontera (ENS=0, máxima descarbonización con FV ref 21,094 MW)
    frontera = resultados_todas_etapas[(resultados_todas_etapas["etapa"] == "frontera") & (resultados_todas_etapas["year"] == 2050)].copy()
    frontera = frontera_unica(frontera)

    frames = []
    for fam in ["BAU", "ALL"]:
        ref = frontera[frontera["familia"] == fam].iloc[0]
        frames.append(pd.DataFrame([{
            "familia": fam,
            "fv_max_mw": float(ref["pv_mw"]),
            "reduction_max_pct": float(ref["reduction_max_pct"]),
            "bess_mwh": float(ref["bess_mwh"]),
            "objective_musd_year": float(ref["objective_usd_year"]) / 1e6,
            "origen": "referencia",
        }]))
        sens = sensitivity[fam].copy()
        sens["familia"] = fam
        sens["objective_musd_year"] = sens["objective_usd_year"] / 1e6
        sens["origen"] = "sensibilidad"
        # usar reduction_max_pct si existe; si no, reduction_pct
        if "reduction_max_pct" not in sens.columns:
            sens["reduction_max_pct"] = sens["reduction_pct"]
        frames.append(sens[["familia", "fv_max_mw", "reduction_max_pct", "bess_mwh", "objective_musd_year", "origen"]])
    df = pd.concat(frames, ignore_index=True)
    df = df.drop_duplicates(subset=["familia", "fv_max_mw"], keep="first")
    df = df.sort_values(["familia", "fv_max_mw"]).reset_index(drop=True)

    if 18 in seleccion:
        # Figura 18
        fig, ax = plt.subplots(figsize=(ANCHO_CM/2.54, 10.5/2.54), constrained_layout=True)
        for fam in ["BAU", "ALL"]:
            sub = df[df["familia"] == fam].sort_values("fv_max_mw")
            ax.plot(sub["fv_max_mw"], sub["reduction_max_pct"], marker="o", linewidth=2.0, color=COLORS[fam], label=fam)
        ax.axhline(50, color="#555555", linestyle="--", linewidth=1.2, label="Meta 50 %")
        ax.axhline(100, color="#999999", linestyle=":", linewidth=1.5, label="Meta 100 %")
        ax.set_xlabel("Capacidad fotovoltaica máxima disponible [MW]")
        ax.set_xticks([21.094,25,30,35], ["21,094","25","30","35"])
        ax.set_ylabel("Máxima reducción de emisiones [%]")
        ax.grid(True)
        ax.set_axisbelow(True)
        ax.yaxis.set_major_formatter(fmt_decimal_comma(1, thousands=False))
    
        ax.legend(frameon=False, loc="lower left", bbox_to_anchor=(0,1.01), ncol=2)
        fig.suptitle("Sensibilidad de la descarbonización a la capacidad fotovoltaica", fontsize=12, fontweight="bold")
        ax.margins(x=.08, y=.18)
        annotate_pair(ax, df, "reduction_max_pct", decimals=2, suffix=" %")

        save_figure(fig, "Figura_18_sensibilidad_descarbonizacion_fv")
        export_csv(df[["familia", "fv_max_mw", "reduction_max_pct", "origen"]], "Figura_18_sensibilidad_descarbonizacion_fv")
        plt.close(fig)

    if 19 in seleccion:
        # Figura 19
        fig, axes = plt.subplots(2, 1, figsize=(ANCHO_CM/2.54, 16/2.54), constrained_layout=True)
        for fam in ["BAU", "ALL"]:
            sub = df[df["familia"] == fam].sort_values("fv_max_mw")
            axes[0].plot(sub["fv_max_mw"], sub["bess_mwh"], marker="o", linewidth=2.0, color=COLORS[fam], label=fam)
            axes[1].plot(sub["fv_max_mw"], sub["objective_musd_year"], marker="o", linewidth=2.0, color=COLORS[fam], label=fam)
        axes[0].set_xlabel("Capacidad fotovoltaica máxima disponible [MW]")
        axes[0].set_ylabel("Capacidad energética BESS [MWh]")
        axes[0].grid(True)
        axes[0].set_axisbelow(True)
        set_subplot_title(axes[0], "(a)", "Capacidad energética BESS")
        axes[0].yaxis.set_major_formatter(fmt_decimal_comma(0, thousands=True))
        axes[0].set_xticks([21.094,25,30,35], ["21,094","25","30","35"])
        axes[0].legend(frameon=False, loc="upper right")

        axes[1].set_xlabel("Capacidad fotovoltaica máxima disponible [MW]")
        axes[1].set_ylabel("Función objetivo económica [MUSD/año]")
        axes[1].grid(True)
        axes[1].set_axisbelow(True)
        set_subplot_title(axes[1], "(b)", "Función objetivo económica")
        axes[1].yaxis.set_major_formatter(fmt_decimal_comma(2, thousands=False))
        axes[1].set_xticks([21.094,25,30,35], ["21,094","25","30","35"])
        axes[1].legend(frameon=False, loc="upper right")
        for ax in axes:
            ax.margins(x=.08, y=.18)
        annotate_pair(axes[0], df, "bess_mwh", decimals=0)
        annotate_pair(axes[1], df, "objective_musd_year", decimals=2)

        save_figure(fig, "Figura_19_sensibilidad_almacenamiento_costos")
        export_csv(df[["familia", "fv_max_mw", "bess_mwh", "objective_musd_year", "origen"]],
                   "Figura_19_sensibilidad_almacenamiento_costos")
        plt.close(fig)


# ============================================================
# VALIDACIONES
# ============================================================


@lru_cache(None)
def measures_validated():
    data = get_measure_timeseries(load_measure_excels())
    principal = load_main_tables()[0].set_index(["scenario","year"])
    for y in YEARS:
        base = principal.loc[("BAU_00",y),"demand_mwh"]
        total = 0.0
        for m,d in data.items():
            value = d.set_index("year").loc[y,"demanda_adicional_mwh"]
            expected = principal.loc[(f"{m}_00",y),"demand_mwh"] - base
            if not np.isclose(value,expected,atol=.01,rtol=0):
                raise ValueError(f"Energia de planilla distinta de V4: {m} {y}")
            total += value
        if not np.isclose(total, principal.loc[("ALL_00",y),"demand_mwh"]-base,atol=.01,rtol=0):
            raise ValueError(f"Energia conjunta distinta de V4: {y}")
    return data


def run_result_figure(n):
    p,t,c,g,b,mo,a = load_main_tables()
    if n == 9: fig_09(measures_validated())
    elif n == 10: fig_10(g)
    elif n == 11: fig_11(p)
    elif n == 12: fig_12(t,b)
    elif n == 13: fig_13(g)
    elif n == 14: fig_14(t)
    elif n == 15: fig_15(t,mo)
    elif n == 16: fig_16(t)
    elif n == 17: fig_17(p,measures_validated())
    elif n in (18,19): fig_18_19(t,load_sensitivity_tables(),(n,))


FIGURAS_METODOLOGIA = {3:figura_03,4:figura_04,6:figura_06}
FIGURAS_RESULTADOS = list(range(9,20))


def main():
    global ROOT, OUTPUT_DIR, CSV_DIR, CONSOLIDADO
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=ROOT,help="Raiz del repositorio; por defecto, carpeta del script.")
    parser.add_argument("--consolidado",type=Path,help="Carpeta que contiene los CSV V4 completos.")
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--capitulo",choices=["metodologia","resultados","todos"],default="todos")
    group.add_argument("--figuras",type=int,nargs="+",choices=[*FIGURAS_METODOLOGIA,*FIGURAS_RESULTADOS])
    parser.add_argument("--permitir-fuente-alternativa",action="store_true",help="Solo pruebas sin Times New Roman.")
    args=parser.parse_args()
    ROOT=args.root.resolve()
    CONSOLIDADO=args.consolidado.resolve() if args.consolidado else None
    OUTPUT_DIR=ROOT/"output"/"figuras_resultados_memoria"
    CSV_DIR=OUTPUT_DIR/"csv"
    configurar_estilo(args.permitir_fuente_alternativa)
    if args.figuras:
        numeros=list(dict.fromkeys(args.figuras))
    elif args.capitulo=="metodologia": numeros=list(FIGURAS_METODOLOGIA)
    elif args.capitulo=="resultados": numeros=FIGURAS_RESULTADOS
    else: numeros=[*FIGURAS_METODOLOGIA,*FIGURAS_RESULTADOS]
    errores=[]
    for n in numeros:
        print(f"\n--- FIGURA {n:02d} ---",flush=True)
        try:
            if n in FIGURAS_METODOLOGIA:
                FIGURAS_METODOLOGIA[n](ROOT, ROOT/"output"/"figuras_metodologia")
            else:
                run_result_figure(n)
        except (OSError,ValueError,KeyError,RuntimeError,AssertionError) as exc:
            errores.append(n)
            print(f"ERROR Figura {n:02d}: {exc}",file=sys.stderr,flush=True)
        finally:
            plt.close("all")
    if errores:
        print(f"Figuras pendientes: {errores}. No se sustituyeron datos faltantes.",file=sys.stderr)
        return 1
    print("\nFiguras solicitadas generadas. No se modificaron datos de entrada ni se ejecutaron simulaciones.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
