#!/usr/bin/env bash
# Saab EPC UMF & Hotspot Extractor Execution Wrapper
set -e

# Change directory to the script directory to keep paths relative
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "Executing Saab EPC UMF Extractor..."
python3 extract.py --epc-dir ./EPC --out-dir ./Output "$@"
