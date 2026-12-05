# -*- coding: utf-8 -*-
# tools：配套工具包的父包（db_copy / db_merge / mail …）。
# v6.15.0 之前这里是"隐式命名空间包"（没有 __init__.py）：源码直跑没问题，
# 但 PyInstaller 的 --collect-submodules 收不到子包，打出来的 exe 会报
# ModuleNotFoundError: No module named 'pm_workbench.tools'。补上这个文件即可。
