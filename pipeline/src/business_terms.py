"""Shared digital-support vocabulary; independent of workflow/gap/approval state."""
DIGITAL_STATUSES = {'有','部分','无','待确认','不纳入本次梳理范畴'}
DIGITAL_ALIASES = {'部分数字化':'部分','数据支撑层面部分数字化':'待确认','资料不足，无法判断':'待确认'}


def normalize_digital(value):
    value=DIGITAL_ALIASES.get(value,value)
    if value not in DIGITAL_STATUSES:
        raise ValueError('无法归一化数字化状态：'+str(value))
    return value
