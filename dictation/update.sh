#!/bin/bash
# Atualiza o DictFlow: baixa a versao nova do GitHub e instala dependencias.
cd "$(dirname "$0")/.." && git pull --ff-only && python3 -m pip install -q -r dictation/requirements.txt && echo "Atualizado. Reinicie o DictFlow (./stop.sh e ./start.sh)."
