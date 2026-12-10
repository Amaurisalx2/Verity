# Verity — guion de presentación

Guion en prosa, sin marcas de tiempo. Duración natural: **4 a 5 minutos**. Si el límite es menor, usa la versión de
90 segundos del final y conserva la demo de OPERA, el diferenciador y el cierre.

Paper de la demo: **OPERA**, `paper_id` `opera`, del benchmark real. Run usado: `runs/real_cold/20261210-020955`
(corrida fría, 6 papers). Las cifras salen de `eval/real/report_cold.json` y de ese run.

---

## Apertura

**[Plano: un PDF largo, una tabla y un script. Un cronómetro corriendo.]**

Revisar un paper es como revisar una casa ajena: uno mira la fachada, firma el contrato y rara vez abre la tubería. En
un paper, la fachada es el resumen; la tubería son las tablas, los datos, el código y las incertidumbres. Y ahí es
donde se escapan los números que no cuadran.

Nosotros construimos Verity para abrir esa tubería.

## Qué es y cuál es el diferenciador

**[Plano: logo de Verity y la frase “THE MODEL PROPOSES. THE CODE DECIDES.”]**

Verity no es un resumen automático. Es un revisor que lee el paper, sus datos y su código, extrae las afirmaciones
principales y produce un dossier por paper. Cada hallazgo apunta a una página, una tabla, una línea de código o una
celda de datos. La garantía es una sola frase: **el modelo propone, el código decide**.

Eso significa que una cita no puede entrar porque “suena bien”. El locator tiene que existir; la cita tiene que
aparecer en esa unidad; un chequeo de entailment tiene que aceptar que la unidad sostiene la frase; y si la frase
incluye un número, ese número tiene que estar en el texto citado. Si algo falla, el hallazgo se descarta o queda
marcado como no verificado. No mostramos una cita inventada para llenar la pantalla.

El segundo diferenciador es el juicio: solo usamos tres etiquetas para un claim, **Verified**, **Contradicted** y
**Cannot be assessed**. “Parcialmente respaldado” no es un Verified disfrazado: es un Cannot be assessed con una nota.
Preferimos decir “no alcanza la evidencia” antes que adivinar.

## La demo: OPERA

**[Plano: dossier.html de OPERA, sección Evidence check.]**

Este es OPERA, el paper del neutrino que parecía llegar antes que la luz. Verity revisó la coherencia interna del
resultado: el `δt` de 6.5 ± 7.4 nanosegundos, la incertidumbre sistemática de −8.0 a +8.3 nanosegundos, y el
`(v−c)/c` de 2.7 ± 3.1 ×10⁻⁶.

El resultado es honesto: **cuatro claims Verified** —la incertidumbre sistemática global (C02), la ecuación de
velocidad (C03), la compatibilidad del tiempo de llegada con la luz (C06) y la dependencia nula con la energía
(C08)— y **cuatro Cannot be assessed**. De esos cuatro, el resultado principal `δt` (C01) y el valor de `(v−c)/c`
(C04) tienen **evidencia parcial**; C05 y C07 no tienen evidencia suficiente. Y hay **cero Contradicted** y cero
`verified_discrepancy`.

No vendemos que Verity “descubrió” el error de OPERA. Lo que mostramos es que Verity no inventó una contradicción:
revisó los números y las fuentes, y dijo exactamente cuánto aguanta la evidencia.

**[Plano: findings.json, F-005 y F-009; luego el PDF de OPERA en la página 25.]**

Mira `F-005`: el valor `δt = 6.5 ± 7.4` nanosegundos, citado en la página 25, sección 1-3, párrafo 35. Y `F-009`:
la incertidumbre sistemática global, `-8.0` a `+8.3` nanosegundos, en la página 27. La ubicación no es decoración: es
la prueba. Por eso Traceability vale 25 puntos y es el primer desempate.

## Cómo funciona el algoritmo

**[Plano: diagrama PDF → claims → investigators → validator → entailment → skeptic → dossier.]**

Por cada paper, Verity construye un grafo de tareas con dependencias, no una cadena fija de prompts. Primero hace
ingest del PDF, suplementos, datos y código. Después extrae los claims. Luego un planificador decide qué revisar.
En la fase de verificación corren en paralelo trabajos distintos: el Statistical Auditor, el Data Auditor, el
Reproducibility Agent, el Methodology Auditor y la búsqueda de evidencia. Hasta cuatro papers corren a la vez; cada
tarea tiene su propio estado, su propio scratch y su propio output. Si una falla, el paper no se cae: esa tarea queda
`failed` o `not_applicable`, y el resto continúa.

El runtime de los agentes es propio: `agents/runtime.py` implementa el bucle de acciones `search`, `read`, `checks` y
`finish`. No hay un framework de agentes detrás; `pyproject.toml` trae pydantic, httpx, pandas y las librerías
científicas, y el grafo vive en `pipeline/tasks.py` y `pipeline/scheduler.py`, con hilos y estados en `tasks.json`.

