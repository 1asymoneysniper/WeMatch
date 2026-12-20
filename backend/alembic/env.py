"""Alembic 环境配置"""

import os
import sys
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

from alembic import context

# 加入专案路径
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

# 导入 Alembic Config 对象
config = context.config

# 解析 alembic.ini 的日志设定
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# 导入所有模型（这样 Alembic 才能侦测到）
from app.core.database import Base

# 设定 MetaData
target_metadata = Base.metadata

# 从环境变数读取资料库 URL
from app.core.config import settings

# Alembic 需要使用同步驱动，将 asyncpg 替换为 psycopg（psycopg3）
sync_database_url = str(settings.DATABASE_URL).replace(
    "postgresql+asyncpg://", "postgresql+psycopg://"
)
config.set_main_option("sqlalchemy.url", sync_database_url)


def include_name(name, type_, parent_names):
    """
    在 schema 层级排除 PostGIS 相关的 schema

    这个函数在更早的阶段过滤，避免 Alembic 去反射不需要的 schema。
    参考: https://alembic.sqlalchemy.org/en/latest/autogenerate.html

    Args:
        name: 对象名称
        type_: 对象类型 (schema, table, column 等)
        parent_names: 父级名称字典

    Returns:
        bool: True 表示包含此对象，False 表示排除
    """
    if type_ == "schema":
        # 只处理 public schema（None = 预设 schema）
        # 排除 tiger, tiger_data, topology 等 PostGIS 相关 schema
        return name in [None, "public"]
    return True


def include_object(object, name, type_, reflected, compare_to):
    """
    排除不需要追踪的表和 schema

    Args:
        object: 资料库对象
        name: 对象名称
        type_: 对象类型 (table, column, index 等)
        reflected: 是否从资料库反射而来
        compare_to: 比较目标

    Returns:
        bool: True 表示包含此对象，False 表示排除
    """
    # 排除 tiger 和 topology schema 的所有对象
    if hasattr(object, "schema") and object.schema in ["tiger", "topology", "tiger_data"]:
        return False

    # 排除 PostGIS 系统表
    postgis_tables = [
        "spatial_ref_sys",
        "geography_columns",
        "geometry_columns",
        "raster_columns",
        "raster_overviews",
    ]
    if type_ == "table" and name in postgis_tables:
        return False

    # 对于从资料库反射的表，只包含在我们的 metadata 中定义的表
    if type_ == "table" and reflected:
        return name in target_metadata.tables

    return True


def run_migrations_offline() -> None:
    """
    在 'offline' 模式下运行迁移

    这会配置 context 只使用 URL，而不需要建立 Engine
    适用于生成 SQL 脚本而不执行
    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,  # 比较栏位类型变更
        compare_server_default=True,  # 比较预设值变更
        include_name=include_name,  # 在 schema 层级排除 PostGIS
        include_object=include_object,  # 排除 PostGIS 表
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """
    在 'online' 模式下运行迁移

    建立 Engine 并关联 connection 到 context
    """
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,  # 比较栏位类型变更
            compare_server_default=True,  # 比较预设值变更
            include_name=include_name,  # 在 schema 层级排除 PostGIS
            include_object=include_object,  # 排除 PostGIS 表
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
