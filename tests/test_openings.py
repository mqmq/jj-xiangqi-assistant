from jj_assistant.board import XiangqiBoard
from jj_assistant.openings import (
    BY_KEY,
    OPENINGS,
    opening_names_for_side,
    openings_for_side,
)
from jj_assistant.protocol import parse_uci_move
from jj_assistant.rules import legal_moves


def test_red_openings_are_legal_first_moves():
    board = XiangqiBoard.initial()
    legal = {move for move in legal_moves(board)}
    for opening in openings_for_side("red"):
        move = parse_uci_move(opening.uci)
        assert move is not None, opening.name
        assert move in legal, f"{opening.name} {opening.uci} 不是红方第一步合法着法"


def test_black_openings_are_legal_after_red_first_move():
    board = XiangqiBoard.initial()
    red_move = parse_uci_move(BY_KEY["center_cannon"].uci)
    assert red_move is not None
    board.apply(red_move)
    legal = {move for move in legal_moves(board)}
    for opening in openings_for_side("black"):
        move = parse_uci_move(opening.uci)
        assert move is not None, opening.name
        assert move in legal, f"{opening.name} {opening.uci} 不是黑方合法着法"


def test_opening_names_are_unique_and_side_filtered():
    names = [opening.name for opening in OPENINGS]
    assert len(names) == len(set(names))
    assert "自动" in opening_names_for_side("red")
    assert "中炮" in opening_names_for_side("red")
    assert "中炮" not in opening_names_for_side("black")
    assert "屏风马" in opening_names_for_side("black")
