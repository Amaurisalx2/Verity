# Verity --- Scientific Evidence Intelligence

## Product Vision, System Architecture, Agent Organization, Workflow, and Experience Specification

> **Working name:** Verity\
> **Product category:** AI-powered scientific paper review and
> evidence-verification platform\
> **Tagline:** Every claim deserves proof.\
> **Document purpose:** Define the complete product concept, system
> behavior, user experience, review methodology, agent responsibilities,
> and implementation expectations. This is a product and architecture
> specification for the coding agent---not an implementation guide. It
> intentionally contains no application code.

------------------------------------------------------------------------

# 1. Executive Summary

Verity is an AI-powered scientific review system that investigates
research papers, checks the evidence behind their claims, verifies
numerical and statistical consistency, examines supplied data and code,
and produces traceable review dossiers.

The central idea is simple:

**Verity does not merely ask an LLM to read a paper and write a review.
It turns claims, evidence, and verification results into structured
objects that can be inspected, challenged, and traced back to their
exact sources.**

A user uploads one or more scientific papers and any available
supplementary material. They can then describe the review they want
through a voice-first interface. A Lead Investigator interprets the
request, creates an investigation plan, and coordinates a team of
specialized agents.

The system progresses through three visible phases:

1.  **Investigation** --- Understand the paper, extract its claims,
    methods, results, figures, tables, and available supplementary
    materials.
2.  **Evidence & Verification** --- Connect each claim to evidence,
    check methodology and numerical consistency, inspect datasets,
    attempt code reproduction, and independently challenge findings.
3.  **Dossier Generation** --- Convert validated findings into a
    structured review dossier, author questions, a recommendation,
    and---when multiple papers are provided---a collection-level
    summary.

The experience should feel like an AI research command center rather
than a conventional document chatbot. A dynamic particle sphere is the
central visual identity. It responds to voice input and changes behavior
as the investigation progresses. Specialized agents become visible as
they are deployed, and their actual work is streamed into the interface
in real time.

The product must prioritize scientific integrity over theatrical AI
behavior. Every visible task, status, result, and animation must
correspond to real system activity. Verity must be comfortable saying
**"Cannot be assessed"** when the available evidence is insufficient.

------------------------------------------------------------------------

# 2. Product Goals

## 2.1 Primary goals

-   Review scientific papers systematically and consistently.
-   Identify the paper's main claims and evaluate whether the presented
    evidence supports them.
-   Trace every finding to a specific paper and precise source location.
-   Detect contradictions, numerical inconsistencies, statistical
    problems, and reporting gaps.
-   Inspect supplementary datasets and code when supplied.
-   Recompute reported results when the available data permits it.
-   Attempt to reproduce computational results in a controlled
    environment.
-   Produce an understandable, structured dossier for each paper.
-   Compare findings across a collection of papers.
-   Make the review process transparent: users should understand what
    was checked, what was found, and what could not be checked.

## 2.2 Secondary goals

-   Provide a memorable voice-first product experience.
-   Let users observe the research process as it happens.
-   Make findings and supporting evidence explorable rather than hiding
    everything in a final report.
-   Allow users to ask follow-up questions about the completed review.
-   Build trust through precise citations, explicit uncertainty, and
    visible verification status.

## 2.3 Non-goals

Verity should not:

-   Pretend that an LLM can establish scientific truth from text alone.
-   Guarantee that a paper is correct, fraudulent, or reproducible.
-   Treat a valid citation as proof that the cited material supports a
    claim.
-   Treat successful code execution as proof that the underlying
    research is scientifically valid.
-   Treat code that fails to run as evidence that the paper is wrong.
-   Invent missing methods, data, or author intentions.
-   Make accusations of misconduct based only on inconsistencies.
-   Display fake agent activity, fake progress, or fabricated
    verification results.
-   Replace expert peer review. It should provide a rigorous,
    evidence-based review aid.

------------------------------------------------------------------------

# 3. Core Product Principles

## 3.1 Claims are structured objects, not paragraphs

The fundamental unit of Verity is a **finding**: a structured object
containing a claim, a verdict, reasoning, evidence references,
verification results, and confidence information.

A finding should be independently inspectable. It must not exist only as
a sentence in an LLM-generated report.

Each finding should conceptually include:

-   Unique finding and claim identifiers.
-   Paper identifier.
-   Claim text.
-   Claim category.
-   Verdict.
-   Severity or importance.
-   Explanation and reasoning.
-   Evidence references.
-   Exact source locators.
-   Verification methods performed.
-   Verification outcomes.
-   Confidence and its basis.
-   Review status, such as pending, verified, challenged, or rejected.
-   Dependencies on other findings or source material.

The coding agent should design the actual data model and validation
rules.

## 3.2 Separate citation validity from evidence relevance

These are two different checks:

1.  **Citation validity:** Does the referenced page, section, figure,
    table, cell, file, or code range exist? Does the quoted text or
    extracted value match the source?
2.  **Evidence relevance:** Does that source actually support,
    contradict, or qualify the claim?

The first can often be checked deterministically. The second requires
contextual reasoning and should be reviewed by specialized verification
logic.

A citation that exists is not automatically a good citation.

## 3.3 Prefer precision and honest uncertainty

Verity should avoid turning weak evidence into confident conclusions.
When it cannot evaluate a claim, it should say so.

The system should distinguish:

-   A verified contradiction.
-   A likely problem requiring human review.
-   A missing detail that prevents assessment.
-   A check that could not be performed because required material was
    unavailable.
-   A check that was attempted but failed for technical reasons.

## 3.4 Reproducibility is not correctness

A script may reproduce a published number while the study design or
interpretation remains flawed. Conversely, a script may fail because
dependencies, data, or environment details are missing even if the
paper's result is correct.

Verity must report these dimensions separately.

## 3.5 Every important result must be traceable

A user should be able to move from a dossier finding to the precise
source location that supports it.

Where possible, source references should include:

-   Paper identifier.
-   Printed page number and PDF page index.
-   Section and subsection.
-   Paragraph or text block.
-   Figure or table identifier.
-   Table row and column, when available.
-   Supplementary filename and location.
-   Code filename and line range.
-   Dataset filename, sheet, column, row range, or relevant record
    identifiers.
-   Physical PDF coordinates or bounding boxes to support highlighting.

Logical locators and physical PDF positions should both be retained.
Page numbers alone are not sufficient because printed page numbering may
differ from the PDF's internal page index.

------------------------------------------------------------------------

# 4. User Experience Overview

## 4.1 The overall experience

The product should feel like commissioning an autonomous research team.

The user arrives at a calm, minimal interface dominated by a slowly
moving particle sphere. They add a paper, optionally add supplementary
files, and describe the task using their voice.

The Lead Investigator acknowledges the request, translates it into an
investigation plan, and deploys the appropriate agents. As the review
progresses, the interface evolves from a focused voice-and-upload
experience into a live research workspace.

The three phases should be visually obvious:

1.  Investigation
2.  Evidence & Verification
3.  Dossier Generation

The user should always understand which phase is active, what is
happening now, and what has already been completed.

## 4.2 Initial screen

The first screen should be intentionally minimal.

Primary elements:

-   Large animated particle sphere at the center.
-   Clear product identity and a concise explanation of what Verity does.
-   Paper upload area.
-   Supplementary material upload option.
-   Microphone / voice interaction control.
-   A restrained text input alternative for users who do not want to
    speak.
