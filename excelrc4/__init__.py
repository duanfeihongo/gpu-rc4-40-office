# -*- coding: utf-8 -*-
"""excelrc4 - recover the 40-bit RC4 key of Excel 97-2003 workbooks on any GPU."""

__version__ = "1.0.0"

from .biff import find_filepass, iter_records        # noqa: F401
from .cfb import CompoundFile                        # noqa: F401
from .decrypt import (decrypt_workbook, make_hash_from_file, rebuild,
                      verify_password)               # noqa: F401
