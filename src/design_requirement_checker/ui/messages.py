"""Chinese recovery guidance for stable domain tokens. No parsing of exception strings."""

from __future__ import annotations

# Keep the preview short. The detail dialog includes the action and exact token.
_WARNING_TITLES = {
    "header-content-not-checked": "页眉未核查",
    "footer-content-not-checked": "页脚未核查",
    "textbox-content-excluded": "文本框内容未核查",
    "drawing-content-excluded": "绘图内容未核查",
    "content-control-content-excluded": "内容控件未核查",
    "alternate-content-excluded": "文档中的替代内容未完整核查",
    "alt-chunk-content-excluded": "外部导入的内容未核查",
    "content-part-excluded": "引用的文档部件未核查",
    "custom-xml-content-excluded": "自定义 XML 内容未核查",
    "embedded-object-excluded": "嵌入对象未核查",
    "field-code-content-excluded": "域代码未核查",
    "footnote-or-endnote-content-excluded": "脚注或尾注未核查",
    "generated-text-excluded": "自动生成的文字未核查",
    "math-content-excluded": "公式内容未核查",
    "nested-hyperlink-content-excluded": "嵌套超链接内容未核查",
    "ruby-content-excluded": "注音内容未核查",
    "smart-tag-content-excluded": "智能标记内容未核查",
    "subdocument-content-excluded": "子文档未核查",
    "symbol-excluded": "特殊符号未核查",
    "tracked-revisions-unsupported": "修订内容未完整核查",
    "ambiguous-style-definition": "样式定义存在歧义",
    "ambiguous-alternate-grid": "表格的替代布局不一致",
    "ambiguous-merged-cell": "无法确认合并单元格的范围",
    "invalid-table-grid": "无法确认表格的行列结构",
    "merged-cell-continuation-content-excluded": "合并单元格中的部分内容未核查",
}


def warning_title(code: str) -> str:
    return _WARNING_TITLES.get(code, "未识别的检查范围限制")


def warning_detail(code: str) -> str:
    match code:
        case "header-content-not-checked":
            action = "请在 Word 中逐节核对首页、奇数页和偶数页的页眉。"
        case "footer-content-not-checked":
            action = "请在 Word 中逐节核对首页、奇数页和偶数页的页脚。"
        case "tracked-revisions-unsupported":
            action = "请在 Word 中查看所有修订，确认哪些要求仍然有效。"
        case "ambiguous-style-definition":
            action = "请对照原文确认删除线及对应要求是否有效。"
        case (
            "ambiguous-alternate-grid"
            | "ambiguous-merged-cell"
            | "invalid-table-grid"
            | "merged-cell-continuation-content-excluded"
        ):
            action = "请逐行核对原文中的表格、合并范围和描述归属。"
        case _:
            action = "请核对原文，确认是否遗漏相关要求。"
    return f"{warning_title(code)}。{action}\n技术代码　{code}"


_IMPORT_GUIDANCE = {
    "file-access-error": "无法访问文件。请检查文件位置和读取权限，然后重新选择文件。",
    "invalid-or-unreadable-document": (
        "文件可能已损坏、受密码保护或格式有误。"
        "请在 Word 中打开并另存为有效的 DOCX，或向文件提供者索取可读取的副本。"
    ),
    "unexpected-parser-error": (
        "解析文档时发生意外错误。请重新选择文件，若仍失败，请向维护人员提供错误代码。"
    ),
    "import-error": "导入时发生意外错误。请重新选择文件，若仍失败，请联系维护人员。",
}


def import_failure_text(reason: str, detail: str) -> str:
    action = _IMPORT_GUIDANCE.get(
        reason, "无法识别失败原因。请重新选择有效的 DOCX，若仍失败，请联系维护人员。"
    )
    return f"无法读取所选文件\n\n{action}\n\n技术详情\n{reason}\n{detail}"


def verification_failure_text(detail: str) -> str:
    return (
        "本次核查未完成，未生成结果。\n\n"
        "请核对当前市场和检查项后，点击「开始核查」重试。若仍失败，请联系维护人员。"
        f"\n\n技术详情\n{detail}"
    )
