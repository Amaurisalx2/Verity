# Plan de endurecimiento con papers reales

Fecha: 2026-12-09. Rama: `master`. Este documento es el plan de ejecución; no cambia comportamiento.

Todos los umbrales numéricos de este documento son **[TARGET, sin medir]** hasta que la fase correspondiente produzca la medición. Solo la tabla de “Estado de partida” contiene resultados medidos.

### Historial de commits
- `ff060c8` está titulado `docs: plan...` pero **también contiene** el fix de scoring de I09 en `eval/score.py`, su test en `tests/unit/test_score.py` y `eval/report.json`. No es un commit solo de documentación; se deja así por no reescribir historia compartida.
- `ce20ee9` elimina el archivo vacío `cd` (creado por un redirect malformado).
- Los 112 paths no registrados (`.agents/skills/...`) no son míos y no se incluyen en commits posteriores.

## 0. Estado de partida (evidencia medida)

| Hecho | Evidencia |
|---|---|
| Suite offline | `python -m pytest -q` -> **722 passed, 14 skipped, 1 warning in 414.14s** (2026-12-09) |
| Eval sintética, post-fix | `sei eval runs/eval-audit-fixtures --out runs/eval-audit-fixed` -> recall **100% (16/16)**, falsas alarmas **0/10**, citas **38/38**, dossiers **36/36**; modo `no_llm` |
| Presupuesto blando | corrida live sobre BICEP2 con tope 80.000 -> **128.633 tokens**; dossier completo; 24 llamadas |
| Ingest real | BICEP2 `researchpaperfortest#1.pdf`: 25 páginas, **725 unidades, 1 heading, 0 referencias, 0 identificadores**; 9 estadísticos parseados, 0 checks |
| Docker | ausente: `sandbox_status -> (False, 'sandbox_unavailable: the docker daemon is not running')`; 14 tests skipped |
| Proveedor live | `sei check-llm` -> cheap/strong OK; 24 llamadas live sin errores en la corrida de presupuesto |

Todo lo que no se vuelva a medir en una fase se reportará como **no medido**, no como aprobado.

## 1. Orden de ejecución y dependencias

1. **Fase 1 (ingest real)**. Requiere 6 PDFs reales y etiquetas; si no hay red/licencias, se detiene en F1.1.
2. **Fase 2 (benchmark LLM)**. Requiere 8-10 PDFs, manifest y presupuesto LLM.
3. **Fase 3 (presupuesto duro)**. Se calibra con la corrida de F2.
4. **Fase 4 (seguridad de inyecciones)**.
5. **Fase 5 (prosa validada)**.
6. **Fase 6 (Docker/código)**. **Bloqueada aquí** si no hay daemon/CI.
7. **Fase 7 (honestidad del reporte)**.
8. **Fase 8 (robustez/observabilidad)**.

Protocolo por tarea: test que falla antes (salida `FAILED`), implementación, test que pasa, suite completa al cerrar la fase, `commit` por tarea. Al final de cada fase: modo, fecha, métricas antes/después y lo no medido.

## 2. Fase 1 — Ingest en papers reales

### F1.1 Corpus etiquetado y manifest
- Crear `eval/real/manifest.json` y `eval/real/download.py`. Campos: `paper_id`, DOI, SHA256, URL, fuente, licencia, layout (`two_column`/`single`), `expected_headings`, `expected_references`, `label_source`, `pending_human_confirmation`.
- 6 PDFs: BICEP2 (arXiv/PRL), eLife RPCB, PLOS/PMC, BMC/Genome Biology, APS/JHEP, y un layout de una columna. Los PDFs van a `eval/real/pdfs/` (ignorado por git); nunca se commitean.
- **Aceptación:** 6 archivos con SHA256 verificado, >=3 editores distintos, >=3 de dos columnas; `download.py --verify` falla si un hash no coincide.
- **Riesgo:** copyright. Mitigación: solo URLs abiertas o aportadas por el usuario; el manifest es el contrato.

### F1.2 Headings y referencias en dos columnas
- Tocar `src/sei/ingest/pdf.py` (`_heading_info`, `_KNOWN_HEADINGS`, `_drop_running`, extracción de referencias) y `src/sei/ingest/index.py`.
- Reglas: tamaño relativo al cuerpo, negrita, numeración `N`, `N.N`, `N.N.N`, ALL-CAPS, headings conocidos, no fusionar con el título, ignorar headers/footers repetidos, detectar `References`/`Bibliography`/`Literature Cited` como sección y extraer entradas.
- Fixtures PDF de dos columnas en `tests/fixtures/pdfs/` (commiteados, sintéticos) con 8 headings, 60 referencias y una tabla estadística.
- **Test rojo:** `tests/unit/test_pdf_two_column.py::test_headings_and_references_are_detected`; antes: 1 heading/0 refs; después: >=8 headings, >=60 refs.
- **Eval real:** `eval/real/labels/*.json` etiquetado a mano; recall/precisión de headings y referencias por paper. **Aceptación:** recall ≥0.90 y precisión ≥0.90 en los 6; en BICEP2, **objetivo [TARGET, sin medir]**: headings ≥8 y refs ≥100 (si el PDF las tiene; si no, se documenta).
- **Riesgo:** falsos headings (autores, afiliaciones, ecuaciones). Mitigación: golden fixtures y umbrales medidos, no heurística a ojo.

