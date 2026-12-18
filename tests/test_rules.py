from jj_assistant.board import XiangqiBoard
from jj_assistant.models import JJMove
from jj_assistant.rules import (
    in_check,
    is_check,
    kings_face,
    legal_move_ucis,
    legal_moves,
    move_to_uci,
)


def test_initial_position_has_44_legal_moves():
    moves = legal_moves(XiangqiBoard.initial())
    assert len(moves) == 44
    ucis = {move_to_uci(move) for move in moves}
    assert "h2e2" in ucis  # 炮二平五
    assert "b2b9" in ucis  # 炮借黑炮作炮架吃黑马
    assert "b2b8" not in ucis  # 不能直接吃炮架


def test_pawn_cannot_move_backwards():
    board = XiangqiBoard.initial()
    assert "c3c2" not in legal_move_ucis(board)
    assert "c3c4" in legal_move_ucis(board)


def test_knight_leg_is_blocked():
    board = XiangqiBoard.from_fen("4k4/9/9/9/4p4/9/9/9/1P7/1N2K4 w - - 0 1")
    ucis = legal_move_ucis(board)
    assert "b0a2" not in ucis
    assert "b0c2" not in ucis


def test_pawn_can_move_sideways_after_crossing_river():
    crossed = XiangqiBoard.from_fen("4k4/9/9/9/4P4/9/4p4/9/9/4K4 w - - 0 1")
    ucis = legal_move_ucis(crossed)
    assert {"e5e6", "e5d5", "e5f5"} <= set(ucis)

    home = XiangqiBoard.from_fen("4k4/9/9/4p4/9/9/4P4/9/9/4K4 w - - 0 1")
    home_ucis = legal_move_ucis(home)
    assert "e3e4" in home_ucis
    assert "e3d3" not in home_ucis
    assert "e3f3" not in home_ucis


def test_kings_facing_is_illegal():
    board = XiangqiBoard.from_fen("4k4/9/9/9/9/9/9/9/9/4K4 w - - 0 1")
    assert kings_face(board.rows)
    assert is_check(board)
    assert in_check(board.rows, True)


def test_legal_moves_do_not_leave_own_king_in_check():
    # 红方帅被黑车将军，只能应将。
    board = XiangqiBoard.from_fen("4k4/9/9/9/9/9/9/9/4r4/4K4 w - - 0 1")
    moves = legal_moves(board)
    assert moves
    for move in moves:
        after = XiangqiBoard.from_fen(board.to_fen())
        after.apply(move)
        assert not in_check(after.rows, True)


def test_move_to_uci():
    move = JJMove(from_x=7, from_y=2, to_x=4, to_y=2)
    assert move_to_uci(move) == "h2e2"
