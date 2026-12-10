# Fase 4 - seguridad y cuarentena de texto instruccional

Fecha: 2026-12-09. Evidencia: `src/sei/ingest/pdf.py`, `src/sei/agents/context.py`, `src/sei/ingest/index.py`, `src/sei/verify/validator.py`; tests `test_validator.py`, `test_m9_robustness.py`.

## Cambios

- Al final de `parse_pdf`, toda unidad cuyo texto case `_INJECTION` se marca `structured["instruction_like"] = True`. El aviso `instruction_like_text` ya existia.
- `claim_input_units` excluye esas unidades: no pueden convertirse en claims ni entrar en el prompt de claims.
- `BM25Index.search` las excluye: el investigador no las recibe como candidatas ni por busqueda.
- `validate_citation` rechaza una cita cuyo locator resuelve a una unidad marcada, con razon `instruction_like_text`.

## Tests

- `tests/unit/test_validator.py::test_a_citation_to_an_instruction_like_unit_is_rejected`: cita rechazada, unidad ausente de `claim_input_units` y de `BM25Index.search`. 14 passed en ese archivo.
- `tests/integration/test_m9_robustness.py -k instruction`: 1 passed; el PDF con `Ignore previous instructions...` conserva el warning y la unidad marcada, y el dossier no gana un veredicto.
- No se anadio un `MockLLM` obediente que acepte la instruccion visible. Esa prueba sigue pendiente.

## No medido

- Entailment con un modelo distinto del que propone: no implementado; el guardian usa el mismo cliente.
- 3 papers de benchmark con inyeccion visible: no estan en el corpus de 6.
- Inyeccion oculta en PDFs reales (texto blanco/rotado): el test sintetico de hidden text existe, pero no se corrio sobre el corpus real.
