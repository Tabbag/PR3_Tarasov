#!/usr/bin/env python3
"""Точка входа практической работы: python lab.py <команда>."""
import sys

sys.dont_write_bytecode = True

import lab_spec  # noqa: E402
import labkit  # noqa: E402

if __name__ == "__main__":
    labkit.main(lab_spec)
