# Fase 2 - benchmark real con LLM (live)

Fecha: 2026-12-09/10. Modo: live (`OPENROUTER_API_KEY`, DeepSeek V4.1 Flash + V4 Pro). Run valido: `runs/real_live2/20261210-000155`. Informe: `eval/real/report.json`.

## Corpus

6 papers reales del manifest (`eval/real/manifest.json`), verificados por SHA256. Faltan 2-4 papers para el objetivo de 8-10; no se descargaron mas.

## Resultado del run valido

| Paper | Claims | Cannot be assessed | Findings verificados | Citas validas | Tokens | Segundos | Recomendacion |
|---|---:|---:|---:|---:|---:|---:|---|
| bicep2 | 8 | 6 | 21 | 25/25 | 137.249 | 776,9 | Major revision (low) |
| opera | 8 | 4 | 19 | 15/15 | 137.616 | 398,5 | Major revision (low) |
| elife_rpcb | 8 | 3 | 11 | 13/13 | 161.877 | 663,2 | Major revision (low) |
| plos_one | 7 | 4 | 13 | 13/13 | 79.049 | 227,4 | Major revision (low) |
| frontiers_psych | 8 | 5 | 12 | 12/12 | 91.526 | 671,0 | Minor revision (low) |
| mdpi_cancers | 8 | 3 | 15 | 10/10 | 48.687 | 445,4 | Major revision (low) |
| **Total** | **47** | **25** | **91** | **88/88 (100%)** | **656.004** | **892,1** | |

Criterio minimo de Fase 2: **cumplido**. Ningun paper termina con todos sus claims en `Cannot be assessed`; el minimo es 3/8 evaluados. Todos los papers tienen 7-8 claims.

## Hallazgos esperados (triaje por palabras clave, pendiente humano)

| Paper | Hallazgo externo | Hit por keywords |
|---|---|---|
| bicep2 | senal B-mode atribuida a polvo/foreground galactico | si |
| opera | resultado superluminal explicado por timing/conector/GPS | si |
| elife_rpcb | mayoria de replicaciones no reproduce efecto/efecto bajo | si |
| plos_one, frontiers_psych, mdpi_cancers | controles negativos, sin hallazgo conocido | n/a |

Esto **no es recall**: es un triaje lexico sobre 3 etiquetas externas. Una persona debe confirmar cada hit y revisar cada miss. `eval/real/expected_findings.json` marca `pending_human_confirmation: true`.

## Falsas alarmas y ruido

- 35 findings verificados en los 3 papers de control, pendientes de triaje humano. No se declaran falsas alarmas.
- 5 notas de "Figure N could not be extracted" se separaron en `control_extraction_notes`; no cuentan como falsas alarmas.
- No hay decoys reales etiquetados; los controles son papers limpios, no cambios inyectados.

## Primer run (invalido, conservado como evidencia)

`runs/real_live/20261209-234608`: 23 claims, 21 findings, 326.073 tokens, 290 s. Tres papers con 0 claims:
- bicep2: ingest timeout de 120 s (el parser tarda 119 s solo; no era un fallo del codigo nuevo).
- opera y elife_rpcb: HTTP 402 `in_flight_budget_exhausted` en claims; frontiers tambien lo sufrio en evidence.

Corregido en Fase 3 y re-ejecutado; los numeros de arriba son del run valido.

## No medido

- Recall semantico de hallazgos esperados y tasa de falsas alarmas humana.
- Precision de locators mas alla del validador (100% de citas aceptadas, no revision manual de cada una).
- Calibracion de confianza como curva (solo recuentos).
- 2-4 papers adicionales del objetivo 8-10.
