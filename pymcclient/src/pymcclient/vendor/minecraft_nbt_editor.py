#!/usr/bin/env python3
"""
Minecraft NBT Parser and Editor
支持解析、编辑和保存 Minecraft NBT (Named Binary Tag) 格式文件

版本支持:
- 完全支持 Minecraft 1.20.5+ (新物品组件格式)
- 向后兼容 Minecraft ≤1.20.4 (传统 tag 格式)
- 兼容 Minecraft 1.21.x 最新版本

主要特性:
- 物品组件系统 (1.20.5+)
- 异构列表支持 (1.21.5+)
- 增强的 SNBT 格式
- VarInt/VarLong 编码支持
"""

import struct
import gzip
import zlib
import io
import re
import json
from typing import Any, Dict, List, Union, BinaryIO
from enum import IntEnum


class NBTTagType(IntEnum):
    """NBT 标签类型定义"""
    TAG_End = 0
    TAG_Byte = 1
    TAG_Short = 2
    TAG_Int = 3
    TAG_Long = 4
    TAG_Float = 5
    TAG_Double = 6
    TAG_Byte_Array = 7
    TAG_String = 8
    TAG_List = 9
    TAG_Compound = 10
    TAG_Int_Array = 11
    TAG_Long_Array = 12


class NBTTag:
    """NBT 标签基类"""
    
    def __init__(self, name: str = "", value: Any = None):
        self.name = name
        self.value = value
    
    def __repr__(self):
        return f"{self.__class__.__name__}('{self.name}': {self.value})"
    
    def to_snbt(self, indent: int = 0) -> str:
        """转换为 SNBT (字符串化NBT) 格式"""
        raise NotImplementedError


class TAG_Byte(NBTTag):
    """TAG_Byte: 8位有符号整数"""
    tag_type = NBTTagType.TAG_Byte
    
    def __init__(self, name: str = "", value: int = 0):
        super().__init__(name, value)
    
    def set(self, value: int):
        """设置值，支持链式调用"""
        self.value = value
        return self
    
    def to_snbt(self, indent: int = 0) -> str:
        return f"{self.value}b"


class TAG_Short(NBTTag):
    """TAG_Short: 16位有符号整数 (大端序)"""
    tag_type = NBTTagType.TAG_Short
    
    def __init__(self, name: str = "", value: int = 0):
        super().__init__(name, value)
    
    def set(self, value: int):
        """设置值，支持链式调用"""
        self.value = value
        return self
    
    def to_snbt(self, indent: int = 0) -> str:
        return f"{self.value}s"


class TAG_Int(NBTTag):
    """TAG_Int: 32位有符号整数 (大端序)"""
    tag_type = NBTTagType.TAG_Int
    
    def __init__(self, name: str = "", value: int = 0):
        super().__init__(name, value)
    
    def set(self, value: int):
        """设置值，支持链式调用"""
        self.value = value
        return self
    
    def to_snbt(self, indent: int = 0) -> str:
        return str(self.value)


class TAG_Long(NBTTag):
    """TAG_Long: 64位有符号整数 (大端序)"""
    tag_type = NBTTagType.TAG_Long
    
    def __init__(self, name: str = "", value: int = 0):
        super().__init__(name, value)
    
    def set(self, value: int):
        """设置值，支持链式调用"""
        self.value = value
        return self
    
    def to_snbt(self, indent: int = 0) -> str:
        return f"{self.value}L"


class TAG_Float(NBTTag):
    """TAG_Float: 32位 IEEE-754 浮点数 (大端序)"""
    tag_type = NBTTagType.TAG_Float
    
    def __init__(self, name: str = "", value: float = 0.0):
        super().__init__(name, value)
    
    def set(self, value: float):
        """设置值，支持链式调用"""
        self.value = value
        return self
    
    def to_snbt(self, indent: int = 0) -> str:
        return f"{self.value}f"


class TAG_Double(NBTTag):
    """TAG_Double: 64位 IEEE-754 浮点数 (大端序)"""
    tag_type = NBTTagType.TAG_Double
    
    def __init__(self, name: str = "", value: float = 0.0):
        super().__init__(name, value)
    
    def set(self, value: float):
        """设置值，支持链式调用"""
        self.value = value
        return self
    
    def to_snbt(self, indent: int = 0) -> str:
        return f"{self.value}d"


class TAG_Byte_Array(NBTTag):
    """TAG_Byte_Array: 字节数组"""
    tag_type = NBTTagType.TAG_Byte_Array
    
    def __init__(self, name: str = "", value: bytes = b""):
        super().__init__(name, value if value else b"")
    
    def set(self, value: bytes):
        """设置值，支持链式调用"""
        self.value = value
        return self
    
    def to_snbt(self, indent: int = 0) -> str:
        return f"[B;{','.join(str(b) for b in self.value)}]"


class TAG_String(NBTTag):
    """TAG_String: UTF-8 字符串"""
    tag_type = NBTTagType.TAG_String
    
    def __init__(self, name: str = "", value: str = ""):
        super().__init__(name, value)
    
    def set(self, value: str):
        """设置值，支持链式调用"""
        self.value = value
        return self
    
    def to_snbt(self, indent: int = 0) -> str:
        # 转义特殊字符
        escaped = self.value.replace('\\', '\\\\').replace('"', '\\"')
        return f'"{escaped}"'


class TAG_List(NBTTag):
    """TAG_List: 列表 (同类型元素)"""
    tag_type = NBTTagType.TAG_List
    
    def __init__(self, name: str = "", value: List[NBTTag] = None, list_type: NBTTagType = None):
        super().__init__(name, value if value is not None else [])
        
        # 自动推断列表类型
        if list_type is None:
            if self.value and len(self.value) > 0:
                # 从第一个元素推断类型
                self.list_type = self.value[0].tag_type
            else:
                # 空列表默认为 TAG_End
                self.list_type = NBTTagType.TAG_End
        else:
            self.list_type = list_type
    
    def __getitem__(self, index: int) -> NBTTag:
        """支持索引访问"""
        return self.value[index]
    
    def __setitem__(self, index: int, value: Union[NBTTag, int, float, str, bool, dict]):
        """支持索引设置，自动转换类型"""
        if isinstance(value, NBTTag):
            if value.tag_type != self.list_type and self.list_type != NBTTagType.TAG_End:
                raise TypeError(f"列表类型不匹配: 期望 {self.list_type}, 得到 {value.tag_type}")
            self.value[index] = value
        else:
            nbt_value = self._python_to_nbt(value, "")
            if nbt_value.tag_type != self.list_type and self.list_type != NBTTagType.TAG_End:
                raise TypeError(f"列表类型不匹配: 期望 {self.list_type}, 得到 {nbt_value.tag_type}")
            self.value[index] = nbt_value
    
    def __len__(self) -> int:
        """返回列表长度"""
        return len(self.value)
    
    def __iter__(self):
        """迭代列表元素"""
        return iter(self.value)
    
    def __delitem__(self, index: int):
        """支持删除元素"""
        del self.value[index]
    
    def append(self, value: Union[NBTTag, int, float, str, bool, dict]):
        """添加元素，自动转换类型"""
        if isinstance(value, NBTTag):
            if self.list_type == NBTTagType.TAG_End:
                self.list_type = value.tag_type
            elif value.tag_type != self.list_type:
                raise TypeError(f"列表类型不匹配: 期望 {self.list_type}, 得到 {value.tag_type}")
            self.value.append(value)
        else:
            nbt_value = self._python_to_nbt(value, "")
            if self.list_type == NBTTagType.TAG_End:
                self.list_type = nbt_value.tag_type
            elif nbt_value.tag_type != self.list_type:
                raise TypeError(f"列表类型不匹配: 期望 {self.list_type}, 得到 {nbt_value.tag_type}")
            self.value.append(nbt_value)
        return self
    
    def extend(self, values: List[Union[NBTTag, int, float, str, bool, dict]]):
        """批量添加元素"""
        for val in values:
            self.append(val)
        return self
    
    def insert(self, index: int, value: Union[NBTTag, int, float, str, bool, dict]):
        """在指定位置插入元素"""
        if isinstance(value, NBTTag):
            if self.list_type == NBTTagType.TAG_End:
                self.list_type = value.tag_type
            elif value.tag_type != self.list_type:
                raise TypeError(f"列表类型不匹配: 期望 {self.list_type}, 得到 {value.tag_type}")
            self.value.insert(index, value)
        else:
            nbt_value = self._python_to_nbt(value, "")
            if self.list_type == NBTTagType.TAG_End:
                self.list_type = nbt_value.tag_type
            elif nbt_value.tag_type != self.list_type:
                raise TypeError(f"列表类型不匹配: 期望 {self.list_type}, 得到 {nbt_value.tag_type}")
            self.value.insert(index, nbt_value)
        return self
    
    def remove(self, value: NBTTag):
        """移除指定元素"""
        self.value.remove(value)
        return self
    
    def pop(self, index: int = -1) -> NBTTag:
        """弹出指定位置的元素"""
        return self.value.pop(index)
    
    def clear(self):
        """清空列表"""
        self.value.clear()
        self.list_type = NBTTagType.TAG_End
        return self
    
    def _python_to_nbt(self, value: Any, name: str = "") -> NBTTag:
        """将 Python 原生类型转换为 NBT 标签"""
        # 如果已经是 NBTTag，直接返回（可能需要更新名称）
        if isinstance(value, NBTTag):
            if name and value.name != name:
                value.name = name
            return value
        elif isinstance(value, bool):
            return TAG_Byte(name, 1 if value else 0)
        elif isinstance(value, int):
            return TAG_Int(name, value)
        elif isinstance(value, float):
            return TAG_Double(name, value)
        elif isinstance(value, str):
            return TAG_String(name, value)
        elif isinstance(value, dict):
            compound = {}
            for k, v in value.items():
                compound[k] = self._python_to_nbt(v, k)
            return TAG_Compound(name, compound)
        else:
            raise ValueError(f"不支持的类型: {type(value)}")
    
    def find_all(self, name: str = None, value: Any = None, 
                 tag_type: NBTTagType = None) -> List[tuple]:
        """递归查找所有匹配的标签
        
        Args:
            name: 标签名称（可选）
            value: 标签值（可选）
            tag_type: 标签类型（可选）
            
        Returns:
            List[tuple]: 匹配的标签列表，每个元素为 (path, tag)
        """
        results = []
        self._find_all_recursive(results, [], name, value, tag_type)
        return results
    
    def _find_all_recursive(self, results: List[tuple], path: List[str],
                           name: str = None, value: Any = None,
                           tag_type: NBTTagType = None):
        """递归查找辅助方法"""
        for i, tag in enumerate(self.value):
            current_path = path + [f"[{i}]"]
            
            # 检查是否匹配条件
            match = True
            if name is not None and tag.name != name:
                match = False
            if value is not None and hasattr(tag, 'value') and tag.value != value:
                match = False
            if tag_type is not None and tag.tag_type != tag_type:
                match = False
            
            if match:
                results.append((''.join(current_path), tag))
            
            # 递归搜索子标签
            if isinstance(tag, TAG_Compound):
                tag._find_all_recursive(results, current_path, name, value, tag_type)
            elif isinstance(tag, TAG_List):
                tag._find_all_recursive(results, current_path, name, value, tag_type)
    
    def filter(self, predicate) -> List[NBTTag]:
        """按条件过滤列表元素
        
        Args:
            predicate: 谓词函数，接收一个标签，返回 bool
            
        Returns:
            List[NBTTag]: 过滤后的标签列表
            
        Examples:
            >>> # 查找所有 count > 1 的物品
            >>> items = inventory.filter(lambda item: item['count'].value > 1)
            
            >>> # 查找所有钻石物品
            >>> diamonds = inventory.filter(lambda item: 'diamond' in item['id'].value)
        """
        return [tag for tag in self.value if predicate(tag)]
    
    def find_first(self, predicate) -> NBTTag:
        """查找第一个匹配的元素
        
        Args:
            predicate: 谓词函数，接收一个标签，返回 bool
            
        Returns:
            NBTTag: 第一个匹配的标签，如果没有则返回 None
        """
        for tag in self.value:
            if predicate(tag):
                return tag
        return None
    
    def to_snbt(self, indent: int = 0) -> str:
        if not self.value:
            return "[]"
        
        items = [tag.to_snbt(indent + 2) for tag in self.value]
        
        # 如果列表很短，在一行显示
        if len(items) <= 3 and all(len(item) < 20 for item in items):
            return f"[{','.join(items)}]"
        
        # 否则多行显示
        indent_str = " " * indent
        next_indent_str = " " * (indent + 2)
        items_str = f",\n{next_indent_str}".join(items)
        return f"[\n{next_indent_str}{items_str}\n{indent_str}]"


