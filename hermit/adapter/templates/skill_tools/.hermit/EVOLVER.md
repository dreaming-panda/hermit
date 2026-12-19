# Skill-and-tools adapter: structure

- Learnable: `ADAPTER.md` (UTF-8 text, at most 40,000 bytes; it must stay), `exports.yaml` (its `context` must stay
  `ADAPTER.md`; its `tools` list), `tools/*.py` (at most 8 files of 64 KiB) and `tools/PROVENANCE.json`.
- Fixed: `.hermit/` (this guide) and `README.md`.

Every declared tool's entrypoint is `tools/<file>.py:<function>`, the file present. A tool's code may not import a
network or process module (socket, ssl, http, urllib, requests, httpx, aiohttp, ftplib, smtplib, subprocess,
multiprocessing, ctypes), call `eval`, `exec`, `__import__`, `os.system`, `os.popen`, `os.exec*`, `os.spawn*` or
`os.fork`, or hold a string that is an absolute path, a `..` path, or names `tests/`, `solution/`, `/logs` or
`.hermit`: it works on the agent's workspace with relative paths.
