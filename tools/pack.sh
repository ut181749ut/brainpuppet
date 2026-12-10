#!/bin/sh
# 使い方: sh tools/pack.sh 出力.zip
set -e
PACK_TMP=/tmp/claude-0/-home-claude/da5578f6-3e2a-59f5-b43d-2e96f1d99564/scratchpad/pack
cd "$(dirname "$0")/../.."
find bp2 -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
rm -rf bp2/*.egg-info bp2/build bp2/.pytest_cache
rm -f "$1"
rm -rf $PACK_TMP && mkdir -p $PACK_TMP && cp -r bp2 $PACK_TMP/brainpuppet
(cd $PACK_TMP && zip -qr "$1" brainpuppet -x 'brainpuppet/tools/pack.sh')
