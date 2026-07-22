"""整理历史持久化与最近一次整理撤销。"""

from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from uuid import uuid4

from core.organizer import (
    ConflictPolicy,
    ExecutionReport,
    MoveStatus,
    find_available_destination,
)


class HistoryStorageError(RuntimeError):
    """历史配置无法读取或保存。"""


class NoUndoAvailableError(LookupError):
    """当前不存在可撤销的整理批次。"""


class UndoStatus(str, Enum):
    """单个历史项目的撤销结果。"""

    RESTORED = "restored"
    PARTIAL = "partial"
    FAILED = "failed"


@dataclass(slots=True)
class HistoryMove:
    """一次成功移动的持久化记录及其撤销状态。"""

    id: str
    source: Path
    destination: Path
    rule_name: str
    is_directory: bool
    device_id: int = 0
    file_id: int = 0
    backup_path: Path | None = None
    restored_path: Path | None = None
    backup_restored: bool = False

    @property
    def is_complete(self) -> bool:
        moved_back = self.restored_path is not None
        backup_done = self.backup_path is None or self.backup_restored
        return moved_back and backup_done

    @property
    def status_text(self) -> str:
        if self.is_complete:
            if self.restored_path == self.source:
                return "已撤销"
            return f"已撤销（恢复为 {self.restored_path.name}）"
        if self.restored_path is not None:
            return "部分撤销（覆盖备份待恢复）"
        return "已移动"

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "source": str(self.source),
            "destination": str(self.destination),
            "rule_name": self.rule_name,
            "is_directory": self.is_directory,
            "device_id": self.device_id,
            "file_id": self.file_id,
            "backup_path": str(self.backup_path) if self.backup_path else None,
            "restored_path": str(self.restored_path) if self.restored_path else None,
            "backup_restored": self.backup_restored,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "HistoryMove":
        source = str(data.get("source") or "")
        destination = str(data.get("destination") or "")
        if not source or not destination:
            raise ValueError("历史移动记录缺少源路径或目标路径。")
        backup = data.get("backup_path")
        restored = data.get("restored_path")
        return cls(
            id=str(data.get("id") or uuid4().hex),
            source=Path(source),
            destination=Path(destination),
            rule_name=str(data.get("rule_name") or ""),
            is_directory=bool(data.get("is_directory", False)),
            device_id=int(data.get("device_id", 0)),
            file_id=int(data.get("file_id", 0)),
            backup_path=Path(str(backup)) if backup else None,
            restored_path=Path(str(restored)) if restored else None,
            backup_restored=bool(data.get("backup_restored", False)),
        )


@dataclass(slots=True)
class HistoryBatch:
    """一次整理执行生成的一组移动记录。"""

    id: str
    desktop_path: Path
    started_at: datetime
    completed_at: datetime
    conflict_policy: ConflictPolicy
    moves: list[HistoryMove]
    skipped_count: int
    failed_count: int
    undone_at: datetime | None = None

    @property
    def is_undone(self) -> bool:
        return bool(self.moves) and all(move.is_complete for move in self.moves)

    @property
    def undoable_count(self) -> int:
        return sum(not move.is_complete for move in self.moves)

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "desktop_path": str(self.desktop_path),
            "started_at": self.started_at.isoformat(timespec="seconds"),
            "completed_at": self.completed_at.isoformat(timespec="seconds"),
            "conflict_policy": self.conflict_policy.value,
            "moves": [move.to_dict() for move in self.moves],
            "skipped_count": self.skipped_count,
            "failed_count": self.failed_count,
            "undone_at": (
                self.undone_at.isoformat(timespec="seconds") if self.undone_at else None
            ),
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "HistoryBatch":
        raw_moves = data.get("moves", [])
        if not isinstance(raw_moves, list):
            raise ValueError("历史批次的 moves 字段必须是数组。")
        desktop_path = str(data.get("desktop_path") or "")
        if not desktop_path:
            raise ValueError("历史批次缺少桌面路径。")
        undone_at = data.get("undone_at")
        return cls(
            id=str(data.get("id") or uuid4().hex),
            desktop_path=Path(desktop_path),
            started_at=datetime.fromisoformat(str(data["started_at"])),
            completed_at=datetime.fromisoformat(str(data["completed_at"])),
            conflict_policy=ConflictPolicy(str(data["conflict_policy"])),
            moves=[HistoryMove.from_dict(move) for move in raw_moves],
            skipped_count=int(data.get("skipped_count", 0)),
            failed_count=int(data.get("failed_count", 0)),
            undone_at=datetime.fromisoformat(str(undone_at)) if undone_at else None,
        )


@dataclass(frozen=True, slots=True)
class UndoItemResult:
    """单个项目的撤销反馈。"""

    source: Path
    destination: Path
    restored_path: Path | None
    status: UndoStatus
    message: str


