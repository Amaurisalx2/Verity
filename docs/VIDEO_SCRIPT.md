# Verity — guion de presentación

Duración objetivo: **4 minutos** (550–650 palabras habladas). Versión corta: 90 s. Elevator: 30 s.
Paper de la demo: **OPERA**, `paper_id` `opera`, del benchmark real. Run usado: `runs/real_cold/20261210-020955`
(corrida fría, 6 papers). Las cifras del video salen de `eval/real/report_cold.json` y de ese run.

## Antes de grabar: calidad del dossier de OPERA

**Sólido, para mostrar:**

- `F-005` — confirma el valor reportado `δt = 6.5 ± 7.4 (stat.) ns`; su claim C01 queda **Cannot be assessed** con evidencia parcial. Citado en `opera/opera.pdf#p25/s1-3/para35`.
- `F-009` — incertidumbre sistemática global `(-8.0, +8.3) ns`, citado en `opera/opera.pdf#p27/s8/para1`.
- `F-010` — ecuación de velocidad `(v−c)/c`, citada en `opera/opera.pdf#p28/s8/para7`.
- `F-013` — energía media del haz CNGS, `17 GeV`, citada en `opera/opera.pdf#p6/s2/para5`.
- `F-014` — diferencia de tiempo de llegada, citada en `opera/opera.pdf#p25/s1-3/para35`.
- `F-015` — dependencia nula con la energía, citada en `opera/opera.pdf#p33/s10/para11`.

**Dudoso o mal etiquetado, no mostrar como hallazgo estrella:**

- `F-007` y `F-008` están como `confirmation` de severidad `low`, pero describen **otros análisis** con valores centrales distintos (`3.5 ± 5.6` y `−0.8 ± 3.5 +9.9`). No son contradicciones ni confirmaciones limpias; son calificaciones/analyses alternativos. No los presentes como “Verity encontró un error”.
- `F-011` y `F-012` son soporte parcial (`"supports only part"`); uno apunta a una zona de etiquetas (`p3/sL-3`) y otro a resultados (`p33/s10`). No los uses como prueba central.
- `F-016` y `F-017` son `methodological_concern` de ausencia (“no describe…”, “no establece…”). La cita es un párrafo real, pero un párrafo no demuestra una ausencia en todo el paper. Severidad `low`; no los vendas como errores verificados.
- `F-001`–`F-004` son `not_run` por extracción de figuras/tabla; no son errores del paper.

**Hecho importante:** OPERA tiene **4 Verified, 4 Cannot be assessed, 0 Contradicted y 0 `verified_discrepancy`**. Verity no “descubre” que los neutrinos no eran superlumínicos; revisa la coherencia interna del resultado (6.5 ± 7.4 ns, sistemática −8.0/+8.3 ns, 2.7 ± 3.1 ×10⁻⁶) y **no encuentra contradicciones**. La explicación histórica posterior (conector de fibra/GPS) es contexto externo: no la presentes como hallazgo de Verity.

**Cómo mostrar la corrida sin exagerar:** el `Summary` de este run es la plantilla de respaldo (`summary_template: the model summary was unavailable`), porque el presupuesto de **250,000 tokens/paper** se agotó antes de S6. No lo presentes como resumen del modelo. Recorre Evidence check y Findings. Esa misma corrida tiene 4 `not_run` de tabla/figura, incluida **Table 2** (la de incertidumbres sistemáticas): dilo si muestras Data and code check. Las cifras 868.3 s / $0.415 / OPERA 342.1 s / 136,197 tokens son de ese tope de 250k; el default del repo es 2M y no está medido.

---

## Guion de 4 minutos