class TAG_Compound(NBTTag):
    """TAG_Compound: 复合标签 (键值对)"""
    tag_type = NBTTagType.TAG_Compound
    
    def __init__(self, name: str = "", value: Dict[str, NBTTag] = None):
        super().__init__(name, value if value is not None else {})
    
    def __getitem__(self, key: str) -> NBTTag:
        return self.value[key]
    
    def __setitem__(self, key: str, value: Union[NBTTag, int, float, str, bool, list, dict]):
        """支持直接设置 Python 原生类型，自动转换为 NBT 标签"""
        if isinstance(value, NBTTag):
            self.value[key] = value
        else:
            self.value[key] = self._python_to_nbt(value, key)
    
    def __contains__(self, key: str) -> bool:
        return key in self.value
    
    def __delitem__(self, key: str):
        """支持删除键"""
        del self.value[key]
    
    def __len__(self) -> int:
        """返回键值对数量"""
        return len(self.value)
    
    def __iter__(self):
        """迭代所有键"""
        return iter(self.value)
    
    def keys(self):
        """返回所有键"""
        return self.value.keys()
    
    def values(self):
        """返回所有值"""
        return self.value.values()
    
    def items(self):
        """返回所有键值对"""
        return self.value.items()
    
    def get(self, key: str, default: Any = None) -> NBTTag:
        return self.value.get(key, default)
    
    def set(self, key: str, value: Union[NBTTag, int, float, str, bool, list, dict]):
        """便捷设置方法，支持链式调用"""
        self[key] = value
        return self
    
    def update(self, other: Union[Dict[str, Any], 'TAG_Compound']):
        """批量更新，支持字典或另一个 TAG_Compound"""
        if isinstance(other, TAG_Compound):
            self.value.update(other.value)
        elif isinstance(other, dict):
            for key, val in other.items():
                self[key] = val
        return self
    
    def _python_to_nbt(self, value: Any, name: str = "") -> NBTTag:
        """将 Python 原生类型转换为 NBT 标签"""
        # 如果已经是 NBTTag，直接返回（可能需要更新名称）
        if isinstance(value, NBTTag):
            if name and value.name != name:
                value.name = name
            return value
        elif isinstance(value, bool):
            return TAG_Byte(name, 1 if value else 0)
        elif isinstance(value, int):
            return TAG_Int(name, value)
        elif isinstance(value, float):
            return TAG_Double(name, value)
        elif isinstance(value, str):
            return TAG_String(name, value)
        elif isinstance(value, list):
            if not value:
                return TAG_List(name, [], NBTTagType.TAG_End)
            items = [self._python_to_nbt(item, "") for item in value]
            list_type = items[0].tag_type if items else NBTTagType.TAG_End
            return TAG_List(name, items, list_type)
        elif isinstance(value, dict):
            compound = {}
            for k, v in value.items():
                compound[k] = self._python_to_nbt(v, k)
            return TAG_Compound(name, compound)
        elif isinstance(value, bytes):
            return TAG_Byte_Array(name, value)
        else:
            raise ValueError(f"不支持的类型: {type(value)}")
    
    def find_all(self, name: str = None, value: Any = None, 
                 tag_type: NBTTagType = None) -> List[tuple]:
        """递归查找所有匹配的标签
        
        Args:
            name: 标签名称（可选）
            value: 标签值（可选）
            tag_type: 标签类型（可选）
            
        Returns:
            List[tuple]: 匹配的标签列表，每个元素为 (path, tag)
            
        Examples:
            >>> # 查找所有名为 "id" 的标签
            >>> results = compound.find_all(name="id")
            
            >>> # 查找所有值为 "minecraft:diamond" 的标签
            >>> results = compound.find_all(value="minecraft:diamond")
            
            >>> # 查找所有 TAG_String 类型的标签
            >>> results = compound.find_all(tag_type=NBTTagType.TAG_String)
        """
        results = []
        self._find_all_recursive(results, [], name, value, tag_type)
        return results
    
    def _find_all_recursive(self, results: List[tuple], path: List[str],
                           name: str = None, value: Any = None,
                           tag_type: NBTTagType = None):
        """递归查找辅助方法"""
        for key, tag in self.value.items():
            current_path = path + [key]
            
            # 检查是否匹配条件
            match = True
            if name is not None and tag.name != name:
                match = False
            if value is not None and hasattr(tag, 'value') and tag.value != value:
                match = False
            if tag_type is not None and tag.tag_type != tag_type:
                match = False
            
            if match:
                results.append(('.'.join(current_path), tag))
            
            # 递归搜索子标签
            if isinstance(tag, TAG_Compound):
                tag._find_all_recursive(results, current_path, name, value, tag_type)
            elif isinstance(tag, TAG_List):
                tag._find_all_recursive(results, current_path, name, value, tag_type)
    
    def get_path(self, path: str) -> NBTTag:
        """通过路径获取标签
        
        Args:
            path: 点分隔的路径，支持数组索引 (例如: "Data.Player.Inventory[0].id")
            
        Returns:
            NBTTag: 找到的标签
            
        Raises:
            KeyError: 路径不存在
            
        Examples:
            >>> tag = compound.get_path("Data.Player.Health")
            >>> item = compound.get_path("Data.Player.Inventory[0]")
        """
        import re
        
        parts = re.split(r'\.|\[|\]', path)
        parts = [p for p in parts if p]  # 移除空字符串
        
        current = self
        for part in parts:
            if part.isdigit():  # 数组索引
                if not isinstance(current, TAG_List):
                    raise KeyError(f"无法在非列表标签上使用索引: {part}")
                current = current[int(part)]
            else:  # 字典键
                if not isinstance(current, TAG_Compound):
                    raise KeyError(f"无法在非复合标签上使用键: {part}")
                current = current[part]
        
        return current
    
    def has_path(self, path: str) -> bool:
        """检查路径是否存在
        
        Args:
            path: 点分隔的路径
            
        Returns:
            bool: 路径是否存在
        """
        try:
            self.get_path(path)
            return True
        except (KeyError, IndexError):
            return False
    
    def tree(self, max_depth: int = 3, show_types: bool = True,
             show_values: bool = False, max_value_len: int = 50) -> str:
        """生成树形结构字符串
        
        Args:
            max_depth: 最大深度
            show_types: 是否显示类型
            show_values: 是否显示值
            max_value_len: 值的最大长度
            
        Returns:
            str: 树形结构字符串
        """
        lines = []
        self._tree_recursive(lines, 0, max_depth, show_types, show_values, max_value_len)
        return '\n'.join(lines)
    
    def _tree_recursive(self, lines: List[str], depth: int, max_depth: int,
                       show_types: bool, show_values: bool, max_value_len: int,
                       prefix: str = ""):
        """递归生成树形结构"""
        if depth > max_depth:
            return
        
        indent = "  " * depth
        
        for i, (key, tag) in enumerate(self.value.items()):
            is_last = (i == len(self.value) - 1)
            connector = "└─ " if is_last else "├─ "
            
            # 构建行
            line = f"{indent}{connector}{key}"
            
            if show_types:
                type_name = tag.tag_type.name if hasattr(tag.tag_type, 'name') else str(tag.tag_type)
                line += f" [{type_name}]"
            
            if show_values and not isinstance(tag, (TAG_Compound, TAG_List)):
                value_str = str(tag.value)
                if len(value_str) > max_value_len:
                    value_str = value_str[:max_value_len] + "..."
                line += f" = {value_str}"
            
            # 对于列表和复合标签，显示子元素数量
            if isinstance(tag, TAG_List):
                line += f" ({len(tag)} items)"
            elif isinstance(tag, TAG_Compound):
                line += f" ({len(tag)} keys)"
            
            lines.append(line)
            
            # 递归处理子标签
            if depth < max_depth:
                if isinstance(tag, TAG_Compound):
                    next_prefix = indent + ("   " if is_last else "│  ")
                    tag._tree_recursive(lines, depth + 1, max_depth, show_types,
                                       show_values, max_value_len, next_prefix)
                elif isinstance(tag, TAG_List) and len(tag) > 0:
                    # 对于列表，只显示前几个元素
                    max_show = 3
                    for j, item in enumerate(tag.value[:max_show]):
                        item_line = f"{indent}{'   ' if is_last else '│  '}  [{j}]"
                        if show_types:
                            type_name = item.tag_type.name if hasattr(item.tag_type, 'name') else str(item.tag_type)
                            item_line += f" [{type_name}]"
                        
                        if isinstance(item, TAG_Compound):
                            item_line += f" ({len(item)} keys)"
                            lines.append(item_line)
                        elif isinstance(item, TAG_List):
                            item_line += f" ({len(item)} items)"
                            lines.append(item_line)
                        else:
                            if show_values:
                                value_str = str(item.value)
                                if len(value_str) > max_value_len:
                                    value_str = value_str[:max_value_len] + "..."
                                item_line += f" = {value_str}"
                            lines.append(item_line)
                    
                    if len(tag) > max_show:
                        lines.append(f"{indent}{'   ' if is_last else '│  '}  ... ({len(tag) - max_show} more)")
    
    def to_snbt(self, indent: int = 0) -> str:
        if not self.value:
            return "{}"
        
        indent_str = " " * indent
        next_indent_str = " " * (indent + 2)
        
        items = []
        for key, tag in self.value.items():
            # 键需要加引号（如果包含特殊字符）
            if any(c in key for c in ' {}[]":,'):
                key_str = f'"{key}"'
            else:
                key_str = key
            
            value_str = tag.to_snbt(indent + 2)
            items.append(f"{key_str}:{value_str}")
        
        # 如果复合标签很简单，在一行显示
        if len(items) <= 2 and all(len(item) < 30 for item in items):
            return f"{{{','.join(items)}}}"
        
        # 否则多行显示
        items_str = f",\n{next_indent_str}".join(items)
        return f"{{\n{next_indent_str}{items_str}\n{indent_str}}}"


class TAG_Int_Array(NBTTag):
    """TAG_Int_Array: 32位整数数组"""
    tag_type = NBTTagType.TAG_Int_Array
    
    def __init__(self, name: str = "", value: List[int] = None):
        super().__init__(name, value if value is not None else [])
    
    def set(self, value: List[int]):
        """设置值，支持链式调用"""
        self.value = value
        return self
    
    def to_snbt(self, indent: int = 0) -> str:
        return f"[I;{','.join(str(i) for i in self.value)}]"


class TAG_Long_Array(NBTTag):
    """TAG_Long_Array: 64位整数数组"""
    tag_type = NBTTagType.TAG_Long_Array
    
    def __init__(self, name: str = "", value: List[int] = None):
        super().__init__(name, value if value is not None else [])
    
    def set(self, value: List[int]):
        """设置值，支持链式调用"""
        self.value = value
        return self
    
    def to_snbt(self, indent: int = 0) -> str:
        return f"[L;{','.join(str(i) for i in self.value)}]"


class NBTReader:
    """NBT 二进制读取器"""
    
    def __init__(self, data: bytes):
        self.buffer = io.BytesIO(data)
    
    def read_byte(self) -> int:
        """读取 1 字节有符号整数"""
        return struct.unpack('>b', self.buffer.read(1))[0]
    
    def read_ubyte(self) -> int:
        """读取 1 字节无符号整数"""
        return struct.unpack('>B', self.buffer.read(1))[0]
    
    def read_short(self) -> int:
        """读取 2 字节有符号整数 (大端序)"""
        return struct.unpack('>h', self.buffer.read(2))[0]
    
    def read_ushort(self) -> int:
        """读取 2 字节无符号整数 (大端序)"""
        return struct.unpack('>H', self.buffer.read(2))[0]
    
    def read_int(self) -> int:
        """读取 4 字节有符号整数 (大端序)"""
        return struct.unpack('>i', self.buffer.read(4))[0]
    
    def read_long(self) -> int:
        """读取 8 字节有符号整数 (大端序)"""
        return struct.unpack('>q', self.buffer.read(8))[0]
    
    def read_float(self) -> float:
        """读取 4 字节浮点数 (大端序)"""
        return struct.unpack('>f', self.buffer.read(4))[0]
    
    def read_double(self) -> float:
        """读取 8 字节浮点数 (大端序)"""
        return struct.unpack('>d', self.buffer.read(8))[0]
    
    def read_varint(self) -> int:
        """读取 VarInt (变长 32 位有符号整数，最多 5 字节)
        
        编码规则：
        - 每个字节的低 7 位存储数据
        - 最高位 (MSB) 为 1 表示还有后续字节，为 0 表示结束
        - 小端序 (低位在前)
        """
        result = 0
        for i in range(5):  # VarInt 最多 5 字节
            byte = self.read_ubyte()
            result |= (byte & 0x7F) << (7 * i)
            if (byte & 0x80) == 0:  # MSB = 0，结束
                break
        
        # 转换为有符号整数
        if result >= 2**31:
            result -= 2**32
        
        return result
    
    def read_varlong(self) -> int:
        """读取 VarLong (变长 64 位有符号整数，最多 10 字节)
        
        编码规则：
        - 每个字节的低 7 位存储数据
        - 最高位 (MSB) 为 1 表示还有后续字节，为 0 表示结束
        - 小端序 (低位在前)
        """
        result = 0
        for i in range(10):  # VarLong 最多 10 字节
            byte = self.read_ubyte()
            result |= (byte & 0x7F) << (7 * i)
            if (byte & 0x80) == 0:  # MSB = 0，结束
                break
        
        # 转换为有符号整数
        if result >= 2**63:
            result -= 2**64
        
        return result
    
    def read_string(self) -> str:
        """读取 UTF-8 字符串"""
        length = self.read_ushort()
        if length == 0:
            return ""
        return self.buffer.read(length).decode('utf-8')
    
    def read_tag(self, tag_type: NBTTagType, with_name: bool = True) -> NBTTag:
        """读取 NBT 标签"""
        name = ""
        if with_name:
            name = self.read_string()
        
        if tag_type == NBTTagType.TAG_Byte:
            return TAG_Byte(name, self.read_byte())
        
        elif tag_type == NBTTagType.TAG_Short:
            return TAG_Short(name, self.read_short())
        
        elif tag_type == NBTTagType.TAG_Int:
            return TAG_Int(name, self.read_int())
        
        elif tag_type == NBTTagType.TAG_Long:
            return TAG_Long(name, self.read_long())
        
        elif tag_type == NBTTagType.TAG_Float:
            return TAG_Float(name, self.read_float())
        
        elif tag_type == NBTTagType.TAG_Double:
            return TAG_Double(name, self.read_double())
        
        elif tag_type == NBTTagType.TAG_Byte_Array:
            length = self.read_int()
            data = self.buffer.read(length)
            return TAG_Byte_Array(name, data)
        
        elif tag_type == NBTTagType.TAG_String:
            return TAG_String(name, self.read_string())
        
        elif tag_type == NBTTagType.TAG_List:
            list_type = NBTTagType(self.read_ubyte())
            length = self.read_int()
            items = []
            for _ in range(length):
                items.append(self.read_tag(list_type, with_name=False))
            return TAG_List(name, items, list_type)
        
        elif tag_type == NBTTagType.TAG_Compound:
            compound = {}
            while True:
                tag_id = self.read_ubyte()
                if tag_id == NBTTagType.TAG_End:
                    break
                tag = self.read_tag(NBTTagType(tag_id), with_name=True)
                compound[tag.name] = tag
            return TAG_Compound(name, compound)
        
        elif tag_type == NBTTagType.TAG_Int_Array:
            length = self.read_int()
            data = [self.read_int() for _ in range(length)]
            return TAG_Int_Array(name, data)
        
        elif tag_type == NBTTagType.TAG_Long_Array:
            length = self.read_int()
            data = [self.read_long() for _ in range(length)]
            return TAG_Long_Array(name, data)
        
        else:
            raise ValueError(f"Unknown tag type: {tag_type}")
    
    def read(self) -> NBTTag:
        """读取根 NBT 标签"""
        tag_type = NBTTagType(self.read_ubyte())
        if tag_type != NBTTagType.TAG_Compound:
            raise ValueError(f"Root tag must be TAG_Compound, got {tag_type}")
        return self.read_tag(tag_type, with_name=True)


