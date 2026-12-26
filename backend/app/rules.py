"""提取和审批使用相同的数量边界。"""


def needs_reason(original: int, final: int) -> bool:
    # 已取消的行走单独的禁用规则，不参与倍数计算。
    return original > 0 and final >= 2 * original
