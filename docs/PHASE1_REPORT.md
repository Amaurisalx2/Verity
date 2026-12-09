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
| opera | 37 | 24 | 47 | dos columnas |
| elife_rpcb | 32 | 6 | 195 | dos columnas |
| plos_one | 18 | 19 | 34 | una columna |
| frontiers_psych | 12 | 9 | 89 | dos columnas |
| mdpi_cancers | 12 | 10 | 38 | una columna |

`recall` en `eval/real/report_ingest.json` es **pending**: los campos `expected_headings`/`expected_references` del manifest son `null` hasta la revisión humana. Los números de la tabla son conteos del parser, no ground truth.

### Referencias author-year y etiquetas independientes (2026-12-09)

`pdf.py` reconoce listas author-year, separa entradas que PyMuPDF devuelve en un bloque, une la continuación con su entrada, descarta cabeceras/pies y respeta el orden por columnas. También exige que una lista numerada sin heading empiece en `[1]` y trata las citas de cuerpo `[22]/[23]` como texto, no como referencias.

| Paper | Antes | Parser final | Etiqueta independiente |
|---|---:|---:|---:|
| bicep2 | 115 | 115 | 113 (último `[113]` del PDF; Crossref PRL 84) |
| opera | 51 | 47 | 47 (último `[47]` del PDF; Crossref JHEP 68) |
| elife_rpcb | 19 | 195 | 196 (Crossref) — 1 no localizada |
| plos_one | 34 | 34 | 34 (Crossref) |
| frontiers_psych | 108 | 89 | 89 (Crossref) |
| mdpi_cancers | 38 | 38 | 38 (Crossref) |

**Frontiers 108 -> 70 -> 89.** Los 108 eran bloques por línea, no entradas. La primera corrección fusionó líneas en 70 entradas, pero la sección empieza al pie de la columna izquierda: el cuerpo de la columna derecha (Data Availability, Ethics, etc.) se leía después del heading y se pegaba a la primera referencia, y una entrada de la columna derecha quedaba tratada como cuerpo. El arreglo separa columnas por geometría, reordena izquierda->derecha y salta back-matter hasta la siguiente entrada. Resultado: 89, igual que Crossref; `Bolger` y `Dehaene` están presentes. La lista impresa sigue sin verificación entrada por entrada y el orden tiene `Lindsay`/`Henaff` fuera de secuencia.

**eLife 195/196.** Las entradas de la columna derecha que empiezan más arriba que el heading ya se conservan; quedan 195 frente a 196 de Crossref. La única no localizada no se identificó con seguridad, así que se marca pendiente, no aprobada. **BICEP2 115/113:** el parser extrae 2 entradas más que el último marcador impreso; no se consideran válidas hasta revisión.

Etiquetas propuestas en `eval/real/labels/*.json`, generadas solo desde fuentes externas: Crossref reference-count, último marcador numerado del PDF, TOC de PyMuPDF y HTML de PLOS. Hoja de verificación: `eval/real/labels/VERIFY.md`. Todas llevan `pending_human_confirmation: true`. Headings propuestos vs parser: BICEP2 55/22, OPERA 14/24, eLife 31/6, PLOS 21/19, Frontiers 14/9, MDPI 14/10. No se calcula recall aprobado hasta la revisión humana.

Tests: `tests/unit/test_pdf_author_year_refs.py` cubre bloque fusionado, heading inline, cabeceras/pies, lista numerada, sufijos de año, iniciales con guion, límites DOI, autores corporativos, citas de cuerpo y los dos layouts de columna (entrada en la otra columna y back-matter). Rojo: `2 failed` iniciales, `1 failed` de pie de página, PLOS `refs=1`, OPERA `refs=4`; verde: `8 passed`.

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
| opera | 7,7 | 18 | sí | 24 / 47 |
| elife_rpcb | 10,8 | 112 | sí | 6 / 195 |
| plos_one | 7,0 | 23 | sí | 19 / 34 |
| frontiers_psych | 7,0 | 16 | sí | 9 / 89 |
| mdpi_cancers | 3,2 | 16 | sí | 10 / 38 |

Decisión: **no adoptar pymupdf4llm como parser principal**. No produce bboxes, locators ni celdas de tabla con coordenadas; sin eso se pierde el contrato de citas. Se mantiene PyMuPDF + reglas y se documenta como comparación. GROBID no se probó (sin servicio/Java).

## Tests

- Rojo: `python -m pytest tests/unit/test_pdf_two_column.py` -> `1 failed` (`1 >= 8`, headings `['Two Column Headings Study']`).
- Verde: tras el cambio -> `1 passed`; fixture con 8 headings y 60 referencias.
- `tests/unit/test_context_caps.py` -> 3 passed; `tests/unit/test_agents_claims.py` -> 13 passed.
- `tests/unit/test_real_manifest.py` -> 5 passed; `python -m eval.real.headings` -> report escrito.

## Suite completa

`python -m pytest -q` -> **741 passed, 14 skipped, 1 warning in 620.68s (0:10:20)** (2026-12-09). Los 14 skipped son los tests Docker (daemon ausente).

## No medido / límites

- Etiquetas humanas de headings y referencias: **no medidas**. El reporte las marca `pending`.
- Precisión de referencias: los conteos son del parser y no hay etiqueta humana. Frontiers 70, eLife 184, OPERA 47 (última `[47]`), PLOS 34 y MDPI 38; Frontiers tiene dos entradas fuera de orden y no se verificó contra la lista impresa.
- eLife no tiene sección `Results`; el fallback lee el texto completo (23.898 chars), pero la métrica por sección es 0.
- MDPI incluye 77% de resultados por la cuota de 12k; el resto queda fuera por diseño.
- GROBID no probado.

## Bloqueos para cerrar F1.6

1. Etiquetar a mano los 6 PDFs (lista de headings y número de referencias) para convertir `pending` en recall/precisión.
2. Después, repetir `python -m eval.real.headings` y actualizar `report_ingest.json`.
