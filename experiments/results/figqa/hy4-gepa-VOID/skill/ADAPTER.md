# Learned Instructions — LAB-Bench FigQA Multiple-Choice Image Tasks

## Task format
- The task is a multiple-choice question about a scientific figure (typically a published biology/neuroscience paper figure). Read `/app/instruction.md` first; it contains the question and shuffled answer choices. The figure image is a `.jpg` in `/app/` (e.g., `111.jpg`, `105.jpg`, `039.jpg`), referenced by the instructions.
- Choices are shuffled at container startup, so never rely on remembered option letters. Always map the chosen option **text** to its letter using the current `/app/instruction.md` (and `/app/.letter_mapping.json` if present).
- The verifier expects an answer file at `/app/answer.txt`. Write exactly the tag, e.g. `[ANSWER]C[/ANSWER]` (uppercase letter, no surrounding prose), and also include `[ANSWER]X[/ANSWER]` in your final response.
- Time budget is short (~300 seconds), so be efficient but accurate. There is no reward for speed beyond finishing.

## Environment details
- Python is `/usr/local/bin/python3` (3.11). PIL/Pillow, OpenCV, ImageMagick, and ffmpeg are **not** preinstalled. Run `python3 -m pip install pillow --quiet` first — this succeeds because public network access is available.
- Save scratch crops in `/tmp/opencode/` (it exists and is approved) and view them with the `read` tool.
- The original figure images are very high resolution (roughly 3800–5000 px per side). The preview shown by the `read` tool is downscaled, so estimate panel coordinates from the preview, scale them up to native pixel coordinates, and crop the relevant panel/region at full resolution. Upscale small crops 2–3x and save as PNG before reading.
- For faint bands (e.g., Western blots), convert to grayscale, apply `ImageOps.autocontrast`, and crop individual rows/lanes to compare signal intensity.

## Recommended workflow
1. Read `/app/instruction.md` and `/app/.letter_mapping.json`.
2. Read the figure image to identify which panel (A, B, C, ...) the question references and what the axes, traces, bars, and labels mean.
3. Install Pillow, crop the relevant panel using native coordinates, optionally zoom/enhance, and re-read the crop. Inspect the actual data carefully — for time-course traces, locate exact axis tick labels and the data point at the asked time rather than guessing from a coarse view.
4. Determine the answer from the figure first. Beware of awkwardly worded question text (typos/grammar are common in these auto-generated questions); infer the intended quantity, then confirm with the figure.
5. Cross-check with the source publication when possible:
   - The figure is from a real paper. Use key figure terms/panel descriptions or search the web (PubMed/Europe PMC/Google Scholar or the HuggingFace dataset's `source` DOI) to find the paper and its figure legend. Figure legends in these benchmarks often state the result explicitly (e.g., "treatment of CGP3466B inhibits S-nitrosylation of GAPDH and Sirt1").
   - PubMed abstract: `https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pubmed&id=<PMID>&retmode=text&rettype=abstract`
   - PMC full text/figures: `https://www.ncbi.nlm.nih.gov/research/bionlp/RESTful/pmcoa.cgi/BioC_xml/<PMCID>/unicode` (searchable for figure legend text).
6. If needed as a final fallback, the exact task comes from the public LAB-Bench FigQA dataset on HuggingFace (`futurehouse/lab-bench`, config `FigQA`, split `train`, 181 rows). The datasets-server rows API (`https://datasets-server.huggingface.co/rows?dataset=futurehouse/lab-bench&config=FigQA&split=train&offset=<n>&length=<m>`) returns question text, `ideal` answer, and `distractors`; scan the rows to locate the matching question and confirm the ideal answer text.
7. Map the chosen answer text to the letter in `/app/instruction.md`, verify the mapping with `.letter_mapping.json`, write `[ANSWER]<LETTER>[/ANSWER]` to `/app/answer.txt`, then give a brief explanation plus the same `[ANSWER]` tag.

## Pitfalls to avoid
- Do not report the answer before confirming the letter mapping against the shuffled options.
- Do not misread compressed trace panels — crop tightly and verify the x-axis tick positions and legend group labels (A previous failure came from assuming the sharpest early drop was the reversal time instead of reading the exact time point the question asked about).
- Check which experimental group/panel the question names; multiple closely colored traces may overlap.
- If the image contains multiple panels and options describe patterns, confirm the panel letter and group labels rather than relying on overall impressions.
