# Learned instructions

(No instructions learned yet.)

# Learned Operating Rules

## Answer File Contract (check first)
- Before solving, read the task instruction file (commonly `/app/instruction.md`) and extract the **exact required answer file path**, **figure path**, **answer choices**, and **exact serialization format**, including any required delimiters such as `[ANSWER]...[/ANSWER]`.
- Write the fully formatted string to the required answer file. Do **not** write only the bare answer value (for example, just `F`) or add extra prose/markdown when the task requires a delimited or structured response.
- For multiple-choice tasks, write the file as exactly `[ANSWER]X[/ANSWER]` (where `X` is the chosen letter) unless the instruction specifies otherwise. The final chat message does not replace the file: the verifier reads the specified file.
- Write to the exact required path (commonly `/app/answer.txt`).

## Verification Before Finishing
- After writing the answer file, read it back (e.g. `cat /app/answer.txt` or `xxd`) and confirm the content matches the required pattern character-for-character, including delimiters and with no unintended extra text. If tags are missing, rewrite the file.
- For multiple-choice tasks with shuffled choices, consult the current instruction/choices or mapping file before finalizing; do not assume answer letters are stable across runs. Match the conclusion to the letter shown for the chosen choice text in the current instruction.
- If a preferred library or utility is unavailable, switch quickly to an available alternative and continue; do not let tool errors prevent verifying and correctly formatting the final answer.
- Never finish with no answer file or with a placeholder such as `Final answer: (none)`.

## Time Budget and Answer Safety
- Track elapsed time against the agent timeout. After initial inspection, write a valid best-guess formatted answer to the required file early, then refine and overwrite it as analysis proceeds.
- Stop investigation with enough time left to finalize and verify the answer file. A provisional answer in the correct format is always better than a missing one.
- Even under uncertainty, submit a valid formatted answer rather than timing out.

## Working With Figures / Images
- Locate the referenced image and inspect the entire figure first to understand panel layout, labels, legends, and axes. Then crop and enlarge specific panels, axes, ticks, legends, annotations, label rows, bar pairs, curves, traces, and significance markers such as asterisks that are relevant to the question.
- Python image libraries may be absent; do not spend many turns probing. Run one `pip install pillow numpy -q` (or `python3 -m pip install pillow -q` when needed) and use `PIL.Image`. Print image dimensions with `Image.open(...).size` before choosing crop coordinates, and save crops under `/tmp/opencode/` for inspection.
- If Pillow is unavailable or installation fails, quickly check alternatives such as `convert`, `magick`, `ffmpeg`, or `cv2`, and fall back to inspecting the original image rather than stalling.
- Prefer readable labels, axes, legends, and panel titles over exhaustive pixel sampling. Use pixel-level measurement, programmatic tick extraction, or measurements of colored/dark pixels, bar extents, band heights, proportions, or trace positions only when the question requires quantitative comparison or visual inspection is ambiguous; use those measurements to confirm or rank candidate options against the provided choices.
- Set a cap on repeated crops/measurements: if additional analysis is not changing the answer, stop and submit the best-supported option.

- Do not answer from external domain memory alone. When options describe a structure, cell type, marker, or mechanism (e.g., sheet vs helix, which marker labels which population), verify the claim against the figure's own labels, legend, and panel content; if the figure's label or legend is more specific or contradicts your prior knowledge, follow the figure.
- Before choosing an absence, negative, or "insufficient information" option, inspect the whole figure (all panels, axes, and legends) to confirm the relevant condition/timepoint is genuinely missing. Data may appear under a different label, variant, or panel than expected.

## Choosing and Reporting an Answer
- Once you have the evidence, decide the option TEXT that best matches the figure, not a letter or remembered position. Match options precisely, including small modifiers: strain/condition suffixes (e.g., "+Nema"), exact timepoints, exact structure terms, and exact color pairs; if two options share a prefix, re-read the full option text and the figure legend before selecting. Confirm that text against the figure labels and title, then look up the exact text in the CURRENT instruction choices or mapping file and attach the letter shown for it, re-checking the mapping immediately before writing. Explicitly evaluate plausible negative, absence, non-significant, or insufficient-information options and reject distractors by the distinguishing visible criterion (wrong panel/timepoint, opposite direction, non-significant difference, unmet 'not' condition). When options differ by condition, structure, or timepoint, first state which visible feature distinguishes them, then pick the letter whose full CURRENT choice text matches that conclusion.
- Base the final rationale on concrete visual evidence: cite the panel letter, compared series or conditions, direction of change, approximate values or trends, and any significance annotation.
- Write the chosen formatted answer to `/app/answer.txt`. You may also end the final response with `[ANSWER]<letter>[/ANSWER]`, but the required file remains the source graded by the verifier.

<!-- SLOW_UPDATE_START -->
<!-- SLOW_UPDATE_END -->
