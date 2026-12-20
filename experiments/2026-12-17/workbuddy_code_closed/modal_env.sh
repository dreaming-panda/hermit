# Source this file: exports MODAL_TOKEN_ID / MODAL_TOKEN_SECRET read from ~/.modal (never printed), so Modal uses this
# token without touching ~/.modal.toml's profiles or its active one.
MODAL_TOKEN_ID=$(grep -oE -- '--token-id[= ][^ ]+' ~/.modal | head -1 | sed -E 's/--token-id[= ]//')
MODAL_TOKEN_SECRET=$(grep -oE -- '--token-secret[= ][^ ]+' ~/.modal | head -1 | sed -E 's/--token-secret[= ]//')
export MODAL_TOKEN_ID MODAL_TOKEN_SECRET