class NBTWriter:
    """NBT 二进制写入器"""
    
    def __init__(self):
        self.buffer = io.BytesIO()
    
    def write_byte(self, value: int):
        """写入 1 字节有符号整数"""
        self.buffer.write(struct.pack('>b', value))
    
    def write_ubyte(self, value: int):
        """写入 1 字节无符号整数"""
        self.buffer.write(struct.pack('>B', value))
    
    def write_short(self, value: int):
        """写入 2 字节有符号整数 (大端序)"""
        self.buffer.write(struct.pack('>h', value))
    
    def write_ushort(self, value: int):
        """写入 2 字节无符号整数 (大端序)"""
        self.buffer.write(struct.pack('>H', value))
    
    def write_int(self, value: int):
        """写入 4 字节有符号整数 (大端序)"""
        self.buffer.write(struct.pack('>i', value))
    
    def write_long(self, value: int):
        """写入 8 字节有符号整数 (大端序)"""
        self.buffer.write(struct.pack('>q', value))
    
    def write_float(self, value: float):
        """写入 4 字节浮点数 (大端序)"""
        self.buffer.write(struct.pack('>f', value))
    
    def write_double(self, value: float):
        """写入 8 字节浮点数 (大端序)"""
        self.buffer.write(struct.pack('>d', value))
    
    def write_varint(self, value: int):
        """写入 VarInt (变长 32 位有符号整数，最多 5 字节)
        
        编码规则：
        - 每个字节的低 7 位存储数据
        - 最高位 (MSB) 为 1 表示还有后续字节，为 0 表示结束
        - 小端序 (低位在前)
        """
        # 转换为无符号整数
        if value < 0:
            value += 2**32
        
        while True:
            byte = value & 0x7F  # 取低 7 位
            value >>= 7
            if value != 0:
                byte |= 0x80  # 设置 MSB = 1，表示还有后续字节
            self.write_ubyte(byte)
            if value == 0:
                break
    
    def write_varlong(self, value: int):
        """写入 VarLong (变长 64 位有符号整数，最多 10 字节)
        
        编码规则：
        - 每个字节的低 7 位存储数据
        - 最高位 (MSB) 为 1 表示还有后续字节，为 0 表示结束
        - 小端序 (低位在前)
        """
        # 转换为无符号整数
        if value < 0:
            value += 2**64
        
        while True:
            byte = value & 0x7F  # 取低 7 位
            value >>= 7
            if value != 0:
                byte |= 0x80  # 设置 MSB = 1，表示还有后续字节
            self.write_ubyte(byte)
            if value == 0:
                break
    
    def write_string(self, value: str):
        """写入 UTF-8 字符串"""
        encoded = value.encode('utf-8')
        self.write_ushort(len(encoded))
        self.buffer.write(encoded)
    
    def write_tag(self, tag: NBTTag, with_name: bool = True, with_type: bool = True):
        """写入 NBT 标签"""
        if with_type:
            self.write_ubyte(tag.tag_type)
        
        if with_name:
            self.write_string(tag.name)
        
        if isinstance(tag, TAG_Byte):
            self.write_byte(tag.value)
        
        elif isinstance(tag, TAG_Short):
            self.write_short(tag.value)
        
        elif isinstance(tag, TAG_Int):
            self.write_int(tag.value)
        
        elif isinstance(tag, TAG_Long):
            self.write_long(tag.value)
        
        elif isinstance(tag, TAG_Float):
            self.write_float(tag.value)
        
        elif isinstance(tag, TAG_Double):
            self.write_double(tag.value)
        
        elif isinstance(tag, TAG_Byte_Array):
            self.write_int(len(tag.value))
            self.buffer.write(tag.value)
        
        elif isinstance(tag, TAG_String):
            self.write_string(tag.value)
        
        elif isinstance(tag, TAG_List):
            self.write_ubyte(tag.list_type if tag.value else NBTTagType.TAG_End)
            self.write_int(len(tag.value))
            for item in tag.value:
                self.write_tag(item, with_name=False, with_type=False)
        
        elif isinstance(tag, TAG_Compound):
            for child_tag in tag.value.values():
                self.write_tag(child_tag, with_name=True, with_type=True)
            self.write_ubyte(NBTTagType.TAG_End)
        
        elif isinstance(tag, TAG_Int_Array):
            self.write_int(len(tag.value))
            for value in tag.value:
                self.write_int(value)
        
        elif isinstance(tag, TAG_Long_Array):
            self.write_int(len(tag.value))
            for value in tag.value:
                self.write_long(value)
    
    def get_data(self) -> bytes:
        """获取写入的数据"""
        return self.buffer.getvalue()


class NBTFile:
    """NBT 文件操作类"""
    
    def __init__(self, root: TAG_Compound = None):
        self.root = root if root is not None else TAG_Compound()
    
    @staticmethod
    def detect_compression(data: bytes) -> str:
        """检测压缩类型"""
        if len(data) < 2:
            return "none"
        
        # GZip 魔数: 0x1f 0x8b
        if data[0] == 0x1f and data[1] == 0x8b:
            return "gzip"
        
        # Zlib 魔数: 0x78 (后面通常是 0x9c, 0xda, 0x01 等)
        if data[0] == 0x78:
            return "zlib"
        
        return "none"
    
    @classmethod
    def load(cls, filename: str) -> 'NBTFile':
        """从文件加载 NBT 数据"""
        with open(filename, 'rb') as f:
            data = f.read()
        
        # 检测并解压缩
        compression = cls.detect_compression(data)
        if compression == "gzip":
            data = gzip.decompress(data)
        elif compression == "zlib":
            data = zlib.decompress(data)
        
        # 解析 NBT
        reader = NBTReader(data)
        root = reader.read()
        
        return cls(root)
    
    def save(self, filename: str, compression: str = "gzip"):
        """保存 NBT 数据到文件
        
        Args:
            filename: 文件名
            compression: 压缩类型 ("gzip", "zlib", "none")
        """
        # 写入 NBT
        writer = NBTWriter()
        writer.write_tag(self.root)
        data = writer.get_data()
        
        # 压缩
        if compression == "gzip":
            data = gzip.compress(data)
        elif compression == "zlib":
            data = zlib.compress(data)
        elif compression != "none":
            raise ValueError(f"Unknown compression type: {compression}")
        
        # 保存文件
        with open(filename, 'wb') as f:
            f.write(data)
    
    def to_snbt(self) -> str:
        """转换为 SNBT 格式"""
        return self.root.to_snbt()
    
    def __getitem__(self, key: str) -> NBTTag:
        return self.root[key]
    
    def __setitem__(self, key: str, value: Union[NBTTag, int, float, str, bool, list, dict]):
        """支持直接设置 Python 原生类型，自动转换为 NBT 标签"""
        self.root[key] = value
    
    def __contains__(self, key: str) -> bool:
        return key in self.root
    
    def __delitem__(self, key: str):
        """支持删除键"""
        del self.root[key]
    
    def get(self, key: str, default: Any = None) -> NBTTag:
        """获取键值，如果不存在返回默认值"""
        return self.root.get(key, default)
    
    def set(self, key: str, value: Union[NBTTag, int, float, str, bool, list, dict]):
        """便捷设置方法，支持链式调用"""
        self.root[key] = value
        return self
    
    def update(self, other: Union[Dict[str, Any], TAG_Compound]):
        """批量更新"""
        self.root.update(other)
        return self
    
    def keys(self):
        """返回所有根级键"""
        return self.root.keys()
    
    def values(self):
        """返回所有根级值"""
        return self.root.values()
    
    def items(self):
        """返回所有根级键值对"""
        return self.root.items()
    
    def find_all(self, name: str = None, value: Any = None, 
                 tag_type: NBTTagType = None) -> List[tuple]:
        """递归查找所有匹配的标签（委托给 root）"""
        return self.root.find_all(name, value, tag_type)
    
    def get_path(self, path: str) -> NBTTag:
        """通过路径获取标签（委托给 root）"""
        return self.root.get_path(path)
    
    def has_path(self, path: str) -> bool:
        """检查路径是否存在（委托给 root）"""
        return self.root.has_path(path)
    
    def tree(self, max_depth: int = 3, show_types: bool = True,
             show_values: bool = False, max_value_len: int = 50) -> str:
        """生成树形结构字符串（委托给 root）"""
        return self.root.tree(max_depth, show_types, show_values, max_value_len)


