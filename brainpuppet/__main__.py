# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
import sys

from .cli import main
from .winpath import hint

if len(sys.argv) <= 1 or sys.argv[1] not in ("setup-path", "-h", "--help", "--version"):
    hint()
main()
