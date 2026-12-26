#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-only
import sys

sys.path.insert(0, "/usr/share/auralis")
from auralis.@MODULE@ import main  # noqa: E402

sys.exit(main())
