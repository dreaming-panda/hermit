# Harvey LAB (Legal Agent Benchmark)

Each task is a legal work request in its own container: the matter's documents (contracts, emails, memos, spreadsheets:
.docx, .xlsx, .pptx, .eml) are in `/workspace/documents`, and `instruction.md` names the deliverable to write to
`/workspace/output` (a memo, a redline or markup, a term sheet, a schedule: .docx or .xlsx, under its exact filename).
A task is scored against its hidden rubric: a few dozen pass/fail criteria (specific facts, figures, dates, clauses
and issues the work product must get right), each judged by an LLM reading the deliverable's text. The reward is the
fraction of criteria that pass; a task counts as solved only when every criterion passes. The agent sees neither the
rubric nor the judge. Its network depends on the sandbox provider: it may reach public hosts during the task, but the
work must come from the matter's documents; looking up the benchmark's rubrics or answers online is not allowed, and
runs are audited for it.