-   A subtle indication that multiple papers can be reviewed together.

The sphere should be the visual focal point. Avoid filling the opening
screen with dashboard panels, navigation, charts, or agent cards before
the user starts an investigation.

## 4.3 Upload experience

Support:

-   One or more research PDFs.
-   Supplementary ZIP archives.
-   Individual supplementary files where practical.
-   Data files such as CSV and common spreadsheet formats.
-   Source code and project files.
-   Relevant documentation such as README files or environment
    specifications.

The interface should clearly show:

-   Which files were added.
-   File type and size.
-   Upload and processing status.
-   Whether a file was successfully parsed.
-   Whether a file is supplementary material for a particular paper.
-   Any unsupported or unreadable files.

The system should not silently ignore files it cannot process.

## 4.4 Voice-first instructions

The user presses the microphone control and speaks naturally. Example:

> "Review this paper thoroughly. Focus on whether the statistical
> results support the main conclusions, check the supplementary dataset
> for inconsistencies, and try to reproduce the main analysis if the
> code is available."

The experience should:

1.  Animate the sphere into its listening state.
2.  Capture audio.
3.  Display a live or completed waveform.
4.  Transcribe the user's request.
5.  Display the transcription so the user can see what was understood.
6.  Allow the user to correct or confirm it when appropriate.
7.  Send the instruction to the Lead Investigator.
8.  Transition into the investigation experience.

Voice is an interface for giving instructions and asking questions. It
is not the mechanism that performs scientific verification.

A text instruction path must always remain available.

## 4.5 Main investigation workspace

Once the investigation begins, the interface gradually reveals more
information.

Recommended layout:

-   **Center:** Large particle sphere, current phase, and current
    activity.
-   **Left panel:** Agent roster, responsibilities, and statuses.
-   **Right panel:** Live activity feed, emerging findings, and
    verification updates.
-   **Bottom:** Voice and text interaction bar for questions or
    additional instructions.

Panels should be visually restrained. The sphere remains the central
visual identity, but it should not prevent users from accessing
meaningful information.

The layout can adapt to screen size. On smaller screens, panels may
become tabs or collapsible drawers.

## 4.6 Agent inspection

Each agent should be clickable.

Opening an agent should show:

-   Its responsibility.
-   Current or most recent task.
-   Status.
-   Inputs it received.
-   Outputs it produced.
-   Relevant evidence references.
-   Checks performed.
-   Errors or limitations.
-   Dependencies on other agents or tasks.

The user should be able to distinguish an agent that is actively
processing from one that has completed its task or is waiting for
another result.

## 4.7 Live findings

Findings should appear progressively as work is completed.

A finding card should communicate:

-   Short title.
-   Affected claim.
-   Current verdict or provisional status.
-   Severity.
-   One-sentence explanation.
-   Evidence source.
-   Verification status.

A finding may initially appear as **Needs verification**. It should only
become a final verified finding after the required checks are complete.

Example of a useful finding presentation:

**Sample size discrepancy**

-   Abstract reports: 120 participants.
-   Table 2 reports: 125 participants.
-   Status: Verification required.
-   Source: Abstract and Table 2.
-   Next action: Check methods and participant-flow reporting.

The system should then update the finding after the relevant
verification work is completed.

## 4.8 Final report experience

At completion, the interface should transition into a dossier view.

The user should be able to:

-   Read the report.
-   Navigate between claims.
-   Open the evidence behind each verdict.
-   Jump to highlighted source locations in the paper.
-   Inspect statistical calculations.
-   Inspect dataset and code checks.
-   Review limitations and unperformed checks.
-   Export or share the dossier.
-   Ask follow-up questions through voice or text.

The final report should feel like a professional scientific review, not
a chat transcript.

------------------------------------------------------------------------

# 5. The Particle Sphere: Visual Identity and Interaction

## 5.1 Concept

The particle sphere is Verity's central visual identity. It should be a
sophisticated, organic, three-dimensional field of particles---not a
static logo or a generic loading spinner.

It should communicate listening, processing, investigation, and
completion through subtle changes in motion, density, light, and
structure.

## 5.2 Visual behavior by state

### Idle

-   Slow, organic rotation.
-   Subtle particle movement.
-   Calm, balanced appearance.
-   Small variations in depth and brightness.
-   No aggressive pulsing.

### Listening

-   Sphere becomes more responsive and alive.
-   Particles expand and contract based on audio amplitude.
-   Ripples travel across the surface as the user speaks.
-   The sphere may subtly deform in response to voice frequency.
-   Motion should remain smooth and controlled.

### Thinking / Planning

-   Particles reorganize or flow inward.
-   The sphere may compress, rotate more deliberately, or form temporary
    structures.
-   Visual behavior communicates processing rather than simply
    increasing animation speed.

### Investigation

-   More energetic particle motion.
-   Pulses or waves travel across the sphere as tasks begin and
    complete.
-   Temporary connections or patterns can suggest information being
    organized.
-   Activity should be linked to actual backend events.

### Agent deployment

When the Lead Investigator delegates work, the sphere may transition
into a network-like arrangement. Individual agent nodes can emerge
around it or connect to it.

This transition should communicate that one central intelligence has
organized specialized workstreams.

### Completion

-   Motion settles.
-   The sphere returns to a stable, balanced form.
-   A subtle glow or final pulse communicates completion.
-   Avoid an exaggerated celebration that would undermine the
    seriousness of the product.

## 5.3 Technical direction

The coding agent should evaluate:

-   Three.js.
-   React Three Fiber.
-   Custom GLSL shaders.
-   Web Audio API for audio amplitude and frequency analysis.

The exact implementation is an engineering decision. The visual
requirements are:

-   Smooth motion.
-   Convincing depth.
-   Organic particle behavior.
-   Responsive interaction.
-   Good performance on ordinary laptops.
-   A fallback or reduced-motion mode for lower-powered hardware and
    accessibility preferences.

The sphere's state should be controlled by the real investigation
lifecycle. It must not randomly switch states or simulate work that is
not happening.

------------------------------------------------------------------------

# 6. Investigation Lifecycle: Three Main Phases

# Phase 1 --- Investigation

## Purpose

Understand the paper and its supporting materials before attempting to
judge its claims.

The goal is to create a structured representation of the research,
identify the claims that need review, and establish an investigation
plan.

## 6.1.1 Receive and interpret the request

The Lead Investigator receives:

-   User instructions.
-   Uploaded papers.
-   Supplementary files.
-   Review scope.
-   Any special emphasis, such as statistical validity, methodology,
    reproducibility, or comparison with other papers.

It should translate the request into a clear plan.

The plan should identify:

-   Papers to review.
-   Review depth.
-   Main areas of focus.
-   Available supplementary material.
-   Required verification tasks.
-   Tasks that cannot be performed due to missing inputs.

If the user's instruction is ambiguous in a way that materially affects
the review, the system may ask a concise clarification before starting.

## 6.1.2 Document ingestion and indexing

Every document must be converted into a structured, addressable
representation.

The ingestion process should:

-   Extract text from PDFs.
-   Preserve page information.
-   Identify section headings and hierarchy.
-   Segment paragraphs and other text blocks.
-   Detect tables and extract their contents.
-   Identify figures and captions.
-   Preserve references to supplementary material.
-   Extract metadata where available.
-   Retain the original document for later inspection.
-   Store source coordinates or bounding boxes when available.

