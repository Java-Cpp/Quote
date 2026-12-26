"""跨数据库类型兼容层。

生产基线为 PostgreSQL 18（UUID/JSONB/INET/NUMERIC）。
本地开发/演示无 PostgreSQL 时回退 SQLite，需将方言专属类型降级为通用类型：
- UUID        -> sqlalchemy.Uuid（跨数据库，PostgreSQL 下自动映射为 UUID）
- JSONB       -> sqlalchemy.JSON
- INET        -> String(45)

金额/尺寸仍使用 Numeric，两种数据库均支持精确小数。
"""
from sqlalchemy import JSON, String
from sqlalchemy import Uuid as SAUuid

# UUID 类型（PostgreSQL 下为 UUID，SQLite 下为 CHAR(32)）
UUIDType = SAUuid(as_uuid=True)

# JSON 类型（PostgreSQL 下可换 JSONB，此处用通用 JSON 保证可移植）
JSONType = JSON

# INET 类型（仅 PostgreSQL 有，SQLite 回退字符串）
def inet_type():
    return String(45)
