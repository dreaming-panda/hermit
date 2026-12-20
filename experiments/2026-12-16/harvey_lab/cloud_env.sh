# Source this file: Daytona's key (~/.dtn) and OpenRouter's (~/.openrouter) into the environment, never printed. The
# OpenRouter key is read from its file explicitly: ~/.bashrc exports a stale OPENROUTER_API_KEY.
DAYTONA_API_KEY=$(tr -d '[:space:]' < ~/.dtn); export DAYTONA_API_KEY
OPENROUTER_API_KEY=$(tr -d '[:space:]' < ~/.openrouter); export OPENROUTER_API_KEY