Supplementary files should be identified and classified:

-   Datasets.
-   Code.
-   Documentation.
-   Additional tables or figures.
-   Other supporting material.

The system should record parsing quality and extraction limitations. A
table that could not be reliably extracted must not be treated as if it
had been read perfectly.

## 6.1.3 Stable source locators

Every extracted unit should receive a stable identifier.

Examples of the intended locator style:

-   `P07:p4:§3.2:¶2`
-   `P07:Table2:r3c2`
-   `P07:Fig3`
-   `P07:SupplementaryTable1`
-   `P07:code/analysis.py:L45-L60`
-   `P07:data/results.csv:rows120-125`

These are illustrative locator conventions, not mandatory literal
formats.

A source locator should resolve back to the original material. The
frontend should use these locators to navigate to the right PDF page,
highlight a paragraph, select a table cell, or open a code range.

## 6.1.4 Extract research structure and main claims

The Research Agent identifies:

-   Research question.
-   Hypotheses.
-   Objectives.
-   Main conclusions.
-   Key claims in the abstract.
-   Claims emphasized in the introduction.
-   Claims made in the results.
-   Claims repeated or strengthened in the discussion and conclusion.
-   Reported limitations.
-   Main outcomes and metrics.

The system should identify approximately 3--8 central claims per paper
as a practical starting point. The number should adapt to the paper's
complexity and should not be an arbitrary hard limit.

Claims should be written in clear, testable language. Compound claims
should be split when different parts require different evidence.

The system should preserve the distinction between:

-   What the authors directly measured.
-   What the authors infer from those measurements.
-   What the authors claim the results imply.
-   What the paper recommends or speculates.

## 6.1.5 Build the initial investigation plan

The Lead Investigator combines the extracted structure with the user's
instructions and assigns tasks to the appropriate agents.

Examples:

-   Research Agent: map central claims to relevant sections.
-   Methodology Auditor: assess study design and methodological
    reporting.
-   Statistical Auditor: inspect reported statistics and numerical
    consistency.
-   Data Auditor: inspect supplied datasets and recompute results where
    possible.
-   Reproducibility Agent: inspect and attempt to run supplied code.
-   Evidence Guardian: validate source references and challenge
    findings.

Some tasks can run in parallel. Others depend on the document
representation or outputs from earlier tasks.

## Phase 1 completion criteria

Phase 1 is complete when:

-   Uploaded materials have been inventoried.
-   Documents have been parsed to a recorded quality level.
-   Source locators have been created.
-   Main claims have been extracted.
-   Relevant methods, results, tables, and figures have been identified.
-   Supplementary material has been classified.
-   An investigation plan has been created.
-   Agents and task dependencies have been established.

The interface should show a clear transition to **Evidence &
Verification**.

------------------------------------------------------------------------

# Phase 2 --- Evidence & Verification

## Purpose

Determine whether the evidence supports, partially supports,
contradicts, or is insufficient to assess each central claim.

This is the core scientific value of Verity.

The system should combine contextual reasoning with deterministic checks
wherever possible.

## 6.2.1 Claim-to-evidence mapping

For each claim, identify relevant evidence across:

-   Methods.
-   Results.
-   Figures.
-   Tables.
-   Supplementary tables and figures.
-   Dataset records.
-   Code outputs.
-   Reported statistical results.
-   Limitations and discussion.

Evidence should be linked to the claim, not merely collected from nearby
text.

The system should identify evidence that:

-   Supports the claim.
-   Contradicts the claim.
-   Qualifies or narrows the claim.
-   Is insufficient to evaluate the claim.
-   Is missing but necessary for evaluation.

## 6.2.2 Methodology audit

The Methodology Auditor examines whether the research design and
reporting are appropriate for the claims being made.

Potential checks include:

-   Whether the study design matches the research question.
-   Whether the sample and recruitment process are described.
-   Whether sample size is justified where relevant.
-   Whether inclusion and exclusion criteria are clear.
-   Whether control groups or comparison groups are appropriate.
-   Whether measurements and instruments are described.
-   Whether outcome variables are defined.
-   Whether confounding factors are considered.
-   Whether selection bias or measurement bias may affect
    interpretation.
-   Whether statistical tests appear appropriate for the design and
    data.
-   Whether the paper distinguishes correlation from causation.
-   Whether limitations are acknowledged.
-   Whether conclusions exceed what the study design can establish.

The agent must distinguish a documented methodological flaw from a
possible limitation or missing report detail.

For example:

-   **Documented problem:** The paper explicitly describes a design that
    cannot support the causal conclusion it makes.
-   **Reporting gap:** The paper does not provide enough information to
    determine how participants were selected.
-   **Potential concern:** The sampling approach may introduce selection
    bias, but the available information is insufficient to establish its
    effect.

## 6.2.3 Statistical audit

The Statistical Auditor checks the numerical and statistical claims in
the paper.

Potential checks include:

-   P-values against reported test statistics and degrees of freedom,
    when enough information is available.
-   Confidence intervals against standard errors and reported estimates.
-   Standard errors and standard deviations for consistency.
-   Sample sizes across sections and tables.
-   Percentages against reported counts and denominators.
-   Totals and subtotals in tables.
-   Rounding consistency.
-   Reported effect sizes and their interpretation.
-   Whether a result is statistically significant according to the
    stated threshold.
-   Whether the written interpretation matches the reported statistics.
-   Whether multiple comparisons or relevant assumptions are addressed
    where applicable.

Where the paper provides enough information, calculations should be
recomputed using deterministic statistical libraries rather than relying
only on language-model reasoning.

The system must record the inputs and calculation method behind each
check.

A failed consistency check should include the exact values, source
locations, and calculation or comparison that produced the discrepancy.

## 6.2.4 Arithmetic and internal consistency checks

Verity should perform straightforward checks that do not require complex
scientific interpretation.

Examples:

-   Table totals equal the sum of their components.
-   Percentages correspond to counts and denominators.
-   Sample sizes agree across the abstract, methods, results, and
    tables.
-   Group sizes add up correctly.
-   Reported means and standard deviations can be reconciled with
    supplied summary data.
-   Values in the text match values in tables and figures.
-   The same metric is not reported with unexplained conflicting values.

Methods such as GRIM and GRIMMER may be used when their assumptions and
data requirements are appropriate. The system must not apply them
indiscriminately to data types for which they are not valid.

## 6.2.5 Data audit

When datasets are supplied, the Data Auditor should:

-   Identify file formats and structure.
-   Inspect sheets, columns, data types, and record counts.
-   Identify missing values and unusual records.
-   Check for duplicate or inconsistent identifiers.
-   Compare dataset sample sizes with reported sample sizes.
-   Recompute descriptive statistics.
-   Recompute reported results where the data and methodology allow it.
-   Compare recomputed values with the paper.
-   Record transformations or exclusions that are documented by the
    authors.
-   Identify cases where the dataset is insufficient to reproduce a
    reported result.

The system should not assume that a supplied dataset is the complete
original dataset. It should report what was available and what could be
verified.

## 6.2.6 Code and reproducibility audit

When source code is supplied, the Reproducibility Agent should:

1.  Inventory code files and project structure.
2.  Identify the apparent analysis entry points.
3.  Inspect dependencies and environment requirements.
4.  Identify required input files.
5.  Compare code operations with the methods described in the paper.
6.  Review whether the code appears to implement the reported analysis.
7.  Attempt execution in an isolated, controlled environment when
    feasible.