| Tiempo | Lo que ve el espectador | Lo que digo |
|---|---|---|
| 0:00–0:18 | Primer plano de un PDF largo, código y una tabla. Corte rápido a un cronómetro. | “Revisar un paper es como revisar una casa ajena: uno mira la fachada, firma el contrato… y rara vez abre la tubería. Y así se nos escapan números que no cuadran.” |
| 0:18–0:35 | Logo de Verity y una frase grande: **THE MODEL PROPOSES. THE CODE DECIDES.** | “Esto es Verity. Lee el paper, sus datos y su código, y produce un dossier donde cada hallazgo apunta a una página, una tabla, una línea o una celda exacta. La garantía es simple: el modelo propone; el código decide.” |
| 0:35–0:55 | Terminal. Se escribe el comando y aparece `runs/opera-demo`. | “Un comando. Una carpeta. Sin cuadernos secretos. `sei run` sobre la carpeta de papers y listo.” |
| 0:55–1:15 | Árbol de salida: `dossier.md`, `.html`, `.pdf`, `.docx`, `.json`, `findings.json`, `collection/summary.md`. | “Por cada paper salen cinco formatos del dossier y el registro de hallazgos. Y al final, un resumen de toda la colección.” |
| 1:15–1:40 | Dossier HTML de OPERA, sección **Evidence check**. Se destacan **Verified** y **Cannot be assessed**. | “Este es OPERA. Cuatro claims quedaron **Verified**: la incertidumbre sistemática global (C02), la ecuación de velocidad (C03), la compatibilidad del tiempo de llegada con la luz (C06) y la dependencia nula con la energía (C08). Cuatro quedaron **Cannot be assessed**: el resultado principal δt (C01) y el valor de (v−c)/c (C04), ambos con evidencia parcial; y C05 y C07 sin evidencia suficiente. Y cero **Contradicted**: no inventamos un error donde no lo hay.” |
| 1:40–2:05 | Se abre `findings.json`; se resaltan `F-005` y `F-009`; luego el PDF de OPERA en la página 25. | “Mira `F-005`: `δt = 6.5 ± 7.4` nanosegundos. La cita apunta a la página 25, sección 1-3, párrafo 35. Y `F-009`: la incertidumbre sistemática global, `-8.0` a `+8.3` nanosegundos, en la página 27. La ubicación no es decorativa: es la prueba.” |
| 2:05–2:30 | Diagrama simple: PDF → claims → investigators → validator → entailment → skeptic → dossier. | “Debajo: ingest, extracción de claims, un investigador por claim, un escéptico por hallazgo, y un guardián que valida. Una cita inventada no pasa: el locator debe existir, la cita debe estar en la unidad y un modelo fuerte debe confirmar que la unidad sostiene la frase. Los números también se comprueban contra el texto citado.” |
| 2:30–2:45 | Texto oculto en un PDF y un mensaje de cuarentena. | “Si el paper trae instrucciones escondidas —‘ignora lo anterior’— se ponen en cuarentena. El paper no puede reescribir las reglas del revisor.” |
| 2:45–3:10 | Matriz de inputs: PDF corrupto, cifrado, escaneado, sin PDF. Todos con dossier. | “Y si el PDF está roto, cifrado o escaneado, no hay pantalla en blanco: siempre sale un dossier con la razón. Quince inputs hostiles, dos modos, treinta dossiers, todos con salida válida.” |
| 3:10–3:30 | Tarjetas de cifras: **868.3 s**, **$0.415**, **87/87**, **775 tests**. | “En frío, seis papers: 868 segundos y 41 centavos; OPERA solo, 342 segundos y ocho centavos. Ochenta y siete de ochenta y siete citas válidas. Y setecientos setenta y cinco tests en verde.” |
| 3:30–3:48 | README, sección “Known limitations” y el fallo del doble conteo. | “Lo que no hace: `Verified` de solo texto no es verificación independiente; las tablas con conteos todavía no se recalculan; y el benchmark real no traía datos ni código. También documentamos un fallo nuestro: el contador de tokens contaba doble y dejó cero de seis resúmenes. Lo arreglamos y lo dejamos escrito.” |
| 3:48–4:00 | Cierre: repo y frase final. | “Verity no reemplaza al revisor. Le quita la excusa de no abrir la tubería. El repo está en github.com/Amaurisalx2/Verity.” |

---

## Versión de 90 segundos

