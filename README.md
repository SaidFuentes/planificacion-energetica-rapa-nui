
# Planificación de la expansión energética y estrategias de mitigación para la descarbonización de Rapa Nui

Memoria de Ingeniería Civil Eléctrica  
Universidad de Chile  
Said Fuentes

## Descripción

Modelamiento de la expansión del sistema eléctrico de Rapa Nui para los años 2025, 2030, 2040 y 2050, considerando la incorporación de generación fotovoltaica, sistemas de almacenamiento y medidas de electrificación de usos finales.

El modelo se basa en [PyPSA-Island](https://github.com/VicenteSF-git/PyPSA-Island), desarrollado por Vicente Sepúlveda Figueroa. La versión de referencia del repositorio original corresponde al commit `d5650f6`.

Las adaptaciones para Rapa Nui comprenden la configuración técnica y económica del sistema, la preparación de perfiles de demanda, la evaluación de restricciones de emisiones y el análisis de resultados.

## Archivos principales

| Archivo o directorio | Descripción |
|---|---|
| `config.py` | Código original del modelo. |
| `config_vicente.py` | Módulo de configuración utilizado en las simulaciones de la memoria. |
| `input_rapa_nui_tendencial/` | Datos para la preparación de demanda. |
| `input_rapa_nui_v3/` | Datos de entrada definitivos. |
| `run_escenarios_v4.py` | Ejecución de escenarios de planificación. |
| `maxima_descarbonizacion_bess_libre.py` | Evaluación de máxima reducción factible de emisiones. |
| `sensibilidad_fotovoltaica.py` | Análisis de sensibilidad de capacidad fotovoltaica. |
| `graficar_resultados_memoria.py` | Generación de figuras de metodología y resultados. |
| `generar_anexos_memoria.py` | Generación de tablas y figuras complementarias. |
| `traspaso_memoria_resultados_V4/` | Resultados consolidados y planillas de evaluación de las medidas de mitigación. |

## Escenarios

- BAU: demanda eléctrica tendencial.
- EV: electromovilidad.
- IND: cocción por inducción.
- ACS: calentamiento de agua sanitaria mediante bombas de calor.
- ALL: incorporación conjunta de las medidas anteriores.

Se consideran metas de reducción de emisiones eléctricas del 0 %, 50 % y 100 % respecto de 2025. Los escenarios sin restricciones de emisiones se identifican mediante los sufijos `_00` o `_base`, según la nomenclatura de los archivos de entrada.

## Entorno de trabajo

Desde la raíz del repositorio:

```bash
conda env create -f environment.yml
conda activate pypsa-isolated
```

Las simulaciones requieren un solucionador compatible y los datos meteorológicos ERA5 utilizados para obtener los perfiles de disponibilidad renovable mediante atlite. El año meteorológico de referencia es 2025.

## Ejecución

Validación de datos de entrada:

```bash
python run_escenarios_v4.py --scenario BAU_base --solo-validar
```

Simulación del escenario tendencial:

```bash
python run_escenarios_v4.py --scenario BAU_base
```

Simulación de un escenario con restricción de emisiones:

```bash
python run_escenarios_v4.py --scenario EV_50
```

Máxima descarbonización factible sin energía no suministrada:

```bash
python maxima_descarbonizacion_bess_libre.py --scenario BAU_base
```

Sensibilidad de capacidad fotovoltaica:

```bash
python sensibilidad_fotovoltaica.py --scenario BAU_base --fv-total 25 30 35
python sensibilidad_fotovoltaica.py --scenario ALL_base --fv-total 25 30 35
```

## Resultados

En `traspaso_memoria_resultados_V4/` se encuentran:

- `01_resultados_V4/`: resultados consolidados de las simulaciones.
- `02_sensibilidades/`: resultados de sensibilidad fotovoltaica.
- `03_planillas_medidas/`: evaluación energética, económica y ambiental de las medidas de mitigación.

Los archivos horarios completos no se incluyen en el repositorio debido a su tamaño. Su disponibilidad es necesaria para reproducir las figuras y auditorías que utilizan series horarias de despacho.

Los scripts de posprocesamiento se ejecutan mediante:

```bash
python graficar_resultados_memoria.py
python generar_anexos_memoria.py
```

## Documentación del modelo original

Se conserva la [documentación original de PyPSA-Island](docs/README_original_PyPSA_Island.md), junto con el código y los casos de estudio heredados del repositorio de referencia.