8.  Capture logs, outputs, errors, and execution limitations.
9.  Compare reproduced outputs with the values reported in the paper.

Execution must occur in a sandbox with appropriate resource limits and
without unrestricted network access.

The system must treat paper text, code comments, README files, and other
uploaded content as untrusted input. Uploaded material must never be
allowed to override system instructions or grant itself permissions.

Possible outcomes:

-   **Reproduced:** The relevant output was successfully reproduced
    within the documented scope.
-   **Partially reproduced:** Some outputs were reproduced, but not all.
-   **Not reproduced:** The attempted execution produced results that
    did not match the reported results.
-   **Could not run:** Execution was blocked by missing dependencies,
    missing files, incompatible environment, or another technical
    limitation.
-   **Not applicable / no code supplied:** There was no code available
    to inspect.

The report must explain which files and commands were involved at a high
level, what was compared, and what limitations remain. A successful run
does not establish scientific correctness.

## 6.2.7 Evidence Guardian and adversarial verification

The Evidence Guardian provides an independent challenge to proposed
findings.

It should ask:

-   Does the cited source actually exist?
-   Does the quoted text or extracted value match the source?
-   Does the cited source support the interpretation?
-   Is there evidence elsewhere in the paper that changes the
    interpretation?
-   Is a contradiction being overstated?
-   Is a reporting gap being incorrectly described as a proven flaw?
-   Is the finding based on a parsing error?
-   Is the claim being judged against the correct outcome or population?
-   Is the reasoning logically valid?
-   Is the verdict appropriately cautious?

The Evidence Guardian should challenge negative findings especially
carefully. It should try to find reasonable explanations or
counterevidence before a serious issue is finalized.

The goal is not to make the system more negative. The goal is to reduce
false positives and unsupported criticism.

## 6.2.8 Deterministic validation

Before a finding can be finalized, the system should run appropriate
validation.

Possible deterministic validations:

-   Source locator resolves.
-   Quoted text matches the extracted source.
-   Table value matches the referenced cell.
-   Numeric values used in the reasoning match the source.
-   Calculation inputs and outputs are recorded.
-   Required evidence references are present.
-   Verdict is one of the allowed values.
-   Required report fields are populated.
-   The finding has a clear verification status.

A finding that fails validation should be repaired, returned for review,
downgraded, or excluded. It must not silently appear as verified.

Deterministic validation can establish that a citation or value matches
the source. It cannot, by itself, establish that the source logically
supports the scientific claim.

## 6.2.9 Verification coverage and confidence

Each claim should have a visible verification profile.

The system should distinguish:

-   **Verdict:** What does the evidence indicate?
-   **Verification coverage:** Which checks were actually completed?
-   **Confidence:** How strong is the basis for the verdict?

Confidence should be grounded in factors such as:

-   Availability and quality of source material.
-   Number and independence of supporting sources.
-   Whether relevant calculations were independently recomputed.
-   Whether data or code checks were possible.
-   Whether the Evidence Guardian found unresolved objections.
-   Whether extraction quality limits interpretation.

Do not generate arbitrary confidence percentages simply because an LLM
can produce them. If a numerical confidence score is used, its meaning
and calibration must be defined and tested. A qualitative confidence
label may be more honest for an initial version.

## Phase 2 completion criteria

Phase 2 is complete when:

-   Central claims have been mapped to relevant evidence.
-   Applicable methodology checks have been performed.
-   Applicable numerical and statistical checks have been performed.
-   Supplied data has been inspected to the extent possible.
-   Supplied code has been inspected and execution attempted where
    feasible.
-   Findings have been challenged.
-   Source locators and quoted values have been validated.
-   Each finding has a final status, verdict, and explanation.
-   Unperformed checks and limitations are explicitly recorded.

------------------------------------------------------------------------

# Phase 3 --- Dossier Generation

## Purpose

Turn the verified findings into a clear, professional, evidence-based
review dossier.

The dossier writer should not independently invent new scientific
findings. It should organize and explain the outputs produced and
validated during Phase 2.

## 6.3.1 Per-paper dossier structure

Each paper should receive its own dossier.

### A. Paper information

-   Title.
-   Authors, when available.
-   Publication or preprint information, when available.
-   Paper identifier.
-   Materials reviewed.
-   Date of review.
-   Scope and user instructions.

### B. Summary --- maximum 150 words

A concise summary of the research question, approach, principal
findings, and overall interpretation.

The summary must remain within the 150-word limit.

### C. Main claims

List the central claims identified during Phase 1.

Each claim should have a stable identifier and a concise description.

### D. Evidence check for each claim

For each claim, provide:

-   Claim statement.
-   Verdict:
    -   **Supported**
    -   **Partially supported**
    -   **Not supported**
    -   **Cannot be assessed**
-   Explanation.
-   Supporting evidence.
-   Contradicting or qualifying evidence.
-   Exact source citations.
-   Verification methods performed.
-   Verification coverage.
-   Confidence and its basis.

### E. Data and code check

Report the status of:

-   Dataset inspection.
-   Data completeness and quality checks.
-   Recalculated statistics.
-   Code inspection.
-   Code execution.
-   Reproduction attempts.
-   Differences between reproduced and reported results.
-   Technical limitations.

Use explicit statuses such as verified, partially verified, failed, or
could not run. Explain what each status means in context.

### F. Reporting gaps

List important information that is missing or insufficiently described.

Examples:

-   Unclear participant selection.
-   Missing details about exclusions.
-   Unspecified preprocessing.
-   Missing code or data required for independent reproduction.
-   Insufficient detail about a statistical test.

Reporting gaps must remain separate from documented problems.

### G. Documented problems

List objectively supported discrepancies, contradictions, or
methodological/statistical problems.

Each item must have evidence and a precise source locator.

Do not infer misconduct or author intent.

### H. Questions for the authors

Generate specific, answerable questions based on unresolved issues.

Questions should help clarify the paper, resolve discrepancies, or
obtain missing information.

### I. Recommendation

Choose one:

-   **Accept**
-   **Minor revision**
-   **Major revision**
-   **Reject**

Include:

-   Reasoning.
-   Main factors influencing the recommendation.
-   Confidence level.
-   Important limitations of the review.

The recommendation should be consistent with the findings and their
severity. It must not be generated as an unexplained LLM opinion.

## 6.3.2 Collection-level summary

When multiple papers are reviewed, produce a collection summary.

It should identify:

-   Findings that agree across papers.
-   Findings that conflict.
-   Differences in methods or populations that may explain conflicting
    results.
-   Shared datasets or overlapping cohorts.
-   Reused data, where identifiable.
-   Shared code or analysis pipelines, where identifiable.
-   Common methodological weaknesses.
-   Evidence gaps across the collection.
-   Additional studies, data, or analyses needed to resolve
    disagreements.

Potential signals of shared data include:

-   DOI or accession identifiers.
-   Dataset names.
-   File hashes.
-   Cohort descriptions.
-   Study dates and recruitment details.
-   Repeated sample characteristics.
-   Author and institution overlap.

These signals should be treated as indicators for review, not automatic
proof of duplicate data.

## 6.3.3 Final report interaction

The dossier should be interactive.

Users should be able to:

-   Click a citation and open the exact source location.
-   Highlight the referenced text or table cell.
-   Inspect calculations.
-   Expand the reasoning behind a verdict.
-   See which agents contributed to a finding.
-   Review unresolved limitations.
-   Navigate from a claim to all related evidence.
-   Export a readable report.

------------------------------------------------------------------------

# 7. Agent Organization

Verity should use specialized agents or specialized workflows coordinated
by a Lead Investigator.

Not every role needs to be a separate, continuously running LLM. Some
tasks should be implemented as deterministic Python services or
conventional processing pipelines. The user experience can still present
these as specialized members of the research team, provided their actual
responsibilities and work are real.

## 7.1 Lead Investigator --- Orchestrator

**Visual identity:** Central role; neutral or primary accent.

### Responsibilities

-   Receive the user's instructions.
-   Understand the requested scope.
-   Review the uploaded material inventory.
-   Create the investigation plan.
-   Identify required agents and workflows.
-   Assign tasks and dependencies.
-   Decide which tasks can run in parallel.
-   Monitor progress.
-   Handle missing inputs and blocked tasks.
-   Resolve conflicting agent outputs.
-   Ensure all required checks are complete or explicitly marked
    unavailable.
-   Coordinate dossier generation.
-   Communicate progress to the user.

### Important behavior

The Lead Investigator should not simply generate the final report from a
quick read. It coordinates the work and relies on verified outputs.

It should maintain a task graph showing:

-   Pending tasks.
-   Active tasks.
-   Completed tasks.
-   Failed or blocked tasks.
-   Dependencies.
-   Outputs.

## 7.2 Research Agent

**Suggested accent:** Blue.

### Responsibilities

-   Read and understand the paper's structure.
-   Extract research questions and hypotheses.
-   Identify central claims.
-   Locate methods, results, conclusions, limitations, figures, and
    tables.
-   Map claims to likely evidence.
-   Identify relevant supplementary materials.
-   Provide structured context to other agents.

### Outputs

-   Paper outline.
-   Claim inventory.
-   Claim-to-source map.
-   Relevant evidence candidates.
-   Extracted study characteristics.

The Research Agent identifies what needs to be checked. It does not
independently certify that a claim is correct.

## 7.3 Methodology Auditor

**Suggested accent:** Teal or cyan.

### Responsibilities

-   Assess study design.
-   Evaluate whether methods align with research questions.
-   Inspect sampling and recruitment descriptions.
-   Review controls, inclusion/exclusion criteria, measurement methods,
    and outcome definitions.
-   Identify potential bias and confounding concerns.
-   Assess whether conclusions exceed the study design.
-   Identify methodological reporting gaps.

### Outputs

-   Methodology observations.
-   Documented methodological issues.
-   Potential concerns requiring human judgment.
-   Reporting gaps.
-   Questions for authors.
-   Evidence references.

## 7.4 Statistical Auditor

**Suggested accent:** Purple.

### Responsibilities

-   Inspect reported statistics.
-   Check internal numerical consistency.
-   Recompute values when possible.
-   Validate p-values, confidence intervals, standard errors, sample
    sizes, percentages, and table totals when sufficient information
    exists.
-   Identify discrepancies between narrative text and reported tables or
    figures.
-   Assess whether statistical interpretations match reported results.

### Outputs

-   Check definitions and inputs.
-   Recomputed values.
-   Comparison with reported values.
-   Discrepancies.
-   Calculation logs.
-   Evidence references.
-   Limitations when a check cannot be completed.

Prefer deterministic calculation tools for arithmetic and statistical
validation. Use an LLM for interpretation and contextual explanation,
not as the calculator of record.

## 7.5 Data Auditor

**Suggested accent:** Green.

### Responsibilities

-   Inspect supplementary datasets.
-   Understand dataset structure and variables.
-   Check record counts, missing values, duplicates, and data types.
-   Compare sample sizes with the paper.
-   Recompute descriptive statistics and reported results where
    possible.
-   Identify differences between the dataset and the paper's reported
    values.
-   Record assumptions and transformations.

### Outputs

-   Dataset inventory.
-   Data-quality observations.
-   Recomputed statistics.
-   Dataset-to-paper comparisons.
-   Reproducibility limitations.
-   Evidence and data locators.

## 7.6 Reproducibility Agent

**Suggested accent:** Orange.

### Responsibilities

-   Inspect supplied source code.
-   Identify analysis entry points.
-   Review dependencies and environment requirements.
-   Map code operations to described methods.
-   Prepare controlled execution.
-   Run relevant code in an isolated sandbox when feasible.
-   Capture logs, outputs, and errors.
-   Compare generated outputs with published results.
-   Explain why reproduction was incomplete or impossible.

### Outputs

-   Code inventory.
-   Environment assessment.
-   Execution status.
-   Execution logs and relevant outputs.
-   Reproduced values.
-   Differences from published results.
-   Technical limitations.

This agent must never run uploaded code with unrestricted access to the
host environment.

## 7.7 Evidence Guardian --- Independent Verifier

**Suggested accent:** Pink or magenta.

### Responsibilities

-   Validate source locators.
-   Check quotations and extracted values against their sources.
-   Assess whether evidence actually supports the claim.
-   Search for counterevidence.
-   Challenge negative findings.
-   Detect overstatement.
-   Distinguish reporting gaps from proven errors.
-   Identify findings based on uncertain document extraction.
-   Validate that final verdicts are justified.
-   Ensure unsupported findings are not included as verified.

### Outputs

-   Citation validation status.
-   Evidence relevance assessment.
-   Counterevidence.
-   Accepted, revised, downgraded, or rejected findings.
-   Explanation of unresolved objections.

The Evidence Guardian is a critical quality-control role, not merely a
citation formatter.

## 7.8 Dossier Writer

**Suggested accent:** Neutral or warm gold.

### Responsibilities

-   Assemble verified findings.
-   Produce the paper summary.
-   Organize claims and verdicts.
-   Present data and code checks.
-   Separate reporting gaps from documented problems.
-   Generate author questions.
-   Formulate the recommendation from the verified evidence.
-   Enforce the summary word limit and required report structure.
-   Produce the collection summary when applicable.

### Important behavior

The Dossier Writer should use the verified finding records as its source
of truth. It should not add new unsupported claims while writing the
report.

## 7.9 Agent collaboration rules

-   The Lead Investigator owns orchestration.
-   The Research Agent creates the shared paper structure and claim
    inventory.
-   Methodology, statistical, data, and reproducibility workstreams may
    run in parallel when their inputs are ready.
-   The Evidence Guardian reviews findings after relevant evidence and
    checks are available.
-   The Dossier Writer works after findings have reached an appropriate
    verified or explicitly limited state.
-   Agents should share structured outputs rather than repeatedly
    rereading entire PDFs.
-   Every task should have an owner, status, inputs, outputs, and
    dependencies.
-   Conflicting outputs must be surfaced to the Lead Investigator rather
    than silently resolved.
-   Agents must be able to report that they cannot complete a task.

------------------------------------------------------------------------

# 8. Shared Evidence Model and Evidence Graph

## 8.1 Why this matters

The evidence graph is one of Verity's most important architectural
concepts.

It connects:

-   Papers.
-   Claims.
-   Methods.
-   Results.
-   Figures.
-   Tables.
-   Datasets.
-   Code.
-   Calculations.
-   Findings.
-   Verification results.

A claim may depend on multiple sources. A single table may support
several claims. A dataset may be used to verify a result that appears in
multiple sections.