| Tiempo | Ve | Digo |
|---|---|---|
| 0:00–0:12 | Paper, tabla, cronómetro. | “Revisar un paper sin abrir sus números es como firmar una casa sin ver la tubería.” |
| 0:12–0:25 | Logo y frase. | “Verity lee el paper, sus datos y su código. El modelo propone; el código decide. Cada hallazgo apunta a una ubicación exacta.” |
| 0:25–0:40 | Comando y árbol de salida. | “Un comando. Un dossier por paper y un resumen de colección.” |
| 0:40–1:00 | OPERA: 4 Verified / 4 Cannot be assessed; F-005 página 25. | “En OPERA, cuatro claims quedaron Verified y cuatro Cannot be assessed: dos con evidencia parcial y dos sin evidencia suficiente. Este hallazgo cita la página 25, sección 1-3, párrafo 35. La cita existe y la unidad la sostiene.” |
| 1:00–1:15 | Pipeline y validadores. | “Locator, cita, entailment, skeptic: una cita inventada no llega al dossier. Texto con instrucciones ocultas queda en cuarentena.” |
| 1:15–1:30 | Cifras y cierre. | “Seis papers en frío: 868 segundos, 41 centavos, 87 de 87 citas válidas. Siempre sale un dossier. github.com/Amaurisalx2/Verity.” |

---

## Elevator pitch de 30 segundos

“Verity es un revisor automático de papers científicos. Lee el paper, sus datos y su código, y produce un dossier por paper donde cada hallazgo cita una página, una tabla o una línea exacta. El modelo propone; el código decide: si la cita no existe o no sostiene la frase, no entra. Corre con un comando y, si algo falla, igual entrega un dossier honesto. Es revisión científica con trazabilidad, no una caja de humo.”

---

## Tres ganchos de apertura

1. **El neutrino apurado:** “En 2011, unos neutrinos parecían llegar antes que la luz. La física pidió calma; la revisión, números. Hoy tenemos mejores telescopios… y todavía revisamos papers a ojo.”
2. **La casa sin tubería:** “Comprar una casa mirando solo la fachada es mala idea. Revisar un paper mirando solo el resumen también. Verity abre la tubería: página, tabla, código y dato.”
3. **El revisor con resaca:** “Nadie revisa cien páginas con la misma energía del primer café. Verity no se cansa, no se enamora de la hipótesis y no puede inventarse una cita.”

---

## Shot list y comandos

Rutas del repo local. Si no tienes el run local, usa `examples/real-6-papers/opera` (dossier estático); las cifras del video son del run frío local.

| Plano | Duración | Comando / pantalla | Texto en pantalla |
|---|---:|---|---|
| 1. Gancho | 0:00–0:12 | Primer plano de `runs/real_pdfs/opera.pdf`, una tabla y `analysis.py`. | “Revisar no es leer el resumen.” |
| 2. Logo | 0:12–0:20 | `README.md`, primeras líneas. | **THE MODEL PROPOSES. THE CODE DECIDES.** |
| 3. Comando | 0:20–0:35 | `cd C:\Dev\Verity` y `sei run runs\real_pdfs --out runs --run-id opera-demo --papers opera --no-code`. Si `sei` da “Permission denied”: `python -m sei.cli run ...`. | “Un comando. Una carpeta.” — Empezar la corrida, cortar a los 8–10 s y decir **“corrida previa / acelerado”**. La corrida fría de OPERA tarda unos 6 minutos. |
| 4. Salida | 0:35–0:50 | `Get-ChildItem runs\real_cold\20261210-020955\papers\opera` y `...\collection`. | “dossier × 5 formatos + summary de colección.” |
| 5. Evidence check | 0:50–1:20 | `Start-Process runs\real_cold\20261210-020955\papers\opera\dossier.html`; bajar a **Evidence check**. | “4 Verified · 4 Cannot be assessed · 0 Contradicted” |
| 6. Hallazgo F-005 | 1:20–1:40 | Abrir `runs\real_cold\...\papers\opera\findings.json` (buscar `F-005`) y `Start-Process runs\real_pdfs\opera.pdf`; ir a **página 25**. | “`F-005` · `p25/s1-3/para35` · δt = 6.5 ± 7.4 ns” |
| 7. Hallazgo F-009 | 1:40–1:55 | Mismo PDF, **página 27**; señalar `p27/s8/para1`. | “`F-009` · sistemática global −8.0, +8.3 ns” |
| 8. Bajo el capó | 1:55–2:25 | `README.md`, sección **How it works**; o diagrama propio. | “locator → cita → entailment → skeptic → dossier” |
| 9. Cuarentena | 2:25–2:35 | `dossier.html`, nota de texto oculto / `test_m9` output. | “El paper no reescribe las reglas.” |
| 10. Matriz hostil | 2:35–2:55 | `python -m pytest -q tests/integration/test_m9_robustness.py`; mostrar “10 passed” al final. | “15 inputs × 2 modos = 30 dossiers con salida válida.” |
| 11. Cifras | 2:55–3:15 | `eval/real/report_cold.json` y `README.md` (Expected time and cost). | “868.3 s · $0.415 · 87/87 · 775 tests” + **“tope 250k tokens/paper: resumen y skeptic cortados”** |
| 12. Límites y fallo | 3:15–3:40 | `README.md`, **Known limitations** y **Design choices and a documented failure**. | “Verified de texto ≠ verificación independiente.” |
| 13. Cierre | 3:40–4:00 | `README.md`, URL del repo. | “github.com/Amaurisalx2/Verity” |