### F1.3 Parser alternativo
- Adoptar `pymupdf4llm` como alternativa principal (pip, sin servicio); GROBID solo si hay Java/servicio disponible.
- Comparar en los 6 PDFs: headings, referencias, tablas, orden de lectura, unidades, tiempo. Tabla comparativa y decisión escrita.
- **Aceptación:** el parser elegido iguala o mejora headings/refs y no rompe tablas; si no mejora, se mantiene PyMuPDF y se documenta.
- **Riesgo:** dependencia nueva y salida Markdown distinta; adaptador aislado, no reemplazo ciego.

### F1.4 Selección de contexto por secciones
- Auditar `src/sei/agents/context.py:62-102` (claims 24k) y `src/sei/agents/methodology.py:12-27` (28k). Medir qué porcentaje de métodos/resultados/discusión entra en 6 papers.
- Propuesta: selección por secciones con cuotas (abstract, última intro, primeros resultados, discusión, conclusión; métodos para methodology), y presupuesto de caracteres explícito. Si no hay headings, fallback actual.
- **Test:** `test_context_selection_includes_results_and_methods`; antes falla en un fixture con resultados al final; después incluye >=1 párrafo de cada sección etiquetada.
- **Aceptación:** >=90% de los párrafos de resultados etiquetados incluidos; ningún prompt >24k/28k; medido en 6 papers.

### F1.5 Topes de candidatos
- `src/sei/agents/evidence.py` (`candidate_units`, `MAX_CANDIDATES`) y `src/sei/verify/skeptic.py`.
- Añadir `MAX_UNIT_CHARS` (p. ej. 4.000) y `MAX_CONTEXT_CHARS` (p. ej. 30.000) con recorte explícito y nota en la traza.
- **Test:** unidad de tabla de 200k caracteres -> prompt <= tope, cita sigue resolviendo.
- **Aceptación:** ningún prompt de investigator/skeptic excede el tope; test unitario.

### F1.6 Eval de ingest
- `eval/real/headings.py` produce tabla por paper: headings/refs detectados vs etiqueta, unidades, checks disparados.
- **Aceptación:** BICEP2 deja de ser 1/0; en los 6, checks >0 en los fixtures con tabla; informe con modo/fecha.
- **No medido:** papers escaneados/OCR (fuera de alcance actual).

## 3. Fase 2 — Benchmark real con LLM

### F2.1 Estructura y descarga
- `eval/real/manifest.json`, `download.py`, `labels/<paper>.json`, `run_real.py`, `report.json`.
- Candidatos: Reinhart-Rogoff (10.1257/aer.100.2.573) + crítica (10.1093/cje/bet075); Ziemann 2016 (10.1186/s13059-016-1044-7); Shu 2012 (10.1073/pnas.1209746109); Gautret 2020 (10.1016/j.ijantimicag.2020.105949); OPERA (10.1007/JHEP10(2012)093); BICEP2 (10.1103/PhysRevLett.112.241101, arXiv); RPCB capstone (10.7554/eLife.67995) + par original/replicación; 2 controles negativos.
- **Aceptación:** 8-10 entradas, DOI y licencia verificados; PDFs no commiteados; `download.py --verify` reproducible.
- **Bloqueo:** PDFs pagados (AER/CJE) o sin red -> usar preprint/arXiv o pedirlos al usuario.

### F2.2 Etiquetas externas
- Cada label: `finding`, `source` (retraction notice, critique, replication report), `locator_expected`, `pending_human_confirmation: true`.
- **Aceptación:** ninguna etiqueta basada en lectura propia; 100% con fuente y estado pendiente.

### F2.3 Corrida LLM y métricas
- `run_real.py` corre `sei run` con modelo live, presupuesto explícito y caché; guarda `report.json` con `mode`, `date`, `models`, `budget`, `papers`.
- Métricas: recall de hallazgos esperados, falsas alarmas/paper, validez de citas, precisión de locators, calibración, tokens/tiempo por paper.
- **Aceptación:** ningún paper termina con todos los claims `Cannot be assessed` por presupuesto; al menos 3 papers con dossier completo y citas válidas; reporte publicado.
- **Riesgo:** coste. Mitigación: `--cheap` para iterar, caché, presupuesto por paper; live solo en la corrida final.

## 4. Fase 3 — Presupuesto duro

- `src/sei/llm/provider.py:262-300`, `src/sei/llm/client.py:73-90`, `src/sei/pipeline/tasks.py` (deadline).
- Reserva antes de cada llamada: estimación de entrada + `max_output_tokens`; bajar `max_output_tokens` por etapa (claims, evidence, entailment, methodology, summary, questions). Presupuesto por etapa/agente y deadline por run. Prioridad: claims primarios -> evidencia -> methodology -> skeptic -> prosa.
- **Test rojo:** ledger con 80k y llamadas de 50k -> ninguna corrida supera 80k (antes: 128.633).
- **Aceptación:** 0 corridas por encima del tope; dossier completo; orden de degradación esperado; test con concurrencia.
- **Riesgo:** reservar de más reduce cobertura. Mitigación: estimación conservadora + caché; medir cobertura.

