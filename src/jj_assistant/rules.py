from __future__ import annotations

from collections.abc import Iterator

from .board import XiangqiBoard
from .models import JJMove

# 棋盘使用 XiangqiBoard.rows：rows[0] 是黑方底线（y=9），rows[9] 是红方底线（y=0）。
# 红方棋子为大写，黑方棋子为小写。


def piece_color(piece: str) -> str:
    return "red" if piece.isupper() else "black"


def side_to_move(board: XiangqiBoard) -> str:
    return "red" if board.red_to_move else "black"


def _at(rows: list[list[str | None]], x: int, y: int) -> str | None:
    if 0 <= x < 9 and 0 <= y < 10:
        return rows[9 - y][x]
    return None


def _in_palace(x: int, y: int, red: bool) -> bool:
    return 3 <= x <= 5 and (0 <= y <= 2 if red else 7 <= y <= 9)


def _crossed_river(y: int, red: bool) -> bool:
    return y >= 5 if red else y <= 4


def _is_own(piece: str | None, red: bool) -> bool:
    return piece is not None and piece.isupper() == red


def _piece_moves(
    rows: list[list[str | None]], x: int, y: int, piece: str
) -> Iterator[tuple[int, int]]:
    red = piece.isupper()
    kind = piece.lower()

    if kind == "k":
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            tx, ty = x + dx, y + dy
            if _in_palace(tx, ty, red) and not _is_own(_at(rows, tx, ty), red):
                yield tx, ty
        return

    if kind == "a":
        for dx, dy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
            tx, ty = x + dx, y + dy
            if _in_palace(tx, ty, red) and not _is_own(_at(rows, tx, ty), red):
                yield tx, ty
        return

    if kind == "b":
        for dx, dy in ((2, 2), (2, -2), (-2, 2), (-2, -2)):
            tx, ty = x + dx, y + dy
            if not (0 <= tx < 9 and 0 <= ty < 10):
                continue
            if _crossed_river(ty, red) != _crossed_river(y, red):
                continue
            if _at(rows, x + dx // 2, y + dy // 2) is not None:
                continue
            if not _is_own(_at(rows, tx, ty), red):
                yield tx, ty
        return

    if kind == "n":
        for dx, dy, lx, ly in (
            (2, 1, 1, 0),
            (2, -1, 1, 0),
            (-2, 1, -1, 0),
            (-2, -1, -1, 0),
            (1, 2, 0, 1),
            (-1, 2, 0, 1),
            (1, -2, 0, -1),
            (-1, -2, 0, -1),
        ):
            if _at(rows, x + lx, y + ly) is not None:
                continue
            tx, ty = x + dx, y + dy
            if 0 <= tx < 9 and 0 <= ty < 10 and not _is_own(_at(rows, tx, ty), red):
                yield tx, ty
        return

    if kind in {"r", "c"}:
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            tx, ty = x + dx, y + dy
            screen_found = False
            while 0 <= tx < 9 and 0 <= ty < 10:
                target = _at(rows, tx, ty)
                if kind == "r":
                    if target is None:
                        yield tx, ty
                    else:
                        if not _is_own(target, red):
                            yield tx, ty
                        break
                else:
                    if not screen_found:
                        if target is None:
                            yield tx, ty
                        else:
                            screen_found = True
                    elif target is not None:
                        if not _is_own(target, red):
                            yield tx, ty
                        break
                tx += dx
                ty += dy
        return

    if kind == "p":
        forward = 1 if red else -1
        ty = y + forward
        if 0 <= ty < 10 and not _is_own(_at(rows, x, ty), red):
            yield x, ty
        if _crossed_river(y, red):
            for dx in (-1, 1):
                tx = x + dx
                if 0 <= tx < 9 and not _is_own(_at(rows, tx, y), red):
                    yield tx, y


def _find_king(rows: list[list[str | None]], red: bool) -> tuple[int, int] | None:
    king = "K" if red else "k"
    for y in range(10):
        for x in range(9):
            if _at(rows, x, y) == king:
                return x, y
    return None


def kings_face(rows: list[list[str | None]]) -> bool:
    red = _find_king(rows, True)
    black = _find_king(rows, False)
    if red is None or black is None or red[0] != black[0]:
        return False
    x = red[0]
    low, high = sorted((red[1], black[1]))
    return all(_at(rows, x, y) is None for y in range(low + 1, high))


def in_check(rows: list[list[str | None]], red: bool) -> bool:
    king = _find_king(rows, red)
    if king is None or kings_face(rows):
        return True
    kx, ky = king
    for y in range(10):
        for x in range(9):
            piece = _at(rows, x, y)
            if piece is None or piece.isupper() == red:
                continue
            if any(tx == kx and ty == ky for tx, ty in _piece_moves(rows, x, y, piece)):
                return True
    return False


def _apply_to_rows(
    rows: list[list[str | None]], move: JJMove
) -> list[list[str | None]]:
    copied = [row[:] for row in rows]
    piece = copied[9 - move.from_y][move.from_x]
    copied[9 - move.from_y][move.from_x] = None
    copied[9 - move.to_y][move.to_x] = piece
    return copied


def legal_moves(board: XiangqiBoard, *, red: bool | None = None) -> list[JJMove]:
    """返回当前行棋方的全部合法着法。"""

    side_is_red = board.red_to_move if red is None else red
    rows = board.rows
    moves: list[JJMove] = []
    for y in range(10):
        for x in range(9):
            piece = _at(rows, x, y)
            if piece is None or piece.isupper() != side_is_red:
                continue
            for tx, ty in _piece_moves(rows, x, y, piece):
                move = JJMove(from_x=x, from_y=y, to_x=tx, to_y=ty)
                if not in_check(_apply_to_rows(rows, move), side_is_red):
                    moves.append(move)
    return moves


def is_check(board: XiangqiBoard) -> bool:
    return in_check(board.rows, board.red_to_move)


def move_to_uci(move: JJMove) -> str:
    return (
        f"{chr(ord('a') + move.from_x)}{move.from_y}"
        f"{chr(ord('a') + move.to_x)}{move.to_y}"
    )


def legal_move_ucis(board: XiangqiBoard) -> list[str]:
    return [move_to_uci(move) for move in legal_moves(board)]