@dataclass(frozen=True, slots=True)
class UndoReport:
    """一次撤销尝试的汇总。"""

    batch_id: str
    results: tuple[UndoItemResult, ...]
    batch_complete: bool

    @property
    def restored_count(self) -> int:
        return sum(result.status is UndoStatus.RESTORED for result in self.results)

    @property
    def partial_count(self) -> int:
        return sum(result.status is UndoStatus.PARTIAL for result in self.results)

    @property
    def failed_count(self) -> int:
        return sum(result.status is UndoStatus.FAILED for result in self.results)


class HistoryRepository:
    """使用 JSON 原子化保存整理批次。"""

    CONFIG_VERSION = 1

    def __init__(self, config_path: str | Path | None = None) -> None:
        self.config_path = (
            Path(config_path)
            if config_path is not None
            else Path(__file__).resolve().parents[1] / "data" / "history.json"
        )

    def load(self) -> list[HistoryBatch]:
        if not self.config_path.exists():
            return []
        try:
            payload = json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise HistoryStorageError(f"无法读取整理历史：{self.config_path}") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("batches"), list):
            raise HistoryStorageError("整理历史配置格式不正确。")
        try:
            batches = [HistoryBatch.from_dict(item) for item in payload["batches"]]
            self._validate(batches)
            return batches
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise HistoryStorageError(f"整理历史包含无效数据：{exc}") from exc

    def save(self, batches: list[HistoryBatch]) -> None:
        self._validate(batches)
        payload = {
            "version": self.CONFIG_VERSION,
            "batches": [batch.to_dict() for batch in batches],
        }
        temporary_path = self.config_path.with_name(self.config_path.name + ".tmp")
        try:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            temporary_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            os.replace(temporary_path, self.config_path)
        except OSError as exc:
            raise HistoryStorageError(f"无法保存整理历史：{self.config_path}") from exc
        finally:
            if temporary_path.exists():
                try:
                    temporary_path.unlink()
                except OSError:
                    pass

    def record_execution(
        self,
        report: ExecutionReport,
        desktop_path: str | Path,
    ) -> HistoryBatch | None:
        """记录成功移动；没有成功项目时不创建空批次。"""
        moves: list[HistoryMove] = []
        for result in report.results:
            if result.status is not MoveStatus.MOVED or result.actual_destination is None:
                continue
            try:
                stat = result.actual_destination.stat()
                device_id = int(stat.st_dev)
                file_id = int(stat.st_ino)
            except OSError:
                device_id = 0
                file_id = 0
            moves.append(
                HistoryMove(
                    id=uuid4().hex,
                    source=result.source,
                    destination=result.actual_destination,
                    rule_name=result.rule_name,
                    is_directory=result.is_directory,
                    device_id=device_id,
                    file_id=file_id,
                    backup_path=result.backup_path,
                )
            )
        if not moves:
            return None
        batch = HistoryBatch(
            id=uuid4().hex,
            desktop_path=Path(desktop_path),
            started_at=report.started_at,
            completed_at=report.completed_at,
            conflict_policy=report.conflict_policy,
            moves=moves,
            skipped_count=report.skipped_count,
            failed_count=report.failed_count,
        )
        batches = self.load()
        batches.append(batch)
        self.save(batches)
        return batch

    @staticmethod
    def _validate(batches: list[HistoryBatch]) -> None:
        batch_ids: set[str] = set()
        move_ids: set[str] = set()
        for batch in batches:
            if not isinstance(batch, HistoryBatch) or not batch.id:
                raise HistoryStorageError("历史列表包含无效批次。")
            if batch.id in batch_ids:
                raise HistoryStorageError(f"历史批次 ID 重复：{batch.id}")
            batch_ids.add(batch.id)
            for move in batch.moves:
                if not move.id or move.id in move_ids:
                    raise HistoryStorageError("历史移动记录 ID 无效或重复。")
                move_ids.add(move.id)


