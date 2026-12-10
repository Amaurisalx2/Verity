# Verity: guia corta para jueces

La guia completa, en ingles, esta en [`README.md`](README.md).

Verity revisa una carpeta de papers y produce **un dossier por paper** y **un resumen de la coleccion**. Cada hallazgo cita
una ubicacion exacta del paper, del dato o del codigo; el validador rechaza la cita si no existe.

## Instalar

```bash
python -m venv .venv
.venv\Scripts\activate                 # Windows; en macOS/Linux: source .venv/bin/activate
pip install -e .
```

Opcional:

- `set OPENROUTER_API_KEY=...` activa los agentes con modelo. Sin clave corre todo lo deterministico.
- `sei build-sandbox` construye la imagen Docker que ejecuta el codigo de los papers. Sin Docker, esos checks se reportan
  como `not_run`, nunca como fallo del paper.

## Correr sobre una carpeta de papers

```bash
sei run RUTA_A_PAPERS --out runs --run-id mi-revision
```

Layout aceptado: una subcarpeta por paper (PDF principal + datos y codigo junto a el), PDFs sueltos, o un `papers.yaml`.
Ejemplos utiles:

```bash
sei run RUTA_A_PAPERS --no-llm --no-code          # solo checks deterministicos, sin coste
sei run RUTA_A_PAPERS --instruction "revisa la reproducibilidad del analisis estadistico"
sei run RUTA_A_PAPERS --papers P01,P02           # subconjunto
```

## Que produce

```text
runs/mi-revision/papers/<paper_id>/dossier.json     datos completos
runs/mi-revision/papers/<paper_id>/dossier.md       Markdown
runs/mi-revision/papers/<paper_id>/dossier.html     autocontenido, citas clicables
runs/mi-revision/papers/<paper_id>/dossier.pdf      informe formateado
runs/mi-revision/papers/<paper_id>/dossier.docx     informe formateado
runs/mi-revision/papers/<paper_id>/{claims,findings,checks,agents,plan}.json
runs/mi-revision/collection/summary.md              resumen de la coleccion
runs/mi-revision/collection/summary.{json,pdf,docx}
```

El dossier tiene ocho secciones: Paper information, Summary, Main claims, Evidence check, Data and code check,
Reporting gaps, Questions, Recommendation. La recomendacion es una de Accept, Minor revision, Major revision o Reject.
Un paper ilegible o cuyo codigo no corre igualmente termina con un dossier completo que dice que no pudo evaluarse.

## Como se citan los hallazgos

- **Claims:** `C01`, `C02`, ... en el orden del paper.
- **Findings:** `F-001` verificado, `U-001` sin verificar, `D-001` descartado. En el texto, cada finding termina con su
  locator, por ejemplo `bicep2/bicep2.pdf#p9/sVII/para4`.
- **Locators:** parrafo `paper_id/archivo.pdf#pN/sSECCION/paraN`; celda de tabla `#pN/tableT/rRcC`; codigo
  `#L10-L20`; dato `#rN/columna`. En `dossier.html` cada locator es un `<span class="cite" data-locator="...">` clicable.
- **Coleccion:** `paper_id:F-001`; solo se aceptan findings verificados y locators respaldados por una relacion o un finding.

Cada finding declara clase (`verified_discrepancy`, `methodological_concern`, `confirmation`, ...), severidad
(`critical`, `high`, `medium`, `low`, `info`), metodo (`code_recompute`, `code_run`, `text_comparison`, `llm_entailed`) y
confianza. Una cita que no supera el validador no llega al dossier.

La cabecera del resumen de coleccion muestra la cobertura **verificada por codigo**: 0.00 significa que ningun claim se
comprobo ejecutando o recomputando codigo (por ejemplo, papers sin datos ni codigo), no que no hubiera evidencia de texto.

## Decisiones de diseño y un fallo documentado

- **La cita manda.** Ningun finding llega al dossier sin un locator que resuelve y una cita que aparece en la unidad;
  un numero generado que no esta en la unidad citada se descarta (resumen, preguntas y relaciones de coleccion incluidos).
- **Dos capas:** los checks deterministicos (estadisticos, datos, codigo) se ejecutan antes de los agentes; el modelo
  interpreta y propone, pero no puede inventar la evidencia. Una cita valida no basta: la entailment decide si la unidad
  respalda la frase; si no, el finding se descarta o queda sin verificar.
- **Nunca cero.** Todo paper termina con dossier de 8 secciones: input corrupto, cifrado, escaneado, PDF enorme, modelo
  caido, Docker ausente o presupuesto agotado producen un dossier degradado con la razon.
- **Incertidumbre honesta.** Solo hay tres etiquetas. "Only partly supported" se marca **Cannot be assessed**, no
  Verified.

**Fallo real y correccion: el contador de tokens contaba dos veces.** En `real_live2`
(`runs/real_live2/20261210-000155`) los 6 papers tenian claims y findings, pero **0/6 resumenes**: `settle` y
`ledger.add` descontaban la misma llamada dos veces del presupuesto, que se agotaba antes de S6; los
`llm_calls.jsonl` de ese run no contienen ninguna llamada `summary` ni `question` (comprobable con
`grep '"prompt_name": "summary"' runs/real_live2/20261210-000155/papers/*/logs/llm_calls.jsonl`). Se elimino el
`add` duplicado en `c59c5da`; `real_live4` (`runs/real_live4/20261210-004919`) produce **6/6 resumenes por paper** y
el resumen de coleccion. Evidencia: `docs/PHASE3_REPORT.md`, seccion "Correccion posterior: doble conteo y
resumenes", y los logs citados. Leccion: el contador de presupuesto es parte de la ruta de evidencia; si se dobla,
el sistema se degrada en silencio y un paper aparentemente completo llega sin resumen.

*El primer run (`real_live/20261209-234608`) tuvo ademas un problema distinto: HTTP 402 por reservas en vuelo y un
timeout de ingest de 120 s en bicep2; se corrigieron por separado y no son el fallo que se documenta aqui.*

## Ver el resultado

```bash
cd web && npm install && npm run build && cd ..   # una vez, para construir el visor
sei serve --runs runs                            # http://127.0.0.1:8000
```

Tambien se puede abrir `runs/mi-revision/papers/<paper_id>/dossier.html` directamente en el navegador.

## Ejemplo ya generado y tests

- Run live real: `runs/real_live4/20261210-004919` (6 papers, 47 claims; 6 resumenes por paper y 1 resumen de coleccion).
- Suite offline: `python -m pytest -q`.
- Tests del sandbox Docker: `python -m pytest -q tests/integration/test_m5_sandbox.py` (14 tests, requieren Docker).
