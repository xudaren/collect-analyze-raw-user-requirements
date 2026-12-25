#!/usr/bin/env python3
"""Validate Issue Intake records under a collection root.

The collection root directly contains {年份}年/ directories. It defaults to
<current working directory>/收集分析原始用户需求; pass a path to validate a
custom root. Records must contain the two-part structure: 总结真实的需求
and 原始需求沟通时间轴信息线, with non-empty subsections and at least one
timeline entry. Records with the old 问题描述/时间轴 structure produce a
migration warning.

Usage: python validate_issues.py [收件根目录]

Exit codes: 0 通过（可能有警告）; 1 有错误; 2 用法错误.
"""

import datetime
import re
import sys
from pathlib import Path

STATUS_VALUES = ("待处理", "已关联", "已关闭")
TYPE_VALUES = ("需求", "Bug", "其他")
REQUIRED_FIELDS = (
    "问题记录",
    "编号",
    "状态",
    "类型",
    "提出日期",
    "提出人",
    "提出方",
    "涉及系统",
)
REQUIRED_SECTIONS = (
    "## 一、总结真实的需求",
    "## 二、原始需求沟通时间轴信息线",
)
REQUIRED_SUBSECTIONS = (
    "### 目标用户",
    "### 使用场景",
    "### 想要解决的问题",
    "### 需求层次",
    "### 附件",
)
OLD_SECTIONS = ("## 问题描述", "## 时间轴")
ID_RE = re.compile(r"^ISS-(\d{8})-(\d{3})$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DIR_RE = re.compile(r"^(\d{8})")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
DESCRIPTION_MIN = 10
DESCRIPTION_MAX = 50


def section_content(text, heading):
    """Return non-empty body lines under heading, or None if heading is absent."""
    level = len(heading) - len(heading.lstrip("#"))
    title = heading[level:].strip()
    capturing = False
    found = False
    content = []
    for line in text.splitlines():
        stripped = line.strip()
        match = HEADING_RE.match(stripped)
        if match:
            if capturing and len(match.group(1)) <= level:
                break
            if (
                not capturing
                and len(match.group(1)) == level
                and match.group(2).strip() == title
            ):
                capturing = True
                found = True
            continue
        if capturing and stripped:
            content.append(stripped)
    return content if found else None


def timeline_content(text):
    """Return body lines under 原始需求沟通时间轴信息线 before its first subheading."""
    capturing = False
    content = []
    for line in text.splitlines():
        stripped = line.strip()
        match = HEADING_RE.match(stripped)
        if match:
            level = len(match.group(1))
            if capturing:
                if level <= 3:
                    break
                continue
            if level == 2 and match.group(2).strip().endswith(
                "原始需求沟通时间轴信息线"
            ):
                capturing = True
            continue
        if capturing and stripped:
            content.append(stripped)
    return content


def parse_frontmatter(text):
    if not text.startswith("---"):
        return None
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    fields = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return fields
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        fields[key.strip()] = value
    return None


def validate(root):
    issues_root = root
    records = []
    errors = []
    warnings = []
    ids = {}

    if not issues_root.is_dir():
        return records, [f"缺少目录：{issues_root}"], warnings

    if not any(
        child.is_dir() and child.name.endswith("年")
        for child in issues_root.iterdir()
    ):
        default_child = issues_root / "收集分析原始用户需求"
        if default_child.is_dir():
            warnings.append(
                f"{issues_root}: 根目录下存在 {default_child.name}/；"
                "若校验默认收件目录，请传入该子目录"
            )

    for path in sorted(issues_root.rglob("*.md")):
        rel = path.relative_to(root)
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            warnings.append(f"{rel}: 不是 UTF-8 文本，已跳过")
            continue

        fields = parse_frontmatter(text)
        is_record = bool(fields) and fields.get("问题记录", "").strip().lower() == "true"
        if not is_record:
            if path.stem == path.parent.name:
                if fields and "问题记录" in fields:
                    warnings.append(
                        f"{rel}: 问题记录 属性为 {fields['问题记录']!r}，"
                        "不是 true，不会进入 Base"
                    )
                else:
                    warnings.append(
                        f"{rel}: 同名记录缺少 问题记录: true，不会进入 Base"
                    )
            continue

        records.append(path)
        prefix = f"{rel}: "
        for field in REQUIRED_FIELDS:
            if field not in fields:
                errors.append(prefix + f"缺少属性 {field}")

        issue_dir = path.parent
        year_dir = issue_dir.parent

        if path.stem != issue_dir.name:
            errors.append(prefix + "文件名与问题目录名不一致")
        if year_dir.parent != issues_root:
            errors.append(prefix + "位置不符合收件根目录下的 {年份}年/{问题目录}/ 结构")

        dir_match = DIR_RE.match(issue_dir.name)
        if not dir_match:
            errors.append(prefix + "问题目录名不是 YYYYMMDD 开头")
        else:
            description = issue_dir.name[8:].strip()
            if not DESCRIPTION_MIN <= len(description) <= DESCRIPTION_MAX:
                warnings.append(
                    prefix
                    + f"问题描述长度 {len(description)} 字，"
                    f"不在 {DESCRIPTION_MIN}～{DESCRIPTION_MAX} 字规则范围内"
                )

        issue_id = fields.get("编号", "")
        id_match = ID_RE.match(issue_id)
        if not id_match:
            errors.append(prefix + f"编号格式非法：{issue_id!r}，应为 ISS-YYYYMMDD-NNN")
        else:
            if dir_match and id_match.group(1) != dir_match.group(1):
                errors.append(prefix + "编号日期与问题目录日期不一致")
            if issue_id in ids:
                errors.append(prefix + f"编号重复：{issue_id}（另见 {ids[issue_id]}）")
            else:
                ids[issue_id] = rel
            if year_dir.name != f"{id_match.group(1)[:4]}年":
                errors.append(prefix + "年份目录与编号日期不一致")

        status = fields.get("状态", "")
        if status not in STATUS_VALUES:
            errors.append(prefix + f"状态非法：{status!r}，允许 {' / '.join(STATUS_VALUES)}")
        issue_type = fields.get("类型", "")
        if issue_type not in TYPE_VALUES:
            errors.append(prefix + f"类型非法：{issue_type!r}，允许 {' / '.join(TYPE_VALUES)}")

        date_value = fields.get("提出日期", "")
        if not DATE_RE.match(date_value):
            errors.append(prefix + f"提出日期格式非法：{date_value!r}，应为 YYYY-MM-DD")
        else:
            try:
                datetime.date.fromisoformat(date_value)
            except ValueError:
                errors.append(prefix + f"提出日期不存在：{date_value!r}")
            else:
                compact = date_value.replace("-", "")
                if dir_match and compact != dir_match.group(1):
                    errors.append(prefix + "提出日期与问题目录日期不一致")

        for field in ("提出人", "提出方", "涉及系统"):
            if not fields.get(field, "").strip():
                errors.append(prefix + f"属性 {field} 为空")

        has_new_structure = all(
            section in text for section in REQUIRED_SECTIONS
        )
        has_old_structure = all(section in text for section in OLD_SECTIONS)
        if has_old_structure and not has_new_structure:
            warnings.append(
                prefix + "旧结构记录：建议在下一次更新时迁移为两部分结构"
            )
        else:
            for section in REQUIRED_SECTIONS + REQUIRED_SUBSECTIONS:
                if section not in text:
                    errors.append(prefix + f"缺少章节 {section}")
                    continue
                if not section_content(text, section):
                    errors.append(prefix + f"章节为空：{section}")
            if has_new_structure and not timeline_content(text):
                errors.append(prefix + "第二部分缺少时间线条目")

    return records, errors, warnings


def main():
    if len(sys.argv) > 2:
        print("用法: python validate_issues.py [收件根目录]", file=sys.stderr)
        return 2
    root = (
        Path(sys.argv[1]).resolve()
        if len(sys.argv) == 2
        else (Path.cwd() / "收集分析原始用户需求").resolve()
    )
    records, errors, warnings = validate(root)

    print(f"收件根目录：{root}")
    print(f"检查收件记录：{len(records)} 条")
    for path in records:
        print(f"  - {path.relative_to(root)}")

    if warnings:
        print("\n警告：")
        for warning in warnings:
            print(f"  - {warning}")

    if errors:
        print("\n错误：")
        for error in errors:
            print(f"  - {error}")
        print(f"\n失败：{len(errors)} 个错误")
        return 1

    print("\n通过：未发现错误")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())