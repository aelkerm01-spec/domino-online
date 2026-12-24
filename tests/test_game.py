import pytest
from fastapi.testclient import TestClient
from backend import server
from backend.engine import Round, Illegal


def test_deal_and_illegal_moves():
    r = Round([0, 1, 2, 3])
    assert len({t for h in r.hands.values() for t in h}) == 28 and not r.boneyard
    with pytest.raises(Illegal):
        r.play((r.turn + 1) % 4, [0, 0], "right")
    with pytest.raises(Illegal):
        r.play(r.turn, [9, 9], "right")


def test_full_rounds_terminate():
    for _ in range(200):
        r = Round([0, 1])
        for _ in range(200):
            s = r.turn
            move = next(((t, r.sides(t)[0]) for t in r.hands[s] if r.sides(t)), None)
            if move:
                if r.play(s, *move) is not None:
                    break
            elif r.boneyard:
                r.draw(s)
            else:
                r.pass_turn(s)
                if r.blocked():
                    break
        else:
            pytest.fail("round never ended")
        assert all(a[1] == b[0] for a, b in zip(r.board, r.board[1:]))


def until(ws, check):
    while not check(m := ws.receive_json()):
        pass
    return m


def test_socket_game_privacy_and_penalty():
    with TestClient(server.app) as c, c.websocket_connect("/ws") as a:
        a.send_json({"type": "create", "name": "A", "size": 2})
        code = a.receive_json()["code"]
        with c.websocket_connect("/ws") as b:
            b.send_json({"type": "join", "code": code, "name": "B"})
            b.receive_json()
            a.send_json({"type": "ready"})
            b.send_json({"type": "ready"})
            until(a, lambda m: all(p["ready"] for p in m["players"].values()) and len(m["players"]) == 2)
            a.send_json({"type": "start"})
            sa = until(a, lambda m: m.get("round"))
            sb = until(b, lambda m: m.get("round"))
            assert not {tuple(t) for t in sa["round"]["hand"]} & {tuple(t) for t in sb["round"]["hand"]}
            for kind in ["app_backgrounded", "app_resumed"] * 2 + ["app_backgrounded"]:
                b.send_json({"type": kind})
            end = until(a, lambda m: m.get("scores") != [0, 0])
            assert end["scores"] == [51, -51] and end["round"] is None
