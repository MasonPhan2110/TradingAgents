"""What a pass of ``collect.run`` got of the day's other data, in words for the CLI and the Telegram bot."""

from tradingagents import collect

_LABELS = {"flow_15m": "Cung cầu 15 phút", "day_summary": "Khối ngoại và room", "put_through": "Thỏa thuận",
           "flow_ratio_1d": "Tỷ lệ một tháng"}
_WHY = {"empty": "không có dữ liệu", "undated": "không xác định được ngày", "mismatch": "lệch ngày hoặc khối lượng"}
_STORED = ("ok", "partial", "already")


def new_data(result: collect.Result, names: bool = False) -> list[str]:
    """One text per new kind of the pass: the listings (floors, for put-through) stored and not stored,
    and why. ``names`` lists them, otherwise each reason gets its count."""
    def told(items: list[str]) -> str:
        return ", ".join(items) if names else str(len(items))

    texts = []
    for kind in collect.NEW_KINDS:
        got = result.new_statuses.get(kind)
        if not got:
            continue
        unit = "sàn" if kind == "put_through" else "mã"
        stored = f"đã lưu {sum(len(got.get(s, [])) for s in _STORED)} {unit}"
        if got.get("partial"):
            stored += f" (thiếu vài nhóm: {told(got['partial'])})"
        missed = {status: items for status, items in got.items() if status not in _STORED}
        lost = f"chưa lưu {sum(map(len, missed.values()))} {unit}"
        if missed:
            why = ("; " if names else ", ").join(f"{_WHY.get(s, s)}: {told(items)}" for s, items in missed.items())
            lost += f" ({why})"
        texts.append(f"{_LABELS[kind]}: {stored}{'; ' if names else ', '}{lost}")
    return texts
