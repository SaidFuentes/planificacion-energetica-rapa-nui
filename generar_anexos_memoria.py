#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Anexos Rapa Nui: lectura exclusiva de V4 y sus insumos definitivos.
Requiere graficar_resultados_memoria.py (version unificada) en la misma carpeta.
No importa PyPSA, no ejecuta simulaciones ni escribe en los insumos.
"""
from pathlib import Path, PurePosixPath
from functools import lru_cache
import argparse, io, re, sys, zipfile
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.ticker import FuncFormatter
import graficar_resultados_memoria as g
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

ROOT=Path(__file__).resolve().parent
OUT=None
YEARS=[2025,2030,2040,2050]
FAMS=['BAU','EV','IND','ACS','ALL']
TOL=1e-4
COLORS=g.COLORS
TABLES={}; SOURCES=[]; NOTES=[]; ERRORS=[]


def note(item,msg):
    NOTES.append({'Elemento':item,'Observación':msg}); print(f'AVISO {item}: {msg}')


def record(item,src,detail):
    SOURCES.append({'Elemento':item,'Fuente':str(src),'Procedimiento / alcance':detail})


def require(ok,msg):
    if not ok: raise ValueError(msg)


def close(a,b,tol=TOL):
    return bool(np.allclose(a,b,atol=tol,rtol=0))


def local_rel(value,anchor):
    """Reubica las rutas Windows del CSV sin escoger otra corrida."""
    parts=PurePosixPath(str(value).replace('\\','/')).parts
    require(anchor in parts,f'Ruta sin {anchor}: {value}')
    return Path(*parts[parts.index(anchor):])


@lru_cache(None)
def archive_index():
    p=ROOT/'output_v4.zip'
    if not p.is_file(): return {}
    with zipfile.ZipFile(p) as z:
        return {n.replace('\\','/'):n for n in z.namelist()}


def read_csv(rel):
    rel=Path(rel)
    p=rel if rel.is_absolute() else ROOT/rel
    if p.is_file(): return pd.read_csv(p)
    try: key=p.relative_to(ROOT).as_posix()
    except ValueError: key=''
    if key in archive_index():
        with zipfile.ZipFile(ROOT/'output_v4.zip') as z:
            return pd.read_csv(io.BytesIO(z.read(archive_index()[key])))
    # V4 conserva tambien ZIP de exportacion horaria en cada corrida.
    if p.parent.name=='diagnostico_horario_2050':
        zp=p.parent.with_suffix('.zip')
        if zp.is_file():
            with zipfile.ZipFile(zp) as z:
                matches=[n for n in z.namelist() if PurePosixPath(n).name==p.name]
                if len(matches)==1: return pd.read_csv(io.BytesIO(z.read(matches[0])))
    raise FileNotFoundError(str(p))


def available(rel):
    p=ROOT/rel
    return p.is_file() or Path(rel).as_posix() in archive_index()


def input_file(name):
    candidates=[ROOT/'input_rapa_nui_v3'/name, ROOT/'traspaso_memoria_resultados_V4'/'05_parametros_base'/name, ROOT/'05_parametros_base'/name]
    for p in candidates:
        if p.is_file(): return pd.read_csv(p),str(p)
    # Respaldo exacto del paquete V4, no usar CSV sueltos de versiones previas.
    zp=ROOT/'traspaso_memoria_resultados_V4.zip'
    member='05_parametros_base/'+name
    if zp.is_file():
        with zipfile.ZipFile(zp) as z:
            if member in z.namelist(): return pd.read_csv(io.BytesIO(z.read(member))),f'{zp}::{member}'
    raise FileNotFoundError(f'No se encontro input_rapa_nui_v3/{name} ni copia V4 en 05_parametros_base')


@lru_cache(None)
def data():
    return g.load_main_tables()


def row(s,stage='principal',year=2050):
    t=data()[1]; q=t[(t.scenario==s)&(t.etapa==stage)&(t.year==year)]
    require(len(q)==1,f'Fila no unica: {s} {stage} {year}')
    return q.iloc[0]


def folder(s,stage='principal'):
    r=row(s,stage); require(r.status=='optimal',f'{s} {stage} no es optimo')
    return local_rel(r.result_folder,'output_v4')


def hfolder(s,stage='principal'):
    return folder(s,stage)/'diagnostico_horario_2050'


def meta(s,stage,filename):
    p=hfolder(s,stage)/filename; d=read_csv(p)
    require('name' in d and d.name.is_unique,f'Activos invalidos en {p}')
    return d.set_index('name')


@lru_cache(None)
def hourly(s,stage,filename):
    p=hfolder(s,stage)/filename; d=read_csv(p)
    idx=pd.DatetimeIndex(pd.to_datetime(d.pop('snapshot'),errors='raise'),name='snapshot')
    g.validar_indice(idx,2050,p)
    d.index=idx; d=d.apply(pd.to_numeric,errors='raise')
    require(np.isfinite(d.to_numpy()).all(),f'Valores no finitos: {p}')
    return d


@lru_cache(None)
def full_hourly(s,stage='principal'):
    # Todos los datos provienen de las exportaciones originales V4.
    gen=meta(s,stage,'generadores.csv'); st=meta(s,stage,'almacenamiento.csv')
    w=hourly(s,stage,'ponderaciones_horarias.csv')
    require(set(w.columns)=={'objective','stores','generators'} and close(w,1,1e-12),'Ponderaciones distintas de 1 h')
    dispatch=hourly(s,stage,'generacion_horaria.csv'); require(set(dispatch.columns)==set(gen.index),'Generadores no coinciden')
    raw={
        'demanda_mw':hourly(s,stage,'demanda_horaria.csv'),
        'carga_bess_mw':hourly(s,stage,'bess_carga_horaria.csv'),
        'descarga_bess_mw':hourly(s,stage,'bess_descarga_horaria.csv'),
        'soc_mwh':hourly(s,stage,'bess_soc_horario.csv'),
        'ens_mw':hourly(s,stage,'ens_horaria.csv'),
        'perdidas_red_mw':hourly(s,stage,'red_perdidas_horarias.csv'),
        'fv_mw':hourly(s,stage,'fv_despachada_horaria.csv'),
        'fv_potencial_mw':hourly(s,stage,'fv_potencial_horaria.csv')}
    for key in ('carga_bess_mw','descarga_bess_mw','soc_mwh'):
        require(set(raw[key].columns)==set(st.index),f'BESS no coincide: {s} {key}')
    for key in ('demanda_mw','carga_bess_mw','descarga_bess_mw','soc_mwh','ens_mw','fv_mw','fv_potencial_mw'):
        require(raw[key].min().min()>=-1e-6,f'Valor negativo: {s} {key}')
    d=pd.DataFrame({k:v.sum(axis=1) for k,v in raw.items()})
    d['diesel_mw']=dispatch[gen.index[gen.carrier.eq('diesel')]].sum(axis=1)
    for c in ['solar','rooftop_pv']:
        d[c+'_mw']=dispatch[gen.index[gen.carrier.eq(c)]].sum(axis=1)
    require(close(d.fv_mw,d.solar_mw+d.rooftop_pv_mw,1e-6),'Despacho FV no coincide')
    require(close(d.ens_mw,dispatch[gen.index[gen.carrier.eq('slack')]].sum(axis=1),1e-6),'ENS no coincide')
    r=row(s,stage); cap=(st.p_nom_opt*st.max_hours).sum()
    require(close([d.demanda_mw.sum(),d.diesel_mw.sum(),d.ens_mw.sum(),cap], [r.demand_mwh,r.diesel_mwh,r.ens_mwh,r.bess_mwh],.01),f'Series no coinciden con resumen: {s} {stage}')
    require((d.soc_mwh<=cap+1e-5).all(),f'SOC excede capacidad: {s}')
    d['soc_pct']=d.soc_mwh/cap*100 if cap>0 else np.nan
    bal=d.diesel_mw+d.fv_mw+d.descarga_bess_mw+d.ens_mw-d.demanda_mw-d.carga_bess_mw-d.perdidas_red_mw
    require(bal.abs().max()<=1e-5,f'Balance agregado incorrecto: {s} {stage}')
    return d,raw,gen,st


def add_table(name,d,source,detail):
    require(isinstance(d,pd.DataFrame) and not d.empty,f'Tabla vacia {name}')
    TABLES[name]=d
    d.to_csv(OUT/(name+'.csv'),index=False,encoding='utf-8-sig')
    record(name,source,detail)
    print('Tabla:',name,len(d),'filas')


def savefig(fig,name,df,source,detail):
    for ext in ('png','svg'): fig.savefig(OUT/(name+'.'+ext),dpi=300,facecolor='white')
    plt.close(fig)
    df.to_csv(OUT/(name+'_datos.csv'),index=False,encoding='utf-8-sig')
    record(name,source,detail); print('Figura:',name)


def axstyle(ax,dec=1):
    ax.set_axisbelow(True); ax.grid(axis='y',color='#D6D6D6',lw=.45)
    ax.yaxis.set_major_formatter(g.fmt_decimal_comma(dec,thousands=True))


def A1():
    f=folder('BAU_00'); h=f/'diagnostico_horario_2050'; red=meta('BAU_00','principal','red.csv'); st=meta('BAU_00','principal','almacenamiento.csv'); gen=meta('BAU_00','principal','generadores.csv')
    storage=f.parent/'storage_capacity_v4.csv'; sc=read_csv(storage)
    require(len(sc)==9 and sc.loc[sc.commissioning_type.eq('flexible'),'p_nom_max_mw'].isna().all(),'Cotas BESS distintas de V4')
    # Modularidad definida por la restriccion entera personalizada, no p_nom_mod.
    source_code=ROOT/'run_escenarios_v4.py'
    if not source_code.exists(): source_code=ROOT/'traspaso_memoria_resultados_V4'/'04_codigo'/'run_escenarios_v4.py'
    module=np.nan
    if source_code.exists():
        txt=source_code.read_text(encoding='utf-8-sig'); m=re.search(r'capacity\s*==\s*modules\s*\*\s*([\d.]+)',txt)
        if m: module=float(m.group(1))
    if not np.isfinite(module): note('A.1','No se pudo leer el tamaño modular en run_escenarios_v4.py')
    rows=[]
    def a(param,val,unit,src,comment=''):
        rows.append({'Parámetro':param,'Valor':val,'Unidad':unit,'Fuente':str(src),'Observación':comment})
    for name,r in red.iterrows():
        a('Eficiencia corredor '+name,r.efficiency,'p.u.',h/'red.csv','Equivalente de pérdidas; no medición física del enlace.')
        a('Capacidad corredor '+name,r.p_nom_opt,'MW',h/'red.csv')
    a('Capacidad diésel existente',gen.loc['diesel_mataveri_existing','p_nom_opt'],'MW',h/'generadores.csv')
    a('Módulo diésel candidato',module,'MW/módulo',source_code,'Restricción entera V4_diesel_modular desde 2030.')
    a('Cota expansión diésel',gen.loc['diesel_mataveri_candidate','p_nom_max'],'MW',h/'generadores.csv')
    a('Eficiencia diésel',gen.loc['diesel_mataveri_existing','efficiency'],'p.u.',h/'generadores.csv')
    for name,r in st.iterrows():
        a('Duración '+name,r.max_hours,'h',h/'almacenamiento.csv')
        if name=='bess_mataveri_committed':
            a('Potencia BESS comprometido',r.p_nom_opt,'MW',h/'almacenamiento.csv'); a('Energía BESS comprometido',r.p_nom_opt*r.max_hours,'MWh',h/'almacenamiento.csv')
    for col,label,unit in [('efficiency_store','Eficiencia carga','p.u.'),('efficiency_dispatch','Eficiencia descarga','p.u.'),('standing_loss','Autodescarga','p.u./h')]:
        require(st[col].nunique()==1,'Parámetro no homogéneo: '+col); a(label,st[col].iloc[0],unit,h/'almacenamiento.csv')
    a('Eficiencia ciclo completo',st.efficiency_store.iloc[0]*st.efficiency_dispatch.iloc[0],'p.u.',h/'almacenamiento.csv','Producto de eficiencias de carga y descarga.')
    a('SOC cíclico',str(st.cyclic_state_of_charge.all()),'booleano',h/'almacenamiento.csv')
    a('Cota BESS candidatos','Sin cota finita','MW',storage,'Ocho candidatos sin límite de potencia explícito.')
    for hours in (2,4,6,8):
        r=st.loc[f'bess_{hours}h_hanga_roa','capital_cost']/st.loc[f'bess_{hours}h_mataveri','capital_cost']-1
        a(f'Recargo Hanga Roa BESS {hours} h (2050)',r*100,'%',h/'almacenamiento.csv','Razón de costos anualizados; pequeño redondeo de CSV.')
    require(gen.loc[gen.carrier.eq('slack'),'marginal_cost'].nunique()==1,'Penalizaciones distintas')
    a('Penalización ENS',gen.loc[gen.carrier.eq('slack'),'marginal_cost'].iloc[0],'USD/MWh',h/'generadores.csv','No es costo de abastecimiento ordinario.')
    add_table('Tabla_A_1',pd.DataFrame(rows),h,'Parámetros efectivos exportados V4 y restricción modular del ejecutor.')


def A2():
    costs,src=input_file('costs.csv'); assets,asrc=input_file('generators_capacity.csv'); storage=read_csv(folder('BAU_00').parent/'storage_capacity_v4.csv')
    keys=set(assets[assets.enabled.astype(str).str.lower().isin(['true','1','yes'])].cost_key)|set(storage.cost_key)
    require('cost_key' in costs and keys.issubset(costs.cost_key),'costs.csv no corresponde al esquema V4')
    rows=[]
    for k in sorted(keys):
        sub=costs[costs.cost_key.eq(k)].sort_values('year')
        require(not sub.year.duplicated().any(),f'Costo duplicado: {k}')
        for y in YEARS:
            past=sub[sub.year<=y]; r=(past.iloc[-1] if len(past) else sub.iloc[0]); base=int(r.get('base_year',r.year))
            def projected(col,ratecol):
                v=r.get(col,np.nan); rate=r.get(ratecol,np.nan)
                if pd.isna(rate): rate=r.get('annual_change',0)
                if pd.isna(rate): rate=0
                # En los CSV definitivos las tasas son fracciones (p.ej. -0.018).
                if abs(rate)>1: rate/=100
                return float(v)*(1+float(rate))**(y-base) if pd.notna(v) else np.nan
            annual=projected('capital_cost','capital_cost_annual_change'); capex=projected('capex','capex_annual_change')
            fom=r.get('fom_fraction',np.nan); life=r.get('lifetime_years',np.nan); rate=r.get('discount_rate',np.nan)
            if pd.notna(capex):
                require(pd.isna(annual) and all(pd.notna(i) for i in (fom,life,rate)),'CAPEX crudo ambiguo/incompleto')
                crf=(1/life if rate==0 else rate*(1+rate)**life/((1+rate)**life-1)); annual=capex*(crf+fom)
            av=pd.concat([assets,storage],ignore_index=True,sort=False); a=av[av.cost_key.eq(k)]
            available_year=pd.to_numeric(a.available_from_year,errors='coerce').min()
            rows.append({'Tecnología':r.technology,'cost_key':k,'Año':y,'Disponible desde':available_year,'Fila CSV año':r.year,'Costo anualizado [USD/MW-año]':annual,'Costo marginal [USD/MWh eléctrico]':projected('marginal_cost','marginal_cost_annual_change'),'Fuente declarada':r.get('source',''),'Archivo':src,'Observación':'Costo marginal diésel incluye combustible; no equiparar con O&M variable puro.' if r.technology=='diesel' else 'Costo marginal efectivo del modelo.'})
    d=pd.DataFrame(rows)
    # Contrastar los costos proyectados con los parámetros efectivamente usados en 2050.
    gen=meta('BAU_00','principal','generadores.csv'); st=meta('BAU_00','principal','almacenamiento.csv'); by=d[d.Año.eq(2050)].set_index('cost_key')
    for a in (assets,storage):
        for _,r in a.iterrows():
            name=r.asset_id; m=gen if name in gen.index else st
            if name not in m.index or r.cost_key not in by.index: continue
            require(close(by.loc[r.cost_key,'Costo anualizado [USD/MW-año]'],m.loc[name,'capital_cost'],.01),f'Costo anualizado no coincide con V4: {name}')
            require(close(by.loc[r.cost_key,'Costo marginal [USD/MWh eléctrico]'],m.loc[name,'marginal_cost'],1e-6),f'Costo marginal no coincide con V4: {name}')
    print('A.2: costos globales anualizados y marginales efectivos del modelo, sin desglose de inversión ni O&M.')
    add_table('Tabla_A_2',d,src+'; '+asrc,'Selección de fila y proyección según _project_costs_for_year de config_vicente.py; contraste con parámetros efectivos 2050. Tecnologías habilitadas; costos previos a disponibilidad son referenciales. Se presentan los costos globales efectivamente utilizados, sin desglose. Costo anualizado cero no implica inversión histórica nula.')


# Instantánea numérica de las tres planillas entregadas el 14-12-2026.
# El anexo no vuelve a leer las planillas: cambios de estilo, nombres de hojas o
# columnas no afectan este código. Si cambian los valores, actualizar esta
# instantánea y volver a verificar contra V4. El resumen solo sirve de contraste.
MEDIDAS_DATOS = {'EV': {'archivo': 'EV_CAR_Evaluacion_Escenarios_Rapa_Nui_ES_actualizado_tarifa2025(1).xlsx', 'parametros': [{'Parámetro': 'AÑO_BASE', 'Valor': 2025, 'Unidad': 'año', 'Estado declarado': 'SUPUESTO', 'Fuente declarada': 'Marco de evaluación EV_CAR', 'Nota original': 'Año base.', 'Celda': 'Entradas_EV_CAR!B6'}, {'Parámetro': 'HORIZONTE_FINAL', 'Valor': 2050, 'Unidad': 'año', 'Estado declarado': 'SUPUESTO', 'Fuente declarada': 'Escenarios EV_CAR definidos hasta 2050', 'Nota original': 'Se fija 2050 para evaluar las trayectorias completas.', 'Celda': 'Entradas_EV_CAR!B7'}, {'Parámetro': 'TASA_DESCUENTO', 'Valor': 0.07, 'Unidad': 'fracción', 'Estado declarado': 'SUPUESTO CON REFERENCIA', 'Fuente declarada': 'Ministerio de Energía (2021), Estrategia Nacional de Electromovilidad, p. 18 del PDF: https://www.sec.cl/sitio-web/descargar/710/ernc/34085/estrategia_nacional_de_electromovilidad_2021_0.pdf#page=18', 'Nota original': '7 % real anual, referencia de costo total de propiedad (ENE 2021). Criterio común para comparar costos privados de medidas; sensibilidad 5,5–10 %. No tasa local ni obligatoria.', 'Celda': 'Entradas_EV_CAR!B8'}, {'Parámetro': 'FLOTA_AUTOS_2025', 'Valor': 2100, 'Unidad': 'vehículos', 'Estado declarado': 'ESTIMACIÓN', 'Fuente declarada': 'MTT–SECTRA, EOD Rapa Nui 2026: https://www.subtrans.gob.cl/primer-estudio-de-movilidad-de-rapa-nui-muestra-fuerte-dependencia-del-automovil-y-un-promedio-de-31-viajes-al-dia/ ; Censo INE 2024', 'Nota original': '2.100 como aproximación residencial redondeada; estimación previa de 2.069 hogares × 1 vehículo operativo/hogar, pendiente de validar tabulado INE. No incluye necesariamente flota comercial.', 'Celda': 'Entradas_EV_CAR!B9'}, {'Parámetro': 'CRECIMIENTO_FLOTA_AUTOS', 'Valor': 0.005, 'Unidad': 'fracción/año', 'Estado declarado': 'SUPUESTO PROVISIONAL', 'Fuente declarada': 'Supuesto propio; pendiente de serie comunal INE', 'Nota original': '0,5 % anual; no es tasa histórica verificada.', 'Celda': 'Entradas_EV_CAR!B10'}, {'Parámetro': 'FRACCIÓN_FLOTA_ELEGIBLE', 'Valor': 1, 'Unidad': 'fracción', 'Estado declarado': 'SUPUESTO', 'Fuente declarada': 'Supuesto propio', 'Nota original': '100 % de la flota residencial estimada es elegible como potencial máximo; sensibilidad mediante este parámetro.', 'Celda': 'Entradas_EV_CAR!B11'}, {'Parámetro': 'KILOMETRAJE_ANUAL', 'Valor': 6000, 'Unidad': 'km/vehículo/año', 'Estado declarado': 'SUPUESTO PROVISIONAL', 'Fuente declarada': 'Supuesto propio; pendiente EOD SECTRA', 'Nota original': '6.000 km/año (16,44 km/día); no corresponde a kilometraje medido.', 'Celda': 'Entradas_EV_CAR!B12'}, {'Parámetro': 'PÉRDIDAS_CARGA', 'Valor': 0.1, 'Unidad': 'fracción', 'Estado declarado': 'SUPUESTO PROVISIONAL', 'Fuente declarada': 'Supuesto técnico del modelo original', 'Nota original': '10 % adicional de pérdidas; pendiente confirmar si el rendimiento oficial ya las incorpora.', 'Celda': 'Entradas_EV_CAR!B13'}, {'Parámetro': 'FACTOR_EMISIÓN_GASOLINA', 'Valor': 2.245, 'Unidad': 'kgCO₂/L', 'Estado declarado': 'ESTIMACIÓN BIBLIOGRÁFICA', 'Fuente declarada': 'MMA, DIN 2024, tabla 3-13 (https://snichile.mma.gob.cl/wp-content/uploads/2025/01/2024_DIN_CL.pdf); SEA, guía GEI 2025, tabla 3 (https://www.sea.gob.cl/sites/default/files/imce/archivos/2025/12/22/Guia-Met-Gases-2025.pdf)', 'Nota original': 'Valor acordado: 69.032 kgCO₂/TJ × 0,730 kg/L × 10.640 kcal/kg × 4.186,8 J/kcal ÷ 10^12 ≈ 2,245 kgCO₂/L. Factor DIN pendiente de cotejo directo.', 'Celda': 'Entradas_EV_CAR!B14'}, {'Parámetro': 'PRECIO_GASOLINA', 'Valor': 1549, 'Unidad': 'CLP/L', 'Estado declarado': 'PROVISIONAL', 'Fuente declarada': 'CNE, precios históricos Bencina en Línea: https://energiaabierta.cl/datasets-estadistica/precios-historicos-de-bencina-en-linea/', 'Nota original': 'Se conserva $1.549/L del Excel original; promedio local 2025 pendiente de verificación.', 'Celda': 'Entradas_EV_CAR!B15'}, {'Parámetro': 'PRECIO_ELECTRICIDAD', 'Valor': 392.29, 'Unidad': 'CLP/kWh', 'Estado declarado': 'REFERENCIA LOCAL', 'Fuente declarada': 'SASIPA, Memoria 2025, p. 60: https://www.sasipa.cl/wp-content/uploads/memorias/memoria2025.pdf#page=60', 'Nota original': 'Tarifa monofásica >75 kWh; referencia al cierre de 2025, aproximación marginal. Homologada con inducción.', 'Celda': 'Entradas_EV_CAR!B16'}, {'Parámetro': 'VIDA_ÚTIL', 'Valor': 12, 'Unidad': 'años', 'Estado declarado': 'SUPUESTO', 'Fuente declarada': 'Supuesto propio del modelo original', 'Nota original': '12 años de vida económica; pendiente validación.', 'Celda': 'Entradas_EV_CAR!B17'}, {'Parámetro': 'CAPEX_CARGADOR', 'Valor': 1500000, 'Unidad': 'CLP/vehículo', 'Estado declarado': 'ESTIMACIÓN BIBLIOGRÁFICA', 'Fuente declarada': 'Ministerio de Energía, FAQ: https://energia.gob.cl/electromovilidad/preguntas-frecuentes', 'Nota original': 'Extremo superior del rango nacional de $500.000–$1.500.000; no cotización insular.', 'Celda': 'Entradas_EV_CAR!B18'}, {'Parámetro': 'AHORRO_OM_CLP', 'Valor': 0, 'Unidad': 'CLP/vehículo/año', 'Estado declarado': 'PENDIENTE', 'Fuente declarada': 'Supuesto conservador', 'Nota original': 'Se conserva cero hasta disponer de costos comparables de mantenimiento.', 'Celda': 'Entradas_EV_CAR!B19'}, {'Parámetro': 'PRECIO_VEHÍCULO_GASOLINA_SUSTITUTO', 'Valor': 10290000, 'Unidad': 'CLP/vehículo', 'Estado declarado': 'APROXIMACIÓN', 'Fuente declarada': 'https://www.autocosmos.cl/catalogo/2025/suzuki/s-presso/glx/179969', 'Nota original': 'Suzuki S-Presso GLX 2025; precio de lista de referencia.', 'Celda': 'Entradas_EV_CAR!B23'}, {'Parámetro': 'RENDIMIENTO_GASOLINA_KM_L', 'Valor': 20.9, 'Unidad': 'km/L', 'Estado declarado': 'REFERENCIA COMERCIAL', 'Fuente declarada': 'Suzuki Chile: https://www.suzuki.cl/blog/factores-que-influyen-en-consumo-de-combustible/', 'Nota original': '20,9 km/L mixto; vehículo representativo, no promedio de flota.', 'Celda': 'Entradas_EV_CAR!B24'}, {'Parámetro': 'INTENSIDAD_COMBUSTIBLE_GASOLINA', 'Valor': 0.04784688995215311, 'Unidad': 'L/km', 'Estado declarado': 'CALCULADO', 'Fuente declarada': 'Calculado', 'Nota original': '= 1 / RENDIMIENTO_GASOLINA_KM_L', 'Celda': 'Entradas_EV_CAR!B25'}, {'Parámetro': 'PRECIO_VEHÍCULO_ELÉCTRICO', 'Valor': 16999000, 'Unidad': 'CLP/vehículo', 'Estado declarado': 'APROXIMACIÓN', 'Fuente declarada': 'https://www.autocosmos.cl/catalogo/2025/renault/kwid-e-tech/intens/179847', 'Nota original': 'Renault Kwid E-Tech Intens 2025; precio de lista.', 'Celda': 'Entradas_EV_CAR!B26'}, {'Parámetro': 'RENDIMIENTO_ELÉCTRICO_KM_KWH', 'Valor': 8.1, 'Unidad': 'km/kWh', 'Estado declarado': 'VERIFICADO', 'Fuente declarada': 'https://energia.gob.cl/electromovilidad/evaluador?modelo-vehiculo-electricos-nueva-flota=RN9036EL0323S00-5', 'Nota original': 'Rendimiento eléctrico informado por el Evaluador de Electromovilidad.', 'Celda': 'Entradas_EV_CAR!B27'}, {'Parámetro': 'EFICIENCIA_ELÉCTRICA', 'Valor': 0.1234567901234568, 'Unidad': 'kWh/km', 'Estado declarado': 'CALCULADO', 'Fuente declarada': 'Calculado', 'Nota original': '= 1 / RENDIMIENTO_ELÉCTRICO_KM_KWH', 'Celda': 'Entradas_EV_CAR!B28'}, {'Parámetro': 'CAPEX_INCREMENTAL', 'Valor': 6709000, 'Unidad': 'CLP/vehículo', 'Estado declarado': 'CALCULADO', 'Fuente declarada': 'Calculado', 'Nota original': '= PRECIO_VEHÍCULO_ELÉCTRICO - PRECIO_VEHÍCULO_GASOLINA_SUSTITUTO', 'Celda': 'Entradas_EV_CAR!B29'}, {'Parámetro': 'CAPEX_TOTAL_POR_ADOPCIÓN', 'Valor': 8209000, 'Unidad': 'CLP/vehículo', 'Estado declarado': 'CALCULADO', 'Fuente declarada': 'Calculado', 'Nota original': '= CAPEX_INCREMENTAL + CAPEX_CARGADOR', 'Celda': 'Entradas_EV_CAR!B30'}], 'columnas': ['Escenario', 'Año', 'Adopción', 'Flota total', 'Flota elegible', 'Parque objetivo de vehículos eléctricos', 'Nuevas adopciones / reemplazos', 'Gasolina evitada [L/año]', 'Demanda eléctrica de vehículos [MWh/año]', 'CO₂ directo evitado [tCO₂/año]', 'CAPEX de adopción [CLP/año]', 'Ahorro en gasolina [CLP/año]', 'Costo de electricidad [CLP/año]', 'Ahorro en O&M [CLP/año]', 'Costo neto preliminar [CLP/año]', 'Factor de descuento', 'Costo neto descontado [CLP]', 'CO₂ acumulado [tCO₂]', 'CAPEX acumulado [CLP]'], 'filas': [['MODERADO', 2025, 0, 2100, 2100, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0], ['MODERADO', 2026, 0.020000000000000004, 2110.5, 2110.5, 42.21000000000001, 42.21000000000001, 12117.7033492823, 34.740740740740755, 27.204244019138766, 346501890.00000006, 18770322.488038283, 13628445.18518519, 0, 341360012.69714695, 0.9345794392523364, 319028049.24967, 27.204244019138766, 346501890.00000006], ['MODERADO', 2027, 0.04000000000000001, 2121.0524999999993, 2121.0524999999993, 84.84209999999999, 42.63209999999998, 24356.583732057414, 69.82888888888887, 54.6805304784689, 349966908.89999986, 37728348.20095693, 27393174.822222218, 0, 339631735.52126515, 0.8734387282732116, 296647511.15491754, 81.88477449760767, 696468798.8999999], ['MODERADO', 2028, 0.06, 2131.657762499999, 2131.657762499999, 127.89946574999993, 43.057365749999946, 36717.54997607654, 105.26704999999994, 82.43089969629183, 353457915.4417496, 56875484.91294256, 41295211.04449998, 0, 337877641.57330704, 0.8162978768908519, 275808801.4651788, 164.3156741938995, 1049926714.3417494], ['MODERADO', 2029, 0.08000000000000002, 2142.3160513124985, 2142.3160513124985, 171.38528410499993, 43.48581835499999, 49201.51696794257, 141.05784699999995, 110.45740559303107, 356975082.87619495, 76213149.78334303, 55335582.79962999, 0, 336097515.8924819, 0.7628952120475252, 256407185.65544146, 274.77307978693057, 1406901797.2179444], ['MODERADO', 2030, 0.1, 2153.0276315690608, 2153.0276315690608, 215.30276315690608, 43.917479051906156, 61809.40569097782, 177.20392029374986, 138.76211577624522, 360518585.53709763, 95742769.41532464, 69515325.89203514, 0, 334291142.01380813, 0.7129861794836684, 238344964.1796575, 413.53519556317576, 1767420382.755042], ['MODERADO', 2031, 0.115, 2163.7927697269056, 2163.7927697269056, 248.83616851859415, 33.53340536168807, 71436.2206273476, 204.80343087950138, 160.37431530839535, 275275724.61409736, 110654705.75176144, 80342337.8997196, 0, 244963356.76205552, 0.6663422238165125, 163229427.8983858, 573.9095108715711, 2042696107.3691394], ['MODERADO', 2032, 0.13, 2174.61173357554, 2174.61173357554, 282.6995253648202, 33.863356846226054, 81157.75847793881, 232.67450647310304, 182.19916778297267, 277984296.3506697, 125713367.88232721, 91275882.1443336, 0, 243546810.61267608, 0.6227497418845911, 151668713.44585943, 756.1086786545438, 2320680403.719809], ['MODERADO', 2033, 0.14500000000000002, 2185.4847922434174, 2185.4847922434174, 316.8952948752956, 34.19576951047537, 90974.72580152025, 260.8191727368688, 204.23825942441297, 280713071.91149235, 140919850.26655486, 102316753.27294627, 0, 242109974.91788372, 0.5820091045650384, 140910209.7082214, 960.3469380789568, 2601393475.6313014], ['MODERADO', 2034, 0.16, 2196.4122162046347, 2196.4122162046347, 351.42595459274156, 34.530659717445985, 100887.83385437557, 289.2394688006103, 226.49318700307316, 283462185.6205141, 156275254.64042777, 113465751.21579143, 0, 240652682.19587773, 0.5439337425841481, 130899114.08971734, 1186.84012508203, 2884855661.2518153], ['MODERADO', 2035, 0.175, 2207.394277285657, 2207.394277285657, 386.29399852499, 34.86804393224844, 110897.79861961436, 317.93744734567076, 248.96555790103426, 286231772.63982743, 171780690.06178266, 124723681.2192332, 0, 239174763.797278, 0.5083492921347178, 121584321.8728346, 1435.8056829830643, 3171087433.8916426], ['MODERADO', 2036, 0.19, 2218.4312486720855, 2218.4312486720855, 421.5019372476963, 35.207938722706274, 121005.3408366592, 346.91517468946194, 271.65699017829996, 289021968.9746958, 187437272.9559851, 136091353.87892902, 0, 237676049.89763972, 0.47509279638758667, 112918179.18022524, 1707.4626731613644, 3460109402.8663383], ['MODERADO', 2037, 0.20500000000000002, 2229.523404915445, 2229.523404915445, 457.05229800766625, 35.550360759969976, 131211.18603090898, 376.17473087050723, 294.5691126393907, 291832911.4785935, 203246127.16187802, 147569585.1731913, 0, 236156369.48990682, 0.4440119592407353, 104856252.30439253, 2002.0317858007552, 3751942314.3449316], ['MODERADO', 2038, 0.22, 2240.671021940022, 2240.671021940022, 492.9476248268048, 78.10532681913861, 141516.06454358032, 405.7182097339957, 317.7035649003378, 641166627.8583089, 219208383.97800592, 159159196.4965492, 0, 581117440.3768523, 0.4149644478885376, 241143077.80438066, 2319.735350701093, 4393108942.20324], ['MODERADO', 2039, 0.23500000000000001, 2251.8743770497217, 2251.8743770497217, 529.1904786066847, 78.87495377987983, 151920.71156172766, 435.5477190178475, 341.0619974560786, 647484495.5790335, 235325182.20911613, 170861014.6935114, 0, 583020328.0634288, 0.3878172410173249, 226105335.08657458, 2660.7973481571717, 5040593437.782274], ['MODERADO', 2040, 0.25, 2263.13374893497, 2263.13374893497, 565.7834372337425, 79.6503243770577, 162425.8671484428, 465.66538043929427, 364.64607174825414, 653849512.8112667, 251597668.2129379, 182675872.09253076, 0, 584927716.6908596, 0.3624460196423597, 212004722.69309586, 3025.443419905426, 5694442950.593541], ['MODERADO', 2041, 0.265, 2274.4494176796443, 2274.4494176796443, 602.7290956851058, 80.43147680636332, 173032.27627323612, 496.0733297819801, 388.4574602334151, 660261993.1034365, 268026995.94724274, 194604606.54017296, 0, 586839603.6963667, 0.33873459779659787, 198782877.12920365, 3413.900880138841, 6354704943.696978], ['MODERADO', 2042, 0.28, 2285.8216647680424, 2285.8216647680424, 640.0300661350519, 81.2184495018522, 183740.68884259864, 526.773716983582, 412.49784645163396, 666722251.9607048, 284614327.0171853, 206648061.43548936, 0, 588755986.379009, 0.3165743904641102, 186385067.52003074, 3826.398726590475, 7021427195.657682], ['MODERADO', 2043, 0.295, 2297.250773091882, 2297.250773091882, 677.6889780621051, 71.19231728874138, 194551.85973074785, 557.7687062239548, 436.76892509552897, 584417732.623278, 301360830.7229284, 218807085.76459524, 0, 501863987.6649449, 0.29586391632159825, 148483444.8513249, 4263.167651686003, 7605844928.28096], ['MODERADO', 2044, 0.31, 2308.737026957341, 2308.737026957341, 715.7084783567758, 71.8828571408967, 205466.54881055767, 589.0604760138074, 461.27240207970203, 590086374.269621, 318267684.10755384, 231082534.1354565, 0, 502901224.2975236, 0.2765083330108395, 139056379.19961855, 4724.440053765706, 8195931302.550581], ['MODERADO', 2045, 0.325, 2320.280712092128, 2320.280712092128, 754.0912314299416, 72.57852258364107, 216485.52098467218, 620.6512192839025, 486.00999461058905, 595797091.8891096, 335336072.0052572, 243475266.8128821, 0, 503936286.6967345, 0.2584190028138687, 130226712.68989398, 5210.450048376295, 8791728394.43969], ['MODERADO', 2046, 0.34, 2331.882115652588, 2331.882115652588, 792.83991932188, 73.27934760938444, 227609.54621680762, 652.5431434747983, 510.9834312567331, 601550164.5254369, 352567187.089835, 255986149.75372863, 0, 504969127.1893305, 0.24151308674193336, 121956652.61687516, 5721.433479633028, 9393278558.965126], ['MODERADO', 2047, 0.355, 2343.54152623085, 2343.54152623085, 831.9572418119518, 73.98536642232023, 238839.39956323974, 684.7384706271208, 536.1944520194731, 607345872.9608268, 369962229.92345834, 268616054.64231324, 0, 505999697.67968166, 0.22571316517937698, 114210793.3430888, 6257.627931652501, 10000624431.925953], ['MODERADO', 2048, 0.37, 2355.2592338620043, 2355.2592338620043, 871.4459165289416, 74.69661343969608, 250175.86120448084, 717.23943747238, 561.6448084040595, 613184499.7264651, 387522409.0057408, 281365858.92604, 0, 507027949.64676434, 0.2109468833452121, 106955965.74689807, 6819.27274005656, 10613808931.652418], ['MODERADO', 2049, 0.385, 2367.0355300313145, 2367.0355300313145, 911.3086790620561, 75.41312329308448, 261619.71647714527, 750.048295524326, 587.3362634911912, 619066329.1129305, 405248940.823098, 294236445.8512379, 0, 508053834.1410704, 0.19714661994879637, 100161096.15293844, 7406.609003547751, 11232875260.765348], ['MODERADO', 2050, 0.4, 2378.8707076814703, 2378.8707076814703, 951.5482830725882, 118.34493082967072, 273171.7559060062, 783.1673111708545, 613.270592008984, 971493537.1807669, 423143049.8984036, 307228704.49921453, 0, 855579191.7815778, 0.18424917752223957, 157639762.3908982, 8019.879595556735, 12204368797.946115]]}, 'IND': {'archivo': 'COOK_INDUCTION_Evaluacion_Escenarios_Rapa_Nui_actualizado(1).xlsx', 'parametros': [{'Parámetro': 'AÑO_BASE', 'Valor': 2025, 'Unidad': 'año', 'Estado declarado': 'SUPUESTO', 'Fuente declarada': 'Rapa_Nui_Mitigation_Measures_v2.xlsx', 'Nota original': 'Año base del marco.', 'Celda': 'Entradas_Inducción!B6'}, {'Parámetro': 'HORIZONTE_FINAL', 'Valor': 2050, 'Unidad': 'año', 'Estado declarado': 'SUPUESTO', 'Fuente declarada': 'Escenarios definidos hasta 2050', 'Nota original': 'Se usa 2050 para cubrir la trayectoria completa de adopción.', 'Celda': 'Entradas_Inducción!B7'}, {'Parámetro': 'TASA_DESCUENTO', 'Valor': 0.07, 'Unidad': 'fracción', 'Estado declarado': 'SUPUESTO COMÚN', 'Fuente declarada': 'Referencia EV: Ministerio de Energía, ENE 2021, p. 18: https://www.sec.cl/sitio-web/descargar/710/ernc/34085/estrategia_nacional_de_electromovilidad_2021_0.pdf#page=18', 'Nota original': '7 % real anual para comparar medidas desde perspectiva privada; no tasa oficial de cocción. Sensibilidad 5,5–10 %.', 'Celda': 'Entradas_Inducción!B8'}, {'Parámetro': 'HOGARES_2024', 'Valor': 2069, 'Unidad': 'hogares', 'Estado declarado': 'ESTIMACIÓN', 'Fuente declarada': 'INE, Censo 2024: https://censo2024.ine.gob.cl/', 'Nota original': 'Se conserva el dato de hogares adoptado; pendiente cotejo del tabulado comunal exacto.', 'Celda': 'Entradas_Inducción!B9'}, {'Parámetro': 'CRECIMIENTO_HOGARES', 'Valor': 0, 'Unidad': 'fracción/año', 'Estado declarado': 'SUPUESTO', 'Fuente declarada': 'Supuesto propio', 'Nota original': 'Sin crecimiento hasta contar con proyección demográfica local.', 'Celda': 'Entradas_Inducción!B10'}, {'Parámetro': 'PRECIO_GLP', 'Valor': 2485, 'Unidad': 'CLP/kg', 'Estado declarado': 'PROVISIONAL', 'Fuente declarada': 'Excel original / REF_ENERGY_PRICES', 'Nota original': 'Precio local histórico pendiente de cotejo; no se presenta como tarifa validada.', 'Celda': 'Entradas_Inducción!B11'}, {'Parámetro': 'PRECIO_ELECTRICIDAD', 'Valor': 392.29, 'Unidad': 'CLP/kWh', 'Estado declarado': 'REFERENCIA LOCAL', 'Fuente declarada': 'SASIPA, Memoria 2025, p. 60: https://www.sasipa.cl/wp-content/uploads/memorias/memoria2025.pdf#page=60', 'Nota original': 'Tarifa monofásica tramo superior a 75 kWh, referencia al cierre de 2025; se aproxima el costo marginal del hogar.', 'Celda': 'Entradas_Inducción!B12'}, {'Parámetro': 'FACTOR_EMISIÓN_GLP', 'Valor': 2.875, 'Unidad': 'kgCO₂/kg GLP', 'Estado declarado': 'PROVISIONAL', 'Fuente declarada': 'SEA, Guía GEI 2025, tabla 3: https://www.sea.gob.cl/guias-sobre-metodologias-y-modelos', 'Nota original': 'Valor de trabajo acordado, pendiente cotejo del factor exacto. Solo CO₂ directo.', 'Celda': 'Entradas_Inducción!B13'}, {'Parámetro': 'ENERGÍA_GAS_REF', 'Valor': 255, 'Unidad': 'kWh/hogar/año', 'Estado declarado': 'REFERENCIA NACIONAL', 'Fuente declarada': 'CDT/In-Data (2019), p. 130: https://www.electricas.cl/wp-content/uploads/2020/07/informe-final-usos-energia-chile-2018.pdf', 'Nota original': 'Consumo final de quemadores a gas (GLP y GN); excluye horno. Aproximación nacional.', 'Celda': 'Entradas_Inducción!B14'}, {'Parámetro': 'USUARIOS_ELEGIBLES', 'Valor': 0.84, 'Unidad': 'fracción de hogares', 'Estado declarado': 'APROX. NACIONAL', 'Fuente declarada': 'CDT/In-Data (2019), tabla 41, p. 41: https://www.electricas.cl/wp-content/uploads/2020/07/informe-final-usos-energia-chile-2018.pdf', 'Nota original': '84 % declara uso de cocina GLP; respuesta múltiple. No dato local ni uso exclusivo.', 'Celda': 'Entradas_Inducción!B18'}, {'Parámetro': 'GLP_BASE_COCINA', 'Valor': 20.14218009478673, 'Unidad': 'kg/hogar/año', 'Estado declarado': 'CALCULADO', 'Fuente declarada': 'CDT/In-Data (2019), p. 130: https://www.electricas.cl/wp-content/uploads/2020/07/informe-final-usos-energia-chile-2018.pdf', 'Nota original': 'Equivalente GLP de los 255 kWh/año; supuesto de sustitución completa del uso de quemadores.', 'Celda': 'Entradas_Inducción!B19'}, {'Parámetro': 'EFICIENCIA_COCINA_GLP', 'Valor': 0.5, 'Unidad': 'fracción', 'Estado declarado': 'ESTIMACIÓN', 'Fuente declarada': 'CDT/In-Data (2019), pp. 130–131: https://www.electricas.cl/wp-content/uploads/2020/07/informe-final-usos-energia-chile-2018.pdf', 'Nota original': 'Eficiencia implícita aproximada: 142 × 0,90 / 255 ≈ 50 %.', 'Celda': 'Entradas_Inducción!B20'}, {'Parámetro': 'EFICIENCIA_INDUCCIÓN', 'Valor': 0.9, 'Unidad': 'fracción', 'Estado declarado': 'REFERENCIA NACIONAL', 'Fuente declarada': 'CDT/In-Data (2019), p. 131: https://www.electricas.cl/wp-content/uploads/2020/07/informe-final-usos-energia-chile-2018.pdf', 'Nota original': 'Eficiencia adoptada por el estudio.', 'Celda': 'Entradas_Inducción!B21'}, {'Parámetro': 'PCI_GLP', 'Valor': 12.66, 'Unidad': 'kWh/kg', 'Estado declarado': 'PROVISIONAL', 'Fuente declarada': 'SEA, Guía GEI 2025, tabla 3: https://www.sea.gob.cl/guias-sobre-metodologias-y-modelos', 'Nota original': 'Valor de trabajo acordado; pendiente cotejo directo del PCI.', 'Celda': 'Entradas_Inducción!B22'}, {'Parámetro': 'CAPEX_INCREMENTAL_REFERENCIA', 'Valor': 250000, 'Unidad': 'CLP/hogar', 'Estado declarado': 'ESTIMACIÓN', 'Fuente declarada': 'CDT/In-Data (2019), p. 131: https://www.electricas.cl/wp-content/uploads/2020/07/informe-final-usos-energia-chile-2018.pdf', 'Nota original': '3,9 UF de diferencia de equipo (7,3 vs 11,2 UF, precios 2019); estimación central incluye adecuaciones, utensilios y logística no cotizados.', 'Celda': 'Entradas_Inducción!B26'}, {'Parámetro': 'CAPEX_INCREMENTAL_CLP', 'Valor': 250000, 'Unidad': 'CLP/hogar', 'Estado declarado': 'CALCULADO', 'Fuente declarada': 'Vinculado a B26', 'Nota original': 'Costo incremental en CLP; no depende del tipo de cambio.', 'Celda': 'Entradas_Inducción!B27'}, {'Parámetro': 'VIDA_ÚTIL', 'Valor': 12, 'Unidad': 'años', 'Estado declarado': 'SUPUESTO', 'Fuente declarada': 'Rapa_Nui_Mitigation_Measures_v2.xlsx', 'Nota original': 'Se utiliza para reemplazos de cohortes.', 'Celda': 'Entradas_Inducción!B28'}], 'columnas': ['Escenario', 'Año', 'Adopción', 'Hogares totales', 'Hogares elegibles', 'Hogares con inducción', 'Nuevas adopciones / reemplazos', 'GLP evitado [kg/año]', 'Demanda eléctrica [MWh/año]', 'CO₂ directo evitado [tCO₂/año]', 'CAPEX anual [CLP]', 'Ahorro GLP [CLP/año]', 'Costo electricidad [CLP/año]', 'Costo neto preliminar [CLP/año]', 'Factor descuento', 'Costo neto descontado [CLP]', 'CO₂ acumulado [tCO₂]', 'CAPEX acumulado [CLP]'], 'filas': [['MODERADO', 2025, 0, 2069, 1737.96, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0], ['MODERADO', 2026, 0.010000000000000002, 2069, 1737.96, 17.379600000000003, 17.379600000000003, 350.06303317535554, 2.462110000000001, 1.0064312203791472, 4344900.000000001, 869906.6374407585, 965861.1319000005, 4440854.494459243, 0.9345794392523364, 4150331.303232937, 1.0064312203791472, 4344900.000000001], ['MODERADO', 2027, 0.020000000000000004, 2069, 1737.96, 34.75920000000001, 17.379600000000003, 700.1260663507111, 4.924220000000002, 2.0128624407582945, 4344900.000000001, 1739813.274881517, 1931722.263800001, 4536808.988918485, 0.8734387282732116, 3962624.6736994362, 3.019293661137442, 8689800.000000002], ['MODERADO', 2028, 0.03, 2069, 1737.96, 52.138799999999996, 17.37959999999999, 1050.1890995260662, 7.386330000000001, 3.0192936611374406, 4344899.999999997, 2609719.9123222744, 2897583.3957000007, 4632763.483377724, 0.8162978768908519, 3781714.9956187033, 6.038587322274882, 13034700], ['MODERADO', 2029, 0.04000000000000001, 2069, 1737.96, 69.51840000000001, 17.379600000000018, 1400.2521327014222, 9.848440000000004, 4.025724881516589, 4344900.000000005, 3479626.549763034, 3863444.527600002, 4728717.977836973, 0.7628952120475252, 3607516.304414882, 10.06431220379147, 17379600.000000004], ['MODERADO', 2030, 0.05, 2069, 1737.96, 86.89800000000001, 17.379599999999996, 1750.3151658767777, 12.310550000000003, 5.032156101895736, 4344899.999999999, 4349533.187203793, 4829305.659500001, 4824672.472296206, 0.7129861794836684, 3439924.793282497, 15.096468305687207, 21724500.000000004], ['MODERADO', 2031, 0.060000000000000005, 2069, 1737.96, 104.2776, 17.379599999999996, 2100.378199052133, 14.772660000000004, 6.038587322274882, 4344899.999999999, 5219439.824644551, 5795166.791400001, 4920626.96675545, 0.6663422238165125, 3278821.515599327, 21.13505562796209, 26069400.000000004], ['MODERADO', 2032, 0.07, 2069, 1737.96, 121.65720000000002, 17.37960000000001, 2450.441232227489, 17.234770000000005, 7.04501854265403, 4344900.000000003, 6089346.462085309, 6761027.923300002, 5016581.461214696, 0.6227497418845911, 3124074.810114477, 28.18007417061612, 30414300.000000007], ['MODERADO', 2033, 0.08, 2069, 1737.96, 139.0368, 17.379599999999982, 2800.504265402844, 19.696880000000004, 8.051449763033176, 4344899.999999995, 6959253.099526067, 7726889.055200002, 5112535.95567393, 0.5820091045650384, 2975542.473618347, 36.2315239336493, 34759200], ['MODERADO', 2034, 0.09, 2069, 1737.96, 156.4164, 17.37960000000001, 3150.5672985781994, 22.158990000000006, 9.057880983412323, 4344900.000000003, 7829159.736966825, 8692750.187100003, 5208490.450133179, 0.5439337425841481, 2833073.7037547342, 45.289404917061624, 39104100], ['MODERADO', 2035, 0.1, 2069, 1737.96, 173.79600000000002, 17.37960000000001, 3500.6303317535553, 24.621100000000006, 10.064312203791472, 4344900.000000003, 8699066.374407586, 9658611.319000002, 5304444.94459242, 0.5083492921347178, 2696510.832751139, 55.3537171208531, 43449000], ['MODERADO', 2036, 0.10999999999999999, 2069, 1737.96, 191.17559999999997, 17.379599999999954, 3850.69336492891, 27.08321, 11.070743424170615, 4344899.999999989, 9568973.011848342, 10624472.450900001, 5400399.439051649, 0.47509279638758667, 2565690.8711090023, 66.42446054502372, 47793899.999999985], ['MODERADO', 2037, 0.12, 2069, 1737.96, 208.55519999999999, 17.37960000000001, 4200.756398104265, 29.545320000000004, 12.077174644549762, 4344900.000000003, 10438879.649289098, 11590333.582800003, 5496353.933510907, 0.4440119592407353, 2440446.8786986996, 78.50163518957348, 52138799.999999985], ['MODERADO', 2038, 0.13, 2069, 1737.96, 225.93480000000002, 34.75920000000002, 4550.819431279621, 32.00743000000001, 13.083605864928913, 8689800.000000006, 11308786.28672986, 12556194.714700004, 9937208.42797015, 0.4149644478885376, 4123588.208865956, 91.58524105450239, 60828599.99999999], ['MODERADO', 2039, 0.14, 2069, 1737.96, 243.31440000000003, 34.75920000000002, 4900.882464454978, 34.46954000000001, 14.09003708530806, 8689800.000000006, 12178692.924170619, 13522055.846600004, 10033162.922429392, 0.3878172410173249, 3891033.5632538875, 105.67527813981044, 69518400], ['MODERADO', 2040, 0.15, 2069, 1737.96, 260.694, 34.75919999999999, 5250.945497630332, 36.93165000000001, 15.096468305687205, 8689799.999999998, 13048599.561611375, 14487916.978500005, 10129117.416888626, 0.3624460196423597, 3671258.2902413826, 120.77174644549766, 78208200], ['MODERADO', 2041, 0.16499999999999998, 2069, 1737.96, 286.7634, 43.448999999999984, 5776.040047393365, 40.624815000000005, 16.606115136255927, 10862249.999999996, 14353459.517772513, 15936708.676350001, 12445499.158577485, 0.33873459779659787, 4215721.151858642, 137.3778615817536, 89070450], ['MODERADO', 2042, 0.18, 2069, 1737.96, 312.8328, 43.44900000000001, 6301.134597156399, 44.31798000000001, 18.115761966824646, 10862250.000000004, 15658319.47393365, 17385500.374200005, 12589430.900266359, 0.3165743904641102, 3985491.413541856, 155.49362354857823, 99932700], ['MODERADO', 2043, 0.195, 2069, 1737.96, 338.9022, 43.448999999999955, 6826.2291469194315, 48.011145000000006, 19.625408797393366, 10862249.999999989, 16963179.430094786, 18834292.07205, 12733362.641955204, 0.29586391632159825, 3767342.539192, 175.1190323459716, 110794949.99999999], ['MODERADO', 2044, 0.21, 2069, 1737.96, 364.97159999999997, 43.44900000000001, 7351.323696682464, 51.70431000000001, 21.135055627962085, 10862250.000000004, 18268039.386255924, 20283083.7699, 12877294.383644082, 0.2765083330108395, 3560679.203711271, 196.25408797393368, 121657199.99999999], ['MODERADO', 2045, 0.22499999999999998, 2069, 1737.96, 391.041, 43.44900000000001, 7876.418246445498, 55.39747500000001, 22.64470245853081, 10862250.000000004, 19572899.34241706, 21731875.46775, 13021226.125332944, 0.2584190028138687, 3364932.270722435, 218.8987904324645, 132519449.99999999], ['MODERADO', 2046, 0.24, 2069, 1737.96, 417.11039999999997, 43.44900000000001, 8401.51279620853, 59.09064000000001, 24.154349289099525, 10862250.000000004, 20877759.298578195, 23180667.165600006, 13165157.867021814, 0.24151308674193336, 3179557.913909286, 243.053139721564, 143381700], ['MODERADO', 2047, 0.255, 2069, 1737.96, 443.1798, 43.44900000000001, 8926.607345971564, 62.78380500000001, 25.663996119668248, 10862250.000000004, 22182619.254739337, 24629458.863450006, 13309089.608710669, 0.22571316517937698, 3004036.741238041, 268.7171358412323, 154243950], ['MODERADO', 2048, 0.27, 2069, 1737.96, 469.24920000000003, 43.448999999999955, 9451.701895734599, 66.47697000000001, 27.17364295023697, 10862249.999999989, 23487479.210900478, 26078250.561300006, 13453021.350399517, 0.2109468833452121, 2837872.9254433746, 295.89077879146924, 165106200], ['MODERADO', 2049, 0.28500000000000003, 2069, 1737.96, 495.31860000000006, 43.44900000000007, 9976.796445497632, 70.17013500000002, 28.683289780805694, 10862250.000000017, 24792339.167061616, 27527042.259150006, 13596953.092088405, 0.19714661994879637, 2680593.3437075643, 324.57406857227494, 175968450.00000003], ['MODERADO', 2050, 0.3, 2069, 1737.96, 521.388, 60.828599999999994, 10501.890995260665, 73.86330000000002, 30.19293661137441, 15207149.999999998, 26097199.12322275, 28975833.95700001, 18085784.83377726, 0.18424917752223957, 3332290.9804676543, 354.76700518364936, 191175600.00000003]]}, 'ACS': {'archivo': 'DHW_HP_Evaluacion_Escenarios_Rapa_Nui_Opcion2_actualizado(1).xlsx', 'parametros': [{'Parámetro': 'AÑO_BASE', 'Valor': 2025, 'Unidad': 'año', 'Estado declarado': 'SUPUESTO', 'Fuente declarada': 'Rapa_Nui_Mitigation_Measures_v2.xlsx', 'Nota original': 'Año base del marco.', 'Celda': 'Entradas_ACS_HP!B7'}, {'Parámetro': 'HORIZONTE_FINAL', 'Valor': 2050, 'Unidad': 'año', 'Estado declarado': 'SUPUESTO', 'Fuente declarada': 'Escenarios DHW_HP definidos hasta 2050', 'Nota original': 'Se usa 2050 para cubrir la trayectoria completa de adopción.', 'Celda': 'Entradas_ACS_HP!B8'}, {'Parámetro': 'TASA_DESCUENTO', 'Valor': 0.07, 'Unidad': 'fracción', 'Estado declarado': 'SUPUESTO COMÚN', 'Fuente declarada': 'Ministerio de Energía (2021), Estrategia Nacional de Electromovilidad, p. 18. https://www.sec.cl/sitio-web/descargar/710/ernc/34085/estrategia_nacional_de_electromovilidad_2021_0.pdf', 'Nota original': 'Tasa real transversal por comparabilidad; referencia original de EV, no tasa oficial para ACS. Sensibilidad 5,5–10%.', 'Celda': 'Entradas_ACS_HP!B9'}, {'Parámetro': 'HOGARES_2024', 'Valor': 2069, 'Unidad': 'hogares', 'Estado declarado': 'REFERENCIA CENSAL', 'Fuente declarada': 'INE, Censo 2024. https://censo2024.ine.gob.cl/', 'Nota original': 'Hogares de Rapa Nui; cotejar tabulado comunal.', 'Celda': 'Entradas_ACS_HP!B10'}, {'Parámetro': 'CRECIMIENTO_HOGARES', 'Valor': 0, 'Unidad': 'fracción/año', 'Estado declarado': 'SUPUESTO', 'Fuente declarada': 'Rapa_Nui_Mitigation_Measures_v2.xlsx', 'Nota original': 'Se mantiene en cero hasta seleccionar proyección demográfica.', 'Celda': 'Entradas_ACS_HP!B11'}, {'Parámetro': 'PRECIO_GLP', 'Valor': 2485, 'Unidad': 'CLP/kg', 'Estado declarado': 'PROVISIONAL', 'Fuente declarada': 'Valor del Excel original; pendiente de fuente local', 'Nota original': 'Precio de GLP por validar para 2025.', 'Celda': 'Entradas_ACS_HP!B12'}, {'Parámetro': 'PRECIO_ELECTRICIDAD', 'Valor': 392.29, 'Unidad': 'CLP/kWh', 'Estado declarado': 'REFERENCIA LOCAL', 'Fuente declarada': 'SASIPA, Memoria Corporativa 2025, p. 60. https://www.sasipa.cl/wp-content/uploads/memorias/memoria2025.pdf', 'Nota original': 'Tarifa residencial marginal de referencia al cierre de 2025, común a las medidas.', 'Celda': 'Entradas_ACS_HP!B13'}, {'Parámetro': 'FACTOR_EMISIÓN_GLP', 'Valor': 2.875, 'Unidad': 'kgCO₂/kg GLP', 'Estado declarado': 'APROX. NACIONAL', 'Fuente declarada': 'Inventario Nacional GEI 2024, tabla 3-7; SEA (2025), guía metodológica GEI, tabla 3. https://www.sea.gob.cl/sites/default/files/imce/archivos/2025/12/22/Guia-Met-Gases-2025.pdf', 'Nota original': 'CO₂ directo; factor común a ACS e inducción, pendiente de cotejo definitivo.', 'Celda': 'Entradas_ACS_HP!B14'}, {'Parámetro': 'TIPO_CAMBIO_USD_CLP', 'Valor': 950, 'Unidad': 'CLP/USD', 'Estado declarado': 'NO UTILIZADO', 'Fuente declarada': 'Parámetro histórico del Excel original', 'Nota original': 'Se conserva solo como referencia; CAPEX ahora directamente en CLP.', 'Celda': 'Entradas_ACS_HP!B15'}, {'Parámetro': 'HOGARES_ACS_GLP_ELEGIBLES', 'Valor': 0.783, 'Unidad': 'fracción de hogares', 'Estado declarado': 'PROXY NACIONAL', 'Fuente declarada': 'Ministerio de Energía (2019), Usos de la energía de los hogares de Chile 2018. https://www.electricas.cl/wp-content/uploads/2020/07/informe-final-usos-energia-chile-2018.pdf Tabla 29, p. 37.', 'Nota original': '78,3% nacional; no es dato medido de Rapa Nui. Estudio Centro de Energía 2015 indica predominio local del GLP.', 'Celda': 'Entradas_ACS_HP!B19'}, {'Parámetro': 'PARTICIPACIÓN_GLP_EN_ELEGIBLES', 'Valor': 1, 'Unidad': 'fracción', 'Estado declarado': 'DEFINICIÓN METODOLÓGICA', 'Fuente declarada': 'Opción 2', 'Nota original': 'No significa que 100% de Rapa Nui use GLP. Significa que 100% de los hogares seleccionados como elegibles tienen ACS base a GLP.', 'Celda': 'Entradas_ACS_HP!B20'}, {'Parámetro': 'DEMANDA_ÚTIL_ACS', 'Valor': 1436.8, 'Unidad': 'kWh térmicos/hogar/año', 'Estado declarado': 'ESTIMACIÓN', 'Fuente declarada': 'Ministerio de Energía (2019), Usos de la energía de los hogares de Chile 2018. https://www.electricas.cl/wp-content/uploads/2020/07/informe-final-usos-energia-chile-2018.pdf Consumo final calefón convencional: 1.796 kWh/año.', 'Nota original': 'Demanda útil estimada: 1.796 × 0,80. Validar consumo local.', 'Celda': 'Entradas_ACS_HP!B21'}, {'Parámetro': 'EFICIENCIA_SISTEMA_GLP_BASE', 'Valor': 0.8, 'Unidad': 'fracción', 'Estado declarado': 'SUPUESTO', 'Fuente declarada': 'Supuesto técnico del modelo original', 'Nota original': 'Eficiencia del calefón; pendiente de validación local.', 'Celda': 'Entradas_ACS_HP!B22'}, {'Parámetro': 'COP_BOMBA_CALOR', 'Valor': 3, 'Unidad': 'kWh térmico/kWh eléctrico', 'Estado declarado': 'SUPUESTO TÉCNICO', 'Fuente declarada': 'Ministerio de Energía, referencia técnica de bombas de calor aerotérmicas; rango 2,5–3,5.', 'Nota original': 'COP estacional de referencia; validar para ACS y condiciones locales.', 'Celda': 'Entradas_ACS_HP!B23'}, {'Parámetro': 'PCI_GLP', 'Valor': 12.66, 'Unidad': 'kWh/kg', 'Estado declarado': 'APROX. NACIONAL', 'Fuente declarada': 'SEA (2025), guía metodológica GEI, tabla 3. https://www.sea.gob.cl/sites/default/files/imce/archivos/2025/12/22/Guia-Met-Gases-2025.pdf', 'Nota original': 'PCI común a inducción y ACS; cotejo definitivo pendiente.', 'Celda': 'Entradas_ACS_HP!B24'}, {'Parámetro': 'CAPEX_INCREMENTAL_REFERENCIA_CLP', 'Valor': 1600000, 'Unidad': 'CLP/hogar', 'Estado declarado': 'ESTIMACIÓN', 'Fuente declarada': 'Ministerio de Energía (2019), Usos de la energía de los hogares de Chile 2018. https://www.electricas.cl/wp-content/uploads/2020/07/informe-final-usos-energia-chile-2018.pdf p. 119; SII, UF diciembre 2025. https://www.sii.cl/valores_y_fechas/uf/uf2025.htm', 'Nota original': 'Diferencia 46,2 − 5,9 = 40,3 UF, redondeada a CLP 1,6 millones. Sensibilidades propias; transporte e instalación pendientes.', 'Celda': 'Entradas_ACS_HP!B28'}, {'Parámetro': 'CAPEX_INCREMENTAL_CLP', 'Valor': 1600000, 'Unidad': 'CLP/hogar', 'Estado declarado': 'CALCULADO', 'Fuente declarada': 'Calculado desde referencia en CLP', 'Nota original': 'Vinculado a B28; sin conversión USD/CLP.', 'Celda': 'Entradas_ACS_HP!B29'}, {'Parámetro': 'VIDA_ÚTIL', 'Valor': 15, 'Unidad': 'años', 'Estado declarado': 'SUPUESTO', 'Fuente declarada': 'Supuesto del modelo original', 'Nota original': 'Vida económica; reemplazo de cohortes. Validar localmente.', 'Celda': 'Entradas_ACS_HP!B30'}, {'Parámetro': 'CAPACIDAD_ESTANQUE_REFERENCIA', 'Valor': 200, 'Unidad': 'L', 'Estado declarado': 'SUPUESTO DE DISEÑO', 'Fuente declarada': 'Decisión de modelamiento', 'Nota original': 'Bomba de calor aire-agua con estanque; calentamiento programado. No afecta balance anual; validar para perfil horario.', 'Celda': 'Entradas_ACS_HP!B38'}], 'columnas': ['Escenario', 'Año', 'Adopción', 'Hogares totales', 'Hogares elegibles ACS-GLP', 'Hogares con bomba de calor', 'Nuevas adopciones / reemplazos', 'GLP evitado [kg/año]', 'Demanda eléctrica adicional [MWh/año]', 'CO₂ directo evitado [tCO₂/año]', 'CAPEX anual [CLP]', 'Ahorro GLP [CLP/año]', 'Costo electricidad [CLP/año]', 'Costo neto preliminar [CLP/año]', 'Factor descuento', 'Costo neto descontado [CLP]', 'CO₂ acumulado [tCO₂]', 'CAPEX acumulado [CLP]'], 'filas': [['MODERADO', 2025, 0, 2069, 1620.027, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0], ['MODERADO', 2026, 0.008, 2069, 1620.027, 12.960216, 12.960216, 1838.5898843601892, 6.2070794496, 5.285945917535544, 20736345.6, 4568895.86263507, 2434975.197283584, 18602424.934648514, 0.9345794392523364, 17385443.86415749, 5.285945917535544, 20736345.6], ['MODERADO', 2027, 0.016, 2069, 1620.027, 25.920432, 12.960216, 3677.1797687203784, 12.4141588992, 10.571891835071089, 20736345.6, 9137791.72527014, 4869950.394567168, 16468504.26929703, 0.8734387282732116, 14384229.425536754, 15.857837752606633, 41472691.2], ['MODERADO', 2028, 0.024, 2069, 1620.027, 38.880648, 12.960215999999999, 5515.769653080568, 18.6212383488, 15.857837752606633, 20736345.599999998, 13706687.587905211, 7304925.591850751, 14334583.603945537, 0.8162978768908519, 11701290.162015157, 31.715675505213266, 62209036.8], ['MODERADO', 2029, 0.032, 2069, 1620.027, 51.840864, 12.960216000000003, 7354.359537440757, 24.8283177984, 21.143783670142177, 20736345.600000005, 18275583.45054028, 9739900.789134337, 12200662.938594058, 0.7628952120475252, 9307827.339659097, 52.85945917535544, 82945382.4], ['MODERADO', 2030, 0.04, 2069, 1620.027, 64.80108, 12.960215999999996, 9192.949421800946, 31.035397248, 26.42972958767772, 20736345.599999994, 22844479.31317535, 12174875.98641792, 10066742.273242563, 0.7129861794836684, 7177448.113245954, 79.28918876303317, 103681728], ['MODERADO', 2031, 0.046, 2069, 1620.027, 74.521242, 9.720162000000002, 10571.891835071088, 35.6907068352, 30.39418902582938, 15552259.200000003, 26271151.210151654, 14001107.384380609, 3282215.374228958, 0.6663422238165125, 2187078.691508471, 109.68337778886254, 119233987.2], ['MODERADO', 2032, 0.052000000000000005, 2069, 1620.027, 84.241404, 9.720162000000002, 11950.83424834123, 40.3460164224, 34.35864846398104, 15552259.200000003, 29697823.107127957, 15827338.782343294, 1681774.8752153404, 0.6227497418845911, 1047324.8694483436, 144.04202625284358, 134786246.4], ['MODERADO', 2033, 0.058, 2069, 1620.027, 93.961566, 9.720162000000002, 13329.776661611373, 45.0013260096, 38.3231079021327, 15552259.200000003, 33124495.004104264, 17653570.180305984, 81334.37620172277, 0.5820091045650384, 47337.34746352064, 182.3651341549763, 150338505.60000002], ['MODERADO', 2034, 0.064, 2069, 1620.027, 103.681728, 9.720162000000002, 14708.719074881514, 49.6566355968, 42.287567340284355, 15552259.200000003, 36551166.90108056, 19479801.578268673, -1519106.1228118837, 0.5439337425841481, -826293.0787635624, 224.65270149526066, 165890764.8], ['MODERADO', 2035, 0.07, 2069, 1620.027, 113.40189000000001, 9.720162000000002, 16087.661488151656, 54.311945184, 46.25202677843601, 15552259.200000003, 39977838.79805686, 21306032.976231363, -3119546.621825494, 0.5083492921347178, -1585819.31698624, 270.90472827369666, 181443024], ['MODERADO', 2036, 0.07600000000000001, 2069, 1620.027, 123.12205200000002, 9.720162000000016, 17466.6039014218, 58.96725477120001, 50.21648621658768, 15552259.200000025, 43404510.69503317, 23132264.374194052, -4719987.120839097, 0.47509279638758667, -2242431.88015284, 321.12121449028433, 196995283.20000002], ['MODERADO', 2037, 0.082, 2069, 1620.027, 132.842214, 9.720161999999988, 18845.546314691943, 63.622564358400005, 54.18094565473933, 15552259.19999998, 46831182.59200948, 24958495.77215674, -6320427.619852759, 0.4440119592407353, -2806345.4507300807, 375.30216014502366, 212547542.4], ['MODERADO', 2038, 0.08800000000000001, 2069, 1620.027, 142.56237600000003, 9.720162000000016, 20224.488727962085, 68.2778739456, 58.145405092891, 15552259.200000025, 50257854.488985784, 26784727.170119427, -7920868.118866332, 0.4149644478885376, -3286878.6657432867, 433.44756523791466, 228099801.60000002], ['MODERADO', 2039, 0.094, 2069, 1620.027, 152.28253800000002, 9.720161999999988, 21603.431141232224, 72.9331835328, 62.10986453104265, 15552259.19999998, 53684526.38596208, 28610958.568082113, -9521308.61787998, 0.3878172410173249, -3692527.6390606924, 495.5574297689573, 243652060.8], ['MODERADO', 2040, 0.1, 2069, 1620.027, 162.0027, 9.720161999999988, 22982.373554502366, 77.58849312, 66.07432396919431, 15552259.19999998, 57111198.28293838, 30437189.966044802, -11121749.116893597, 0.3624460196423597, -4031033.698879013, 561.6317537381516, 259204320], ['MODERADO', 2041, 0.11000000000000001, 2069, 1620.027, 178.20297000000002, 29.16048600000002, 25280.610909952604, 85.347342432, 72.68175636611375, 46656777.60000003, 62822318.11123222, 33480908.962649282, 17315368.45141709, 0.33873459779659787, 5865314.368090667, 634.3135101042653, 305861097.6], ['MODERADO', 2042, 0.12000000000000001, 2069, 1620.027, 194.40324, 29.16048599999999, 27578.84826540284, 93.106191744, 79.28918876303317, 46656777.59999999, 68533437.93952607, 36524627.95925376, 14647967.619727686, 0.3165743904641102, 4637171.420753315, 713.6026988672985, 352517875.2], ['MODERADO', 2043, 0.13, 2069, 1620.027, 210.60351, 29.160485999999963, 29877.085620853075, 100.865041056, 85.89662115995259, 46656777.59999994, 74244557.7678199, 39568346.955858245, 11980566.788038298, 0.29586391632159825, 3544617.409661482, 799.4993200272511, 399174652.79999995], ['MODERADO', 2044, 0.14, 2069, 1620.027, 226.80378000000002, 29.16048600000005, 32175.322976303312, 108.623890368, 92.50405355687202, 46656777.600000076, 79955677.59611373, 42612065.952462725, 9313165.956349075, 0.2765083330108395, 2575167.9936433835, 892.0033735841231, 445831430.40000004], ['MODERADO', 2045, 0.15000000000000002, 2069, 1620.027, 243.00405000000003, 29.16048599999999, 34473.56033175355, 116.38273968000001, 99.11148595379147, 46656777.59999999, 85666797.42440757, 45655784.949067205, 6645765.124659628, 0.2584190028138687, 1717391.9964497269, 991.1148595379145, 492488208], ['MODERADO', 2046, 0.16, 2069, 1620.027, 259.20432, 25.920431999999977, 36771.79768720378, 124.141588992, 105.71891835071088, 41472691.199999966, 91377917.2527014, 48699503.94567168, -1205722.1070297658, 0.24151308674193336, -291197.6678217465, 1096.8337778886255, 533960899.2], ['MODERADO', 2047, 0.16999999999999998, 2069, 1620.027, 275.40459, 25.920432000000005, 39070.03504265402, 131.90043830399998, 112.3263507476303, 41472691.20000001, 97089037.08099523, 51743222.94227616, -3873122.938719064, 0.22571316517937698, -874214.8376271301, 1209.1601286362559, 575433590.4], ['MODERADO', 2048, 0.18000000000000002, 2069, 1620.027, 291.60486000000003, 25.920432000000005, 41368.27239810426, 139.659287616, 118.93378314454975, 41472691.20000001, 102800156.90928908, 54786941.93888064, -6540523.770408437, 0.2109468833452121, -1379703.1048129355, 1328.0939117808057, 616906281.6], ['MODERADO', 2049, 0.19, 2069, 1620.027, 307.80513, 25.920432000000062, 43666.5097535545, 147.418136928, 125.54121554146919, 41472691.2000001, 108511276.73758294, 57830660.93548512, -9207924.60209772, 0.19714661994879637, -1815311.2120469313, 1453.635127322275, 658378972.8000001], ['MODERADO', 2050, 0.2, 2069, 1620.027, 324.0054, 25.92043199999995, 45964.74710900473, 155.17698624, 132.14864793838862, 41472691.19999992, 114222396.56587677, 60874379.932089604, -11875325.433787242, 0.18424917752223957, -2188018.943984232, 1585.7837752606636, 699851664]]}, 'control_resumen': {'archivo': 'Resumen_General_Medidas_Mitigacion_Rapa_Nui_V2(1).xlsx', 'columnas': ['Medida', 'Unidad adopción', 'Escenario', 'Adopción 2050', 'Stock adoptado 2050', 'CO₂ directo evitado acumulado [tCO₂]', 'Combustible evitado acumulado', 'Unidad combustible', 'Cambio demanda eléctrica acumulada [MWh]', 'CAPEX total [CLP]', 'O&M acumulado [CLP]', 'VAN costo neto [CLP]', 'Costo abatimiento directo [CLP/tCO₂]', 'CAPEX por adopción [CLP]'], 'filas': [['Electromovilidad EV_CAR', 'vehículo', 'MODERADO', 0.4, 951.5482830725882, 8019.879595556735, 3572329.4412279446, 'L', 10241.657794466946, 12204368797.946115, 0, 4395414617.429323, 548064.9135760743, 8209000], ['Cocción por inducción', 'hogar', 'MODERADO', 0.3, 521.388, 354.76700518364936, 123397.2191943128, 'kg', 867.8937750000002, 191175600.00000003, 0, 84470671.70204753, 238101.82589646487, 250000], ['Bomba de calor ACS', 'hogar', 'MODERADO', 0.2, 324.0054, 1585.7837752606636, 551576.9653080568, 'kg', 1862.1238348799998, 699851664, 0, 56557867.50502467, 35665.56070718277, 1600000]]}}


def B():
    measure_sheets={}; summaries=[]; params=[]; m={}
    control=MEDIDAS_DATOS['control_resumen']
    ref=pd.DataFrame(control['filas'],columns=control['columnas'])
    for k in ('EV','IND','ACS'):
        snap=MEDIDAS_DATOS[k]; path=snap['archivo']
        inp=pd.DataFrame(snap['parametros']); inp.insert(0,'Medida',k); inp['Archivo de origen']=path
        params.append(inp)
        rate=inp.loc[inp['Parámetro'].eq('TASA_DESCUENTO'),'Valor']
        require(len(rate)==1 and close(float(rate.iloc[0]),.07,1e-12),f'Tasa no es 7 %: {k}')
        d=pd.DataFrame(snap['filas'],columns=snap['columnas']).sort_values('Año')
        require(list(d.Año)==list(range(2025,2051)) and d.Escenario.eq('MODERADO').all(),f'Horizonte o trayectoria incorrecta: {k}')
        expected={'EV':[0,.1,.25,.4],'IND':[0,.05,.15,.3],'ACS':[0,.04,.1,.2]}[k]
        require(close(d.set_index('Año').loc[YEARS,'Adopción'],expected,1e-10),f'Adopción distinta V4: {k}')
        factor=next(c for c in d if c.lower().startswith('factor'))
        require(close(d[factor],1/(1+.07)**(d.Año-2025),1e-9),'Factor descuento incorrecto')
        require(close(d['Costo neto descontado [CLP]'],d['Costo neto preliminar [CLP/año]']*d[factor],.02),'Costo descontado no coincide')
        dem=next(c for c in d if c.startswith('Demanda eléctrica')); co2='CO₂ directo evitado [tCO₂/año]'
        stock={'EV':'Parque objetivo de vehículos eléctricos','IND':'Hogares con inducción','ACS':'Hogares con bomba de calor'}[k]
        price=inp.loc[inp['Parámetro'].eq('PRECIO_ELECTRICIDAD'),'Valor'].item()
        elec=next(c for c in d if c.lower().startswith('costo de electricidad') or c.lower().startswith('costo electricidad'))
        require(close(d[elec],d[dem]*1000*price,.02),f'Tarifa distinta de los flujos anuales: {k}')
        m[k]=d.set_index('Año')[dem]
        v=d.iloc[-1]; total_co2=d[co2].sum(); vpn=d['Costo neto descontado [CLP]'].sum()
        refrow=ref.iloc[('EV','IND','ACS').index(k)]
        for actual,expected_value in [(total_co2,refrow['CO₂ directo evitado acumulado [tCO₂]']),(d[dem].sum(),refrow['Cambio demanda eléctrica acumulada [MWh]']),(vpn,refrow['VAN costo neto [CLP]'])]:
            require(close(actual,expected_value,.02),f'Resumen no coincide con planilla individual: {k}')
        cap_key='CAPEX_TOTAL_POR_ADOPCIÓN' if k=='EV' else 'CAPEX_INCREMENTAL_CLP'
        cap=inp.loc[inp['Parámetro'].eq(cap_key),'Valor'].item()
        life=inp.loc[inp['Parámetro'].eq('VIDA_ÚTIL'),'Valor'].item()
        summaries.append({'Medida':k,'Adopción 2050':v.Adopción,'Stock 2050':v[stock],'CAPEX incremental por adopción [CLP]':cap,'Vida útil [años]':life,'Tarifa eléctrica [CLP/kWh]':price,'Demanda 2050 [MWh/año]':v[dem],'CO2 directo evitado 2050 [tCO2/año]':v[co2],'Demanda acumulada 2025-2050 [MWh]':d[dem].sum(),'CO2 directo evitado acumulado [tCO2]':total_co2,'Costo neto preliminar 2050 [CLP/año]':v['Costo neto preliminar [CLP/año]'],'VPN costo neto privado [CLP 2025]':vpn,'Costo abatimiento directo [CLP/tCO2]':vpn/total_co2,'Tasa descuento':.07,'Fuente':path+' / Cálculo_Anual'})
        d.insert(0,'Medida',k);d['Tasa descuento']=.07;d['Fuente']=path+' / Cálculo_Anual';measure_sheets[k]=d
        record('Indicadores_'+k,path,'Instantánea de valores anuales MODERADO; no depende del formato Excel. Costos privados y emisiones directas.')
    for y in YEARS:
        demand0=row('BAU_00',year=y).demand_mwh; total=0
        for k,serie in m.items():
            extra=serie.loc[y]
            require(close(extra,row(k+'_00',year=y).demand_mwh-demand0,.01),f'Demanda medida distinta V4: {k} {y}')
            total+=extra
        require(close(total,row('ALL_00',year=y).demand_mwh-demand0,.01),f'Demanda conjunta distinta V4: {y}')
    base=pd.DataFrame({'Año':YEARS})
    for k in ('EV','IND','ACS'): base[k+' [MWh/año]']=m[k].loc[YEARS].to_numpy()
    base['ALL [MWh/año]']=base.iloc[:,1:].sum(axis=1)
    files='; '.join(MEDIDAS_DATOS[k]['archivo'] for k in ('EV','IND','ACS'))
    add_table('Tabla_B_1',base,files+'; resultados_principales.csv','Datos MODERADO extraídos de Cálculo_Anual; diferencias de demanda contrastadas con V4.')
    param_table=pd.concat(params,ignore_index=True)
    add_table('Tabla_B_2',param_table,files,'Parámetros unitarios técnicos y económicos extraídos de las hojas Entradas; unidades, estado y celda originales. No son los costos de generación y almacenamiento de A.2.')
    measure_sheets={'Resumen':pd.DataFrame(summaries),'Parámetros':param_table,**measure_sheets}
    workbook(OUT/'Indicadores_medidas_mitigacion.xlsx',measure_sheets)
    for k,d in measure_sheets.items(): d.to_csv(OUT/f'Indicadores_medidas_{k}.csv',index=False,encoding='utf-8-sig')
    record('Indicadores_medidas_mitigacion.xlsx',files+'; control: '+control['archivo'],'Tasa 7 % verificada; VPN y demanda/emisiones acumuladas contrastados con el resumen. No sustituye costos sistémicos. Datos de las medidas integrados en el script; el formato de origen no se copia.')
    note('B.2','O&M: EV registra ahorro incremental de O&M igual a cero (supuesto); IND y ACS no desglosan O&M específico. No confundir falta de desglose con costo nulo. Los costos privados se mantienen en CLP; A.2 permanece en USD.')


def C1():
    p=row('BAU_00',year=2025); z=data()[3]; z=z[(z.scenario=='BAU_00')&(z.etapa=='principal')&(z.year==2025)].iloc[0]
    f=folder('BAU_00'); links=read_csv(f/'rapa_nui_links_by_year.csv'); eff=links.loc[links.year.eq(2025),'efficiency'].iloc[0]
    try:
        general,src=input_file('general.csv'); vals=dict(zip(general.parameter,general.value)); refs={k:float(vals[k]) for k in ['annual_external_demand_mwh','reported_generation_mwh','reported_internal_consumption_mwh','network_loss_fraction'] if k in vals}
    except FileNotFoundError:
        refs={};src='input_rapa_nui_v3/general.csv (no localizado)';note('C.1','Antecedentes SASIPA en general.csv no disponibles aquí. Comparación externa queda pendiente si falta en repositorio.')
    def ref(k):return refs.get(k,np.nan)
    reported_demand=ref('annual_external_demand_mwh')+ref('reported_internal_consumption_mwh'); gen=z.diesel_mwh+z.solar_mwh+z.rooftop_pv_mwh
    rows=[]
    def a(metric,model,reference,unit,comment): rows.append({'Indicador':metric,'Modelo':model,'Referencia de entrada SASIPA':reference,'Diferencia modelo-referencia':model-reference if pd.notna(reference) else np.nan,'Unidad':unit,'Observación':comment})
    a('Demanda anual total',p.demand_mwh,reported_demand,'MWh','Demanda facturada + consumo interno; insumo de calibración.')
    a('Generación primaria',gen,ref('reported_generation_mwh'),'MWh','Diésel + FV; no incluye descarga BESS.')
    a('Pérdidas equivalentes',gen-p.demand_mwh,ref('reported_generation_mwh')-reported_demand,'MWh','Diferencia energética en 2025, sin BESS ni ENS.')
    a('Fracción de pérdidas',1-eff,ref('network_loss_fraction'),'p.u.','Parámetro de calibración, no validación independiente.')
    a('Demanda máxima',p.peak_mw,np.nan,'MW','Perfil sintético; máximo real no aportado aquí.')
    for label,value,unit in [('Capacidad diésel',p.diesel_mw,'MW'),('Capacidad FV',p.pv_mw,'MW'),('Generación diésel',z.diesel_mwh,'MWh'),('Generación FV',z.solar_mwh+z.rooftop_pv_mwh,'MWh'),('Emisiones eléctricas',p.co2_tons,'tCO2'),('ENS',p.ens_mwh,'MWh'),('Función objetivo',p.objective_usd_year,'USD/año')]: a(label,value,np.nan,unit,'Resultado V4; contraste independiente no disponible.')
    add_table('Tabla_C_1',pd.DataFrame(rows),str(f)+'; '+src,'Contraste con antecedentes de entrada, no validación independiente con medición horaria.')


def C2():
    p,t,c,z,b,mo,a=data(); rows=[]
    for _,r in a.iterrows():
        s,e=r.scenario,r.etapa; q=row(s,e); item=r.to_dict()
        item['estado_optimizacion']=q.status; item['co2_tons']=q.co2_tons;item['co2_cap_tons']=q.co2_cap_tons
        item['exceso_co2_tons']=max(0,q.co2_tons-q.co2_cap_tons) if pd.notna(q.co2_cap_tons) else np.nan
        item['ens_exceso_mwh']=max(0,q.ens_mwh) if e!='diagnostico' else max(0,q.ens_mwh-row(s,'min_ens').ens_mwh)
        item['comprobacion_ens']='mínimo diagnóstico' if e=='diagnostico' else 'ENS cero'
        item['fv_exceso_despacho_mw']=np.nan;item['fv_exceso_disponibilidad_pu']=np.nan
        try:
            d,raw,gen,st=full_hourly(s,e); pot=raw['fv_potencial_mw']; fv=raw['fv_mw']; require(set(pot)==set(fv),'Activos FV no coinciden')
            item['fv_exceso_despacho_mw']=max(0,float((fv-pot).max().max()))
            cap=gen.loc[pot.columns,'p_nom_opt']; require((pot.loc[:,cap<=1e-9].abs()<=1e-6).all().all(),'Potencial con capacidad cero')
            avail=pot.loc[:,cap>1e-9].div(cap[cap>1e-9],axis=1)
            item['fv_exceso_disponibilidad_pu']=max(0,float(avail.max().max()-1)) if len(avail.columns) else 0
            item['balance_agregado_max_mw']=float((d.diesel_mw+d.fv_mw+d.descarga_bess_mw+d.ens_mw-d.demanda_mw-d.carga_bess_mw-d.perdidas_red_mw).abs().max())
            item['comprobacion_fv']='CSV horarios originales'
        except (FileNotFoundError,ValueError,KeyError) as exc:
            item['comprobacion_fv']='No comprobada: '+str(exc);note('C.2',f'{s} {e}: {exc}')
        checks=[r.balance_nodal_max_mw<=1e-5,r.soc_error_max_mwh<=1e-5,r.soc_exceso_max_mwh<=1e-5,r.potencia_exceso_max_mw<=1e-5,r.carga_descarga_simultanea_horas_activo==0,r.flujo_bidireccional_simultaneo_horas==0,item['ens_exceso_mwh']<=1.1e-4,q.status=='optimal',pd.isna(item['exceso_co2_tons']) or item['exceso_co2_tons']<=.01]
        fv_ok=pd.notna(item['fv_exceso_despacho_mw']) and pd.notna(item['fv_exceso_disponibilidad_pu'])
        item['resultado_control']='Revisar' if not all(checks) else ('Cumple' if fv_ok and item['fv_exceso_despacho_mw']<=1e-5 and item['fv_exceso_disponibilidad_pu']<=1e-7 else 'FV pendiente / revisar')
        if item['resultado_control']!='Cumple': note('C.2',f'{s} {e}: {item["resultado_control"]}')
        item['fuente']='auditoria_horaria_2050.csv; resultados_todas_etapas.csv; '+str(hfolder(s,e));rows.append(item)
    add_table('Tabla_C_2',pd.DataFrame(rows),'auditoria_horaria_2050.csv + resultados_todas_etapas.csv + CSV horarios','21 soluciones económicas 2050; comprobaciones internas, no validación empírica. Excesos positivos = desviación; cap vacío = sin restricción. ENS positiva permitida solo diagnóstico.')
    q=t[['scenario','year','etapa','status','co2_tons','co2_cap_tons','ens_mwh','ens_min_mwh','co2_min_tons','error_balance_max_mw','archivo_origen']].copy()
    q['exceso_co2_tons']=(q.co2_tons-q.co2_cap_tons).clip(lower=0)
    add_table('C_2_estados_optimizacion',q,'resultados_todas_etapas.csv','60 problemas principales y 24 etapas complementarias; infactibles no son soluciones con indicadores cero.')


def main_year(y):
    p,t,c,z,b,mo,a=data(); q=p[p.year.eq(y)].copy(); d=q.merge(z[z.etapa.eq('principal') & z.year.eq(y)][['scenario','etapa','year','solar_mwh','solar_mw','rooftop_pv_mwh','rooftop_pv_mw']],on=['scenario','etapa','year'],validate='one_to_one')
    cols=['scenario','year','status','demand_mwh','peak_mw','diesel_mw','solar_mw','rooftop_pv_mw','bess_mw','bess_mwh','diesel_mwh','solar_mwh','rooftop_pv_mwh','co2_tons','reduction_pct','co2_cap_tons','ens_mwh','objective_usd_year','archivo_origen']
    d=d[cols];d['objective_musd_year']=d.objective_usd_year/1e6
    add_table('Tabla_D_'+('1' if y==2030 else '2'),d,'resultados_principales.csv; generacion_por_tecnologia.csv','15 escenarios; meta ambiental solo en 2050, por ello trayectorias repetidas por familia. Generación primaria excluye BESS.')


def D3():
    p,t,c,z,b,mo,a=data(); q=p[(p.year==2050)&p.status.eq('optimal')]; d=q.merge(a[a.etapa.eq('principal')],on=['scenario','etapa'],suffixes=('','_audit'),validate='one_to_one')
    require(len(d)==9,'Se esperaban 9 soluciones principales factibles 2050')
    d=d[['scenario','demand_mwh','peak_mw','diesel_mwh','pv_mw','bess_mw','bess_mwh','fv_potencial_mwh','fv_despachada_mwh','vertimiento_mwh','renovable_pct','perdidas_red_mwh','perdidas_bess_mwh','bess_carga_mwh','bess_descarga_mwh','bess_carga_max_mw','bess_descarga_max_mw','bess_soc_max_mwh','ens_mwh','archivo_origen']].copy()
    d['vertimiento_pct']=100*d.vertimiento_mwh/d.fv_potencial_mwh; d['ciclos_equivalentes_descarga']=d.bess_descarga_mwh/d.bess_mwh
    add_table('Tabla_D_3',d,'resultados_principales.csv; auditoria_horaria_2050.csv','Solo factibles 2050; renovable_pct = FV despachada / generación primaria; ciclos equivalentes = descarga anual / capacidad energética instalada.')


def D4():
    p,t,c,z,b,mo,a=data(); q=t[(t.year==2050)&t.etapa.eq('diagnostico')].copy(); au=a[a.etapa.eq('diagnostico')]
    q=q.merge(au[['scenario','etapa','horas_ens','ens_max_mw']],on=['scenario','etapa'],validate='one_to_one'); q=q.merge(z[['scenario','etapa','year','solar_mw','rooftop_pv_mw']],on=['scenario','etapa','year'],validate='one_to_one')
    q['ens_min_mwh']=q.scenario.map(t[t.etapa.eq('min_ens')].set_index('scenario').ens_mwh)
    require(len(q)==6 and close(q.ens_mwh,q.ens_min_mwh,1.1e-4),'Diagnostico no conserva minimo ENS')
    require((q.co2_tons<=q.co2_cap_tons+.01).all(),'Diagnostico no conserva restriccion ambiental')
    cols=['scenario','year','status','co2_cap_tons','co2_tons','demand_mwh','ens_min_mwh','ens_mwh','horas_ens','ens_max_mw','supplied_pct','diesel_mw','solar_mw','rooftop_pv_mw','bess_mw','bess_mwh','result_folder']
    add_table('Tabla_D_4',q[cols],'resultados_todas_etapas.csv; auditoria_horaria_2050.csv; generacion_por_tecnologia.csv','Incluye ALL_50 y cinco metas 100 %. Despacho diagnóstico de costo mínimo que conserva ENS mínima y cap original. No se incluyen objetivos monetarios con ENS.')



@lru_cache(None)
def recurso_fv_comun():
    """Horas equivalentes por activo, verificadas contra dos exportaciones V4.
    No genera ni reconstruye despacho de sensibilidades.
    """
    perfiles=[]
    for escenario in ('BAU_00','ALL_00'):
        meta_fv=meta(escenario,'principal','generadores.csv')
        meta_fv=meta_fv[meta_fv.carrier.isin(['solar','rooftop_pv'])]
        potencia=hourly(escenario,'principal','fv_potencial_horaria.csv')
        require(set(potencia.columns)==set(meta_fv.index) and (meta_fv.p_nom_opt>0).all(), 'Activos FV V4 incompletos')
        pu=potencia.div(meta_fv.p_nom_opt,axis=1).sort_index(axis=1)
        require(pu.min().min()>=-1e-9 and pu.max().max()<=1+1e-9,'Perfil efectivo FV V4 invalido')
        raw=read_csv(folder(escenario)/'solar_cf_2050.csv')
        idx=pd.DatetimeIndex(pd.to_datetime(raw.pop('snapshot')),name='snapshot')
        g.validar_indice(idx,2050,escenario+' solar_cf_2050.csv')
        for activo,rr in meta_fv.iterrows():
            require(close(pu[activo],raw[rr.bus.removeprefix('elec_')],1e-8),f'Perfil efectivo distinto del recurso V4: {activo}')
        require(close(potencia.sum().sum(),data()[6].loc[(data()[6].scenario==escenario)&data()[6].etapa.eq('principal'),'fv_potencial_mwh'].item(),.01),'Potencial V4 no coincide con auditoría')
        perfiles.append(pu)
    require(perfiles[0].columns.equals(perfiles[1].columns) and close(perfiles[0],perfiles[1],1e-8),'Recurso BAU y ALL V4 distinto')
    return perfiles[0].sum()


def potencial_sensibilidad_comun(rel,cap,r):
    """Postproceso anual condicional, a partir de recurso común y cap exportada.
    Los códigos originales usan config_vicente, data/rapa_nui_2025.nc,
    atlite_technology, año meteorológico 2025 y Pacific/Easter.
    El recurso exacto histórico de sensibilidad no quedó exportado.
    """
    base,base_src=input_file('generators_capacity.csv')
    caso=rel.parent/f'generators_capacity_FV{r.fv_max_mw:g}.csv'
    sens=read_csv(caso)
    def pv_inputs(d):
        q=d[d.technology.isin(['solar','rooftop_pv']) & d.enabled.astype(str).str.lower().isin(['true','1','yes','y'])].copy()
        require(q.asset_id.is_unique,'Activos de entrada FV duplicados')
        return q.set_index('asset_id').sort_index()
    base=pv_inputs(base); sens=pv_inputs(sens)
    require(base.index.equals(sens.index),'Activos FV de entrada cambiaron')
    try:
        pd.testing.assert_frame_equal(base.drop(columns='installed_capacity'),sens.drop(columns='installed_capacity'),check_dtype=False)
    except AssertionError as exc:
        raise ValueError('Parámetros FV cambiaron entre configuración base y sensibilidad') from exc
    objetivo='solar_mataveri_candidate_2050'
    require(close(base.drop(index=objetivo).installed_capacity,sens.drop(index=objetivo).installed_capacity,1e-8),'Se modificaron cotas FV distintas de la candidata 2050')
    require(close(sens.installed_capacity.sum(),r.fv_max_mw,1e-6),'Cota FV de entrada no coincide con resumen')
    h=recurso_fv_comun()
    require(cap.name.is_unique and set(cap.name)==set(h.index)==set(sens.index),'Activos FV exportados incompatibles con V4')
    c=cap.set_index('name').reindex(h.index)
    require((c.bus==('elec_'+sens.zone.reindex(h.index))).all() and (c.carrier==sens.technology.reindex(h.index)).all(),'Nodos o tecnologías distintos')
    require((c.p_nom_opt_mw>=-1e-6).all() and (c.p_nom_opt_mw<=sens.installed_capacity.reindex(h.index)+1e-5).all(),'Capacidades FV exportadas fuera de cotas')
    return c.p_nom_opt_mw*h, f'{caso}; {base_src}; V4 BAU_00 y ALL_00: fv_potencial_horaria.csv, generadores.csv, solar_cf_2050.csv'


def D5():
    p,t,c,z,b,mo,a=data(); f=g.frontera_unica(t[(t.year==2050)&t.etapa.eq('frontera')]); rows=[]
    for _,r in f.iterrows():
        s=r.scenario; gen=z[(z.scenario==s)&(z.year==2050)&z.etapa.eq('frontera')].iloc[0]; au=a[(a.scenario==s)&a.etapa.eq('frontera')].iloc[0]
        rows.append(dict(familia=r.familia,scenario=s,origen='Frontera V4',fv_max_mw=r.pv_mw,pv_mw=r.pv_mw,diesel_mw=r.diesel_mw,bess_mw=r.bess_mw,bess_mwh=r.bess_mwh,diesel_mwh=gen.diesel_mwh,solar_mwh=gen.solar_mwh,rooftop_pv_mwh=gen.rooftop_pv_mwh,fv_potencial_mwh=au.fv_potencial_mwh,vertimiento_mwh=au.vertimiento_mwh,co2_min_tons=r.co2_min_tons,co2_tons=r.co2_tons,reduction_max_pct=r.reduction_max_pct,ens_mwh=r.ens_mwh,objective_usd_year=r.objective_usd_year,fuente=r.result_folder,detalle='Minimización económica en frontera de CO2 con tolerancia 0,01 t. ALL_50 y ALL_100 equivalentes.'))
    try: sens=g.load_sensitivity_tables()
    except (FileNotFoundError,ValueError) as exc: note('D.5',str(exc));sens={}
    for fam,d in sens.items():
        for _,r in d.iterrows():
            rel=local_rel(r.result_folder,'output_sensibilidad_fv'); detail='Sensibilidad complementaria: diésel continuo en su formulación original; sin expansión efectiva (4,088 MW).'
            entry={k:r[k] for k in ['scenario','fv_max_mw','pv_mw','diesel_mw','bess_mw','bess_mwh','diesel_mwh','co2_min_tons','co2_tons','reduction_max_pct','ens_mwh','objective_usd_year']}
            entry.update(familia=fam,origen='Sensibilidad FV',fuente=str(rel),detalle=detail,solar_mwh=np.nan,rooftop_pv_mwh=np.nan,fv_potencial_mwh=np.nan,vertimiento_mwh=np.nan)
            try:
                gen=read_csv(rel/'rapa_nui_dispatch_by_year.csv'); gen=gen[gen.year.eq(2050)]; cap=read_csv(rel/'rapa_nui_capacity_by_year.csv'); cap=cap[(cap.year.eq(2050))&cap.carrier.isin(['solar','rooftop_pv'])]
                require(close(gen.loc[gen.carrier.eq('diesel'),'energy_mwh'].sum(),r.diesel_mwh,.01),'Despacho sensibilidad no coincide con resumen')
                require(close(cap.p_nom_opt_mw.sum(),r.pv_mw,1e-5),'Capacidad sensibilidad no coincide')
                for tech in ['solar','rooftop_pv']: entry[tech+'_mwh']=gen.loc[gen.carrier.eq(tech),'energy_mwh'].sum()
                # Conservar las cifras de despacho observadas aun si falta el recurso.
                require(cap.name.is_unique and gen[gen.carrier.isin(['solar','rooftop_pv'])].name.is_unique,'Activos FV duplicados')
                desp=gen[gen.carrier.isin(['solar','rooftop_pv'])].set_index('name').energy_mwh
                require(set(desp.index)==set(cap.name) and np.isfinite(desp).all() and (desp>=-1e-6).all(),'Despacho FV por activo incompleto')
                try:
                    cf=read_csv(rel/'solar_cf_2050.csv')
                except FileNotFoundError:
                    pot,src=potencial_sensibilidad_comun(rel,cap,r)
                    entry['metodo_potencial']='Derivado con recurso común V4; no exportado de sensibilidad'
                    entry['fuente_potencial']=src
                    entry['detalle']+=' Potencial anual derivado condicionalmente del recurso común V4; no se conserva CF original de sensibilidad.'
                else:
                    idx=pd.DatetimeIndex(pd.to_datetime(cf.pop('snapshot')),name='snapshot'); g.validar_indice(idx,2050,rel/'solar_cf_2050.csv')
                    require(np.isfinite(cf).all().all() and cf.min().min()>=-1e-9 and cf.max().max()<=1+1e-9,'Disponibilidad FV inválida')
                    # Contrastar recurso nativo con el efectivo V4 y los parámetros de entrada.
                    pot,src=potencial_sensibilidad_comun(rel,cap,r)
                    direct=pd.Series({rr['name']:rr.p_nom_opt_mw*cf[rr.bus.removeprefix('elec_')].sum() for _,rr in cap.iterrows()})
                    require(close(pot,direct.reindex(pot.index),.01),'Potencial nativo no coincide con recurso común')
                    pot=direct
                    entry['metodo_potencial']='Calculado con recurso nativo de sensibilidad'
                    entry['fuente_potencial']=str(rel/'solar_cf_2050.csv')+'; '+str(rel/'rapa_nui_capacity_by_year.csv')
                require((desp.reindex(pot.index)<=pot+.01).all(),'Despacho FV anual superior al potencial por activo')
                potential=float(pot.sum()); curtailed=potential-entry['solar_mwh']-entry['rooftop_pv_mwh'];require(curtailed>=-.01,'Vertimiento negativo')
                entry['fv_potencial_mwh']=potential;entry['vertimiento_mwh']=max(0,curtailed)
                print(f"D.5 {fam} {r.fv_max_mw:g} MW: FV potencial={potential:.3f} MWh, vertimiento={max(0,curtailed):.3f} MWh; {entry['metodo_potencial']}")
            except (FileNotFoundError,KeyError,ValueError,AssertionError) as exc:
                note('D.5',f'{fam} {r.fv_max_mw:g} MW: detalle FV no disponible completo: {exc}');entry['detalle']+=' Campos faltantes = no disponible; localizar exportaciones nativas y CSV de capacidad de sensibilidad.'
                entry['metodo_potencial']='No disponible'; entry['fuente_potencial']=''
            rows.append(entry)
    d=pd.DataFrame(rows);d.loc[d.origen.eq('Frontera V4'),'metodo_potencial']='Auditoría horaria V4';d.loc[d.origen.eq('Frontera V4'),'fuente_potencial']='auditoria_horaria_2050.csv';d['objective_musd_year']=d.objective_usd_year/1e6;require(close(d.ens_mwh,0),'ENS positiva en frontera')
    add_table('Tabla_D_5',d,'resultados_todas_etapas.csv; generacion_por_tecnologia.csv; auditoria_horaria_2050.csv; sensibilidades y exportaciones nativas','Frontera de referencia y sensibilidades; ENS=0, objetivo anual sin penalización. Potencial anual de sensibilidad calculado con CF original si existe o recurso efectivo común de V4, condicionado a coincidencia de parámetros FV y cotas. El recurso histórico de sensibilidad no fue exportado: los valores derivados no son una verificación independiente. No se reconstruye despacho horario. Comparación complementaria con distinta formulación modular.')


def Dfig():
    p,t,c,z,b,mo,a=data(); q=b[b.etapa.eq('principal')].copy(); q=q.merge(p[(p.year==2050)&p.status.eq('optimal')][['scenario','bess_mwh']],on='scenario',validate='many_to_one')
    order=[f'{f}_{k}' for f in FAMS for k in ['00','50'] if (f,k)!=('ALL','50')]
    require(set(q.scenario)==set(order),'Escenarios BESS incorrectos')
    require(close(q.groupby('scenario').energia_mwh.sum().reindex(order),p.set_index(['scenario','year']).loc[[(s,2050) for s in order],'bess_mwh'].to_numpy(),1e-4),'BESS no coincide con totales')
    q['duracion']=q.activo.str.extract(r'bess_(\d+h)_')[0]; q.loc[q.activo.eq('bess_mataveri_committed'),'duracion']='Comprometido';require(q.duracion.notna().all(),'Duración desconocida')
    durations=['2h','4h','6h','8h','Comprometido']; palette=['#9DB8CC','#527DA0','#294E70','#795B77','#A36724'];fig,axs=plt.subplots(2,1,figsize=(g.ANCHO_CM/2.54,17/2.54),layout='constrained',sharex=True)
    for ax,node,panel in zip(axs,['elec_mataveri','elec_hanga_roa'],['(a) Mataveri','(b) Hanga Roa']):
        d=q[q.nodo.eq(node)].pivot_table(index='scenario',columns='duracion',values='energia_mwh',aggfunc='sum').reindex(index=order,columns=durations).fillna(0)
        x=np.arange(len(order)); bottom=np.zeros(len(order))
        for lab,col in zip(durations,palette):
            ax.bar(x,d[lab],bottom=bottom,label=lab.replace('h',' h') if lab!='Comprometido' else lab,color=col,edgecolor='white',width=.75);bottom+=d[lab].to_numpy()
        ax.set_title(panel,loc='left',fontweight='bold');ax.set_ylabel('Capacidad BESS [MWh]');axstyle(ax,0);ax.set_ylim(0,max(1,bottom.max()*1.17));
        for xx,val in zip(x,bottom):
            if val>0: ax.annotate(g.etiqueta_numero(val,1),(xx,val),xytext=(0,3),textcoords='offset points',ha='center',fontsize=9)
    axs[0].legend(ncol=3,loc='upper left',frameon=False,fontsize=10)
    axs[1].set_xticks(np.arange(len(order)),order,rotation=35,ha='right');axs[1].set_xlabel('Escenario principal factible')
    fig.suptitle('Capacidad energética BESS por nodo y duración (2050)',fontsize=12,fontweight='bold')
    savefig(fig,'Figura_D_1_BESS_nodo_duracion',q,'bess_por_activo_2050.csv; resultados_principales.csv','9 soluciones principales factibles. ALL_50 excluido por infactibilidad. Comprometido: 3 MW / 2 MWh; se distingue de candidatos de 2 h.')


def week_select(d,months):
    mask=d.index.month.isin(months); seasonal=d.loc[mask,'demanda_mw']; target=seasonal.mean(); candidates=[]
    for ts in d.index[(d.index.dayofweek==0)&(d.index.hour==0)]:
        end=ts+pd.Timedelta(hours=167); w=d.loc[ts:end]
        if len(w)==168 and w.index.month.isin(months).all(): candidates.append((abs(w.demanda_mw.mean()-target),ts))
    require(bool(candidates),'No hay semanas completas en estación'); error,start=min(candidates)
    return start,target,error


def E_dispatch(season,months,number):
    cases=['BAU_00','EV_50']; series={s:full_hourly(s)[0] for s in cases}; start,target,error=week_select(series['BAU_00'],months);end=start+pd.Timedelta(hours=167)
    print(f'{season}: {start:%d/%m/%Y}–{end:%d/%m/%Y}, media estacional {target:.6f} MW; diferencia {error:.6f} MW')
    fig,axs=plt.subplots(2,1,figsize=(g.ANCHO_CM/2.54,17.5/2.54),sharex=True,layout='constrained');out=[];common_max=max(series[s].loc[start:end,['diesel_mw','fv_mw','descarga_bess_mw','demanda_mw']].max().max() for s in cases);common_min=-max(series[s].loc[start:end,'carga_bess_mw'].max() for s in cases)
    for ax,s,lab in zip(axs,cases,['(a)','(b)']):
        w=series[s].loc[start:end].copy();require(len(w)==168 and w.index.equals(series['BAU_00'].loc[start:end].index),'Fechas distintas')
        # Líneas, no apilar demanda como generación; carga con signo negativo solo para visualizar.
        ax.plot(w.index,w.demanda_mw,color='#222222',lw=1.45,label='Demanda')
        ax.plot(w.index,w.diesel_mw,color=COLORS['Diesel'],ls='--',label='Diésel')
        ax.plot(w.index,w.fv_mw,color=COLORS['FV centralizada'],label='FV total')
        ax.plot(w.index,w.descarga_bess_mw,color=COLORS['Hanga Roa'],label='Descarga BESS')
        ax.plot(w.index,-w.carga_bess_mw,color=COLORS['Mataveri'],label='Carga BESS (−)')
        ax.axhline(0,color='#555555',lw=.65);ax.set_ylim(common_min*1.13,common_max*1.13);axstyle(ax,0);ax.set_ylabel('Potencia [MW]');ax.set_title(f'{lab} {s}',loc='left',fontweight='bold');w.insert(0,'scenario',s);out.append(w.reset_index())
    axs[0].legend(ncol=3,fontsize=10,loc='lower left',bbox_to_anchor=(0,1.12),borderaxespad=0)
    axs[1].xaxis.set_major_locator(mdates.DayLocator());axs[1].xaxis.set_major_formatter(mdates.DateFormatter('%d/%m'));axs[1].set_xlabel('Fecha local de Rapa Nui (2050)')
    fig.suptitle(f'Despacho horario de {season} ({start:%d/%m}–{end:%d/%m})',fontweight='bold',fontsize=12)
    savefig(fig,f'Figura_E_{number}_despacho_{season}',pd.concat(out,ignore_index=True),'; '.join(str(hfolder(s)) for s in cases),f'Semana lunes–domingo de 168 h, íntegramente en {months}; menor diferencia absoluta entre demanda media semanal BAU_00 y media estacional BAU_00 ({target:.9f} MW; diferencia {error:.9f} MW); empate: fecha más temprana. Mismo intervalo para EV_50. Carga graficada negativa, CSV positivo; demanda no equivale a generación por pérdidas y carga BESS.')


def E3():
    specs=[('BAU_00','principal','BAU_00',COLORS['BAU']),('BAU_100','frontera','Frontera BAU',COLORS['EV'])];fig,axs=plt.subplots(2,1,figsize=(g.ANCHO_CM/2.54,16/2.54),sharex=True,layout='constrained');out=[]
    for s,e,lab,color in specs:
        d=full_hourly(s,e)[0];r=row(s,e);require(r.ens_mwh<=TOL,'ENS positiva en SOC');axs[0].plot(d.index,d.soc_mwh,label=lab,color=color,lw=.85);axs[1].plot(d.index,d.soc_pct,label=lab,color=color,lw=.85);x=d[['soc_mwh','soc_pct']].copy();x.insert(0,'scenario',s);x['etapa']=e;x['capacidad_mwh']=r.bess_mwh;out.append(x.reset_index())
    for ax,title,ylab in zip(axs,['(a) Energía almacenada','(b) Estado de carga relativo'],['Energía almacenada [MWh]','SOC agregado [%]']):
        ax.set_title(title,loc='left',fontweight='bold');ax.set_ylabel(ylab);axstyle(ax,0);ax.legend(loc='upper right',fontsize=10,frameon=True,facecolor='white',framealpha=.95);ax.set_xlim(pd.Timestamp('2050-01-01'),pd.Timestamp('2050-12-31 23:00'))
    axs[0].set_ylim(bottom=0);axs[1].set_ylim(0,105);axs[1].xaxis.set_major_locator(mdates.MonthLocator());axs[1].xaxis.set_major_formatter(FuncFormatter(lambda v,pos:g.MESES[mdates.num2date(v).month-1]));axs[1].set_xlabel('Mes (2050)')
    fig.suptitle('Evolución anual del estado de carga BESS',fontsize=12,fontweight='bold')
    savefig(fig,'Figura_E_3_SOC_anual',pd.concat(out,ignore_index=True),'; '.join(str(hfolder(s,e)) for s,e,_,_ in specs),'8760 h originales. SOC agregado = suma de energías; SOC relativo = suma SOC / suma capacidad nominal energética; no promedio de porcentajes de activos. Frontera con ENS=0; no diagnóstico BAU_100.')


def E4():
    fig,ax=plt.subplots(figsize=(g.ANCHO_CM/2.54,11/2.54),layout='constrained');out=[]
    for s,color in [('BAU_100',COLORS['BAU']),('ALL_100',COLORS['ALL'])]:
        d=full_hourly(s,'diagnostico')[0];r=row(s,'diagnostico');minimum=row(s,'min_ens');require(abs(r.co2_tons)<1e-6 and close(d.ens_mw.sum(),minimum.ens_mwh,1.1e-4),'ENS diagnóstico incompatible con mínimo');vals=d.ens_mw.clip(lower=0).sort_values(ascending=False,kind='stable').reset_index(drop=True);rank=np.arange(1,len(vals)+1);ax.plot(rank,vals,color=color,label=s,lw=1.4);out.append(pd.DataFrame({'scenario':s,'etapa':'diagnostico','hora_ordenada':rank,'potencia_no_suministrada_mw':vals}));print(s,'ENS=',vals.sum(),'MWh; max=',vals.max(),'MW')
    ax.set_xlim(0,8760);ax.set_ylim(bottom=0);ax.set_xlabel('Horas ordenadas de mayor a menor déficit [h]');ax.set_ylabel('Potencia no suministrada [MW]');axstyle(ax,1);ax.xaxis.set_major_formatter(g.fmt_decimal_comma(0,thousands=True));ax.legend();ax.set_title('Curva de duración de la potencia no suministrada (2050)',fontweight='bold')
    savefig(fig,'Figura_E_4_duracion_ENS',pd.concat(out,ignore_index=True),'; '.join(str(hfolder(s,'diagnostico')/'ens_horaria.csv') for s in ['BAU_100','ALL_100']),'8760 horas ordenadas por potencia no suministrada; conserva horas con ENS cero. Diagnóstico que mantiene emisiones nulas y mínimo ENS. No representa cronología ni predicción de cortes reales.')


def workbook(path,sheets):
    # pandas/openpyxl ya están instalados en el entorno pypsa-isolated.
    # Escribe un nuevo libro; jamás guarda sobre las planillas de origen.
    with pd.ExcelWriter(path,engine='openpyxl') as writer:
        for name,df in sheets.items():
            df=df.copy().replace([np.inf,-np.inf],['Inf','-Inf'])
            df.to_excel(writer,sheet_name=name[:31],index=False,na_rep='')
            ws=writer.sheets[name[:31]];ws.freeze_panes='B2';ws.auto_filter.ref=ws.dimensions;ws.sheet_view.showGridLines=False
            for cell in ws[1]:
                cell.font=Font(name='Times New Roman',size=12,bold=True,color='FFFFFF');cell.fill=PatternFill('solid',fgColor='294E70');cell.alignment=Alignment(wrap_text=True,vertical='center')
            ws.row_dimensions[1].height=40
            for col in ws.iter_cols():
                header=str(col[0].value); width=max(13,min(40,max([len(header), *(min(45,len(str(c.value))) for c in col[1:])])+2));ws.column_dimensions[get_column_letter(col[0].column)].width=width
                for cell in col[1:]:
                    cell.font=Font(name='Times New Roman',size=11)
                    if isinstance(cell.value,(int,float)) and not isinstance(cell.value,bool):
                        cell.number_format='0.000E+00' if 0<abs(cell.value)<1e-3 else '#,##0.000000' if isinstance(cell.value,float) else '#,##0'
                    if isinstance(cell.value,str) and len(cell.value)>width: cell.alignment=Alignment(wrap_text=True,vertical='top')
            # Excel conserva valores numéricos completos; configuración regional gobierna coma decimal.
    print('Excel:',path)


def main():
    global ROOT,OUT
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--root',type=Path,default=ROOT);parser.add_argument('--consolidado',type=Path);parser.add_argument('--anexo',nargs='+',choices=list('ABCDE'),default=list('ABCDE'));parser.add_argument('--permitir-fuente-alternativa',action='store_true');args=parser.parse_args();ROOT=args.root.resolve();OUT=ROOT/'output'/'anexos_memoria';OUT.mkdir(parents=True,exist_ok=True)
    g.ROOT=ROOT;g.CONSOLIDADO=args.consolidado.resolve() if args.consolidado else None;g.configurar_estilo(args.permitir_fuente_alternativa)
    data() # validación estricta V4 antes de cualquier salida
    jobs={'A':[('A.1',A1),('A.2',A2)],'B':[('B.1 e indicadores',B)],'C':[('C.1',C1),('C.2',C2)],'D':[('D.1',lambda:main_year(2030)),('D.2',lambda:main_year(2040)),('D.3',D3),('D.4',D4),('D.5',D5),('Figura D.1',Dfig)],'E':[('E.1',lambda:E_dispatch('verano',[12,1,2],1)),('E.2',lambda:E_dispatch('invierno',[6,7,8],2)),('E.3',E3),('E.4',E4)]}
    for section in args.anexo:
        for label,fn in jobs[section]:
            print('\n---',label,'---',flush=True)
            try:fn()
            except (OSError,ValueError,KeyError,AssertionError,RuntimeError) as exc:
                ERRORS.append(label);note(label,'NO GENERADO / INCOMPLETO: '+str(exc));plt.close('all')
    sources=pd.DataFrame(SOURCES,columns=['Elemento','Fuente','Procedimiento / alcance']);notes=pd.DataFrame(NOTES,columns=['Elemento','Observación'])
    suffix='' if set(args.anexo)==set('ABCDE') else '_'+''.join(args.anexo)
    sources.to_csv(OUT/f'Fuentes_y_procedencia{suffix}.csv',index=False,encoding='utf-8-sig');notes.to_csv(OUT/f'Observaciones{suffix}.csv',index=False,encoding='utf-8-sig')
    # Evitar que ejecución parcial reemplace un libro consolidado completo.
    workbook(OUT/f'Tablas_anexos_memoria{suffix}.xlsx',{'Fuentes':sources,'Observaciones':notes,**TABLES})
    print('\nSalida:',OUT);print('Tablas:',list(TABLES));print('Elementos con error:',ERRORS);print('No se ejecutaron simulaciones. Consultar Observaciones.csv para campos faltantes.')
    return int(bool(ERRORS))


if __name__=='__main__':sys.exit(main())
