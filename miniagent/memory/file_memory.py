from pathlib import Path
from typing import Any
import json
class FileMemory:
    def __init__(self, path: str | Path) -> None:
        # 记忆文件的位置
        self.path = Path(path)
        # 加载到内存里的记忆数据
        self.data: dict[str, Any] = self._load()

    #这是从磁盘JSON -> Python 字典
    def _load(self) -> dict[str, Any]:
        #记忆文件不存在时，从空记忆开始
        if not self.path.exists():
            #文件不存在时返回空字典
            return {}
        #文件存在时读取文件内容
        text = self.path.read_text(encoding="utf-8")
        try:
            #将记忆文件内容转换为字典
            data = json.loads(text)
        except json.JSONDecodeError as e:
            #格式错误时抛出异常
            raise ValueError(f"记忆文件不是有效的 JSON：{self.path}；原因：{e}") from e
        if not isinstance(data, dict):
            raise ValueError( f"记忆文件的顶层结构必须是 JSON 对象：{self.path}")
        return data

    #这是从Python 字典 -> 磁盘JSON
    def _save(self) -> None:
        #self.path.parent 是记忆文件的父目录 path:data/user/memory.json path.parent:data/user
        #parents=True  data 和 user 都不存在时逐层创建。
        #exist_ok=True 目录已存在时不要报错
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # json.dumps 是将Python 字典转换为JSON字符串
        # ensure_ascii=False 是确保JSON字符串中的非ASCII字符不被转换为\uXXXX格式
        # indent=2 是缩进2个空格
        text = json.dumps(
            self.data,
            ensure_ascii=False,
            indent=2,
        )
        #把字符串写到磁盘
        self.path.write_text(text, encoding="utf-8")
    #=======================实现方法===========================
    #设置记忆
    def set(self,key:str,value:Any) -> None:
        """新增或更新一条记忆，并立即持久化。"""
        self.data[key] = value
        self._save() 
    #读取记忆
    def get(self, key:str, default:Any = None) -> Any:
        """读取一条记忆，key 不存在时返回默认值。"""
        return self.data.get(key, default)
    #删除记忆
    def delete(self, key:str) -> bool:
        """删除一条记忆，并立即持久化。"""
        #判断key是否存在
        if key not in self.data:
            #不存在返回False
            return False
        #存在就删除＋持久化保存
        self.data.pop(key,None)
        self._save()
        #返回True
        return True
    #清空记忆
    def clear(self) -> None:
        """清空所有记忆，并立即持久化。"""
        self.data.clear()
        self._save()