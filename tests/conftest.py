"""测试共享 fixture。"""

import shutil
import uuid
from pathlib import Path

import pytest


@pytest.fixture
def workdir():
    """项目内可写的临时目录，测试结束自动删除。

    不使用 pytest 的 ``tmp_path``：它走 ``tempfile.mkdtemp``（权限 0o700），
    在某些受限环境（例如带额外 ACL 的沙箱）里建出来的目录无法再写入。
    这里用默认权限在项目目录下创建，兼容两种环境。
    """
    base = Path(__file__).resolve().parent / "_tmp"
    base.mkdir(exist_ok=True)
    path = base / f"case_{uuid.uuid4().hex}"
    path.mkdir()
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)