The system should preserve these relationships.

## 8.2 Example relationship

A claim in a paper may be supported by:

1.  A result paragraph.
2.  A row in Table 2.
3.  A figure showing the same trend.
4.  A dataset from which the value can be recomputed.
5.  A script that generates the reported analysis.

The evidence graph should connect all of these elements.

## 8.3 Impact analysis

If a source is later found to be unreliable---for example, a table was
parsed incorrectly---the system should identify which findings depend on
that source.

This allows Verity to:

-   Reopen affected findings.
-   Re-run relevant checks.
-   Mark dependent verdicts as needing review.
-   Avoid leaving stale conclusions in the final dossier.

The graph should be designed for traceability and review impact, not
only visualization.

------------------------------------------------------------------------

# 9. System Architecture

The exact implementation is the coding agent's responsibility, but the
system should follow these architectural boundaries.

## 9.1 Frontend

**Recommended direction:**

-   React.
-   Vite.
-   TypeScript.
-   Tailwind CSS.
-   shadcn/ui for suitable interface primitives.
-   Motion for interface transitions.
-   Three.js or React Three Fiber for the particle sphere.
-   PDF.js for document viewing and source highlighting.
-   A charting library such as Recharts where useful.

Do not use Next.js or rely on the Vercel ecosystem. The application
should be structured as a conventional React frontend that can be
deployed independently.

The frontend owns:

-   Upload experience.
-   Voice controls.
-   Particle sphere.
-   Agent visualization.
-   Live activity feed.
-   Finding cards.
-   Investigation timeline.
-   Dossier viewer.
-   PDF and source navigation.
-   Follow-up question interface.

The frontend should not be responsible for scientific verification
logic.

## 9.2 Backend

**Recommended direction:**

-   Python.
-   FastAPI.
-   A task orchestration system suitable for long-running workflows.
-   PostgreSQL for persistent application data.
-   A queue and worker system where needed.
-   Server-Sent Events (SSE) for real-time updates, with WebSockets as
    an alternative if bidirectional streaming becomes necessary.

The backend owns:

-   Authentication and investigation ownership.
-   File management.
-   Document ingestion.
-   Source indexing.
-   Claim and evidence records.
-   Agent orchestration.
-   Statistical and data verification.
-   Sandboxed code execution.
-   Dossier generation.
-   Event persistence.
-   Export generation.

Long-running reviews should not depend on a single HTTP request
remaining open. Tasks should be persisted and recoverable.

## 9.3 Document processing

Potential tools to evaluate:

-   PyMuPDF for PDF extraction, page information, and coordinates.
-   Docling for structured document understanding.
-   GROBID where scholarly metadata and structure extraction are useful.
-   Camelot or pdfplumber for table extraction where appropriate.
-   OCR for scanned documents.
-   PDF.js for frontend rendering and navigation.

The system should retain the original file and record extraction
quality. It should not treat imperfect extraction as complete evidence.

## 9.4 Scientific and numerical processing

Potential tools:

-   Pandas for data manipulation.
-   NumPy for numerical operations.
-   SciPy for statistical tests and calculations.
-   Statsmodels for statistical modeling and related checks.

Use deterministic functions for calculations that can be computed
directly. LLMs should explain and contextualize the results.

## 9.5 Data storage

Use PostgreSQL or an equivalent relational database for persistent
structured records.

Conceptual entities include:

-   User.
-   Investigation.
-   Paper.
-   Uploaded file.
-   Extracted source unit.
-   Claim.
-   Evidence reference.
-   Finding.
-   Verification check.
-   Agent task.
-   Agent output.
-   Investigation event.
-   Dossier.
-   Collection summary.

Large files should be stored in object/file storage rather than as
ordinary database records. The database should retain metadata and
stable references to those files.

The actual schema, migrations, and storage provider are engineering
decisions.

## 9.6 Real-time event system

The backend should emit events that describe actual state changes.

Illustrative event names:

-   `investigation.created`
-   `document.uploaded`
-   `document.parsing.started`
-   `document.parsed`
-   `voice.transcribed`
-   `phase.investigation.started`
-   `investigation.plan.created`
-   `agent.started`
-   `agent.progress`
-   `agent.completed`
-   `agent.failed`
-   `claim.extracted`
-   `evidence.mapped`
-   `phase.verification.started`
-   `verification.started`
-   `verification.completed`
-   `finding.detected`
-   `finding.verification.started`
-   `finding.verified`
-   `finding.revised`
-   `finding.rejected`
-   `phase.dossier.started`
-   `dossier.generated`
-   `investigation.completed`

Events should include enough metadata for the frontend to update the
correct investigation, phase, agent, task, or finding.

Persist events so that a user who refreshes the page can recover the
investigation state and activity history.

The frontend should animate in response to these events. It should not
invent progress independently.

## 9.7 Deployment direction

The application should be deployable without Vercel or Next.js.

Possible deployment approaches include:

-   A conventional container-based deployment.
-   A self-hosted deployment platform such as Coolify.
-   A managed application platform such as Railway or Render.
-   A VPS or dedicated server environment.

The coding agent should choose a practical deployment approach based on
the hackathon timeline, resource requirements, and reliability.

------------------------------------------------------------------------

# 10. Voice System

## 10.1 Voice input

The browser should capture microphone audio and provide visual feedback.

Potential browser capabilities and services:

-   MediaRecorder API for audio capture.
-   Web Audio API for waveform and amplitude analysis.
-   Whisper or Deepgram for transcription.

The exact provider should be selected based on latency, accuracy, cost,
and implementation time.

## 10.2 Voice output

Verity may speak short acknowledgments and status updates.

Potential options:

-   Browser SpeechSynthesis.
-   A dedicated text-to-speech provider.

Speech should be concise and purposeful. The system should not narrate
every internal event.

## 10.3 Ask the Auditor

After or during an investigation, the user should be able to ask
questions about the paper and the review.

Examples:

-   "Why did you flag the sample size?"
-   "Show me the evidence behind the second claim."
-   "Did you actually reproduce the main result?"
-   "What would the authors need to clarify?"
-   "Which findings are still uncertain?"

Answers must be grounded in the stored investigation, evidence,
verification records, and dossier.

The assistant must not invent details that are absent from the review.
If the answer is not available, it should say so and explain what would
be needed.

## 10.4 Voice should remain optional

Users must be able to complete the entire workflow through text and
standard controls. Voice is a distinctive interaction layer, not a
mandatory dependency.

------------------------------------------------------------------------

# 11. Security, Reliability, and Scientific Integrity

## 11.1 Untrusted document and code handling

Uploaded papers, supplementary files, code, comments, and documentation
must be treated as untrusted data.

They must not be allowed to:

-   Override system instructions.
-   Change agent responsibilities.
-   Access secrets.
-   Exfiltrate files.
-   Make unrestricted network requests.
-   Execute arbitrary host commands.

## 11.2 Code sandbox

Code execution must be isolated and resource-limited.

The engineering design should consider:

-   No unrestricted network access.
-   CPU and memory limits.
-   Execution timeouts.
-   Restricted filesystem access.
-   Temporary workspaces.
-   Controlled dependencies.
-   Process isolation.
-   Cleanup after execution.
-   Logging of commands and outputs.

## 11.3 Failure handling

Every major workflow stage should support:

-   Success.
-   Partial success.
-   Failure.
-   Blocked due to missing input.
-   Not applicable.
-   Needs human review.

A failed task should not cause the system to silently fabricate a result
or claim that a check was completed.

The user should see a clear explanation of important failures and
limitations.

## 11.4 Auditability

Store enough information to understand how a finding was produced:

-   Source references.
-   Relevant extracted values.
-   Calculation inputs.
-   Calculation outputs.
-   Tool or workflow used.
-   Execution status.
-   Agent/task provenance.
-   Verification decisions.
-   Timestamps and version information where appropriate.

The goal is to make important conclusions reviewable and reproducible.

------------------------------------------------------------------------

# 12. Interface Behavior and Motion Design

## 12.1 Design direction

The interface should feel like a polished, modern AI research product.

Visual qualities:

-   Minimal but information-rich.
-   Precise typography.
-   Strong hierarchy.
-   Refined spacing.
-   Subtle depth and translucency where useful.
-   Carefully controlled color.
-   Smooth, purposeful transitions.
-   High-quality particle rendering.
-   Clear status indicators.
-   No unnecessary dashboard clutter.

Avoid a generic admin template aesthetic.

## 12.2 Agent cards

Each agent card should display:

-   Agent name.
-   Short responsibility.
-   Current task.
-   Status.
-   Latest meaningful output.
-   A visual indicator of activity.

Possible statuses:

-   Idle.
-   Queued.
-   Working.
-   Waiting.
-   Completed.
-   Needs review.
-   Failed.

Do not use color alone to communicate status. Include labels or icons
for accessibility.

## 12.3 Activity feed

The activity feed should show meaningful milestones, not every low-level
internal operation.

Examples:

-   "Research Agent identified 6 central claims."
-   "Statistical Auditor is checking reported confidence intervals."
-   "Data Auditor found 125 records in the supplied dataset."
-   "Evidence Guardian is reviewing a sample-size discrepancy."
-   "Reproducibility Agent could not execute the analysis because a
    required dependency is unavailable."

Each activity item should be grounded in an actual event or output.

## 12.4 Finding visualization

Findings should be visually distinct from routine activity.

Use a compact but informative presentation with:

-   Finding title.
-   Severity.
-   Verdict/status.
-   Claim reference.
-   Evidence link.
-   Short explanation.

Users should be able to expand a finding to inspect its full reasoning
and source material.

## 12.5 Phase transitions

Phase transitions should be visually meaningful:

-   Investigation to Evidence & Verification: the system moves from
    understanding the paper to testing its claims.
-   Evidence & Verification to Dossier Generation: active checks settle
    into a structured set of validated findings.
-   Dossier Generation to completion: the final report becomes available
    and the sphere returns to a stable state.

Animations should be elegant and brief. They should not slow down the
workflow.

## 12.6 Accessibility and reduced motion

Provide:

-   Keyboard-accessible controls.
-   Clear focus states.
-   Readable contrast.
-   Text alternatives to visual-only statuses.
-   Captions or visible transcriptions for spoken interactions.
-   Reduced-motion support.
-   A usable experience when 3D rendering is unavailable.

------------------------------------------------------------------------

# 13. Example End-to-End Investigation

This example illustrates how the system should behave. The numbers are
hypothetical and are not claims about a real paper.

## User request

The user uploads a paper, a CSV dataset, and a ZIP containing analysis
code.

They say:

> "Review this paper thoroughly. Check whether the results support the
> main conclusions, inspect the dataset for inconsistencies, and try to
> reproduce the main statistical analysis."

## Phase 1: Investigation

1.  The sphere enters its listening state while the user speaks.
2.  The request is transcribed and confirmed.
3.  The Lead Investigator creates an investigation.
4.  The PDF, CSV, and ZIP are inventoried.
5.  The PDF is parsed and indexed.
6.  Tables, figures, methods, and conclusions are identified.
7.  The Research Agent extracts the central claims.
8.  The Lead Investigator assigns methodology, statistics, data,
    reproducibility, and evidence tasks.

The interface shows the agents becoming active as their tasks are
actually scheduled.

## Phase 2: Evidence & Verification

1.  The Research Agent maps the main claims to the results section and
    tables.
2.  The Methodology Auditor reviews study design and sampling.
3.  The Statistical Auditor checks sample sizes and reported statistics.
4.  The Data Auditor inspects the CSV.
5.  The Reproducibility Agent inspects the analysis code and attempts
    execution in the sandbox.
6.  A discrepancy is detected: the abstract reports 120 participants
    while a results table reports 125.
7.  The Evidence Guardian checks both source locations, searches for an
    explanation elsewhere in the paper, and determines whether the
    discrepancy is real or a reporting issue.
8.  The finding is updated with a verdict and confidence appropriate to
    the evidence.
9.  Other findings undergo the same validation process.

The interface displays the discrepancy as a finding, not as an
unsupported accusation.

## Phase 3: Dossier Generation

1.  The Dossier Writer receives the validated findings.
2.  It creates a summary within the 150-word limit.
3.  It lists the paper's central claims and verdicts.
4.  It reports the dataset and code checks.
5.  It separates documented problems from reporting gaps.
6.  It creates questions for the authors.
7.  It formulates a recommendation with reasoning and confidence.
8.  The final dossier becomes available with clickable citations.

The user can then ask:

> "Why did you flag the sample size?"

Verity retrieves the finding and its source references, explains the
discrepancy, and opens the relevant abstract and table locations.

------------------------------------------------------------------------

# 14. Collection-Level Review

When multiple papers are uploaded, Verity should not simply run isolated
reviews and concatenate the reports.

After individual dossiers are complete, the Lead Investigator should
coordinate a collection analysis.

The collection analysis should examine:

-   Agreement and disagreement between central findings.
-   Differences in study design, sample, measurement, or analysis.
-   Shared datasets and potentially overlapping cohorts.
-   Repeated or reused analysis code.
-   Differences in reported effect sizes.
-   Common limitations.
-   Missing evidence needed to compare the papers fairly.

The system should avoid treating two papers as contradictory when they
study different populations, outcomes, or conditions.

The collection summary should link back to the relevant paper dossiers
and evidence.

------------------------------------------------------------------------

# 15. Quality Assurance and Self-Test Harness

Verity must be tested for whether it can detect known problems and avoid
inventing problems.

Build a small evaluation set of papers or controlled test documents with
known issues.

Examples of injected or known test cases:

-   Incorrect sample size in the abstract.
-   A p-value inconsistent with the reported statistic.
-   A table total that does not add up.
-   A percentage inconsistent with the stated denominator.
-   A conclusion that claims causation from correlational evidence.
-   A mismatch between a paper's reported result and supplied data.
-   Code that produces a different result from the paper.
-   A missing dependency that prevents execution.
-   A citation that points to the wrong table.
-   A reporting gap that should not be labeled as a proven error.

Evaluate:

-   Whether the system detects the issue.
-   Whether it cites the correct location.
-   Whether the reasoning is valid.
-   Whether it assigns an appropriate verdict.
-   Whether it correctly reports uncertainty.
-   Whether it avoids false positives.
-   Whether it distinguishes a scientific discrepancy from a technical
    execution failure.

Measure both detection and false-positive behavior. A system that flags
everything is not a rigorous reviewer.

The coding agent should create a repeatable evaluation workflow so
changes to prompts, models, extraction, or validation do not silently
degrade review quality.