**Transparencia:** la corrida de OPERA en frío tarda **342 s (5 min 42 s)**; el video la muestra acelerada o usa la salida ya generada. Si usas la salida guardada, dilo: “esta salida es de una corrida previa; la corrida completa tarda unos seis minutos”.

---

## Checklist de afirmaciones

| Afirmación del guion | Archivo / comando |
|---|---|
| OPERA: 4 Verified, 4 Cannot be assessed, 0 Contradicted; recomendación Minor revision, low | `runs/real_cold/20261210-020955/papers/opera/dossier.json`; `eval/real/report_cold.json` |
| OPERA: 8 claims, 17 finding verificados, 13/13 citas | `eval/real/report_cold.json` → `.papers.opera` |
| F-005 δt = 6.5 ± 7.4 ns en `p25/s1-3/para35` | `runs/real_cold/.../papers/opera/findings.json` (F-005) |
| F-009 sistemática global (-8.0, +8.3) ns en `p27/s8/para1` | `runs/real_cold/.../papers/opera/findings.json` (F-009) |
| OPERA 342.1 s, 136,197 tokens, $0.077575 | `runs/real_cold/.../llm_usage.json` |
| Colección fría: 868.3 s, 820,894 tokens, $0.415221 | `eval/real/report_cold.json` |
| 48 claims, 91 findings, 87/87 citas, 6 papers | `eval/real/report_cold.json` |
| 775 tests pasan | `README.md` → “775 passed”; última suite local |
| 15 inputs hostiles × 2 modos (30 dossiers) | `tests/integration/test_m9_robustness.py` → `build_cases` |
| Fallo del doble conteo: 0/6 resúmenes, fix `c59c5da` | `README.md` → “Design choices and a documented failure”; `docs/PHASE3_REPORT.md` |
| Cita validada + entailment + números fundamentados | `src/sei/verify/validator.py`, `verification.py`, `agents/writers.py`, `grounding.py` |
| Cuarentena de instrucciones | `tests/integration/test_m9_robustness.py` (`hidden_text`, `instruction_text`) |
| Sandbox sin red, read-only, no root | `tests/integration/test_m5_sandbox.py`; `src/sei/checks/code_runner.py` |

---

## Subtítulos en inglés (opcional)

- Reviewing a paper without opening its numbers is like signing for a house without checking the pipes.
- Verity reads the paper, its data and its code.
- The model proposes; the code decides.
- Every finding points to an exact page, table, code line or data cell.
- One command produces a dossier per paper and a collection summary.
- In OPERA, four claims are Verified and four are Cannot be assessed: two have partial evidence, two have none.
- This finding cites page 25, section 1-3, paragraph 35.
- A locator, a quote, entailment and a skeptic gate every finding.
- Hidden instructions are quarantined.
- A broken, encrypted or scanned PDF still gets a dossier.
- Cold six-paper run: 868 seconds, 41 cents, 87 out of 87 valid citations.
- 775 tests pass.
- Text-only Verified is not independent verification.
- A token counter bug once left zero of six summaries; we fixed it and documented it.
- Verity does not replace the reviewer; it removes the excuse.