class NBTHelper:
    """NBT 辅助工具类 - 提供便捷函数创建常见的 Minecraft NBT 结构
    
    支持 Minecraft 1.20.5+ 的新物品组件格式
    """
    
    @staticmethod
    def create_item(item_id: str, count: int = 1, slot: int = None, 
                   components: Dict[str, Any] = None, 
                   legacy_format: bool = False) -> TAG_Compound:
        """创建物品 NBT 结构（支持 1.20.5+ 新格式）
        
        Args:
            item_id: 物品 ID (例如: "minecraft:diamond_sword")
            count: 物品数量 (默认 1)
            slot: 槽位编号 (可选)
            components: 物品组件字典 (1.20.5+ 格式，可选)
            legacy_format: 是否使用旧格式 (≤1.20.4)，默认 False
            
        Returns:
            TAG_Compound: 物品的 NBT 结构
            
        Example (新格式 1.20.5+):
            >>> item = NBTHelper.create_item("minecraft:dark_oak_log", count=2, slot=32)
            >>> sword = NBTHelper.create_item(
            ...     "minecraft:diamond_sword",
            ...     count=1,
            ...     components={
            ...         "minecraft:damage": 10,
            ...         "minecraft:custom_name": '{"text":"神剑"}'
            ...     }
            ... )
            
        Example (旧格式 ≤1.20.4):
            >>> sword = NBTHelper.create_item(
            ...     "minecraft:diamond_sword",
            ...     count=1,
            ...     components={"Damage": 10, "CustomName": '{"text":"神剑"}'},
            ...     legacy_format=True
            ... )
        """
        if legacy_format:
            # 旧格式 (≤1.20.4): Count 是 Byte, 使用 tag 字段
            item_data = {
                "id": TAG_String("id", item_id),
                "Count": TAG_Byte("Count", count),
            }
            
            if slot is not None:
                item_data["Slot"] = TAG_Byte("Slot", slot)
            
            if components:
                tag_compound = {}
                for key, value in components.items():
                    tag_compound[key] = NBTHelper._python_to_nbt(value, key)
                item_data["tag"] = TAG_Compound("tag", tag_compound)
        else:
            # 新格式 (≥1.20.5): count 是 Int, 使用 components 字段
            item_data = {
                "id": TAG_String("id", item_id),
                "count": TAG_Int("count", count),
            }
            
            if slot is not None:
                item_data["Slot"] = TAG_Byte("Slot", slot)
            
            if components:
                components_compound = {}
                for key, value in components.items():
                    # 确保组件键有命名空间
                    if ':' not in key and not key.startswith('minecraft:'):
                        # 自动添加 minecraft: 前缀用于标准组件
                        if key in ['custom_data', 'enchantments', 'custom_name', 'lore', 
                                  'damage', 'max_damage', 'unbreakable', 'custom_model_data']:
                            key = f'minecraft:{key}'
                    components_compound[key] = NBTHelper._python_to_nbt(value, key)
                item_data["components"] = TAG_Compound("components", components_compound)
        
        return TAG_Compound("", item_data)
    
    @staticmethod
    def create_enchantment(enchant_id: str, level: int = 1, legacy_format: bool = False) -> TAG_Compound:
        """创建附魔 NBT 结构
        
        Args:
            enchant_id: 附魔 ID (例如: "minecraft:sharpness")
            level: 附魔等级
            legacy_format: 是否使用旧格式 (≤1.20.4)
            
        Returns:
            TAG_Compound: 附魔的 NBT 结构
        """
        if legacy_format:
            return TAG_Compound("", {
                "id": TAG_String("id", enchant_id),
                "lvl": TAG_Short("lvl", level)
            })
        else:
            # 1.20.5+ 格式：附魔的键是附魔 ID，值是等级
            return TAG_Compound("", {
                enchant_id: TAG_Int(enchant_id, level)
            })
    
    @staticmethod
    def create_enchanted_item(item_id: str, enchantments: List[tuple], 
                             count: int = 1, slot: int = None,
                             legacy_format: bool = False) -> TAG_Compound:
        """创建带附魔的物品
        
        Args:
            item_id: 物品 ID
            enchantments: 附魔列表，格式为 [(id, level), ...]
            count: 物品数量
            slot: 槽位编号
            legacy_format: 是否使用旧格式 (≤1.20.4)
            
        Returns:
            TAG_Compound: 附魔物品的 NBT 结构
            
        Example (新格式 1.20.5+):
            >>> sword = NBTHelper.create_enchanted_item(
            ...     "minecraft:diamond_sword",
            ...     [("minecraft:sharpness", 5), ("minecraft:unbreaking", 3)]
            ... )
            
        Example (旧格式):
            >>> sword = NBTHelper.create_enchanted_item(
            ...     "minecraft:diamond_sword",
            ...     [("minecraft:sharpness", 5), ("minecraft:unbreaking", 3)],
            ...     legacy_format=True
            ... )
        """
        if legacy_format:
            enchant_list = TAG_List("Enchantments", [], NBTTagType.TAG_Compound)
            for enchant_id, level in enchantments:
                enchant_list.append(TAG_Compound("", {
                    "id": TAG_String("id", enchant_id),
                    "lvl": TAG_Short("lvl", level)
                }))
            return NBTHelper.create_item(item_id, count, slot, {"Enchantments": enchant_list}, legacy_format=True)
        else:
            # 1.20.5+ 格式：使用 minecraft:enchantments 组件
            # 结构：components:{"minecraft:enchantments":{"minecraft:xxx":5}}
            # 注意：直接在 minecraft:enchantments 下放附魔，不需要 levels 嵌套
            enchants_compound = {}
            for enchant_id, level in enchantments:
                enchants_compound[enchant_id] = TAG_Int(enchant_id, level)
            
            # minecraft:enchantments 组件直接包含附魔映射
            enchantments_component = TAG_Compound("", enchants_compound)
            
            return NBTHelper.create_item(
                item_id, count, slot,
                {"minecraft:enchantments": enchantments_component},
                legacy_format=False
            )
    
    @staticmethod
    def create_position(x: float, y: float, z: float, 
                       as_list: bool = True) -> Union[TAG_List, TAG_Compound]:
        """创建位置坐标
        
        Args:
            x: X 坐标
            y: Y 坐标
            z: Z 坐标
            as_list: True 返回列表格式 [x, y, z]，False 返回复合格式 {x, y, z}
            
        Returns:
            TAG_List 或 TAG_Compound
        """
        if as_list:
            pos_list = TAG_List("Pos", [], NBTTagType.TAG_Double)
            pos_list.append(TAG_Double("", x))
            pos_list.append(TAG_Double("", y))
            pos_list.append(TAG_Double("", z))
            return pos_list
        else:
            return TAG_Compound("Pos", {
                "x": TAG_Int("x", int(x)),
                "y": TAG_Int("y", int(y)),
                "z": TAG_Int("z", int(z))
            })
    
    @staticmethod
    def create_rotation(yaw: float, pitch: float) -> TAG_List:
        """创建旋转角度
        
        Args:
            yaw: 偏航角 (水平旋转)
            pitch: 俯仰角 (垂直旋转)
            
        Returns:
            TAG_List: 旋转角度列表 [yaw, pitch]
        """
        rotation = TAG_List("Rotation", [], NBTTagType.TAG_Float)
        rotation.append(TAG_Float("", yaw))
        rotation.append(TAG_Float("", pitch))
        return rotation
    
    @staticmethod
    def create_motion(x: float, y: float, z: float) -> TAG_List:
        """创建运动向量
        
        Args:
            x: X 方向速度
            y: Y 方向速度
            z: Z 方向速度
            
        Returns:
            TAG_List: 运动向量 [x, y, z]
        """
        motion = TAG_List("Motion", [], NBTTagType.TAG_Double)
        motion.append(TAG_Double("", x))
        motion.append(TAG_Double("", y))
        motion.append(TAG_Double("", z))
        return motion
    
    @staticmethod
    def create_entity(entity_id: str, pos: tuple, rotation: tuple = None,
                     motion: tuple = None, nbt: Dict[str, Any] = None) -> TAG_Compound:
        """创建实体 NBT 结构
        
        Args:
            entity_id: 实体 ID (例如: "minecraft:zombie")
            pos: 位置坐标 (x, y, z)
            rotation: 旋转角度 (yaw, pitch) (可选)
            motion: 运动向量 (x, y, z) (可选)
            nbt: 额外的 NBT 数据 (可选)
            
        Returns:
            TAG_Compound: 实体的 NBT 结构
            
        Example:
            >>> zombie = NBTHelper.create_entity(
            ...     "minecraft:zombie",
            ...     pos=(100, 64, 200),
            ...     rotation=(0, 0),
            ...     nbt={"CustomName": '{"text":"强力僵尸"}', "Health": 40}
            ... )
        """
        entity_data = {
            "id": TAG_String("id", entity_id),
            "Pos": NBTHelper.create_position(*pos, as_list=True)
        }
        
        if rotation:
            entity_data["Rotation"] = NBTHelper.create_rotation(*rotation)
        
        if motion:
            entity_data["Motion"] = NBTHelper.create_motion(*motion)
        
        if nbt:
            for key, value in nbt.items():
                entity_data[key] = NBTHelper._python_to_nbt(value, key)
        
        return TAG_Compound("", entity_data)
    
    @staticmethod
    def create_player(name: str, pos: tuple, health: float = 20.0,
                     food_level: int = 20, game_mode: int = 0,
                     inventory: List[TAG_Compound] = None) -> TAG_Compound:
        """创建玩家 NBT 结构
        
        Args:
            name: 玩家名称
            pos: 位置坐标 (x, y, z)
            health: 生命值 (默认 20.0)
            food_level: 饱食度 (默认 20)
            game_mode: 游戏模式 (0=生存, 1=创造, 2=冒险, 3=观察)
            inventory: 物品栏列表 (可选)
            
        Returns:
            TAG_Compound: 玩家的 NBT 结构
        """
        player_data = {
            "playerGameType": TAG_Int("playerGameType", game_mode),
            "Health": TAG_Float("Health", health),
            "foodLevel": TAG_Int("foodLevel", food_level),
            "Pos": NBTHelper.create_position(*pos, as_list=True),
            "Rotation": NBTHelper.create_rotation(0.0, 0.0),
            "Motion": NBTHelper.create_motion(0.0, 0.0, 0.0),
        }
        
        if inventory:
            inv_list = TAG_List("Inventory", [], NBTTagType.TAG_Compound)
            for item in inventory:
                inv_list.append(item)
            player_data["Inventory"] = inv_list
        else:
            player_data["Inventory"] = TAG_List("Inventory", [], NBTTagType.TAG_Compound)
        
        return TAG_Compound("", player_data)
    
    @staticmethod
    def create_block_entity(block_id: str, x: int, y: int, z: int,
                           nbt: Dict[str, Any] = None) -> TAG_Compound:
        """创建方块实体 NBT 结构（箱子、熔炉等）
        
        Args:
            block_id: 方块实体 ID (例如: "minecraft:chest")
            x: X 坐标
            y: Y 坐标
            z: Z 坐标
            nbt: 额外的 NBT 数据 (可选)
            
        Returns:
            TAG_Compound: 方块实体的 NBT 结构
            
        Example:
            >>> chest = NBTHelper.create_block_entity(
            ...     "minecraft:chest",
            ...     x=100, y=64, z=200,
            ...     nbt={"CustomName": '{"text":"宝箱"}'}
            ... )
        """
        block_data = {
            "id": TAG_String("id", block_id),
            "x": TAG_Int("x", x),
            "y": TAG_Int("y", y),
            "z": TAG_Int("z", z)
        }
        
        if nbt:
            for key, value in nbt.items():
                block_data[key] = NBTHelper._python_to_nbt(value, key)
        
        return TAG_Compound("", block_data)
    
    @staticmethod
    def create_inventory_with_items(items: List[TAG_Compound]) -> TAG_List:
        """创建物品栏列表
        
        Args:
            items: 物品列表
            
        Returns:
            TAG_List: 物品栏的 NBT 结构
        """
        inv_list = TAG_List("Inventory", [], NBTTagType.TAG_Compound)
        for item in items:
            inv_list.append(item)
        return inv_list
    
    @staticmethod
    def create_potion_effect(effect_id: str, amplifier: int = 0, 
                            duration: int = 200,
                            ambient: bool = False,
                            show_particles: bool = True,
                            show_icon: bool = True) -> TAG_Compound:
        """创建药水效果
        
        Args:
            effect_id: 效果 ID (例如: "minecraft:speed", "minecraft:water_breathing")
            amplifier: 效果等级 (0 = I 级, 1 = II 级, ...)
            duration: 持续时间 (刻，20刻=1秒, 2147483647=无限)
            ambient: 是否为环境效果（如信标）
            show_particles: 是否显示粒子效果
            show_icon: 是否在界面显示图标
            
        Returns:
            TAG_Compound: 药水效果的 NBT 结构
        """
        # 兼容不同版本的字段名
        return TAG_Compound("", {
            "id": TAG_String("id", effect_id),  # 1.20.5+
            "amplifier": TAG_Byte("amplifier", amplifier),
            "duration": TAG_Int("duration", duration),
            "ambient": TAG_Byte("ambient", 1 if ambient else 0),
            "show_particles": TAG_Byte("show_particles", 1 if show_particles else 0),
            "show_icon": TAG_Byte("show_icon", 1 if show_icon else 0)
        })
    
    @staticmethod
    def create_effects_list(effects: List[tuple]) -> TAG_List:
        """创建药水效果列表
        
        Args:
            effects: 效果列表，每个元素为 (effect_id, amplifier, duration) 或
                    (effect_id, amplifier, duration, ambient, show_particles, show_icon)
        
        Examples:
            >>> effects = NBTHelper.create_effects_list([
            ...     ("minecraft:speed", 1, 600),
            ...     ("minecraft:strength", 0, 1200)
            ... ])
            
            >>> effects = NBTHelper.create_effects_list([
            ...     ("minecraft:water_breathing", 0, 2147483647, False, True, True)
            ... ])
        
        Returns:
            TAG_List: 药水效果列表
        """
        effect_tags = []
        for effect in effects:
            if len(effect) == 3:
                effect_id, amplifier, duration = effect
                effect_tags.append(NBTHelper.create_potion_effect(
                    effect_id, amplifier, duration
                ))
            elif len(effect) >= 6:
                effect_id, amplifier, duration, ambient, show_particles, show_icon = effect[:6]
                effect_tags.append(NBTHelper.create_potion_effect(
                    effect_id, amplifier, duration, ambient, show_particles, show_icon
                ))
            else:
                raise ValueError(f"效果元组长度错误: {len(effect)}，应为 3 或 6")
        
        return TAG_List("active_effects", effect_tags)
    
    @staticmethod
    def _python_to_nbt(value: Any, name: str = "") -> NBTTag:
        """将 Python 原生类型转换为 NBT 标签"""
        # 如果已经是 NBTTag，直接返回（可能需要更新名称）
        if isinstance(value, NBTTag):
            if name and value.name != name:
                value.name = name
            return value
        elif isinstance(value, bool):
            return TAG_Byte(name, 1 if value else 0)
        elif isinstance(value, int):
            return TAG_Int(name, value)
        elif isinstance(value, float):
            return TAG_Double(name, value)
        elif isinstance(value, str):
            return TAG_String(name, value)
        elif isinstance(value, list):
            if not value:
                return TAG_List(name, [], NBTTagType.TAG_End)
            items = [NBTHelper._python_to_nbt(item, "") for item in value]
            list_type = items[0].tag_type if items else NBTTagType.TAG_End
            return TAG_List(name, items, list_type)
        elif isinstance(value, dict):
            compound = {}
            for k, v in value.items():
                compound[k] = NBTHelper._python_to_nbt(v, k)
            return TAG_Compound(name, compound)
        elif isinstance(value, bytes):
            return TAG_Byte_Array(name, value)
        else:
            raise ValueError(f"不支持的类型: {type(value)}")


class ChunkAnalyzer:
    """区块数据分析工具
    
    提供便捷方法来查询和分析 Minecraft 区块（Chunk）数据，
    特别适用于处理从 RegionFile 获取的大型复杂 NBT 结构。
    """
    
    @staticmethod
    def get_chunk_info(chunk: TAG_Compound) -> Dict[str, Any]:
        """获取区块基本信息
        
        Args:
            chunk: 区块 NBT 数据
            
        Returns:
            Dict: 区块信息
        """
        info = {}
        
        # 基本坐标
        if 'xPos' in chunk.value:
            info['x'] = chunk['xPos'].value
        if 'zPos' in chunk.value:
            info['z'] = chunk['zPos'].value
        
        # 数据版本
        if 'DataVersion' in chunk.value:
            info['data_version'] = chunk['DataVersion'].value
        
        # 生成状态
        if 'Status' in chunk.value:
            info['status'] = chunk['Status'].value
        
        # 区段信息
        if 'sections' in chunk.value:
            info['section_count'] = len(chunk['sections'])
            sections = []
            for section in chunk['sections']:
                if 'Y' in section.value:
                    sections.append(section['Y'].value)
            info['section_y_levels'] = sorted(sections)
        
        # 实体数量
        if 'entities' in chunk.value:
            info['entity_count'] = len(chunk['entities'])
        else:
            info['entity_count'] = 0
        
        # 方块实体数量
        if 'block_entities' in chunk.value:
            info['block_entity_count'] = len(chunk['block_entities'])
        else:
            info['block_entity_count'] = 0
        
        # 高度图
        if 'Heightmaps' in chunk.value:
            info['has_heightmaps'] = True
        
        return info
    
    @staticmethod
    def find_blocks(chunk: TAG_Compound, block_id: str) -> List[Dict]:
        """查找区块中的特定方块
        
        Args:
            chunk: 区块 NBT 数据
            block_id: 方块 ID (例如: "minecraft:diamond_ore")
            
        Returns:
            List[Dict]: 找到的方块信息列表
        """
        results = []
        
        if 'sections' not in chunk.value:
            return results
        
        for section in chunk['sections']:
            if 'block_states' not in section.value:
                continue
            
            block_states = section['block_states']
            if 'palette' not in block_states.value:
                continue
            
            palette = block_states['palette']
            
            # 在调色板中查找目标方块
            for i, block in enumerate(palette):
                if 'Name' in block.value and block['Name'].value == block_id:
                    section_y = section['Y'].value if 'Y' in section.value else 0
                    results.append({
                        'section_y': section_y,
                        'palette_index': i,
                        'block': block
                    })
        
        return results
    
    @staticmethod
    def get_entities(chunk: TAG_Compound, entity_id: str = None) -> List[TAG_Compound]:
        """获取区块中的实体
        
        Args:
            chunk: 区块 NBT 数据
            entity_id: 实体 ID 过滤器（可选，例如: "minecraft:zombie"）
            
        Returns:
            List[TAG_Compound]: 实体列表
        """
        if 'entities' not in chunk.value:
            return []
        
        entities = chunk['entities']
        
        if entity_id is None:
            return list(entities)
        else:
            return entities.filter(
                lambda e: 'id' in e.value and e['id'].value == entity_id
            )
    
    @staticmethod
    def get_block_entities(chunk: TAG_Compound, block_id: str = None) -> List[TAG_Compound]:
        """获取区块中的方块实体（如箱子、熔炉等）
        
        Args:
            chunk: 区块 NBT 数据
            block_id: 方块实体 ID 过滤器（可选，例如: "minecraft:chest"）
            
        Returns:
            List[TAG_Compound]: 方块实体列表
        """
        if 'block_entities' not in chunk.value:
            return []
        
        block_entities = chunk['block_entities']
        
        if block_id is None:
            return list(block_entities)
        else:
            return block_entities.filter(
                lambda be: 'id' in be.value and be['id'].value == block_id
            )
    
    @staticmethod
    def get_biomes(chunk: TAG_Compound) -> List[str]:
        """获取区块中的生物群系
        
        Args:
            chunk: 区块 NBT 数据
            
        Returns:
            List[str]: 生物群系 ID 列表
        """
        biomes = set()
        
        if 'sections' not in chunk.value:
            return list(biomes)
        
        for section in chunk['sections']:
            if 'biomes' not in section.value:
                continue
            
            biome_data = section['biomes']
            if 'palette' in biome_data.value:
                for biome in biome_data['palette']:
                    if isinstance(biome, TAG_String):
                        biomes.add(biome.value)
                    elif isinstance(biome, TAG_Compound) and 'Name' in biome.value:
                        biomes.add(biome['Name'].value)
        
        return sorted(list(biomes))
    
    @staticmethod
    def get_structure_references(chunk: TAG_Compound) -> List[str]:
        """获取区块中引用的结构
        
        Args:
            chunk: 区块 NBT 数据
            
        Returns:
            List[str]: 结构 ID 列表
        """
        structures = []
        
        if 'structures' in chunk.value:
            struct_data = chunk['structures']
            if 'References' in struct_data.value:
                for key in struct_data['References'].keys():
                    structures.append(key)
        
        return structures
    
    @staticmethod
    def print_summary(chunk: TAG_Compound):
        """打印区块摘要信息
        
        Args:
            chunk: 区块 NBT 数据
        """
        info = ChunkAnalyzer.get_chunk_info(chunk)
        
        print("=" * 60)
        print("区块摘要")
        print("=" * 60)
        print(f"坐标: ({info.get('x', '?')}, {info.get('z', '?')})")
        print(f"数据版本: {info.get('data_version', '?')}")
        print(f"生成状态: {info.get('status', '?')}")
        print(f"区段数量: {info.get('section_count', 0)}")
        if 'section_y_levels' in info:
            print(f"区段 Y 层级: {info['section_y_levels']}")
        print(f"实体数量: {info.get('entity_count', 0)}")
        print(f"方块实体数量: {info.get('block_entity_count', 0)}")
        
        biomes = ChunkAnalyzer.get_biomes(chunk)
        if biomes:
            print(f"生物群系: {', '.join(biomes[:5])}")
            if len(biomes) > 5:
                print(f"           ...还有 {len(biomes) - 5} 个")
        
        structures = ChunkAnalyzer.get_structure_references(chunk)
        if structures:
            print(f"结构引用: {', '.join(structures)}")
        
        print("=" * 60)


