# Planificación de la expansión energética y estrategias de mitigación para la descarbonización de Rapa Nui

## Descripción

Repositorio asociado a una memoria de Ingeniería Civil
Eléctrica de la Universidad de Chile, orientada al análisis
de la expansión del sistema eléctrico de Rapa Nui y su
descarbonización mediante la integración de energías
renovables, almacenamiento energético y medidas de
electrificación de usos finales.

El modelamiento se basa en PyPSA-Island, desarrollado
originalmente por Vicente Sepulveda, y contempla adaptaciones
específicas para el sistema eléctrico de Rapa Nui.

Repositorio original:
https://github.com/VicenteSF-git/PyPSA-Island

La versión de referencia del código original corresponde
al commit d5650f6 del repositorio clonado inicialmente.

## Contribuciones de la memoria

- Configuración técnica y económica del sistema eléctrico
  de Rapa Nui.
- Modelamiento de la demanda eléctrica tendencial.
- Incorporación de perfiles horarios de electrificación.
- Evaluación de escenarios con restricciones de emisiones.
- Diagnóstico de escenarios infactibles.
- Determinación de la máxima descarbonización factible.
- Sensibilidades de capacidad fotovoltaica.
- Generación de figuras y tablas de la investigación.

## Estructura

| Archivo o directorio | Descripción |
|---|---|
| `config.py` | Configuración original de PyPSA-Island |
| `config_vicente.py` | Configuración utilizada en las simulaciones de la memoria |
| `input_rapa_nui_tendencial/` | Datos para la preparación de la demanda |
| `input_rapa_nui_v3/` | Entradas definitivas de las simulaciones V4 |
| `calcular_factores.py` | Cálculo de factores de demanda |
| `crear_perfil_acs.py` | Construcción del perfil ACS |
| `preparar_demanda_mitigacion.py` | Preparación de perfiles de electrificación |
| `preparar_demanda_conjunta.py` | Preparación del escenario conjunto ALL |
| `run_escenarios_v4.py` | Simulaciones definitivas |
| `maxima_descarbonizacion_bess_libre.py` | Máxima reducción factible de emisiones |
| `sensibilidad_fotovoltaica.py` | Sensibilidades de capacidad FV |
| `graficar_resultados_memoria.py` | Figuras de metodología y resultados |
| `generar_anexos_memoria.py` | Tablas y figuras complementarias |
| `environment.yml` | Entorno computacional de referencia |

El código y los casos de estudio originales se mantienen
como parte de la estructura heredada de PyPSA-Island.

## Entorno computacional

Crear el entorno Conda:

```bash
conda env create -f environment.yml
conda activate pypsa-isolated
```

La reproducción de las simulaciones requiere disponer del
solucionador correspondiente y de los archivos de entrada
y recursos meteorológicos utilizados en el estudio.

## Escenarios

Se consideran cinco familias de escenarios:

- BAU: demanda eléctrica tendencial.
- EV: incorporación de electromovilidad.
- IND: incorporación de cocción por inducción.
- ACS: electrificación del calentamiento de agua sanitaria
  mediante bombas de calor.
- ALL: incorporación conjunta de las tres medidas.

Se evalúan restricciones de reducción de emisiones del
0 %, 50 % y 100 %, considerando los años 2025, 2030,
2040 y 2050.

La nomenclatura `_00` corresponde a escenarios sin
restricción de reducción de emisiones. En algunos archivos
internos se conserva la denominación `_base`.

## Ejecución de las simulaciones

Validación de las entradas del escenario tendencial:

```bash
python run_escenarios_v4.py --scenario BAU_base --solo-validar
```

Ejecución del escenario tendencial:

```bash
python run_escenarios_v4.py --scenario BAU_base
```

Ejemplo de ejecución con restricción de emisiones:

```bash
python run_escenarios_v4.py --scenario EV_50
```

Para ejecutar únicamente la planificación principal,
sin diagnósticos complementarios de infactibilidad:

```bash
python run_escenarios_v4.py --scenario EV_50 --solo-principal
```

Los resultados se generan en `output_v4/`.

## Máxima descarbonización factible

```bash
python maxima_descarbonizacion_bess_libre.py --scenario BAU_base
```

Los resultados se generan en
`output_frontera_co2_bess_libre/`.

Esta evaluación busca determinar la máxima reducción
factible de emisiones manteniendo el abastecimiento
íntegro de la demanda eléctrica.

## Sensibilidad fotovoltaica

```bash
python sensibilidad_fotovoltaica.py --scenario BAU_base --fv-total 25 30 35
python sensibilidad_fotovoltaica.py --scenario ALL_base --fv-total 25 30 35
```

Los resultados se generan en `output_sensibilidad_fv/`.

## Visualización de resultados

Generación de figuras de metodología y resultados:

```bash
python graficar_resultados_memoria.py --capitulo todos
```

Generación de tablas y figuras de anexos:

```bash
python generar_anexos_memoria.py
```

Ambos scripts requieren los resultados definitivos V4 y
los archivos complementarios empleados en la investigación.

## Disponibilidad de datos y reproducibilidad

Los resultados de simulaciones de gran tamaño y los
paquetes de respaldo no se incorporan automáticamente
al repositorio.

Algunos datos y archivos complementarios pueden estar
sujetos a restricciones de acceso o confidencialidad.

La reproducción exacta de las figuras de la memoria
requiere las exportaciones originales V4, incluyendo
los resultados horarios y los archivos consolidados.

## Autoría

El código base corresponde al desarrollo original de
PyPSA-Island.

Las adaptaciones, configuraciones específicas para
Rapa Nui, procedimientos de simulación y análisis de
resultados corresponden al desarrollo de la memoria.

La distribución del código y los datos queda sujeta
a las autorizaciones y condiciones aplicables a sus
respectivos autores y proveedores.