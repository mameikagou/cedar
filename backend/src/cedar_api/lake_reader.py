"""读取数据湖已发布版本及其登记的 Parquet 对象。"""

import hashlib
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uuid import UUID

import psycopg
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq


class LakeDataError(Exception):
    pass


class LakeContractError(LakeDataError):
    pass


class LakeColumnsError(LakeDataError):
    pass


@dataclass(frozen=True)
class LakeObject:
    relative_path: str
    content_hash: str
    byte_count: int
    row_count: int


@dataclass(frozen=True)
class LakeVersion:
    version_id: UUID
    content_hash: str
    published_at: datetime
    row_count: int
    objects: tuple[LakeObject, ...]


def resolve_dataset_version(
    reader_dsn: str, dataset_key: str, allowed_contract_versions: tuple[int, ...]
) -> LakeVersion:
    with psycopg.connect(
        reader_dsn,
        connect_timeout=5,
        options="-c default_transaction_read_only=on -c statement_timeout=10000",
    ) as connection:
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        row = connection.execute(
            "SELECT version_id, content_hash, published_at, row_count, contract_version "
            "FROM api.dataset_current WHERE dataset_key = %s",
            (dataset_key,),
        ).fetchone()
        if not row or row[4] not in allowed_contract_versions:
            raise LakeContractError("数据湖数据集缺失或合同版本尚未支持。")
        objects = connection.execute(
            "SELECT relative_path, object_content_hash, object_byte_count, object_row_count, "
            "version_status, physical_status FROM api.dataset_version_objects "
            "WHERE dataset_key = %s AND version_id = %s ORDER BY ordinal",
            (dataset_key, row[0]),
        ).fetchall()
    if not objects or any(o[4] != "available" or o[5] != "available" for o in objects):
        raise LakeDataError("数据湖版本包含不可用对象。")
    if sum(o[3] for o in objects) != row[3]:
        raise LakeDataError("数据湖对象行数与发布版本不一致。")
    if len({o[0] for o in objects}) != len(objects):
        raise LakeDataError("数据湖版本包含重复对象。")
    return LakeVersion(row[0], row[1], row[2], row[3], tuple(LakeObject(*o[:4]) for o in objects))


def object_path(root: Path, relative_path: str) -> Path:
    root = root.resolve(strict=True)
    path = (root / relative_path).resolve(strict=True)
    if not path.is_relative_to(root) or path.suffix != ".parquet":
        raise LakeDataError("数据湖对象路径越界或类型错误。")
    return path


def _contains_symbol(parquet: pq.ParquetFile, target_symbols: set[str]) -> bool:
    if not target_symbols:
        return False
    # 行组统计按物理列编号，嵌套字段可能占用多列。
    schema = parquet.schema
    index = next((i for i in range(len(schema)) if schema[i].path == "symbol"), None)
    if index is None:
        raise LakeColumnsError("数据湖对象缺少 symbol 列。")
    targets = pa.array(list(target_symbols))
    for group in range(parquet.num_row_groups):
        stats = parquet.metadata.row_group(group).column(index).statistics
        if stats is not None and stats.has_min_max:
            lower, upper = stats.min, stats.max
            if not any(lower <= symbol <= upper for symbol in target_symbols):
                continue
        symbols = parquet.read_row_group(group, columns=["symbol"])["symbol"]
        if pc.any(pc.is_in(symbols, value_set=targets)).as_py():
            return True
    return False


@contextmanager
def open_verified_parquet(
    root: Path,
    obj: LakeObject,
    required_columns: tuple[str, ...],
    *,
    target_symbols: set[str] | None = None,
) -> Iterator[pq.ParquetFile | None]:
    """仅在确认对象不含目标代码时返回 None，命中时校验整个对象。"""
    with object_path(root, obj.relative_path).open("rb") as source:
        parquet = None
        if target_symbols is not None:
            parquet = pq.ParquetFile(source)
            if not _contains_symbol(parquet, target_symbols):
                yield None
                return
            source.seek(0)
        if os.fstat(source.fileno()).st_size != obj.byte_count:
            raise LakeDataError("数据湖对象大小与登记值不一致。")
        if hashlib.file_digest(source, "sha256").hexdigest() != obj.content_hash:
            raise LakeDataError("数据湖对象校验和不匹配。")
        source.seek(0)
        if parquet is None:
            parquet = pq.ParquetFile(source)
        if parquet.metadata.num_rows != obj.row_count:
            raise LakeDataError("数据湖对象行数校验失败。")
        if not set(required_columns).issubset(parquet.schema_arrow.names):
            raise LakeColumnsError("数据湖对象字段不完整。")
        yield parquet