La parte de evidencia no es un solo agente leyendo todo. Es **un investigador por claim**, hasta ocho en paralelo
(`agents.workers: 8`), aunque las llamadas al modelo se limitan a cuatro simultáneas
(`budgets.max_concurrent_llm_calls: 4`). Cada investigador empieza con candidatos que elige código —referencias
cruzadas y búsqueda BM25— y puede buscar más, leer una unidad o consultar los checks deterministas antes de proponer
un edge. Si no encuentra nada, se lanza un segundo investigador con más esfuerzo.

Después, el skeptic desafía **los hallazgos verificados que dependen de lectura del modelo**; no desafía un `not_run`
ni una confirmación que código recomputó o ejecutó, porque la aritmética y la ejecución no son opiniones. Una
discrepancia encontrada por código sí se desafía. En OPERA, además, el pase de skeptic se cortó por el tope de
250,000 tokens, así que no todos los hallazgos fueron desafiados. El **Evidence Guardian** valida las citas, ejecuta
entailment, aplica el skeptic y fusiona todo en un orden fijo, para que el resultado no dependa de qué agente terminó
primero.

## Nuestro propio harness

**[Plano: `eval/inject.py`, `eval/score.py`, `eval/real/run_real.py`.]**

No probamos esto “a ojo”. Construimos nuestro propio harness de evaluación. `eval/inject.py` genera papers
sintéticos con un error inyectado de distintos tipos —un tamaño de muestra, un p-valor, una tabla, un código, una
constante— y sabe dónde debería quedar el locator. `eval/score.py` mide recall, validez de citas, precisión de
locators, calibración y falsas alarmas. `eval/real/run_real.py` corre el benchmark real con manifiesto y SHA-256 de
cada PDF. Además tenemos pruebas adversariales —una cita real que no sostiene la frase, un locator inexistente, un
número inventado, un archivo de código inventado— y una matriz de inputs hostiles: PDF corrupto, cifrado, escaneado,
sin PDF, con basura al lado. En todos los casos sale un dossier válido.

Ese harness es parte del producto: nos permite decir qué mejora y qué no, en lugar de confiar en la sensación de que
“el modelo respondió bien”.

## Por qué puede ganar

**[Plano: tabla de la rúbrica y README.]**

La rúbrica pone Review quality 30, Traceability 25, Judgment 10, Speed y Cost 10 cada uno, Reproducibility 10 y
Writeup 5, y dice que el primer desempate es Traceability. Verity está construido en ese orden. La trazabilidad no es
un adorno: es la puerta de entrada. El juicio no es “todo verificado”: es `Cannot be assessed` cuando la evidencia es
parcial. La reproducibilidad es un comando y un dossier por paper, sin cuadernos ni pasos manuales. La velocidad y el
coste se miden, no se prometen.

En frío, seis papers: 868.3 segundos, 41 centavos, 87 de 87 citas válidas. OPERA solo: 342 segundos y 136,197 tokens.
Y 775 tests pasan. Esas cifras son de la corrida con tope de 250,000 tokens por paper; el default del repo es más
grande y no está medido, y lo decimos.

## Honestidad y límites

**[Plano: README, “Known limitations” y el fallo documentado.]**

Lo que no hacemos: `Verified` de solo texto no es verificación independiente; las tablas con conteos todavía no se
recalculan; el parser puede perder encabezados en layouts raros; y el benchmark real de seis papers no traía datos ni
código. Los checks de datos y código se ejercieron en el benchmark sintético y en un fixture con datos y código, no
en los papers reales; ese camino en vivo sigue sin probarse. También nos pasó un fallo real: el contador de tokens
contaba doble y dejó cero de seis resúmenes. Lo arreglamos y lo documentamos en el README. Eso no es una debilidad
escondida; es la clase de cosa que un revisor honesto tiene que contar.

## Cierre

**[Plano: URL del repo.]**

Verity no reemplaza al revisor. Le quita la excusa de no abrir la tubería. El repo está en
**github.com/Amaurisalx2/Verity**.

---

## Versión de 90 segundos, en prosa

Revisar un paper sin abrir sus números es como firmar una casa sin ver la tubería. Verity lee el paper, sus datos y
su código, y produce un dossier donde cada hallazgo apunta a una página, una tabla, una línea o una celda exacta. El
modelo propone; el código decide.

En OPERA, cuatro claims quedaron **Verified** y cuatro **Cannot be assessed**: dos con evidencia parcial y dos sin
evidencia suficiente. Cero **Contradicted**. Este hallazgo cita la página 25, sección 1-3, párrafo 35; la cita existe
y la unidad la sostiene.

Debajo hay un grafo de tareas con trabajos distintos que corren en paralelo, un investigador por claim, un skeptic
por hallazgo y un guardián que valida. Una cita inventada no entra. Texto con instrucciones ocultas queda en
cuarentena. Y si el PDF está roto, cifrado o escaneado, igual sale un dossier con la razón.