class RegionFile:
    """Minecraft 区域文件 (.mca) 解析器
    
    Region 文件包含 32x32 个区块的数据
    文件格式：
    - 前 4KB：区块位置表（每个区块 4 字节）
    - 后 4KB：区块时间戳（每个区块 4 字节）
    - 剩余部分：区块数据（使用 Zlib/Gzip 压缩）
    """
    
    SECTOR_SIZE = 4096  # 扇区大小：4KB
    CHUNK_HEADER_SIZE = 5  # 区块头部大小：4字节长度 + 1字节压缩类型
    
    # 压缩类型
    COMPRESSION_GZIP = 1
    COMPRESSION_ZLIB = 2
    COMPRESSION_NONE = 3
    COMPRESSION_LZ4 = 4  # 1.20.2+ 可能使用
    
    def __init__(self, filename: str = None):
        """初始化区域文件
        
        Args:
            filename: .mca 文件路径（可选）
        """
        self.filename = filename
        self.locations = [[None for _ in range(32)] for _ in range(32)]
        self.timestamps = [[0 for _ in range(32)] for _ in range(32)]
        self.chunks = {}  # 缓存已加载的区块
        
        if filename:
            self.load(filename)
    
    @staticmethod
    def get_region_coords(chunk_x: int, chunk_z: int) -> tuple:
        """获取区块所在的区域文件坐标
        
        Args:
            chunk_x: 区块 X 坐标
            chunk_z: 区块 Z 坐标
            
        Returns:
            (region_x, region_z): 区域文件坐标
        """
        return (chunk_x >> 5, chunk_z >> 5)
    
    @staticmethod
    def get_local_coords(chunk_x: int, chunk_z: int) -> tuple:
        """获取区块在区域文件中的本地坐标
        
        Args:
            chunk_x: 区块 X 坐标
            chunk_z: 区块 Z 坐标
            
        Returns:
            (local_x, local_z): 本地坐标 (0-31)
        """
        return (chunk_x & 31, chunk_z & 31)
    
    def load(self, filename: str):
        """加载区域文件
        
        Args:
            filename: .mca 文件路径
        """
        self.filename = filename
        
        with open(filename, 'rb') as f:
            # 读取位置表（前 4KB）
            for z in range(32):
                for x in range(32):
                    data = f.read(4)
                    if len(data) < 4:
                        break
                    
                    # 解析位置信息：3 字节偏移 + 1 字节扇区数
                    offset = int.from_bytes(data[:3], byteorder='big')
                    sector_count = data[3]
                    
                    if offset != 0 and sector_count != 0:
                        self.locations[x][z] = (offset, sector_count)
            
            # 读取时间戳表（后 4KB）
            for z in range(32):
                for x in range(32):
                    data = f.read(4)
                    if len(data) < 4:
                        break
                    timestamp = int.from_bytes(data, byteorder='big')
                    self.timestamps[x][z] = timestamp
    
    def has_chunk(self, x: int, z: int) -> bool:
        """检查区块是否存在
        
        Args:
            x: 区块本地 X 坐标 (0-31)
            z: 区块本地 Z 坐标 (0-31)
            
        Returns:
            bool: 区块是否存在
        """
        if not (0 <= x < 32 and 0 <= z < 32):
            return False
        return self.locations[x][z] is not None
    
    def get_chunk(self, x: int, z: int) -> TAG_Compound:
        """获取区块 NBT 数据
        
        Args:
            x: 区块本地 X 坐标 (0-31)
            z: 区块本地 Z 坐标 (0-31)
            
        Returns:
            TAG_Compound: 区块的 NBT 数据
            
        Raises:
            ValueError: 区块不存在或读取失败
        """
        if not (0 <= x < 32 and 0 <= z < 32):
            raise ValueError(f"区块坐标超出范围: ({x}, {z})")
        
        # 检查缓存
        cache_key = (x, z)
        if cache_key in self.chunks:
            return self.chunks[cache_key]
        
        # 检查区块是否存在
        if not self.has_chunk(x, z):
            raise ValueError(f"区块不存在: ({x}, {z})")
        
        offset, sector_count = self.locations[x][z]
        
        with open(self.filename, 'rb') as f:
            # 跳到区块数据位置
            f.seek(offset * self.SECTOR_SIZE)
            
            # 读取区块长度（4 字节）
            length_data = f.read(4)
            if len(length_data) < 4:
                raise ValueError(f"无法读取区块长度: ({x}, {z})")
            
            chunk_length = int.from_bytes(length_data, byteorder='big')
            
            # 读取压缩类型（1 字节）
            compression_type = f.read(1)[0]
            
            # 读取压缩数据
            compressed_data = f.read(chunk_length - 1)
            
            # 解压缩
            if compression_type == self.COMPRESSION_GZIP:
                data = gzip.decompress(compressed_data)
            elif compression_type == self.COMPRESSION_ZLIB:
                data = zlib.decompress(compressed_data)
            elif compression_type == self.COMPRESSION_NONE:
                data = compressed_data
            else:
                raise ValueError(f"不支持的压缩类型: {compression_type}")
            
            # 解析 NBT
            reader = NBTReader(data)
            chunk_nbt = reader.read()
            
            # 缓存区块
            self.chunks[cache_key] = chunk_nbt
            
            return chunk_nbt
    
    def get_all_chunks(self) -> Dict[tuple, TAG_Compound]:
        """获取所有存在的区块
        
        Returns:
            dict: {(x, z): chunk_nbt} 字典
        """
        chunks = {}
        for x in range(32):
            for z in range(32):
                if self.has_chunk(x, z):
                    try:
                        chunks[(x, z)] = self.get_chunk(x, z)
                    except Exception as e:
                        print(f"警告: 无法加载区块 ({x}, {z}): {e}")
        return chunks
    
    def get_chunk_count(self) -> int:
        """获取区域中的区块数量
        
        Returns:
            int: 区块数量
        """
        count = 0
        for x in range(32):
            for z in range(32):
                if self.has_chunk(x, z):
                    count += 1
        return count
    
    def get_chunk_info(self, x: int, z: int) -> Dict[str, Any]:
        """获取区块信息
        
        Args:
            x: 区块本地 X 坐标 (0-31)
            z: 区块本地 Z 坐标 (0-31)
            
        Returns:
            dict: 区块信息
        """
        if not self.has_chunk(x, z):
            return None
        
        offset, sector_count = self.locations[x][z]
        timestamp = self.timestamps[x][z]
        
        return {
            'x': x,
            'z': z,
            'offset': offset,
            'sector_count': sector_count,
            'size_bytes': sector_count * self.SECTOR_SIZE,
            'timestamp': timestamp
        }
    
    def save_chunk(self, x: int, z: int, chunk_nbt: TAG_Compound, 
                   compression: str = "zlib"):
        """保存区块数据（注意：此功能需要重写整个文件，较为复杂）
        
        Args:
            x: 区块本地 X 坐标 (0-31)
            z: 区块本地 Z 坐标 (0-31)
            chunk_nbt: 区块的 NBT 数据
            compression: 压缩类型 ("gzip", "zlib", "none")
        """
        # TODO: 实现区块保存功能
        # 这需要：
        # 1. 重新组织所有区块数据
        # 2. 更新位置表和时间戳表
        # 3. 写入新的 .mca 文件
        raise NotImplementedError("区块保存功能尚未实现")
    
    def get_block(self, x: int, y: int, z: int, as_dict: bool = False):
        """根据世界坐标获取方块
        
        Args:
            x: 世界 X 坐标
            y: 世界 Y 坐标
            z: 世界 Z 坐标
            as_dict: 是否返回 Python 字典（默认 False，返回 TAG_Compound）
            
        Returns:
            TAG_Compound: 方块的 NBT 标签（as_dict=False，默认）
            dict: 方块信息字典（as_dict=True），包含 'Name' 和可选的 'Properties'
            False: 如果此区域文件不包含该坐标或方块不存在
            
        Examples:
            >>> region = RegionFile('region/r.0.0.mca')
            >>> # 返回 NBT 标签（默认）
            >>> block = region.get_block(10, 64, 20)
            >>> if block:
            ...     print(f"方块: {block['Name'].value}")
            ...     print(block.to_snbt())
            
            >>> # 返回 Python 字典
            >>> block_dict = region.get_block(10, 64, 20, as_dict=True)
            >>> if block_dict:
            ...     print(f"方块: {block_dict['Name']}")
        """
        # 1. 计算区块坐标
        chunk_x = x >> 4  # 除以 16
        chunk_z = z >> 4
        
        # 2. 转换为区域内本地坐标
        local_chunk_x, local_chunk_z = self.get_local_coords(chunk_x, chunk_z)
        
        # 3. 检查区块是否在此区域文件中
        if not (0 <= local_chunk_x < 32 and 0 <= local_chunk_z < 32):
            return False
        
        # 4. 检查区块是否存在
        if not self.has_chunk(local_chunk_x, local_chunk_z):
            return False
        
        try:
            # 5. 获取区块数据
            chunk = self.get_chunk(local_chunk_x, local_chunk_z)
            
            # 6. 检查 sections 是否存在
            if 'sections' not in chunk.value:
                return False
            
            # 7. 计算区块内坐标
            in_chunk_x = x & 15  # x % 16
            in_chunk_y = y
            in_chunk_z = z & 15  # z % 16
            
            # 8. 计算 section Y 坐标
            section_y = y >> 4  # y // 16
            
            # 9. 查找对应的 section
            sections = chunk['sections']
            target_section = None
            
            for section in sections:
                if 'Y' in section.value and section['Y'].value == section_y:
                    target_section = section
                    break
            
            if target_section is None:
                return False
            
            # 10. 检查 block_states 是否存在
            if 'block_states' not in target_section.value:
                return False
            
            block_states = target_section['block_states']
            
            # 11. 检查 palette 是否存在
            if 'palette' not in block_states.value:
                return False
            
            palette = block_states['palette']
            
            # 12. 如果 palette 只有一个元素，整个 section 都是这个方块
            if len(palette) == 1:
                block = palette[0]
                return self._extract_block_info(block) if as_dict else block
            
            # 13. 如果有多个 palette 元素，需要从 data 数组中查找索引
            if 'data' not in block_states.value:
                # 没有 data 数组，但有多个 palette，这是异常情况
                # 返回第一个方块
                return self._extract_block_info(palette[0]) if as_dict else palette[0]
            
            # 14. 计算方块在 section 中的索引
            section_y_offset = y & 15  # y % 16
            block_index = section_y_offset * 256 + in_chunk_z * 16 + in_chunk_x
            
            # 15. 从 data 数组中获取 palette 索引
            data = block_states['data']
            
            # 计算每个索引需要的位数
            palette_size = len(palette)
            bits_per_block = max(4, (palette_size - 1).bit_length())
            
            # 从 long 数组中提取索引
            longs_data = data.value
            blocks_per_long = 64 // bits_per_block
            long_index = block_index // blocks_per_long
            block_offset = block_index % blocks_per_long
            
            if long_index >= len(longs_data):
                return False
            
            long_value = longs_data[long_index]
            bit_offset = block_offset * bits_per_block
            mask = (1 << bits_per_block) - 1
            palette_index = (long_value >> bit_offset) & mask
            
            # 16. 从 palette 中获取方块
            if palette_index >= len(palette):
                return False
            
            block = palette[palette_index]
            return self._extract_block_info(block) if as_dict else block
            
        except Exception as e:
            # 如果发生任何错误，返回 False
            return False
    
    def _extract_block_info(self, block: TAG_Compound) -> dict:
        """从 NBT 标签中提取方块信息
        
        Args:
            block: 方块的 NBT 标签
            
        Returns:
            dict: 包含 'Name' 和可选 'Properties' 的字典
        """
        result = {}
        
        if 'Name' in block.value:
            result['Name'] = block['Name'].value
        
        if 'Properties' in block.value:
            properties = {}
            props = block['Properties']
            for key, value in props.value.items():
                properties[key] = value.value
            result['Properties'] = properties
        
        return result
    
    def find_blocks(self, block_id: str, 
                    min_x: int = None, min_y: int = None, min_z: int = None,
                    max_x: int = None, max_y: int = None, max_z: int = None,
                    limit: int = None) -> list:
        """在指定范围内查找所有匹配的方块
        
        Args:
            block_id: 方块 ID（如 "minecraft:diamond_ore"）
            min_x, min_y, min_z: 搜索范围的最小坐标（可选）
            max_x, max_y, max_z: 搜索范围的最大坐标（可选）
            limit: 最大返回结果数（可选）
            
        Returns:
            list: [(x, y, z, block_nbt), ...] 包含坐标和方块NBT的列表
            
        Examples:
            >>> region = RegionFile('region/r.0.0.mca')
            >>> # 查找所有钻石矿
            >>> diamonds = region.find_blocks('minecraft:diamond_ore')
            >>> print(f"找到 {len(diamonds)} 个钻石矿")
            
            >>> # 在特定范围内查找
            >>> blocks = region.find_blocks('minecraft:chest', 
            ...                            min_x=0, max_x=100,
            ...                            min_y=0, max_y=64,
            ...                            min_z=0, max_z=100)
        """
        results = []
        
        # 确定搜索范围
        # 区域文件覆盖的世界坐标范围
        region_x, region_z = 0, 0
        if self.filename:
            # 尝试从文件名解析区域坐标（如 r.0.0.mca）
            import os
            basename = os.path.basename(self.filename)
            if basename.startswith('r.') and basename.endswith('.mca'):
                parts = basename[2:-4].split('.')
                if len(parts) == 2:
                    try:
                        region_x, region_z = int(parts[0]), int(parts[1])
                    except:
                        pass
        
        # 区域的世界坐标范围
        region_min_x = region_x * 512  # 32 chunks * 16 blocks
        region_max_x = region_min_x + 511
        region_min_z = region_z * 512
        region_max_z = region_min_z + 511
        
        # 应用用户指定的范围
        search_min_x = max(min_x if min_x is not None else region_min_x, region_min_x)
        search_max_x = min(max_x if max_x is not None else region_max_x, region_max_x)
        search_min_y = min_y if min_y is not None else -64
        search_max_y = max_y if max_y is not None else 319
        search_min_z = max(min_z if min_z is not None else region_min_z, region_min_z)
        search_max_z = min(max_z if max_z is not None else region_max_z, region_max_z)
        
        # 遍历所有区块
        for local_x in range(32):
            for local_z in range(32):
                if not self.has_chunk(local_x, local_z):
                    continue
                
                try:
                    chunk = self.get_chunk(local_x, local_z)
                    chunk_x = chunk.get_path('xPos')
                    chunk_z_val = chunk.get_path('zPos')
                    
                    if not chunk_x or not chunk_z_val:
                        continue
                    
                    chunk_x = chunk_x.value
                    chunk_z_val = chunk_z_val.value
                    
                    # 区块的世界坐标范围
                    chunk_world_x = chunk_x * 16
                    chunk_world_z = chunk_z_val * 16
                    
                    # 检查区块是否在搜索范围内
                    if (chunk_world_x + 15 < search_min_x or chunk_world_x > search_max_x or
                        chunk_world_z + 15 < search_min_z or chunk_world_z > search_max_z):
                        continue
                    
                    # 遍历区块中的方块
                    for y in range(max(search_min_y, -64), min(search_max_y, 320)):
                        for dx in range(16):
                            for dz in range(16):
                                x = chunk_world_x + dx
                                z = chunk_world_z + dz
                                
                                # 检查是否在搜索范围内
                                if not (search_min_x <= x <= search_max_x and
                                       search_min_y <= y <= search_max_y and
                                       search_min_z <= z <= search_max_z):
                                    continue
                                
                                block = self.get_block(x, y, z)
                                if block and 'Name' in block.value:
                                    if block['Name'].value == block_id:
                                        results.append((x, y, z, block))
                                        
                                        # 检查是否达到限制
                                        if limit and len(results) >= limit:
                                            return results
                
                except Exception as e:
                    # 跳过有问题的区块
                    continue
        
        return results
    
    def find_nearest_block(self, block_id: str, 
                          center_x: int, center_y: int, center_z: int,
                          max_distance: int = 100) -> tuple:
        """查找最近的匹配方块
        
        Args:
            block_id: 方块 ID
            center_x, center_y, center_z: 中心坐标
            max_distance: 最大搜索距离（默认100格）
            
        Returns:
            (x, y, z, block_nbt, distance): 坐标、方块NBT和距离
            None: 如果未找到
            
        Examples:
            >>> region = RegionFile('region/r.0.0.mca')
            >>> # 查找玩家附近的箱子
            >>> result = region.find_nearest_block('minecraft:chest', 100, 64, 200)
            >>> if result:
            ...     x, y, z, block, dist = result
            ...     print(f"最近的箱子在 ({x}, {y}, {z})，距离 {dist:.1f} 格")
        """
        min_x = center_x - max_distance
        max_x = center_x + max_distance
        min_y = max(-64, center_y - max_distance)
        max_y = min(319, center_y + max_distance)
        min_z = center_z - max_distance
        max_z = center_z + max_distance
        
        # 查找范围内的所有匹配方块
        blocks = self.find_blocks(block_id, min_x, min_y, min_z, max_x, max_y, max_z)
        
        if not blocks:
            return None
        
        # 计算距离并找到最近的
        min_distance = float('inf')
        nearest = None
        
        for x, y, z, block in blocks:
            distance = ((x - center_x)**2 + (y - center_y)**2 + (z - center_z)**2)**0.5
            if distance < min_distance:
                min_distance = distance
                nearest = (x, y, z, block, distance)
        
        return nearest
    
    def find_all_blocks(self, block_id: str, limit: int = None) -> list:
        """查找整个区域文件中的所有匹配方块
        
        Args:
            block_id: 方块 ID
            limit: 最大返回结果数（可选）
            
        Returns:
            list: [(x, y, z, block_nbt), ...] 包含坐标和方块NBT的列表
            
        Examples:
            >>> region = RegionFile('region/r.0.0.mca')
            >>> # 查找所有末地传送门
            >>> portals = region.find_all_blocks('minecraft:end_portal_frame')
            >>> print(f"找到 {len(portals)} 个末地传送门框架")
        """
        return self.find_blocks(block_id, limit=limit)
    
    def count_blocks(self, block_id: str,
                    min_x: int = None, min_y: int = None, min_z: int = None,
                    max_x: int = None, max_y: int = None, max_z: int = None) -> int:
        """统计指定范围内的方块数量
        
        Args:
            block_id: 方块 ID
            min_x, min_y, min_z: 搜索范围的最小坐标（可选）
            max_x, max_y, max_z: 搜索范围的最大坐标（可选）
            
        Returns:
            int: 方块数量
            
        Examples:
            >>> region = RegionFile('region/r.0.0.mca')
            >>> # 统计地表的草方块数量
            >>> grass_count = region.count_blocks('minecraft:grass_block', 
            ...                                   min_y=60, max_y=70)
            >>> print(f"地表有 {grass_count} 个草方块")
        """
        blocks = self.find_blocks(block_id, min_x, min_y, min_z, max_x, max_y, max_z)
        return len(blocks)
    
    def find_blocks_by_pattern(self, pattern: str, **kwargs) -> list:
        """使用通配符模式查找方块
        
        Args:
            pattern: 方块 ID 模式（支持通配符 *）
            **kwargs: 传递给 find_blocks 的其他参数
            
        Returns:
            list: [(x, y, z, block_nbt), ...] 包含坐标和方块NBT的列表
            
        Examples:
            >>> region = RegionFile('region/r.0.0.mca')
            >>> # 查找所有矿石
            >>> ores = region.find_blocks_by_pattern('minecraft:*_ore')
            >>> # 查找所有木头
            >>> logs = region.find_blocks_by_pattern('minecraft:*_log')
        """
        import fnmatch
        results = []
        
        # 获取所有唯一的方块类型
        block_types = set()
        for local_x in range(32):
            for local_z in range(32):
                if not self.has_chunk(local_x, local_z):
                    continue
                try:
                    chunk = self.get_chunk(local_x, local_z)
                    if 'sections' in chunk.value:
                        for section in chunk['sections']:
                            if 'block_states' in section.value and 'palette' in section['block_states'].value:
                                for block in section['block_states']['palette']:
                                    if 'Name' in block.value:
                                        block_types.add(block['Name'].value)
                except:
                    continue
        
        # 查找匹配模式的方块类型
        matching_types = [bt for bt in block_types if fnmatch.fnmatch(bt, pattern)]
        
        # 对每个匹配的类型进行查找
        limit = kwargs.get('limit', None)
        for block_type in matching_types:
            blocks = self.find_blocks(block_type, **kwargs)
            results.extend(blocks)
            
            if limit and len(results) >= limit:
                return results[:limit]
        
        return results
    
    def __repr__(self):
        chunk_count = self.get_chunk_count()
        return f"RegionFile('{self.filename}', chunks={chunk_count})"


