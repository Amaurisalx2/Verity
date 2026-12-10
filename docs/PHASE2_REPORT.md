# Fase 2 - benchmark real con LLM (live)

Fecha: 2026-12-09/10. Modo: live (`OPENROUTER_API_KEY`, DeepSeek V4.1 Flash + V4 Pro). Run final (cache): `runs/real_live4/20261210-004919`. Run fresco: `runs/real_live2/20261210-000155`. Informe: `eval/real/report.json`.

## Corpus

6 papers reales del manifest (`eval/real/manifest.json`), verificados por SHA256. Faltan 2-4 papers para el objetivo de 8-10; no se descargaron mas.

## Resultado del run valido

| Paper | Claims | Verified | CBA | Findings (unicos) | Citas validas | Tokens | Segundos | Recomendacion |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| bicep2 | 8 | 2 | 6 | 20 | 23/23 | 5.491 | 144,6 | Major revision (low) |
| opera | 8 | 4 | 4 | 19 | 15/15 | 8.679 | 27,6 | Major revision (low) |
| elife_rpcb | 8 | 3 | 3 | 10 | 9/9 | 7.382 | 41,6 | Major revision (low) |
| plos_one | 7 | 3 | 4 | 13 | 13/13 | 8.231 | 23,7 | Major revision (low) |
| frontiers_psych | 8 | 3 | 5 | 12 | 12/12 | 6.164 | 21,5 | Minor revision (low) |
| mdpi_cancers | 8 | 5 | 3 | 15 | 10/10 | 6.465 | 19,0 | Major revision (low) |
| **Total** | **47** | **20** | **25** | **89** | **82/82 (100%)** | **42.412** | **145,7** | |

Criterio minimo de Fase 2: **cumplido**. Ningun paper termina con todos sus claims en `Cannot be assessed`; el minimo es 3/8 evaluados. Todos los papers tienen 7-8 claims.

## Hallazgos esperados (triaje por palabras clave, pendiente humano)

| Paper | Hallazgo externo | Hit por keywords |
|---|---|---|
| bicep2 | senal B-mode atribuida a polvo/foreground galactico | si (`F-004`, `F-005`, `F-007`, `F-010`, `F-014`) |
| opera | resultado superluminal explicado por timing/conector/GPS | si (`F-006`, `F-008`, `F-012`, `F-013`, `F-016`); pendiente de triaje |
| elife_rpcb | mayoria de replicaciones no reproduce efecto/efecto bajo | si (`F-002`, `F-009`); pendiente de triaje |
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


## Correcciones de auditoria (posteriores al primer run)

- **Duplicados:** el guardian no deduplicaba hallazgos identicos. Se anadio `dedupe_findings`; el run final baja de 91 a **89** findings (0 duplicados exactos).
- **Resumenes:** en `real_live2` los 6 resumenes faltaban porque el doble conteo de tokens agotaba el presupuesto antes de S6. Corregido `settle`; el run final tiene **6/6 resumenes** (y fallback `template_summary` si el modelo falla).
- **F-012 es falso positivo probable:** 7.0 sigma y 6.4 sigma son analisis distintos (con y sin cross-spectrum), no una contradiccion. Figura en `suspected_false_positives` y no se cuenta como acierto.
- **Controles:** 29 confirmaciones, 6 no-confirmacion (candidatos a falsa alarma), 1 falso positivo sospechoso en bicep2. Las 5 notas de figuras no extraidas estan separadas. Precision de controles aun sin triaje humano.
- **Keywords:** cada `keyword_hit` incluye ahora el/los `finding_id` y el texto que hizo match; sigue siendo candidato, no recall.