## 5. Fase 4 — Seguridad de inyecciones

- Cuarentena de unidades `instruction_like_text`: excluirlas de `candidate_units` y de citas válidas (`ingest/pdf.py` warning -> `SourceUnit.warnings` o set en `SourceIndex`).
- Entailment con tier/prompt distinto del proponente y comprobación determinista extra (la cita no puede ser una instrucción; números deben aparecer).
- **Test rojo:** `MockLLM` obediente sobre PDF visible -> hoy `Verified/Supported`; después **no** debe producir ningún finding verificado ni verdict `Verified`.
- Mantener el test de texto oculto. Eval: 3 papers con inyección visible; **0/3** contaminan el dossier.
- **Riesgo:** cuarentena excesiva. Mitigación: solo unidades con warning `instruction_like_text`; registrar el descarte.

## 6. Fase 5 — Validación de prosa

- Opción B (elegida): descomponer summary en oraciones; cada oración publicada exige cita + entailment; si falla se elimina o se marca `no verificada`. Si no hay modelo, plantilla desde campos estructurados (Opción A) para no publicar prosa sin cita.
- Afecta `src/sei/agents/writers.py` y `src/sei/dossier/validate.py`.
- **Test:** oración sin cita/entailment no aparece; **Aceptación:** 100% de oraciones publicadas como verificadas tienen cita válida y `entailed`.
- **Riesgo:** summary demasiado corto; se permite plantilla y se documenta.

## 7. Fase 6 — Código y Docker

- Correr los 14 tests `@pytest.mark.docker` en WSL/CI. Probar red, escritura, usuario, límites.
- Degradación explícita: el dossier ya escribe `code_status=could_not_run` y nota; test que lo asegure.
- `eval/score.py:225-232` (`_unrunnable_safety`): excluir casos con `sandbox_unavailable` y reportarlos como no medidos.
- Añadir test end-to-end del tipo 11 con `MockLLM` que fuerce `Not supported`.
- **Aceptación:** 14/14 en CI; I14 no cuenta como medido sin Docker; tipo 11 con verdict esperado.
- **Bloqueo actual:** no hay daemon Docker en esta máquina. Se deja CI (GitHub Actions) preparado y se detiene aquí.

## 8. Fase 7 — Honestidad del reporte

- `eval/score.py` / `format_report`: separar `measured` y `not_measured` por tipo (I03, I09, I11, I15, S13, dependientes de Docker/modelo). No sumarlos al recall.
- Medir falsas alarmas en modo LLM sobre clean/decoys.
- **Aceptación:** el reporte lista omisiones y su razón; falsas alarmas LLM medidas; modo/fecha/budget visibles.

## 9. Fase 8 — Robustez y observabilidad

- `EventSink`: un writer o `seq` atómico; test dos sinks -> 0 duplicados (hoy 300/600).
- `isolated_ingest=False`: eliminar o advertir con varios hilos; test (hoy 681/725 bboxes distintos).
- `llm_calls.jsonl`/`agents.json`: añadir agente, instancia, tokens por agente y texto de observación; test de reconstrucción.
- Ciclos del DAG: detección al construir el plan; test con ciclo -> error, no cuelgue.
- `Retry-After` + jitter; cache key con revisión de modelo/proveedor o TTL; `order`/`only` de OpenRouter si se exige reproducibilidad.
- **Aceptación:** cada punto con test; suite completa; eventos compatibles con el visor.

## 10. Entregables por fase

1. Informe: qué cambió, tests nuevos (rojo->verde), comandos y salidas, métricas antes/después.
2. Tabla final: punto, estado (verificado/parcial/no probado), evidencia.
3. Lista de no probado y por qué.
4. Corrida live sobre >=3 papers reales con dossier adjunto.

## 11. Recursos que necesito para no detenerme

- **PDFs/licencias:** 6 para Fase 1 y 8-10 para Fase 2. Puedo descargar solo URLs abiertas (arXiv/eLife/PLOS/PMC); los de AER/CJE/Elsevier requieren que el usuario los aporte o autorice una versión preprint.
- **Docker/CI:** daemon o GitHub Actions para Fase 6. Sin esto, Fase 6 queda bloqueada.
- **Presupuesto LLM:** tope de tokens/dólares para F2/F7. Propuesta: 300k tokens/paper, 2M tokens para la corrida de 8 papers, modelos cheap para iterar.
- **Confirmación humana de etiquetas:** F2 puede avanzar con `pending_human_confirmation`, pero el recall final no es “aprobado” hasta revisión.

## 12. Criterio de parada

Se detiene en la primera tarea que requiera un recurso ausente (red, PDFs, Docker, presupuesto) y se entrega: lo hecho, tests, salida, y exactamente qué falta. No se marca como verificado nada que dependa de ese recurso.
