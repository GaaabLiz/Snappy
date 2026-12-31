"""Collect offline manual files in folder and one-file PyInstaller builds."""

from PyInstaller.utils.hooks import collect_data_files

datas = collect_data_files("snappy.manuals", include_py_files=False)
