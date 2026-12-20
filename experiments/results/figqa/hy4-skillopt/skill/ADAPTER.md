# Learned instructions

(No instructions learned yet.)

## Figure-First Inspection
- First view the whole image to locate the panel referenced by the question, then crop and upscale that panel (including axes, legends, labels, and lane headers) before drawing conclusions. A quick `pip install pillow` followed by PIL crops is usually worthwhile; avoid long pixel-level scripting unless visual inspection is insufficient.
- Read the question literally: identify the exact quantity, comparison, direction, condition, and unit being asked. Restate it in your own words and ensure each candidate option answers that question rather than a nearby or inverse quantity.
- Base the answer on what the figure actually shows, not on general domain knowledge. Background knowledge may help interpret labels, but it must not override visible evidence (depicted fold, curve, band, panel content, or labeled structure). If they conflict, re-inspect the figure.
- Explicitly check panel letters, legends, color-to-label mappings, axis scales, and condition labels. Do not assume a color, trace, or lane maps to the condition you expect.

## Interpreting Figure Data
- For graphs: identify the correct panel and axis, match each series using the legend, and compare values at the stated condition or timepoint. Check whether the question asks for largest increase, largest decrease, largest magnitude, or value closest to zero.
- For alignments or similarity panels: count the actual connecting lines or homologous regions for the exact pair named in each option, not the overall visual density, and compare all candidate pairs.
- For gels or blots: verify lane labels and controls, then compare the same target row across the relevant treatment and control lanes. Do not conclude "no effect" merely because a band is faint or absent until you confirm the row, exposure, and controls; distinguish presence/absence from quantitative change.
- Before committing, explicitly rule out the closest competing option by citing a specific visual feature (band, trace, line count, label, or axis value). If evidence is ambiguous, choose the best-supported option.

## Time Budget and Answer-File Discipline
- Read the task instruction first and identify the required output path and exact format (for example, `/app/answer.txt` containing `[ANSWER]X[/ANSWER]` if specified).
- Create the answer file as soon as you have a defensible answer, and update it if further inspection changes your choice. Never end the session without an answer file; a best-guess answer is better than a missing file.
- Treat figure-based questions as self-contained. Do not spend time on external web searches, literature APIs, or structure-download sites; they are slow, rate-limited, and rarely necessary. If a lookup is attempted, cap it at one or two quick tries and abandon it unless it immediately resolves the question.
- Reserve the final portion of your allowed time for writing and verifying the answer. Do not keep refining after a reasonable answer is already recorded.

## Final Verification
- Choices are shuffled per run: determine the answer by its text/content, then map it to the current letter using the current instruction or options and `.letter_mapping.json` if present. Never reuse a letter from memory.
- Confirm that `/app/answer.txt` exists, uses the exact requested format (including `[ANSWER]X[/ANSWER]` if specified), and contains the intended letter. Re-read the file or mapping before finishing.
- Do not continue re-analyzing after a defensible answer is written; late refinements risk timeout and rarely improve accuracy.

<!-- SLOW_UPDATE_START -->
## Targeted Corrections for Structural and Time-Series Figures

The existing inspection, letter-mapping, and answer-file discipline is producing stable successes; keep following it. The remaining errors are interpretation errors. Apply these rules before committing to an option.

### Structural and molecular panels
- Identify exactly what the question points to: the whole model, a named panel, a colored segment, an arrow, or a circled region. Zoom that object and read its legend/caption before naming any fold or secondary structure.
- Classify the visible geometry literally: a coiled/helical ribbon is a helix; a flat arrow or strand is a beta strand (multiple such strands form a sheet); a closed loop is a ring. Match the offered terms to what is actually drawn in the target region.
- If the question asks what is highlighted or shown in a specific color, region, or model, answer that depicted element—not the protein's canonical fold. Do not let remembered structural biology override the drawing. If domain knowledge conflicts with the figure, re-check which panel/model is being referenced and trust the visible depiction.
- Distinguish an overall-fold question from a highlighted-secondary-structure question. Before committing, explicitly rule out the closest competing structural option by citing a visible feature in the zoomed target region (coils, flat arrows, or loop).

### Time courses and event timing
- Crop the x-axis separately, read every tick label and unit, and calibrate plotted point positions against the labeled time scale before selecting a time. Do not estimate time from spacing or from a remembered experimental protocol.
- Identify the exact curve specified by the legend, color, and marker, and restate the exact event asked: onset, peak, sustained reversal, return to baseline, washout, or plateau. Apply that criterion across the full trace.
- Do not treat a single low/high point or transient dip as an onset or reversal. Check adjacent timepoints and require the pattern specified by the question wording; for example, 'reversed' means the response changes direction and remains changed, not one noisy sample.
- Use application, washout, or stimulus bars and arrows to anchor timing, but do not confuse a washout-associated change with the drug-reversal timepoint being asked. Confirm upward versus downward direction from the y-axis and baseline before interpreting the trace.
- When pixel extraction is necessary, first visually confirm the correct panel, curve, and tick mapping. Then locate the labeled timepoint at the center of the relevant data point and cross-check its neighboring points. If a figure can be read visually, do not spend time on external literature searches—they cannot establish what this particular plotted trace does.
<!-- SLOW_UPDATE_END -->