class NBTJSONParser:
    """JSON-NBT 解析器
    
    支持将扩展的 JSON 格式解析为 NBT 标签对象
    
    格式示例:
        {
            "byte": 1b,
            "short": 65535s,
            "int": 123123,
            "long": 999999L,
            "float": 3.14f,
            "double": 2.718d,
            "string": "hello",
            "list": [1, 2, 3],
            "byte_array": [B;1,2,3],
            "int_array": [I;1,2,3],
            "long_array": [L;1,2,3],
            "compound": {
                "nested": "value"
            }
        }
    
    类型后缀:
        - b: byte
        - s 或 h: short
        - (无后缀): int (默认)
        - L: long
        - f: float
        - d: double
    """
    
    def __init__(self):
        # 数字模式匹配
        self.byte_pattern = re.compile(r'^(-?\d+)b$', re.IGNORECASE)
        self.short_pattern = re.compile(r'^(-?\d+)[sh]$', re.IGNORECASE)
        self.long_pattern = re.compile(r'^(-?\d+)L$', re.IGNORECASE)
        self.float_pattern = re.compile(r'^(-?[\d.]+(?:[eE][+-]?\d+)?)f$', re.IGNORECASE)
        self.double_pattern = re.compile(r'^(-?[\d.]+(?:[eE][+-]?\d+)?)d$', re.IGNORECASE)
        
        # 数组模式匹配
        self.byte_array_pattern = re.compile(r'^\[B;(.*)\]$', re.IGNORECASE)
        self.int_array_pattern = re.compile(r'^\[I;(.*)\]$', re.IGNORECASE)
        self.long_array_pattern = re.compile(r'^\[L;(.*)\]$', re.IGNORECASE)
    
    def parse(self, json_str: str, name: str = "") -> Union[NBTTag, TAG_Compound]:
        """解析 JSON-NBT 字符串
        
        Args:
            json_str: JSON-NBT 格式的字符串
            name: 根标签的名称
            
        Returns:
            解析后的 NBT 标签对象
        """
        # 预处理：将类型后缀标记为字符串
        json_str = self._preprocess_json(json_str)
        
        # 解析 JSON
        try:
            data = json.loads(json_str)
        except json.JSONDecodeError as e:
            raise ValueError(f"JSON 解析错误: {e}")
        
        # 转换为 NBT
        return self._convert_value(data, name)
    
    def _preprocess_json(self, json_str: str) -> str:
        """预处理 JSON 字符串，将带类型后缀的数字转换为带引号的字符串
        同时支持 SNBT 格式（无引号的键名）"""
        # 简单方法：先用占位符替换字符串，处理完后再替换回来
        strings = []
        string_placeholder = "__STRING_PLACEHOLDER_{}_"
        
        # 提取所有字符串
        def save_string(match):
            idx = len(strings)
            strings.append(match.group(0))
            return f'"{string_placeholder.format(idx)}"'
        
        # 保存字符串（包括转义）
        json_str = re.sub(r'"(?:[^"\\]|\\.)*"', save_string, json_str)
        
        # 为无引号的键名添加引号（SNBT 支持）
        # 匹配模式：{ 或 , 后面跟着的无引号标识符，然后是 :
        # 例如：{ key: 或 , key:
        json_str = re.sub(r'([{,]\s*)([a-zA-Z_][a-zA-Z0-9_]*)\s*:', r'\1"\2":', json_str)
        
        # 处理类型数组 [B;...], [I;...], [L;...] - 必须先处理，避免与后面的规则冲突
        # 匹配完整的类型数组
        def convert_typed_array(match):
            return f'"{match.group(0)}"'
        
        json_str = re.sub(r'\[([BIL]);[^\]]*\]', convert_typed_array, json_str, flags=re.IGNORECASE)
        
        # 处理带类型后缀的数字
        # byte: 123b
        json_str = re.sub(r'\b(-?\d+)b\b', r'"\1b"', json_str, flags=re.IGNORECASE)
        # short: 123s or 123h
        json_str = re.sub(r'\b(-?\d+)[sh]\b', r'"\1s"', json_str, flags=re.IGNORECASE)
        # long: 123L
        json_str = re.sub(r'\b(-?\d+)L\b', r'"\1L"', json_str, flags=re.IGNORECASE)
        # float: 3.14f or 3.14e10f
        json_str = re.sub(r'\b(-?[\d.]+(?:[eE][+-]?\d+)?)f\b', r'"\1f"', json_str, flags=re.IGNORECASE)
        # double: 2.718d
        json_str = re.sub(r'\b(-?[\d.]+(?:[eE][+-]?\d+)?)d\b', r'"\1d"', json_str, flags=re.IGNORECASE)
        
        # 恢复字符串
        for idx, string in enumerate(strings):
            placeholder = f'"{string_placeholder.format(idx)}"'
            json_str = json_str.replace(placeholder, string)
        
        return json_str
    
    def _convert_value(self, value: Any, name: str = "") -> NBTTag:
        """将 Python 值转换为 NBT 标签"""
        # 字符串可能是带类型后缀的
        if isinstance(value, str):
            return self._parse_typed_value(value, name)
        
        # 布尔值转为 byte
        elif isinstance(value, bool):
            return TAG_Byte(name, 1 if value else 0)
        
        # 整数默认为 int
        elif isinstance(value, int):
            # 根据大小自动选择类型
            if -128 <= value <= 127:
                return TAG_Int(name, value)  # 默认用 int 而不是 byte
            elif -32768 <= value <= 32767:
                return TAG_Int(name, value)
            else:
                return TAG_Int(name, value)
        
        # 浮点数默认为 double
        elif isinstance(value, float):
            return TAG_Double(name, value)
        
        # 列表
        elif isinstance(value, list):
            if not value:
                return TAG_List(name, [], NBTTagType.TAG_End)
            
            # 转换所有元素
            items = [self._convert_value(item, "") for item in value]
            
            # 确定列表类型
            list_type = items[0].tag_type if items else NBTTagType.TAG_End
            
            return TAG_List(name, items, list_type)
        
        # 字典 -> Compound
        elif isinstance(value, dict):
            compound = {}
            for key, val in value.items():
                compound[key] = self._convert_value(val, key)
            return TAG_Compound(name, compound)
        
        # None -> 空字符串
        elif value is None:
            return TAG_String(name, "")
        
        else:
            raise ValueError(f"不支持的值类型: {type(value)}")
    
    def _parse_typed_value(self, value_str: str, name: str = "") -> NBTTag:
        """解析带类型后缀的字符串值"""
        # Byte
        match = self.byte_pattern.match(value_str)
        if match:
            return TAG_Byte(name, int(match.group(1)))
        
        # Short
        match = self.short_pattern.match(value_str)
        if match:
            return TAG_Short(name, int(match.group(1)))
        
        # Long
        match = self.long_pattern.match(value_str)
        if match:
            return TAG_Long(name, int(match.group(1)))
        
        # Float
        match = self.float_pattern.match(value_str)
        if match:
            return TAG_Float(name, float(match.group(1)))
        
        # Double
        match = self.double_pattern.match(value_str)
        if match:
            return TAG_Double(name, float(match.group(1)))
        
        # Byte Array
        match = self.byte_array_pattern.match(value_str)
        if match:
            content = match.group(1).strip()
            if not content:
                return TAG_Byte_Array(name, b"")
            values = [int(x.strip()) for x in content.split(',')]
            return TAG_Byte_Array(name, bytes(values))
        
        # Int Array
        match = self.int_array_pattern.match(value_str)
        if match:
            content = match.group(1).strip()
            if not content:
                return TAG_Int_Array(name, [])
            values = [int(x.strip()) for x in content.split(',')]
            return TAG_Int_Array(name, values)
        
        # Long Array
        match = self.long_array_pattern.match(value_str)
        if match:
            content = match.group(1).strip()
            if not content:
                return TAG_Long_Array(name, [])
            values = [int(x.strip()) for x in content.split(',')]
            return TAG_Long_Array(name, values)
        
        # 普通字符串
        return TAG_String(name, value_str)
    
    @staticmethod
    def parse_json_nbt(json_str: str, name: str = "") -> Union[NBTTag, TAG_Compound]:
        """静态方法：解析 JSON-NBT 字符串
        
        Args:
            json_str: JSON-NBT 格式的字符串
            name: 根标签的名称
            
        Returns:
            解析后的 NBT 标签对象
        """
        parser = NBTJSONParser()
        return parser.parse(json_str, name)
    
    @staticmethod
    def parse_to_file(json_str: str, name: str = "") -> 'NBTFile':
        """静态方法：解析 JSON-NBT 字符串并直接创建 NBTFile
        
        Args:
            json_str: JSON-NBT 格式的字符串
            name: 根标签的名称
            
        Returns:
            NBTFile 对象
        """
        parser = NBTJSONParser()
        parsed = parser.parse(json_str, name)
        
        # 确保根标签是 TAG_Compound
        if not isinstance(parsed, TAG_Compound):
            # 如果不是，将其包装为一个 TAG_Compound
            root = TAG_Compound(name, {"data": parsed})
        else:
            root = parsed
        
        return NBTFile(root)
    
    def parse_file(self, json_str: str, name: str = "") -> 'NBTFile':
        """实例方法：解析 JSON-NBT 字符串并直接创建 NBTFile
        
        Args:
            json_str: JSON-NBT 格式的字符串
            name: 根标签的名称
            
        Returns:
            NBTFile 对象
        """
        parsed = self.parse(json_str, name)
        
        # 确保根标签是 TAG_Compound
        if not isinstance(parsed, TAG_Compound):
            # 如果不是，将其包装为一个 TAG_Compound
            root = TAG_Compound(name, {"data": parsed})
        else:
            root = parsed
        
        return NBTFile(root)


