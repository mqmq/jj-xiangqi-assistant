from jj_assistant.board import XiangqiBoard
from jj_assistant.client import BOARD_OFFSET, CELL, MARGIN, JJClient, _board_from_request
from jj_assistant.models import JJMove
from jj_assistant.notation import format_chinese_move


def test_board_before_move_restores_source_square():
    board_after = XiangqiBoard.initial()
    move = JJMove(from_x=0, from_y=3, to_x=0, to_y=4)
    board_after.apply(move)

    before = JJClient._board_before_move(board_after, move)

    assert before is not None
    assert before.piece_at(0, 3) == "P"
    assert before.piece_at(0, 4) is None
    assert format_chinese_move(before, move) == "兵九进一"


def test_board_from_challenge_request():
    initial = XiangqiBoard.initial()
    first = JJMove(from_x=0, from_y=3, to_x=0, to_y=4)
    initial.apply(first)
    event = {
        "kind": "http_request",
        "challenge_state": {
            "initial_fen": XiangqiBoard.initial().to_fen(),
            "history_uci": ["a3a4"],
        },
    }

    board = _board_from_request(event)

    assert board is not None
    assert board.to_fen() == initial.to_fen()


def test_board_from_challenge_request_rejects_bad_move():
    event = {
        "kind": "http_request",
        "challenge_state": {
            "initial_fen": XiangqiBoard.initial().to_fen(),
            "history_uci": ["z9z9"],
        },
    }
    assert _board_from_request(event) is None
    assert _board_from_request({"kind": "http_request"}) is None


def test_board_flips_for_black_perspective():
    client = object.__new__(JJClient)

    origin = MARGIN + BOARD_OFFSET
    client._flip = False
    assert client._px(0) == origin
    assert client._px(8) == origin + 8 * CELL
    assert client._py(0) == origin + 9 * CELL
    assert client._py(9) == origin

    client._flip = True
    assert client._px(0) == origin + 8 * CELL
    assert client._px(8) == origin
    assert client._py(0) == origin
    assert client._py(9) == origin + 9 * CELL
