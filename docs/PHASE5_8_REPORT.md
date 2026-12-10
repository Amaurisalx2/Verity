# Fases 5-8: estado real

Fecha: 2026-12-09. Este archivo separa lo verificado de lo que sigue sin medir; no declara aprobado nada no ejecutado.

## Fase 5 - prosa

- El resumen se genera por frases y `write_summary` descarta toda frase cuyo `unit_id` no este en las unidades del prompt; cada frase conserva su locator.
- Tests existentes: `tests/unit/test_writers.py` cubre frases sin unidad, unidades fuera del input, limite de palabras y recorte.
- Si el modelo de resumen falla, se usa una plantilla determinista con una frase citada por claim principal (`template_summary`). Test: `test_writers.py` 8 passed.
- **No implementado:** entailment por frase. La validacion es de locator, no de que la frase se siga de la unidad.

## Fase 6 - codigo y Docker

- 14 tests Docker saltados: no hay daemon en esta maquina (`741 passed, 14 skipped`).
- La degradacion a revision estatica esta implementada en `checks/code_runner.py` (`sandbox_unavailable`); no se ejecuto un contenedor real.
- **No medido:** limites de red/escritura/usuario dentro del contenedor, y el test end-to-end tipo 11 con modelo scripted que fuerce `Not supported`.

## Fase 7 - honestidad

- `eval/real/report.json` incluye `not_measured`; el informe de Fase 2 separa recall por keywords de recall humano.
- **No medido:** tipos I03, I09, I11, I15 y los que dependen de Docker o de modelo; falsas alarmas humanas sobre papers limpios y decoys.

## Fase 8 - robustez y observabilidad

- `EventSink`: secuencia compartida por archivo con lock de modulo; dos sinks sobre el mismo archivo producen seq 1,2,3 sin duplicados. Test: `tests/unit/test_events.py`.
- Deteccion de ciclos del DAG con Kahn en `PaperScheduler.run`; un ciclo marca las tareas `blocked` con razon `dependency cycle`. Test: `tests/unit/test_scheduler_cycle.py`.
- Reintentos: 402/408/409/425/429, `Retry-After` y jitter.
- `llm_calls.jsonl` registra `agent` e `instance` (investigator/skeptic y el claim o finding concreto) sin cambiar la clave de cache. Tests: `test_provider_client.py` y `test_agent_runtime.py`.
- `isolated_ingest=False` emite un aviso en `document.parsed` (`isolation: in-process`, `notice`) y una nota del dossier. Test: `test_m1_acceptance.py`.
- **Pendiente:** cache sin revision de proveedor ni TTL.
