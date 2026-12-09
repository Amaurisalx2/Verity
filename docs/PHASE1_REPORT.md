# Fase 1 — Ingest en papers reales (informe)

Fecha: 2026-12-09. Modo de las mediciones de ingest: parser local, sin LLM. PDFs fuera del repo en `runs/real_pdfs/`.

## Qué cambió

| Commit | Cambio |
|---|---|
| `3842aa1` | Headings romanos en tamaño de cuerpo, subheadings ligados a su sección padre, lista de referencias sin heading, `References` embebido y prefijos de emails |
| `182e389` | `eval/real/manifest.json` (6 papers, DOI/SHA256/licencia/layout), `download.py` y tests |
| `b67e989` | Selección de claims por secciones con cuota de resultados (12k) y topes de 4k/unidad y 30k total para investigator/skeptic |
| `99f24dbb` | `eval/real/headings.py` y `report_ingest.json` con conteos; etiquetas humanas pendientes |

Historial: `a50a469` mezcló el cambio de docs con el fixture/test de ingest; `ff060c8` mezcló el plan con el fix de I09. Se deja constancia; no se reescribió historia.

## Resultados medidos

### BICEP2, mismo archivo de 25 páginas

| Métrica | Antes | Después |
|---|---|---|
| Headings | 1 (solo título) | 13 |
| Referencias | 0 | 113 únicas (115 en la versión arXiv de 26 páginas) |

### Corpus de 6 PDFs reales (conteo del parser; etiqueta humana pendiente)

| Paper | Páginas | Headings | Referencias | Layout |
|---|---:|---:|---:|---|
| bicep2 | 26 | 22 | 115 | dos columnas |
| opera | 37 | 24 | 51 | dos columnas |
| elife_rpcb | 32 | 8 | 19 | dos columnas |
| plos_one | 18 | 19 | 34 | una columna |
| frontiers_psych | 12 | 9 | 108 | dos columnas |
| mdpi_cancers | 12 | 10 | 38 | una columna |

`recall` en `eval/real/report_ingest.json` es **pending**: los campos `expected_headings`/`expected_references` del manifest son `null` hasta la revisión humana. Los números de la tabla son conteos del parser, no ground truth.

### Cobertura de resultados en la selección de claims

| Paper | Chars elegidos | Resultados totales | Incluidos | Antes |
|---|---:|---:|---:|---:|
| bicep2 | 15.363 | 8.455 | 8.455 | 1% |
| opera | 8.464 | 4.998 | 4.998 | 34% |
| elife_rpcb | 23.898 | 0 (sin sección Results; fallback texto completo) | 0 | 0% |
| plos_one | 4.708 | 907 | 907 | 40% |
| frontiers_psych | 17.597 | 7.396 | 7.396 | 10% |
| mdpi_cancers | 23.710 | 15.658 | 11.987 | 1% (77% por cuota 12k) |

Ningún prompt excede 24k. Los subheadings `C.` de BICEP2 heredan la categoría de su sección padre (`results`), lo que elevó los resultados de 2.118 a 8.455 caracteres.

### Parser alternativo (pymupdf4llm 2.2)

| Paper | pymupdf4llm seg | headings `#` | refs heading | Nuestro parser headings/refs |
|---|---:|---:|---|---|
| bicep2 | 89,6 | 53 | no | 22 / 115 |
| opera | 7,7 | 18 | sí | 24 / 51 |
| elife_rpcb | 10,8 | 112 | sí | 8 / 19 |
| plos_one | 7,0 | 23 | sí | 19 / 34 |
| frontiers_psych | 7,0 | 16 | sí | 9 / 108 |
| mdpi_cancers | 3,2 | 16 | sí | 10 / 38 |

Decisión: **no adoptar pymupdf4llm como parser principal**. No produce bboxes, locators ni celdas de tabla con coordenadas; sin eso se pierde el contrato de citas. Se mantiene PyMuPDF + reglas y se documenta como comparación. GROBID no se probó (sin servicio/Java).

## Tests

- Rojo: `python -m pytest tests/unit/test_pdf_two_column.py` -> `1 failed` (`1 >= 8`, headings `['Two Column Headings Study']`).
- Verde: tras el cambio -> `1 passed`; fixture con 8 headings y 60 referencias.
- `tests/unit/test_context_caps.py` -> 3 passed; `tests/unit/test_agents_claims.py` -> 13 passed.
- `tests/unit/test_real_manifest.py` -> 5 passed; `python -m eval.real.headings` -> report escrito.

## Suite completa

`python -m pytest -q` -> **733 passed, 14 skipped, 1 warning in 447.25s (0:07:27)**. Los 14 skipped son los tests Docker (daemon ausente).

## No medido / límites

- Etiquetas humanas de headings y referencias: **no medidas**. El reporte las marca `pending`.
- Precisión de referencias author-year: Frontiers produce 108 bloques, no 108 entradas verificadas; eLife 19 bloques. Falta fusión de entradas partidas.
- eLife no tiene sección `Results`; el fallback lee el texto completo (23.898 chars), pero la métrica por sección es 0.
- MDPI incluye 77% de resultados por la cuota de 12k; el resto queda fuera por diseño.
- GROBID no probado.

## Bloqueos para cerrar F1.6

1. Etiquetar a mano los 6 PDFs (lista de headings y número de referencias) para convertir `pending` en recall/precisión.
2. Después, repetir `python -m eval.real.headings` y actualizar `report_ingest.json`.
