# -*- coding: utf-8 -*-
"""仓库测试包标记。

让 tests 成为常规包（regular package），从而优先于环境里可能存在的同名 site-packages 包
（部分 conda / pip 环境自带 tests 包）。命名空间包优先级低于常规包，没有本文件时
`from tests.fixtures... import ...` 会在装了同名包的机器上解析到 site-packages 而报
ModuleNotFoundError。

有了本文件，pytest 的 rootdir 插入点变成仓库根，测试之间互相引用统一写成
`from tests.tela_support import ...`。
"""