def main():
    """主函数 - 演示 NBT 编辑器的使用"""
    print("=" * 60)
    print("Minecraft NBT Parser and Editor")
    print("支持 Minecraft 1.21.x 版本")
    print("=" * 60)
    print()
    
    # 示例 1: 创建一个新的 NBT 文件
    print("示例 1: 创建新的 NBT 数据")
    print("-" * 60)
    
    nbt = NBTFile()
    nbt.root = TAG_Compound("", {
        "version": TAG_Int("version", 1),
        "name": TAG_String("name", "测试世界"),
        "seed": TAG_Long("seed", 123456789),
        "hardcore": TAG_Byte("hardcore", 0),
        "spawn": TAG_Compound("spawn", {
            "x": TAG_Int("x", 100),
            "y": TAG_Int("y", 64),
            "z": TAG_Int("z", 200),
        }),
        "players": TAG_List("players", [
            TAG_Compound("", {
                "name": TAG_String("name", "Player1"),
                "health": TAG_Float("health", 20.0),
                "inventory": TAG_List("inventory", [], NBTTagType.TAG_Compound),
            }),
        ], NBTTagType.TAG_Compound),
        "gameRules": TAG_Compound("gameRules", {
            "keepInventory": TAG_String("keepInventory", "true"),
            "doDaylightCycle": TAG_String("doDaylightCycle", "true"),
        }),
    })
    
    print("创建的 NBT 数据:")
    print(nbt.to_snbt())
    print()
    
    # 保存文件
    test_file = "/Users/wuzhixiang/hahhaha/test_world.nbt"
    nbt.save(test_file, compression="gzip")
    print(f"✓ 已保存到: {test_file}")
    print()
    
    # 示例 2: 读取并修改 NBT 文件
    print("示例 2: 读取并修改 NBT 数据")
    print("-" * 60)
    
    loaded_nbt = NBTFile.load(test_file)
    print(f"当前版本: {loaded_nbt['version'].value}")
    print(f"世界名称: {loaded_nbt['name'].value}")
    print(f"种子: {loaded_nbt['seed'].value}")
    print()
    
    # 修改数据
    loaded_nbt['version'] = TAG_Int("version", 2)
    loaded_nbt['name'] = TAG_String("name", "修改后的世界")
    loaded_nbt.root['spawn']['y'] = TAG_Int("y", 128)
    
    print("修改后的数据:")
    print(f"新版本: {loaded_nbt['version'].value}")
    print(f"新名称: {loaded_nbt['name'].value}")
    print(f"新 Y 坐标: {loaded_nbt.root['spawn']['y'].value}")
    print()
    
    # 保存修改
    modified_file = "/Users/wuzhixiang/hahhaha/test_world_modified.nbt"
    loaded_nbt.save(modified_file, compression="gzip")
    print(f"✓ 已保存修改到: {modified_file}")
    print()
    
    # 示例 3: 展示所有 NBT 标签类型
    print("示例 3: 所有 NBT 标签类型示例")
    print("-" * 60)
    
    all_types_nbt = NBTFile()
    all_types_nbt.root = TAG_Compound("root", {
        "byte_example": TAG_Byte("byte_example", 127),
        "short_example": TAG_Short("short_example", 32767),
        "int_example": TAG_Int("int_example", 2147483647),
        "long_example": TAG_Long("long_example", 9223372036854775807),
        "float_example": TAG_Float("float_example", 3.14159),
        "double_example": TAG_Double("double_example", 2.718281828),
        "byte_array_example": TAG_Byte_Array("byte_array_example", b"\x01\x02\x03\x04\x05"),
        "string_example": TAG_String("string_example", "Hello, Minecraft!"),
        "list_example": TAG_List("list_example", [
            TAG_String("", "item1"),
            TAG_String("", "item2"),
            TAG_String("", "item3"),
        ], NBTTagType.TAG_String),
        "int_array_example": TAG_Int_Array("int_array_example", [1, 2, 3, 4, 5]),
        "long_array_example": TAG_Long_Array("long_array_example", [100, 200, 300]),
    })
    
    print("所有标签类型的 SNBT 表示:")
    print(all_types_nbt.to_snbt())
    print()
    
    # 保存
    all_types_file = "/Users/wuzhixiang/hahhaha/all_types_example.nbt"
    all_types_nbt.save(all_types_file, compression="gzip")
    print(f"✓ 已保存到: {all_types_file}")
    print()
    
    print("=" * 60)
    print("演示完成!")
    print("=" * 60)
    
    # 示例 4: JSON-NBT 解析
    print("\n示例 4: JSON-NBT 解析器")
    print("-" * 60)
    
    json_nbt_str = '''{
        "byte": 1b,
        "compound": {
            "string": "hello",
            "short": 32767s,
            "int": 123123,
            "list": [2, 3, 4]
        },
        "long_value": 9999999999L,
        "float_value": 3.14f,
        "double_value": 2.718281828d,
        "byte_array": [B;1,2,3,4,5],
        "int_array": [I;100,200,300],
        "long_array": [L;1000,2000,3000],
        "nested": {
            "level1": {
                "level2": {
                    "deep": "深层数据"
                }
            }
        }
    }'''
    
    print("输入的 JSON-NBT:")
    print(json_nbt_str)
    print()
    
    # 解析
    parsed_nbt = NBTJSONParser.parse_json_nbt(json_nbt_str, "root")
    
    print("解析后的 NBT 结构:")
    print(f"  byte = {parsed_nbt['byte'].value} (类型: {parsed_nbt['byte'].__class__.__name__})")
    print(f"  compound.string = {parsed_nbt['compound']['string'].value}")
    print(f"  compound.short = {parsed_nbt['compound']['short'].value} (类型: {parsed_nbt['compound']['short'].__class__.__name__})")
    print(f"  compound.int = {parsed_nbt['compound']['int'].value}")
    print(f"  compound.list = {[item.value for item in parsed_nbt['compound']['list'].value]}")
    print(f"  long_value = {parsed_nbt['long_value'].value} (类型: {parsed_nbt['long_value'].__class__.__name__})")
    print(f"  float_value = {parsed_nbt['float_value'].value} (类型: {parsed_nbt['float_value'].__class__.__name__})")
    print(f"  byte_array = {list(parsed_nbt['byte_array'].value)} (类型: {parsed_nbt['byte_array'].__class__.__name__})")
    print(f"  int_array = {parsed_nbt['int_array'].value}")
    print()
    
    print("转换为 SNBT:")
    print(parsed_nbt.to_snbt())
    print()
    
    # 保存为 NBT 文件
    json_nbt_file = NBTFile(parsed_nbt)
    json_nbt_file.save("/Users/wuzhixiang/hahhaha/json_nbt_example.nbt", compression="gzip")
    print("✓ 已保存解析的 JSON-NBT 到文件: json_nbt_example.nbt")
    print()
    
    # 示例 5: VarInt 和 VarLong
    print("示例 5: VarInt 和 VarLong 变长整数编码")
    print("-" * 60)
    
    print("VarInt 编码示例 (32位有符号整数):")
    varint_values = [0, 1, 127, 128, 300, 65535, 2147483647, -1]
    for value in varint_values:
        writer = NBTWriter()
        writer.write_varint(value)
        encoded = writer.get_data()
        hex_str = ' '.join(f'{b:02X}' for b in encoded)
        
        # 验证解码
        reader = NBTReader(encoded)
        decoded = reader.read_varint()
        
        print(f"  {value:15d} → [{hex_str:20s}] ({len(encoded)} 字节) → {decoded}")
    
    print()
    print("VarLong 编码示例 (64位有符号整数):")
    varlong_values = [0, 127, 32768, 2147483647, 9223372036854775807, -1]
    for value in varlong_values:
        writer = NBTWriter()
        writer.write_varlong(value)
        encoded = writer.get_data()
        hex_str = ' '.join(f'{b:02X}' for b in encoded)
        
        # 验证解码
        reader = NBTReader(encoded)
        decoded = reader.read_varlong()
        
        print(f"  {value:25d} → [{hex_str:35s}] ({len(encoded):2d} 字节)")
    
    print()
    print("字节效率说明:")
    print("  • 小数值（0-127）：仅用 1 字节")
    print("  • 中等值（128-16383）：用 2 字节")
    print("  • 大数值和负数：使用更多字节（VarInt最多5字节，VarLong最多10字节）")
    print("  • 适用于 Minecraft 网络协议和部分 NBT 变体")
    print()
    
    # 示例 6: 新的便捷修改方法
    print("示例 6: TAG 类型的便捷修改方法")
    print("-" * 60)
    
    # 创建 NBT 文件
    nbt = NBTFile()
    
    # 使用便捷方法设置数据（支持原生 Python 类型）
    nbt.set("name", "新世界")  # 自动转换为 TAG_String
    nbt.set("level", 5)         # 自动转换为 TAG_Int
    nbt.set("seed", 123456789)  # 自动转换为 TAG_Int
    nbt.set("hardcore", True)   # 自动转换为 TAG_Byte (1)
    
    # 设置嵌套结构（使用字典）
    nbt["spawn"] = {
        "x": 100,
        "y": 64,
        "z": 200
    }
    
    # 链式调用
    nbt.set("difficulty", 2).set("allowCommands", True)
    
    print("便捷创建的 NBT 结构:")
    print(nbt.to_snbt())
    print()
    
    # TAG_Compound 的便捷操作
    spawn = nbt["spawn"]
    print(f"当前坐标: X={spawn['x'].value}, Y={spawn['y'].value}, Z={spawn['z'].value}")
    
    # 使用 set 方法修改
    spawn.set("y", 128).set("angle", 45.0)
    print(f"修改后坐标: X={spawn['x'].value}, Y={spawn['y'].value}, Z={spawn['z'].value}, Angle={spawn['angle'].value}")
    print()
    
    # TAG_List 的便捷操作
    players_list = TAG_List("players", [], NBTTagType.TAG_Compound)
    
    # 使用 append 添加玩家（支持字典自动转换）
    players_list.append({
        "name": "Player1",
        "health": 20.0,
        "level": 10
    })
    
    players_list.append({
        "name": "Player2",
        "health": 18.5,
        "level": 8
    })
    
    nbt["players"] = players_list
    
    print(f"玩家数量: {len(nbt['players'])}")
    print(f"第一个玩家: {nbt['players'][0]['name'].value}")
    print()
    
    # 使用 update 批量更新
    nbt.update({
        "gamemode": 1,
        "time": 1000,
        "raining": False
    })
    
    print("批量更新后的完整结构:")
    print(nbt.to_snbt())
    print()
    
    # 示例 7: JSON-NBT 直接转 NBTFile
    print("示例 7: JSON-NBT 直接转换为 NBTFile")
    print("-" * 60)
    
    json_str = '''{
        "DataVersion": 3105,
        "version": {
            "Id": 19133,
            "Name": "1.21",
            "Snapshot": 0b
        },
        "WorldGenSettings": {
            "seed": 9876543210L,
            "generate_features": 1b,
            "bonus_chest": 0b
        },
        "Player": {
            "Pos": [100.5d, 64.0d, 200.5d],
            "Health": 20.0f,
            "foodLevel": 20,
            "Inventory": []
        }
    }'''
    
    # 使用新方法直接转换为 NBTFile
    nbt_from_json = NBTJSONParser.parse_to_file(json_str, "Data")
    
    print("从 JSON-NBT 创建的 NBT 文件:")
    print(f"  DataVersion: {nbt_from_json['DataVersion'].value}")
    print(f"  游戏版本: {nbt_from_json['version']['Name'].value}")
    print(f"  世界种子: {nbt_from_json['WorldGenSettings']['seed'].value}")
    print(f"  玩家生命值: {nbt_from_json['Player']['Health'].value}")
    print()
    
    # 使用便捷方法修改
    nbt_from_json["Player"]["Health"].set(15.0)
    nbt_from_json["Player"]["foodLevel"].set(10)
    
    print("修改后:")
    print(f"  玩家生命值: {nbt_from_json['Player']['Health'].value}")
    print(f"  玩家饱食度: {nbt_from_json['Player']['foodLevel'].value}")
    print()
    
    # 保存
    json_file = "/Users/wuzhixiang/hahhaha/json_to_nbt_demo.nbt"
    nbt_from_json.save(json_file, compression="gzip")
    print(f"✓ 已保存到: {json_file}")
    print()
    
    # 示例 8: 使用 NBTHelper 便捷函数
    print("示例 8: 使用 NBTHelper 便捷函数创建常见结构")
    print("-" * 60)
    
    # 创建普通物品 (新格式 1.20.5+)
    print("1. 创建普通物品 (新格式 1.20.5+):")
    log_item = NBTHelper.create_item("minecraft:dark_oak_log", count=2, slot=32)
    print(f"   深色橡木原木 x2 (槽位 32):")
    print(f"   {log_item.to_snbt()}")
    print()
    
    # 创建带附魔的物品 (新格式)
    print("2. 创建带附魔的钻石剑 (新格式 1.20.5+):")
    enchanted_sword = NBTHelper.create_enchanted_item(
        "minecraft:diamond_sword",
        enchantments=[
            ("minecraft:sharpness", 5),
            ("minecraft:unbreaking", 3),
            ("minecraft:fire_aspect", 2)
        ],
        slot=0
    )
    print(f"   锋利V + 耐久III + 火焰附加II:")
    print(f"   {enchanted_sword.to_snbt()}")
    print()
    
    # 创建旧格式物品 (≤1.20.4)
    print("3. 创建旧格式物品 (≤1.20.4):")
    legacy_sword = NBTHelper.create_enchanted_item(
        "minecraft:diamond_sword",
        enchantments=[
            ("minecraft:sharpness", 5),
            ("minecraft:unbreaking", 3)
        ],
        count=1,
        slot=0,
        legacy_format=True
    )
    print(f"   旧格式钻石剑 (Count是Byte, 使用tag字段):")
    print(f"   {legacy_sword.to_snbt()}")
    print()
    
    # 创建带自定义名称的物品 (新格式)
    print("4. 创建带自定义组件的物品 (新格式 1.20.5+):")
    custom_item = NBTHelper.create_item(
        "minecraft:diamond",
        count=64,
        slot=1,
        components={
            "minecraft:custom_name": '{"text":"传说之钻","color":"aqua","bold":true}',
            "minecraft:lore": [
                '{"text":"传说中的宝石","color":"gray","italic":true}',
                '{"text":"拥有神秘力量","color":"dark_purple","italic":true}'
            ],
            "minecraft:custom_model_data": 12345,
            "minecraft:custom_data": {
                "rarity": "legendary",
                "power_level": 9999
            }
        }
    )
    print(f"   传说之钻 x64 (带自定义组件):")
    # 只显示部分结构，因为太长
    print(f"   id: {custom_item['id'].value}")
    print(f"   count: {custom_item['count'].value}")
    print(f"   有自定义名称、Lore、模型数据和自定义数据")
    print()
    
    # 创建实体
    print("5. 创建僵尸实体:")
    zombie = NBTHelper.create_entity(
        "minecraft:zombie",
        pos=(100.5, 64.0, 200.5),
        rotation=(45.0, 0.0),
        motion=(0.0, 0.0, 0.0),
        nbt={
            "CustomName": '{"text":"强力僵尸","color":"red"}',
            "Health": 40.0,
            "IsBaby": False,
            "CanPickUpLoot": True
        }
    )
    print(f"   强力僵尸 (生命值40, 位置 100.5, 64, 200.5):")
    print(f"   id: {zombie['id'].value}")
    print(f"   Health: {zombie['Health'].value}")
    print()
    
    # 创建玩家并添加物品栏
    print("6. 创建玩家数据:")
    player_inventory = [
        NBTHelper.create_item("minecraft:diamond_sword", slot=0),
        NBTHelper.create_item("minecraft:bow", slot=1),
        NBTHelper.create_item("minecraft:arrow", count=64, slot=9),
        NBTHelper.create_item("minecraft:cooked_beef", count=32, slot=10)
    ]
    
    player = NBTHelper.create_player(
        name="TestPlayer",
        pos=(0, 64, 0),
        health=20.0,
        food_level=20,
        game_mode=0,
        inventory=player_inventory
    )
    print(f"   玩家 TestPlayer (生存模式):")
    print(f"   生命值: {player['Health'].value}")
    print(f"   饱食度: {player['foodLevel'].value}")
    print(f"   物品栏物品数: {len(player['Inventory'])}")
    print(f"   位置: [{player['Pos'][0].value}, {player['Pos'][1].value}, {player['Pos'][2].value}]")
    print()
    
    # 创建方块实体（箱子）
    print("7. 创建箱子方块实体:")
    chest_items = TAG_List("Items", [], NBTTagType.TAG_Compound)
    chest_items.append(NBTHelper.create_item("minecraft:diamond", count=64, slot=0))
    chest_items.append(NBTHelper.create_item("minecraft:gold_ingot", count=32, slot=1))
    
    chest = NBTHelper.create_block_entity(
        "minecraft:chest",
        x=100, y=64, z=200,
        nbt={
            "CustomName": '{"text":"宝箱"}',
            "Items": chest_items
        }
    )
    print(f"   宝箱 (坐标 100, 64, 200):")
    print(f"   内含: 64个钻石, 32个金锭")
    print()
    
    # 创建药水效果
    print("8. 创建药水效果:")
    speed_effect = NBTHelper.create_potion_effect("minecraft:speed", amplifier=1, duration=600)
    strength_effect = NBTHelper.create_potion_effect("minecraft:strength", amplifier=0, duration=400)
    print(f"   速度 II (30秒): {speed_effect.to_snbt()}")
    print(f"   力量 I (20秒): {strength_effect.to_snbt()}")
    print()
    
    # 创建完整的示例 NBT 文件
    print("9. 创建完整的游戏数据文件:")
    game_data = NBTFile()
    
    # 添加世界信息
    game_data.update({
        "DataVersion": 3105,
        "WorldName": "测试世界",
        "Seed": 123456789,
        "Time": 1000,
        "GameType": 0
    })
    
    # 添加玩家
    game_data["Player"] = player
    
    # 添加实体列表
    entities = TAG_List("Entities", [], NBTTagType.TAG_Compound)
    entities.append(zombie)
    entities.append(NBTHelper.create_entity(
        "minecraft:creeper",
        pos=(110, 64, 210),
        nbt={"powered": True, "ExplosionRadius": 5}
    ))
    game_data["Entities"] = entities
    
    # 添加方块实体列表
    block_entities = TAG_List("BlockEntities", [], NBTTagType.TAG_Compound)
    block_entities.append(chest)
    game_data["BlockEntities"] = block_entities
    
    print("   完整游戏数据结构已创建！")
    print(f"   - 数据版本: {game_data['DataVersion'].value}")
    print(f"   - 世界名称: {game_data['WorldName'].value}")
    print(f"   - 玩家物品数: {len(game_data['Player']['Inventory'])}")
    print(f"   - 实体数量: {len(game_data['Entities'])}")
    print(f"   - 方块实体数量: {len(game_data['BlockEntities'])}")
    print()
    
    # 保存文件
    helper_demo_file = "/Users/wuzhixiang/hahhaha/nbt_helper_demo.nbt"
    game_data.save(helper_demo_file, compression="gzip")
    print(f"✓ 已保存到: {helper_demo_file}")
    print()
    
    # 示例 9: NBT 标签查找功能
    print("示例 9: NBT 标签查找功能")
    print("-" * 60)
    
    # 创建测试数据
    search_test = NBTFile()
    search_test['Data'] = {}
    search_test['Data']['Player'] = {}
    search_test['Data']['Player']['id'] = TAG_String('id', 'minecraft:player')
    search_test['Data']['Player']['Health'] = TAG_Float('Health', 20.0)
    search_test['Data']['Player']['Inventory'] = TAG_List('Inventory', [
        TAG_Compound('', {
            'id': TAG_String('id', 'minecraft:diamond_sword'),
            'count': TAG_Int('count', 1)
        }),
        TAG_Compound('', {
            'id': TAG_String('id', 'minecraft:diamond'),
            'count': TAG_Int('count', 64)
        })
    ])
    
    # 查找所有名为 "id" 的标签
    print("查找所有名为 'id' 的标签:")
    results = search_test.find_all(name='id')
    for path, tag in results:
        print(f"  {path}: {tag.value}")
    print()
    
    # 通过路径访问
    print("通过路径访问标签:")
    health = search_test.get_path('Data.Player.Health')
    print(f"  Health = {health.value}")
    first_item = search_test.get_path('Data.Player.Inventory[0].id')
    print(f"  第一个物品 = {first_item.value}")
    print()
    
    # 列表过滤
    print("列表过滤 - 查找钻石物品:")
    inventory = search_test['Data']['Player']['Inventory']
    diamonds = inventory.filter(lambda item: 'diamond' in item['id'].value)
    print(f"  找到 {len(diamonds)} 个钻石物品")
    print()
    
    # 树形结构展示
    print("树形结构展示:")
    print(search_test['Data']['Player'].tree(max_depth=2, show_types=True))
    print()
    
    # 示例 10: Region 文件解析（如果有 .mca 文件）
    print("示例 10: Region 文件解析 (.mca 文件)")
    print("-" * 60)
    
    # 检查是否有测试用的 region 文件
    import os
    region_test_files = []
    
    # 查找可能的 region 文件
    if os.path.exists("/Users/wuzhixiang/hahhaha/region"):
        for f in os.listdir("/Users/wuzhixiang/hahhaha/region"):
            if f.endswith(".mca"):
                region_test_files.append(os.path.join("/Users/wuzhixiang/hahhaha/region", f))
                if len(region_test_files) >= 1:  # 只测试第一个
                    break
    
    if region_test_files:
        print(f"找到 Region 文件: {region_test_files[0]}")
        print()
        
        try:
            # 加载 region 文件
            region = RegionFile(region_test_files[0])
            print(f"Region 文件信息: {region}")
            print(f"包含 {region.get_chunk_count()} 个区块")
            print()
            
            # 列出前 5 个区块的信息
            print("前 5 个区块信息:")
            count = 0
            for x in range(32):
                for z in range(32):
                    if region.has_chunk(x, z):
                        info = region.get_chunk_info(x, z)
                        print(f"  区块 ({info['x']}, {info['z']}): "
                              f"偏移={info['offset']}, 大小={info['size_bytes']}字节")
                        count += 1
                        if count >= 5:
                            break
                if count >= 5:
                    break
            print()
            
            # 读取第一个区块
            for x in range(32):
                for z in range(32):
                    if region.has_chunk(x, z):
                        print(f"读取区块 ({x}, {z})...")
                        chunk = region.get_chunk(x, z)
                        
                        # 显示区块的一些信息
                        if 'xPos' in chunk.value:
                            chunk_x = chunk['xPos'].value
                            chunk_z = chunk['zPos'].value
                            print(f"  世界坐标: ({chunk_x}, {chunk_z})")
                        
                        if 'Status' in chunk.value:
                            print(f"  生成状态: {chunk['Status'].value}")
                        
                        if 'sections' in chunk.value:
                            print(f"  区段数量: {len(chunk['sections'])}")
                        
                        print(f"  根标签键: {list(chunk.value.keys())[:5]}...")
                        break
                else:
                    continue
                break
            print()
        except Exception as e:
            print(f"解析失败: {e}")
            print()
    else:
        print("未找到测试用的 .mca 文件")
        print()
        print("使用方式:")
        print("  from minecraft_nbt_editor import RegionFile")
        print()
        print("  # 加载 region 文件")
        print("  region = RegionFile('region/r.0.0.mca')")
        print("  print(f'区块数量: {region.get_chunk_count()}')")
        print()
        print("  # 检查区块是否存在")
        print("  if region.has_chunk(0, 0):")
        print("      chunk = region.get_chunk(0, 0)")
        print("      print(chunk.to_snbt())")
        print()
        print("  # 获取所有区块")
        print("  all_chunks = region.get_all_chunks()")
        print("  for (x, z), chunk_nbt in all_chunks.items():")
        print("      print(f'区块 ({x}, {z})')")
        print()
    
    print("=" * 60)
    print("所有示例完成！")
    print()
    print("=" * 60)
    print("功能总结")
    print("=" * 60)
    print()
    print("版本支持:")
    print("  ✓ Minecraft 1.20.5+ (新物品组件格式)")
    print("  ✓ Minecraft ≤1.20.4 (传统 tag 格式)")
    print("  ✓ Minecraft 1.21.x 最新版本")
    print()
    print("核心特性:")
    print("  1. TAG_* 类型的 set() 方法支持链式调用")
    print("  2. TAG_Compound 和 NBTFile 支持直接赋值 Python 原生类型")
    print("  3. TAG_List 支持 append, extend, insert 等列表操作")
    print("  4. TAG_Compound 支持字典操作: keys(), values(), items(), update()")
    print("  5. NBTJSONParser.parse_to_file() 直接将 JSON-NBT 转为 NBTFile")
    print()
    print("NBTHelper 便捷函数:")
    print("  • create_item() - 创建物品 (支持新旧格式)")
    print("    - 新格式 (1.20.5+): count(Int) + components")
    print("    - 旧格式 (≤1.20.4): Count(Byte) + tag")
    print("  • create_enchanted_item() - 创建附魔物品")
    print("    - 新格式: minecraft:enchantments 组件")
    print("    - 旧格式: Enchantments 标签列表")
    print("  • create_entity() - 创建实体")
    print("  • create_player() - 创建玩家")
    print("  • create_block_entity() - 创建方块实体")
    print("  • create_potion_effect() - 创建药水效果")
    print("  • create_position(), create_rotation(), create_motion() - 坐标/旋转/运动")
    print()
    print("使用方式:")
    print("  # 新格式 (默认)")
    print("  item = NBTHelper.create_item('minecraft:diamond_sword', count=1)")
    print()
    print("  # 旧格式")
    print("  item = NBTHelper.create_item('minecraft:diamond_sword', count=1, legacy_format=True)")
    print()
    print("NBT 标签查找功能:")
    print("  • find_all() - 递归查找匹配的标签")
    print("    - 按名称、值或类型查找")
    print("    - 返回所有匹配项及其路径")
    print("  • get_path() - 通过路径访问标签")
    print("    - 支持点分隔路径: 'Data.Player.Health'")
    print("    - 支持数组索引: 'Inventory[0].id'")
    print("  • has_path() - 检查路径是否存在")
    print("  • tree() - 生成树形结构展示")
    print("    - 可配置深度、显示类型和值")
    print("  • filter() - TAG_List 按条件过滤")
    print("  • find_first() - 查找第一个匹配元素")
    print()
    print("区块分析工具:")
    print("  • ChunkAnalyzer - 分析 Minecraft 区块数据")
    print("    - get_chunk_info() - 获取区块基本信息")
    print("    - find_blocks() - 查找特定方块")
    print("    - get_entities() - 获取实体列表")
    print("    - get_block_entities() - 获取方块实体")
    print("    - get_biomes() - 获取生物群系")
    print("    - print_summary() - 打印区块摘要")
    print()
    print("Region 文件解析:")
    print("  • RegionFile - 解析 .mca 区域文件")
    print("    - 支持读取 32x32 区块区域")
    print("    - 自动处理 Gzip/Zlib 压缩")
    print("    - 提供区块信息查询")
    print("    - 区块 NBT 数据缓存")
    print("    - 方块查找功能（新增！）:")
    print("      * find_blocks() - 在范围内查找方块")
    print("      * find_nearest_block() - 查找最近的方块")
    print("      * find_all_blocks() - 查找所有匹配方块")
    print("      * count_blocks() - 统计方块数量")
    print("      * find_blocks_by_pattern() - 通配符查找")
    print()
    print("RegionFile 方块查找示例:")
    print("-" * 60)
    print("""
    # 查找所有钻石矿
    region = RegionFile('region/r.0.0.mca')
    diamonds = region.find_blocks('minecraft:diamond_ore')
    print(f'找到 {len(diamonds)} 个钻石矿')
    
    # 在范围内查找箱子
    chests = region.find_blocks('minecraft:chest',
                               min_x=0, max_x=100,
                               min_y=0, max_y=64,
                               min_z=0, max_z=100)
    
    # 查找最近的村庄钟
    result = region.find_nearest_block('minecraft:bell',
                                       center_x=100, center_y=64, center_z=200,
                                       max_distance=200)
    if result:
        x, y, z, block, dist = result
        print(f'最近的钟在 ({x}, {y}, {z})，距离 {dist:.1f} 格')
    
    # 统计铁矿数量
    iron_count = region.count_blocks('minecraft:iron_ore')
    
    # 查找所有矿石（通配符）
    ores = region.find_blocks_by_pattern('minecraft:*_ore', limit=100)
    
    # 查找所有木头
    logs = region.find_blocks_by_pattern('minecraft:*_log')
    """)
    print("=" * 60)
    print()
    print("💡 提示: 运行 region_block_search_example.py 查看完整示例")
    print("=" * 60)


if __name__ == "__main__":
    main()