class HistoryManager:
    """执行最近一次整理的安全撤销，并更新历史状态。"""

    def __init__(
        self,
        repository: HistoryRepository,
        *,
        backup_root: str | Path,
    ) -> None:
        self.repository = repository
        self.backup_root = self._resolve(Path(backup_root))
        self._protected_paths = tuple(
            self._resolve(path)
            for path in (
                Path(__file__).resolve().parents[1],
                Path(sys.executable),
                Path(sys.argv[0]),
            )
        )

    def latest_undoable(self, batches: list[HistoryBatch] | None = None) -> HistoryBatch | None:
        history = batches if batches is not None else self.repository.load()
        return next((batch for batch in reversed(history) if batch.undoable_count), None)

    def undo_latest(self) -> UndoReport:
        batches = self.repository.load()
        batch = self.latest_undoable(batches)
        if batch is None:
            raise NoUndoAvailableError("没有可撤销的整理记录。")

        results: list[UndoItemResult] = []
        for move in reversed(batch.moves):
            if move.is_complete:
                continue
            results.append(self._undo_move(batch, move))

        if batch.is_undone:
            batch.undone_at = datetime.now()
        self.repository.save(batches)
        return UndoReport(
            batch_id=batch.id,
            results=tuple(results),
            batch_complete=batch.is_undone,
        )

    def _undo_move(self, batch: HistoryBatch, move: HistoryMove) -> UndoItemResult:
        messages: list[str] = []
        if move.restored_path is None:
            validation_error = self._validate_move_back(batch, move)
            if validation_error:
                return self._undo_result(move, UndoStatus.FAILED, validation_error)
            try:
                restore_path = find_available_destination(
                    move.source,
                    move.is_directory,
                )
            except RuntimeError as exc:
                return self._undo_result(move, UndoStatus.FAILED, str(exc))
            try:
                shutil.move(str(move.destination), str(restore_path))
            except (OSError, shutil.Error) as exc:
                return self._undo_result(move, UndoStatus.FAILED, f"恢复到桌面失败：{exc}")
            move.restored_path = restore_path
            if restore_path == move.source:
                messages.append("已恢复到原桌面位置")
            else:
                messages.append(f"原位置存在同名项目，已恢复为 {restore_path.name}")

        if move.backup_path is not None and not move.backup_restored:
            backup_error = self._restore_overwrite_backup(move)
            if backup_error:
                messages.append(backup_error)
                return self._undo_result(
                    move,
                    UndoStatus.PARTIAL,
                    "；".join(messages),
                )
            messages.append("原同名目标已从备份恢复")

        return self._undo_result(move, UndoStatus.RESTORED, "；".join(messages))

    def _validate_move_back(self, batch: HistoryBatch, move: HistoryMove) -> str | None:
        if not batch.desktop_path.is_dir():
            return "原桌面目录不存在或不可访问。"
        if not self._same_path(move.source.parent, batch.desktop_path):
            return "历史源路径不在记录的桌面第一层，已拒绝撤销。"
        if move.source.suffix.casefold() == ".lnk":
            return "快捷方式不允许参与撤销。"
        if not move.destination.exists():
            return "移动后的项目已不存在，无法撤销。"
        if move.destination.is_dir() != move.is_directory:
            return "移动后的路径已被不同类型的项目替换，已拒绝撤销。"
        if move.file_id:
            try:
                current_stat = move.destination.stat()
            except OSError as exc:
                return f"无法验证移动后项目：{exc}"
            if (
                int(current_stat.st_ino) != move.file_id
                or (move.device_id and int(current_stat.st_dev) != move.device_id)
            ):
                return "移动后的路径已被其他项目替换，已拒绝撤销。"
        if self._is_protected(move.destination):
            return "移动后的项目位于应用保护路径，已拒绝撤销。"
        return None

    def _restore_overwrite_backup(self, move: HistoryMove) -> str | None:
        backup_path = move.backup_path
        if backup_path is None:
            return None
        resolved_backup = self._resolve(backup_path)
        if not self._is_relative_to(resolved_backup, self.backup_root):
            return "备份路径不在 Desktop Organizer 备份目录内，已拒绝恢复。"
        if not backup_path.exists():
            return "覆盖备份已不存在，无法恢复原同名目标。"
        if move.destination.exists():
            return "原目标位置再次出现项目，为避免覆盖，暂未恢复备份。"
        if not move.destination.parent.is_dir():
            return "原目标文件夹已不存在，暂未恢复备份。"
        try:
            shutil.move(str(backup_path), str(move.destination))
        except (OSError, shutil.Error) as exc:
            return f"恢复覆盖备份失败：{exc}"
        move.backup_restored = True
        return None

    def _is_protected(self, path: Path) -> bool:
        resolved = self._resolve(path)
        return any(
            resolved == protected or self._is_relative_to(protected, resolved)
            for protected in self._protected_paths
        )

    @staticmethod
    def _resolve(path: Path) -> Path:
        try:
            return path.resolve(strict=False)
        except OSError:
            return path.absolute()

    @classmethod
    def _same_path(cls, first: Path, second: Path) -> bool:
        return os.path.normcase(str(cls._resolve(first))) == os.path.normcase(
            str(cls._resolve(second))
        )

    @classmethod
    def _is_relative_to(cls, path: Path, parent: Path) -> bool:
        try:
            cls._resolve(path).relative_to(cls._resolve(parent))
            return True
        except ValueError:
            return False

    @staticmethod
    def _undo_result(
        move: HistoryMove,
        status: UndoStatus,
        message: str,
    ) -> UndoItemResult:
        return UndoItemResult(
            source=move.source,
            destination=move.destination,
            restored_path=move.restored_path,
            status=status,
            message=message,
        )