En frío: seis papers, 868 segundos, 41 centavos, 87 de 87 citas válidas. Verity no reemplaza al revisor; le quita la
excusa. github.com/Amaurisalx2/Verity.

## Elevator pitch de 30 segundos

Verity es un revisor automático de papers científicos. Lee el paper, sus datos y su código, y produce un dossier por
paper donde cada hallazgo cita una página, una tabla o una línea exacta. El modelo propone; el código decide: si la
cita no existe o no sostiene la frase, no entra. Corre con un comando y, si algo falla, igual entrega un dossier
honesto. Es revisión científica con trazabilidad, no una caja de humo.

---

## Qué mostrar y qué no

**Sólido para la demo:** `F-005` (δt = 6.5 ± 7.4 ns, `p25/s1-3/para35`), `F-009` (sistemática global −8.0/+8.3 ns,
`p27/s8/para1`), `F-010` (ecuación de velocidad, `p28/s8/para7`), `F-013` (17 GeV, `p6/s2/para5`), `F-014` (tiempo de
llegada, `p25/s1-3/para35`) y `F-015` (dependencia nula con la energía, `p33/s10/para11`).

**No mostrar como hallazgo estrella:** `F-007` y `F-008` (análisis alternativos etiquetados como confirmation low),
`F-011` y `F-012` (soporte parcial), `F-016` y `F-017` (concerns de ausencia) y `F-001`–`F-004` (`not_run` de
extracción). No son contradicciones.

**Cuidado con el resumen:** en este run el `Summary` es la plantilla de respaldo porque el presupuesto de 250k
tokens/paper se agotó; no lo presentes como resumen del modelo. La misma corrida tiene cuatro `not_run`, incluida
Table 2. Las cifras 868.3 s / $0.415 / OPERA 342.1 s son de ese tope de 250k; el default de 2M no está medido.

---

## Tomas y comandos, en orden (sin tiempos)

1. Primer plano de `runs/real_pdfs/opera.pdf`, una tabla y `analysis.py`. Texto: “Revisar no es leer el resumen.”
2. `README.md`, frase **THE MODEL PROPOSES. THE CODE DECIDES.**
3. Terminal: `cd C:\Dev\Verity` y
   `sei run runs\real_pdfs --out runs --run-id opera-demo --papers opera --no-code`.
   Si `sei` da “Permission denied”: `python -m sei.cli run ...` con los mismos argumentos. Empieza la corrida, corta a
   los pocos segundos y di **“corrida previa / acelerado”**. La corrida fría de OPERA tarda unos 6 minutos.
4. `Get-ChildItem runs\real_cold\20261210-020955\papers\opera` y `...\collection`.
5. `Start-Process runs\real_cold\20261210-020955\papers\opera\dossier.html`; baja a **Evidence check**.
6. `findings.json`, busca `F-005`; abre `runs/real_pdfs/opera.pdf` en la página 25.
7. Mismo PDF, página 27, `F-009`.
8. `README.md`, sección **How it works**.
9. `python -m pytest -q tests/integration/test_m9_robustness.py`; al final debe decir **10 passed**.
10. `eval/real/report_cold.json` y `README.md`; muestra 868.3 s, $0.415, 87/87, 775 tests y el aviso del tope de 250k.
11. `README.md`, **Known limitations** y **Design choices and a documented failure**.
12. Cierre con `github.com/Amaurisalx2/Verity`.

## Checklist de afirmaciones

| Afirmación | Fuente |
|---|---|
| OPERA: 4 Verified (C02, C03, C06, C08), 4 Cannot be assessed, 0 Contradicted, 0 discrepancy | `runs/real_cold/20261210-020955/papers/opera/dossier.json`; `eval/real/report_cold.json` |
| C01 y C04 parciales; C05 y C07 sin finding | `.../papers/opera/dossier.json` → `claim_verdicts` |
| OPERA: 8 claims, 17 findings, 13/13 citas, Minor revision low | `eval/real/report_cold.json` → `.papers.opera` |
| F-005 δt y F-009 sistemática; locators p25/p27 | `.../papers/opera/findings.json` |
| OPERA 342.1 s, 136,197 tokens, $0.077575 | `runs/real_cold/.../llm_usage.json` |
| Colección: 868.3 s, 820,894 tokens, $0.415221, 87/87 | `eval/real/report_cold.json` |
| 775 tests | `README.md`; última suite local |
| 15 inputs × 2 modos = 30 dossiers | `tests/integration/test_m9_robustness.py` → `build_cases` |
| 10 tests en m9 | `pytest --collect-only -q tests/integration/test_m9_robustness.py` |
| Fallo del doble conteo, 0/6 resúmenes, fix `c59c5da` | `README.md`; `docs/PHASE3_REPORT.md` |
| Validación de cita, entailment, números, cuarentena | `src/sei/verify/validator.py`, `verification.py`, `src/sei/grounding.py`; `test_m9_robustness.py` |
