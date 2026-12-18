import sys

import pytest

from jj_assistant.engine import EngineError, PikafishEngine


def test_pikafish_engine_uses_uci_protocol(tmp_path):
    fake = tmp_path / "fake_engine.py"
    fake.write_text(
        """
import sys

for raw in sys.stdin:
    command = raw.strip()
    if command == 'uci':
        print('id name FakePikafish', flush=True)
        print('uciok', flush=True)
    elif command == 'isready':
        print('readyok', flush=True)
    elif command.startswith('go '):
        print('info depth 3 score cp 12', flush=True)
        print('bestmove d8d7', flush=True)
    elif command == 'quit':
        break
""",
        encoding="utf-8",
    )

    with PikafishEngine([sys.executable, "-u", str(fake)]) as engine:
        assert engine.best_move("4k4/9/9/9/9/9/9/9/9/4K4 b - - 0 1") == "d8d7"


def test_engine_reports_rejected_position_without_waiting_for_timeout(tmp_path):
    fake = tmp_path / "reject_engine.py"
    fake.write_text(
        """
import sys
for raw in sys.stdin:
    command = raw.strip()
    if command == 'uci':
        print('uciok', flush=True)
    elif command == 'isready':
        print('readyok', flush=True)
    elif command.startswith('position '):
        print('info string CRITICAL ERROR: Unsupported position. King can be captured.', flush=True)
        break
""",
        encoding="utf-8",
    )
    engine = PikafishEngine([sys.executable, "-u", str(fake)], startup_timeout=1)
    with pytest.raises(EngineError, match="Unsupported position"):
        engine.best_move("invalid", movetime_ms=10)


def test_analyze_parses_multipv_info(tmp_path):
    fake = tmp_path / "multi_engine.py"
    fake.write_text(
        """
import sys
for raw in sys.stdin:
    command = raw.strip()
    if command == 'uci':
        print('uciok', flush=True)
    elif command == 'isready':
        print('readyok', flush=True)
    elif command.startswith('go '):
        print('info depth 12 multipv 1 score cp 45 pv h2e2 h9g7', flush=True)
        print('info depth 12 multipv 2 score cp 30 pv b2e2 h7e7', flush=True)
        print('info depth 13 multipv 1 score cp 50 pv h2e2 h9g7 b2b6', flush=True)
        print('bestmove h2e2', flush=True)
    elif command == 'quit':
        break
""",
        encoding="utf-8",
    )

    with PikafishEngine([sys.executable, "-u", str(fake)]) as engine:
        analysis = engine.analyze("4k4/9/9/9/9/9/9/9/9/4K4 b - - 0 1", multipv=2)

    assert analysis.best_move == "h2e2"
    assert [line.multipv for line in analysis.lines] == [1, 2]
    assert analysis.primary is not None
    assert analysis.primary.depth == 13
    assert analysis.primary.score_cp == 50
    assert analysis.primary.pv == ["h2e2", "h9g7", "b2b6"]
    assert analysis.lines[1].score_cp == 30
    assert analysis.primary.score_text == "+0.50"
