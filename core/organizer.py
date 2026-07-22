"""整理预览、冲突处理与安全文件移动。"""

from __future__ import annotations

import os
import shutil
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from uuid import uuid4

from core.rules import OrganizingRule
from core.scanner import ScanResult


class ConflictPolicy(str, Enum):
    """目标位置存在同名项目时的处理方式。"""

    AUTO_RENAME = "auto_rename"
    OVERWRITE = "overwrite"
    SKIP = "skip"

    @property
    def label(self) -> str:
        return {
            ConflictPolicy.AUTO_RENAME: "自动重命名（推荐）",
            ConflictPolicy.OVERWRITE: "覆盖（保留备份）",
            ConflictPolicy.SKIP: "跳过",
        }[self]


class PlanStatus(str, Enum):
    """预览项目在执行前的可用状态。"""

    READY = "ready"
    TARGET_MISSING = "target_missing"
    SAME_LOCATION = "same_location"
    TARGET_INSIDE_SOURCE = "target_inside_source"


class MoveStatus(str, Enum):
    """单个移动项目的最终执行状态。"""

    MOVED = "moved"
    SKIPPED = "skipped"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class MovePlan:
    """一个桌面项目的移动预览。"""

    source: Path
    target_directory: Path
    desired_destination: Path
    rule_id: str
    rule_name: str
    is_directory: bool
    status: PlanStatus
    conflict_at_preview: bool

    def can_execute(self, policy: ConflictPolicy) -> bool:
        if self.status is not PlanStatus.READY:
            return False
        return not (self.conflict_at_preview and policy is ConflictPolicy.SKIP)

    def operation_text(self, policy: ConflictPolicy) -> str:
        """返回预览表中的操作说明。"""
        if self.status is PlanStatus.TARGET_MISSING:
            return "不可执行：目标文件夹不存在"
        if self.status is PlanStatus.SAME_LOCATION:
            return "跳过：已在目标位置"
        if self.status is PlanStatus.TARGET_INSIDE_SOURCE:
            return "不可执行：目标位于源文件夹内部"
        if not self.conflict_at_preview:
            return "移动"
        return {
            ConflictPolicy.AUTO_RENAME: "自动重命名后移动",
            ConflictPolicy.OVERWRITE: "覆盖（旧项目保留备份）",
            ConflictPolicy.SKIP: "跳过：存在同名项目",
        }[policy]


@dataclass(frozen=True, slots=True)
class OrganizationPreview:
    """一次整理前的完整预览。"""

    desktop_path: Path
    plans: tuple[MovePlan, ...]
    unmatched_count: int
    protected_target_count: int

    def executable_count(self, policy: ConflictPolicy) -> int:
        return sum(plan.can_execute(policy) for plan in self.plans)

    @property
    def invalid_count(self) -> int:
        return sum(plan.status is not PlanStatus.READY for plan in self.plans)

    @property
    def conflict_count(self) -> int:
        return sum(
            plan.status is PlanStatus.READY and plan.conflict_at_preview
            for plan in self.plans
        )


@dataclass(frozen=True, slots=True)
class MoveResult:
    """单个移动计划的执行结果。"""

    source: Path
    requested_destination: Path
    actual_destination: Path | None
    rule_name: str
    is_directory: bool
    status: MoveStatus
    message: str
    backup_path: Path | None = None


@dataclass(frozen=True, slots=True)
class ExecutionReport:
    """一次整理的执行汇总；第五阶段会将其写入历史记录。"""

    started_at: datetime
    completed_at: datetime
    conflict_policy: ConflictPolicy
    results: tuple[MoveResult, ...]
    cancelled: bool = False
    unprocessed_count: int = 0

    @property
    def moved_count(self) -> int:
        return sum(result.status is MoveStatus.MOVED for result in self.results)

    @property
    def skipped_count(self) -> int:
        return sum(result.status is MoveStatus.SKIPPED for result in self.results)

    @property
    def failed_count(self) -> int:
        return sum(result.status is MoveStatus.FAILED for result in self.results)


ProgressCallback = Callable[[int, int, Path], None]
CancelCallback = Callable[[], bool]


def find_available_destination(
    desired: Path,
    is_directory: bool,
    reserved: Iterable[Path] = (),
) -> Path:
    """按 name(1).ext 规则寻找未占用的目标路径。"""
    reserved_paths = {Path(path) for path in reserved}
    if not desired.exists() and desired not in reserved_paths:
        return desired

    suffix = "" if is_directory else desired.suffix
    stem = desired.name if is_directory else desired.stem
    for index in range(1, 100_000):
        candidate = desired.with_name(f"{stem}({index}){suffix}")
        if not candidate.exists() and candidate not in reserved_paths:
            return candidate
    raise RuntimeError(f"无法为同名项目生成可用名称：{desired.name}")


