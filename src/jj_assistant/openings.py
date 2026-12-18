from __future__ import annotations

from dataclasses import dataclass

AUTO_OPENING = "auto"


@dataclass(frozen=True, slots=True)
class Opening:
    key: str
    name: str
    side: str
    uci: str
    description: str


# 起手式只用于我方第一步。走完第一步后由 Pikafish 接管。
OPENINGS: tuple[Opening, ...] = (
    Opening("center_cannon", "中炮", "red", "h2e2", "炮二平五，直攻中路，最主流。"),
    Opening("flying_elephant", "飞相局", "red", "g0e2", "相三进五，先固己阵，稳中求进。"),
    Opening("immortal_guide", "仙人指路", "red", "c3c4", "兵七进一，先通马路，试探黑方应手。"),
    Opening("desperate_cannon", "敢死炮", "red", "h2h9", "炮二进七，深入敌阵的冷门开局。"),
    Opening("royal_expedition", "御驾亲征", "red", "e0e1", "帅五进一，趣味开局。"),
    Opening("river_patrol_cannon", "巡河炮", "red", "h2h4", "炮二进二，炮守巡河，伺机而动。"),
    Opening("palace_crossing_cannon", "过宫炮", "red", "h2d2", "炮二平六，炮过宫，侧重侧翼。"),
    Opening("advisor_corner_cannon", "士角炮", "red", "h2f2", "炮二平四，占士角，稳健。"),
    Opening("horse_opening", "起马局", "red", "h0g2", "马二进三，先出马。"),
    Opening("advisor_opening", "上仕局", "red", "f0e1", "仕四进五，先补仕。"),
    Opening("edge_pawn", "边兵局", "red", "i3i4", "兵一进一，边路试探。"),
    Opening("screen_horses", "屏风马", "black", "b9c7", "马2进3，屏风马防守，稳健。"),
    Opening("same_direction_cannon", "顺炮", "black", "b7e7", "顺炮对攻，针锋相对。"),
    Opening("opposite_cannon", "列炮", "black", "h7e7", "列炮对攻，形成不对称局面。"),
)

BY_KEY = {opening.key: opening for opening in OPENINGS}
BY_NAME = {opening.name: opening for opening in OPENINGS}


def openings_for_side(side: str | None) -> list[Opening]:
    if side not in {"red", "black"}:
        side = "red"
    return [opening for opening in OPENINGS if opening.side == side]


def opening_names_for_side(side: str | None) -> list[str]:
    return ["自动"] + [opening.name for opening in openings_for_side(side)]


def get_opening(key: str) -> Opening | None:
    return BY_KEY.get(key)
