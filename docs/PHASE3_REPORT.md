# Fase 3 - presupuesto y errores del proveedor

Fecha: 2026-12-09. Evidencia: `runs/real_live/20261209-234608` (antes) y `runs/real_live2/20261210-000155` (despues).

## Causa raiz

El primer run live fallo en claims/evidence con HTTP 402 `in_flight_budget_exhausted` de OpenRouter. Cada llamada pedia `max_tokens=32768` y habia hasta 8 llamadas concurrentes; el credito en vuelo se agotaba. No era el tope de tokens del ledger (326k de 1.5M).

Ademas, BICEP2 agoto el timeout de ingest de 120 s. Medido solo: `parse_pdf` tarda 119,16 s (26 paginas, 525 unidades, 115 referencias). El perfil muestra que el coste esta en `pdfplumber.find_tables` (~80 s) y extraccion de texto de PyMuPDF (~77 s), no en el codigo de columnas/referencias anadido en Fase 1.

## Cambios

- `LLMRequest.max_output_tokens` y mapa por etapa en `llm/provider.py`, calibrado con los maximos observados:
  claims 4096, evidence 12288, entailment 4096, skeptic 2048, methodology 12288, summary 2048, collection_tag 12288, question/instruction 512, check 256.
- `TokenLedger.reserve`/`settle`: antes de cada llamada se reserva `entrada estimada + max_output + 1500/imagen`; las llamadas en vuelo no pueden sobrepasar el tope. `settle` sustituye la reserva por el uso medido, en una sola seccion critica.
- HTTP 402 se trata como reintentable; se honra `Retry-After` (hasta 30 s) y se anade jitter.
- `max_concurrent_llm_calls` baja de 8 a 4.
- `pdf_timeout_seconds` sube de 120 a 300 para PDFs grandes; el parser no se hizo mas lento en esta sesion.

## Antes / despues

| Metrica | Run invalido | Run valido |
|---|---:|---:|
| Claims | 23 | 47 |
| Papers con 0 claims | 3 | 0 |
| Findings verificados | 21 | 91 |
| Citas validas | 11/11 | 88/88 |
| Tokens | 326.073 | 656.004 |
| Tiempo | 290 s | 892 s |
| Presupuesto | 1,5M | 1,5M (no excedido) |

Ningun paper excedio 250k tokens; el maximo fue 161.877 (elife_rpcb). El run completo uso 656.004 de 1.500.000.

## Tests

- `tests/unit/test_provider_client.py`: 32 passed. Incluye 402 reintentado, cap por etapa, reserva que bloquea antes de HTTP, y `settle` que sustituye la reserva.
- `tests/unit/test_events.py`: 1 passed (Fase 8).
- `tests/unit/test_scheduler_cycle.py`: 1 passed (Fase 8).
- Suite completa: 748 passed, 14 skipped, 1 warning in 795.52s (0:13:15). Los 14 skipped son Docker.

## No medido / parcial

- No hay presupuesto duro **por etapa** (p. ej. claims 25%, evidence 50%): el tope sigue siendo por paper/run. El orden ya prioriza claims, pero una etapa temprana puede consumir la mayor parte.
- El deadline por paper existe (900 s) pero el run valido tardo 892 s; esta al limite.
- No se probo un 402 persistente sin creditos: se reintenta y, si falla, el paper degrada a dossier completo.


## Correccion posterior: doble conteo y resumenes

El primer rerun (`real_live2`) agotaba el presupuesto antes de S6 aunque `llm_usage.json` mostraba 137k-161k por paper: `settle` y `ledger.add` contaban la misma llamada dos veces. Se elimino el `add` duplicado; el run final `real_live4` produce **6/6 resumenes**.

| Run | Modo | Tokens | s | Resumenes | Findings |
|---|---|---:|---:|---:|---:|
| real_live2 | fresco | 656.004 | 892,1 | 0/6 | 91 (1 dup) |
| real_live4 | cache | 42.412 | 145,7 | 6/6 | 89 (0 dup) |

El coste/tiempo representativo es el fresco; el final reutiliza la cache para completar dossiers. Ningun paper excedio 350k en el run final.