class FileOrganizer:
    """根据规则生成预览，并在二次确认后执行安全移动。"""

    def __init__(
        self,
        *,
        protected_paths: Iterable[str | Path] = (),
        backup_root: str | Path | None = None,
    ) -> None:
        default_protected = {
            Path(__file__).resolve().parents[1],
            Path(sys.executable),
            Path(sys.argv[0]),
        }
        default_protected.update(Path(path) for path in protected_paths)
        self._protected_paths = tuple(self._resolve(path) for path in default_protected)

        if backup_root is None:
            local_data = os.environ.get("LOCALAPPDATA")
            base = Path(local_data) if local_data else Path.home() / ".desktop_organizer"
            backup_root = base / "DesktopOrganizer" / "overwrite_backups"
        self.backup_root = Path(backup_root).expanduser()

    def build_preview(
        self,
        scan_result: ScanResult,
        rules: Sequence[OrganizingRule],
    ) -> OrganizationPreview:
        """为每个命中第一条启用规则的桌面项目生成移动计划。"""
        enabled_rules = [rule for rule in rules if rule.enabled]
        protected_targets = {
            self._resolve(Path(rule.target).expanduser()) for rule in enabled_rules
        }
        plans: list[MovePlan] = []
        unmatched_count = 0
        protected_target_count = 0

        for item in scan_result.items:
            source = Path(item.path)
            if self._resolve(source) in protected_targets:
                protected_target_count += 1
                continue

            matched_rule = next(
                (rule for rule in enabled_rules if rule.matches(item)),
                None,
            )
            if matched_rule is None:
                unmatched_count += 1
                continue

            target_directory = Path(matched_rule.target).expanduser()
            desired_destination = target_directory / source.name
            status = self._plan_status(source, target_directory, item.is_directory)
            plans.append(
                MovePlan(
                    source=source,
                    target_directory=target_directory,
                    desired_destination=desired_destination,
                    rule_id=matched_rule.id,
                    rule_name=matched_rule.name,
                    is_directory=item.is_directory,
                    status=status,
                    conflict_at_preview=(
                        status is PlanStatus.READY and desired_destination.exists()
                    ),
                )
            )

        return OrganizationPreview(
            desktop_path=scan_result.desktop_path,
            plans=tuple(plans),
            unmatched_count=unmatched_count,
            protected_target_count=protected_target_count,
        )

    def execute(
        self,
        preview: OrganizationPreview,
        policy: ConflictPolicy,
        *,
        progress_callback: ProgressCallback | None = None,
        cancel_callback: CancelCallback | None = None,
    ) -> ExecutionReport:
        """执行已确认的预览，并对每个项目再次进行安全校验。"""
        started_at = datetime.now()
        results: list[MoveResult] = []
        reserved_destinations: set[Path] = set()
        cancelled = False

        for index, plan in enumerate(preview.plans):
            if cancel_callback and cancel_callback():
                cancelled = True
                break
            if progress_callback:
                progress_callback(index, len(preview.plans), plan.source)
            result = self._execute_plan(
                preview.desktop_path,
                plan,
                policy,
                reserved_destinations,
            )
            results.append(result)
            if result.actual_destination is not None:
                reserved_destinations.add(result.actual_destination)

        if progress_callback:
            progress_callback(len(results), len(preview.plans), Path())
        return ExecutionReport(
            started_at=started_at,
            completed_at=datetime.now(),
            conflict_policy=policy,
            results=tuple(results),
            cancelled=cancelled,
            unprocessed_count=len(preview.plans) - len(results),
        )

    def _execute_plan(
        self,
        desktop_path: Path,
        plan: MovePlan,
        policy: ConflictPolicy,
        reserved_destinations: set[Path],
    ) -> MoveResult:
        if plan.status is not PlanStatus.READY:
            return self._result(
                plan,
                MoveStatus.SKIPPED,
                plan.operation_text(policy),
            )

        source = plan.source
        target_directory = plan.target_directory
        if source.suffix.casefold() == ".lnk":
            return self._result(plan, MoveStatus.SKIPPED, "安全跳过快捷方式。")
        if not source.exists():
            return self._result(plan, MoveStatus.FAILED, "源项目已不存在。")
        if not self._is_immediate_desktop_child(source, desktop_path):
            return self._result(plan, MoveStatus.FAILED, "源项目不在桌面第一层，已拒绝移动。")
        if self._is_protected(source):
            return self._result(plan, MoveStatus.SKIPPED, "源项目属于应用保护路径。")
        if not target_directory.is_dir():
            return self._result(plan, MoveStatus.FAILED, "目标文件夹不存在或不可访问。")
        if self._same_path(source.parent, target_directory):
            return self._result(plan, MoveStatus.SKIPPED, "源项目已经位于目标文件夹。")
        if plan.is_directory and self._is_relative_to(target_directory, source):
            return self._result(plan, MoveStatus.FAILED, "不能把文件夹移动到其自身内部。")

        desired = target_directory / source.name
        destination = desired
        backup_path: Path | None = None
        conflict = destination.exists() or destination in reserved_destinations

        if conflict and policy is ConflictPolicy.SKIP:
            return self._result(plan, MoveStatus.SKIPPED, "目标位置存在同名项目。")
        if conflict and policy is ConflictPolicy.AUTO_RENAME:
            try:
                destination = find_available_destination(
                    desired,
                    plan.is_directory,
                    reserved_destinations,
                )
            except RuntimeError as exc:
                return self._result(plan, MoveStatus.FAILED, str(exc))
        elif conflict and policy is ConflictPolicy.OVERWRITE:
            if destination in reserved_destinations and not destination.exists():
                return self._result(plan, MoveStatus.FAILED, "同一批任务占用了目标路径。")
            if source.is_dir() != destination.is_dir():
                return self._result(
                    plan,
                    MoveStatus.FAILED,
                    "源项目和同名目标的类型不同，拒绝覆盖。",
                )
            try:
                backup_path = self._backup_existing(destination)
            except OSError as exc:
                return self._result(plan, MoveStatus.FAILED, f"无法备份同名目标：{exc}")

        try:
            shutil.move(str(source), str(destination))
        except (OSError, shutil.Error) as exc:
            restore_note = ""
            if backup_path is not None and not destination.exists():
                try:
                    shutil.move(str(backup_path), str(destination))
                    backup_path = None
                    restore_note = "；原同名项目已恢复"
                except (OSError, shutil.Error):
                    restore_note = f"；原同名项目保留在备份位置 {backup_path}"
            return self._result(
                plan,
                MoveStatus.FAILED,
                f"移动失败：{exc}{restore_note}",
                backup_path=backup_path,
            )

        message = "移动成功。"
        if backup_path is not None:
            message = f"移动成功；原同名项目已备份到 {backup_path}。"
        return self._result(
            plan,
            MoveStatus.MOVED,
            message,
            actual_destination=destination,
            backup_path=backup_path,
        )

    def _backup_existing(self, destination: Path) -> Path:
        day_directory = self.backup_root / datetime.now().strftime("%Y-%m-%d")
        day_directory.mkdir(parents=True, exist_ok=True)
        backup_path = day_directory / f"{uuid4().hex}_{destination.name}"
        shutil.move(str(destination), str(backup_path))
        return backup_path

    def _plan_status(
        self,
        source: Path,
        target_directory: Path,
        is_directory: bool,
    ) -> PlanStatus:
        if not target_directory.is_dir():
            return PlanStatus.TARGET_MISSING
        if self._same_path(source.parent, target_directory):
            return PlanStatus.SAME_LOCATION
        if is_directory and self._is_relative_to(target_directory, source):
            return PlanStatus.TARGET_INSIDE_SOURCE
        return PlanStatus.READY

    def _is_protected(self, source: Path) -> bool:
        resolved_source = self._resolve(source)
        for protected in self._protected_paths:
            if resolved_source == protected or self._is_relative_to(protected, resolved_source):
                return True
        return False

    @classmethod
    def _is_immediate_desktop_child(cls, source: Path, desktop_path: Path) -> bool:
        return cls._same_path(source.parent, desktop_path)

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
    def _result(
        plan: MovePlan,
        status: MoveStatus,
        message: str,
        *,
        actual_destination: Path | None = None,
        backup_path: Path | None = None,
    ) -> MoveResult:
        return MoveResult(
            source=plan.source,
            requested_destination=plan.desired_destination,
            actual_destination=actual_destination,
            rule_name=plan.rule_name,
            is_directory=plan.is_directory,
            status=status,
            message=message,
            backup_path=backup_path,
        )
