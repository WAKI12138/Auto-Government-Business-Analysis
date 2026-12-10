"""Format and validate Stage 2 system-to-module associations.

Legacy approved artifacts without module fields remain readable; missing module
information is never presented as a verified digital implementation.
"""


def system_label(system):
    name = system.get("name", "")
    number = system.get("number")
    return name if not number else f"{name}（{number}）"


def module_label(system):
    return f"{system_label(system)}—{system.get('module') or '模块待确认'}"


def module_text(assessment):
    systems = assessment.get("systems", [])
    if not systems:
        return "待确认" if assessment.get("digital_status") in ("有", "部分", "待确认") else ""
    return "；".join(module_label(system) for system in systems)


def module_errors(assessment, index):
    errors = []
    references = {ref.get("evidence_id"): ref for ref in assessment.get("evidence_refs", [])}
    for system in assessment.get("systems", []):
        label = system_label(system)
        module = system.get("module")
        source = system.get("module_source")
        ids = system.get("module_evidence_ids", [])
        if not isinstance(ids, list):
            errors.append(f"第 {index} 项 {label} 模块证据 ID 必须为列表")
            continue
        if module is None or module == "":
            if source not in (None, "unconfirmed") or ids:
                errors.append(f"第 {index} 项 {label} 模块未确认但标注了来源或证据")
            continue
        if not isinstance(module, str) or not module.strip() or module.strip() == "待确认":
            errors.append(f"第 {index} 项 {label} 模块名称无效")
        if source not in ("document", "human"):
            errors.append(f"第 {index} 项 {label} 已填写模块但缺少来源")
        if source == "document":
            if not ids or any(
                not isinstance(ref_id, str) or ref_id not in references
                or references[ref_id].get("strength") != "direct"
                or "systems" not in references[ref_id].get("supports", [])
                for ref_id in ids
            ):
                errors.append(f"第 {index} 项 {label} 模块缺少支持系统归属的直接证据 ID")
        elif ids:
            errors.append(f"第 {index} 项 {label} 人工确认模块不应冒用文档证据 ID")
        if source == "human" and not any(
            isinstance(note, str) and module in note and system.get("name", "") in note
            for note in assessment.get("human_additions", [])
        ):
            errors.append(f"第 {index} 项 {label} 人工确认模块缺少系统和模块对应说明")
    return errors