------------------------------------------------------------------------

# 16. MVP Scope and Prioritization

The product vision is broad. The implementation should be phased to
protect the core value and ensure a reliable demonstration.

## Priority 1 --- Functional review engine

Build first:

-   Upload one PDF.
-   Parse and index its contents.
-   Extract central claims.
-   Map claims to source locations.
-   Generate structured findings.
-   Validate locators and quoted evidence.
-   Perform basic numerical consistency checks.
-   Generate a dossier with the required sections.

This is the minimum credible scientific-review product.

## Priority 2 --- Real investigation orchestration

Add:

-   Lead Investigator.
-   Specialized agent workflows.
-   Task dependencies.
-   Persisted task statuses.
-   Real-time backend events.
-   Live activity feed.
-   Progressive findings.

The agent interface must reflect real backend work.

## Priority 3 --- Supplementary data verification

Add:

-   CSV and spreadsheet ingestion.
-   Dataset structure inspection.
-   Record counts and missing-value checks.
-   Recalculation of basic descriptive statistics.
-   Comparisons with reported paper values.

## Priority 4 --- Code reproduction

Add:

-   Code inventory.
-   Dependency/environment inspection.
-   Sandboxed execution.
-   Execution logs.
-   Output comparison.
-   Clear failure and limitation reporting.

## Priority 5 --- High-quality product experience

Add:

-   Particle sphere.
-   Voice recording and transcription.
-   Agent deployment visuals.
-   Phase transitions.
-   PDF viewer with source highlighting.
-   Interactive dossier.

The sphere and voice experience are important to the product identity,
but they should not be allowed to consume the majority of development
time before the review engine works.

## Priority 6 --- Follow-up and collection intelligence

Add:

-   Ask the Auditor.
-   Multiple-paper collection summary.
-   Shared-data and cohort analysis.
-   Cross-paper contradiction analysis.
-   Export and sharing improvements.

These can be prioritized based on available time.

------------------------------------------------------------------------

# 17. Demo Strategy

The demo should communicate both the product's intelligence and its
reliability.

## 17.1 Opening moment

The first 30 seconds should be memorable:

1.  The user sees the isolated, slowly rotating particle sphere.
2.  The user uploads a research paper.
3.  The user presses the microphone control.
4.  The sphere responds to their voice.
5.  The transcription appears.
6.  The Lead Investigator acknowledges the task.
7.  Specialized agents are deployed.

The experience should feel polished immediately, without requiring the
user to understand the internal architecture.

## 17.2 Show real work

During the investigation, demonstrate:

-   A claim being extracted.
-   A statistical check beginning.
-   A numerical discrepancy being detected.
-   A dataset being inspected.
-   A code reproduction attempt.
-   The Evidence Guardian challenging a finding.
-   A citation opening the exact source location.

These moments are more convincing than generic "AI is thinking"
animations.

## 17.3 Choose a suitable demonstration paper

Prepare a paper and supplementary materials that allow the system to
demonstrate at least a few meaningful checks.

Ideally, the demonstration material should contain known, explainable
issues or allow a meaningful recomputation.

The team should know the expected outcomes in advance.

If model outputs or parsing results are cached for demo reliability, the
interface or demo explanation must not imply that those particular
checks were freshly executed during the presentation. Be transparent
about precomputed work.

## 17.4 End with the dossier

The final moment should show a professional dossier with:

-   Clear claims.
-   Evidence-based verdicts.
-   A concrete finding.
-   Clickable citations.
-   Data/code verification status.
-   Author questions.
-   A reasoned recommendation.

The audience should leave understanding that Verity does more than
summarize papers: it checks the evidence behind their claims.

------------------------------------------------------------------------

# 18. Key Product Decisions and Guardrails

The following principles should guide implementation decisions:

1.  **The evidence model comes before the report.** Reports are
    generated from structured findings, not the other way around.
2.  **The source of truth is the original material plus validated
    extracted representations.**
3.  **Citation existence and evidence relevance are separate
    validations.**
4.  **Deterministic checks should be used whenever a result can be
    calculated or compared directly.**
5.  **LLMs should interpret and explain, not replace deterministic
    arithmetic.**
6.  **A failed code run is not proof of a flawed paper.**
7.  **A successful code run is not proof of a correct paper.**
8.  **Missing information is not automatically evidence of wrongdoing.**
9.  **The system must be allowed to return "Cannot be assessed."**
10. **The Evidence Guardian should challenge negative findings.**
11. **The system must record what it did not check.**
12. **The interface must show real progress, not simulated progress.**
13. **Every important finding must link to its evidence.**
14. **Every agent task must have a meaningful responsibility and
    inspectable output.**
15. **The Lead Investigator coordinates; it does not bypass
    verification.**
16. **The final recommendation must be traceable to the findings.**
17. **The application must not depend on Next.js or Vercel.**
18. **The implementation should be modular enough to improve extraction,
    models, agents, and validation independently.**

------------------------------------------------------------------------

# 19. Expected Deliverables from the Coding Agent

The coding agent should translate this specification into a working
product. It should make reasonable engineering decisions without
requiring the product owner to prescribe every implementation detail.

Expected outcomes:

## Product experience

-   Polished opening screen.
-   PDF and supplementary-file upload.
-   Voice and text instructions.
-   Responsive particle sphere.
-   Three-phase investigation experience.
-   Agent roster and inspectable agent activity.
-   Live findings and activity feed.
-   Interactive dossier.
-   Source navigation and highlighting.
-   Ask the Auditor interaction, if time permits.

## Backend and review engine

-   Persistent investigation model.
-   Document ingestion and indexing.
-   Stable source locators.
-   Structured claim and finding records.
-   Agent/task orchestration.
-   Deterministic validation layer.
-   Statistical and numerical checks.
-   Dataset inspection.
-   Sandboxed code execution where feasible.
-   Dossier generation.
-   Collection summary support.
-   Persisted event stream.

## Reliability

-   Clear failure states.
-   Input validation.
-   Safe file handling.
-   Isolated code execution.
-   Reproducible evaluation tests.
-   No fabricated verification statuses.
-   Documentation of limitations.

## Engineering quality

-   Clear separation between frontend, backend, document processing,
    orchestration, verification, and reporting.
-   Maintainable project structure.
-   Environment configuration documented.
-   Database migrations.
-   Sensible logging.
-   Error handling.
-   A straightforward local development workflow.
-   Deployment instructions compatible with a non-Vercel deployment.

The coding agent should first inspect the repository and current project
state, then propose a practical implementation sequence. It should not
assume that any of the features described here already exist.

------------------------------------------------------------------------

# 20. Final Product Vision

Verity should feel like having a specialized scientific review team
available on demand.

The user gives it a paper and an objective. The Lead Investigator
organizes the work. Specialized agents investigate different dimensions
of the research. Statistical and data checks use deterministic
computation where possible. Code is inspected and executed safely when
available. The Evidence Guardian challenges findings and checks that
evidence actually supports the conclusions. The Dossier Writer turns the
verified results into a structured, traceable review.

The particle sphere, voice interaction, agent deployment, and live
activity feed make the process understandable and memorable. But the
real product is the evidence-verification system underneath.

**Verity's promise is not that AI can automatically determine scientific
truth. Its promise is that every important review finding can be traced
to evidence, every check has a recorded outcome, and every limitation is
made explicit.**

**Every claim deserves proof.**
