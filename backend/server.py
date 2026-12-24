"""FastAPI WebSocket server: rooms, turns, scoring, fair-play timers."""
import asyncio, json, secrets, time
from pathlib import Path
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from .engine import Round, Illegal

BG_GRACE, NET_GRACE, MAX_EXITS, PENALTY, TARGET = 7, 30, 3, 51, 101
app = FastAPI()
rooms: dict[str, "Room"] = {}


class Player:
    def __init__(self, name, ws):
        self.name, self.ws, self.token = name[:20] or "لاعب", ws, secrets.token_urlsafe(24)
        self.ready, self.exits, self.timers = False, 0, {}

    def cancel(self, kind=None):
        for k in [kind] if kind else list(self.timers):
            if t := self.timers.pop(k, None):
                t.cancel()


class Room:
    def __init__(self, code, size):
        self.code, self.size = code, size
        self.players: dict[int, Player] = {}
        self.round, self.scores, self.starter = None, [0, 0], None
        self.log, self.seq = [], 0

    def team(self, seat):
        return seat % 2

    def paused(self):
        return any(p.timers for p in self.players.values())

    def note(self, text):
        self.log = (self.log + [{"t": int(time.time()), "text": text}])[-30:]

    async def send_all(self, extra=None):
        self.seq += 1
        r = self.round
        for seat, p in list(self.players.items()):
            if not p.ws:
                continue
            msg = extra or {
                "type": "state", "code": self.code, "you": seat, "token": p.token,
                "size": self.size, "scores": self.scores, "log": self.log, "paused": self.paused(),
                "players": {s: {"name": q.name, "ready": q.ready, "online": bool(q.ws),
                                "away": bool(q.timers), "count": len(r.hands[s]) if r else 0}
                            for s, q in self.players.items()},
                # only the receiver's own hand is ever sent
                "round": r and {"board": r.board, "turn": r.turn, "boneyard": len(r.boneyard),
                                "hand": r.hands[seat],
                                "moves": [r.sides(t) for t in r.hands[seat]]}}
            try:
                await p.ws.send_json({**msg, "seq": self.seq, "ts": time.time()})
            except Exception:
                pass

    def end_round(self):
        self.round = None
        for p in self.players.values():
            p.cancel()
            p.ready, p.exits = False, 0

    def finish(self, winner_team, points, reason):
        self.scores[winner_team] += points
        self.note(f"{reason} (+{points} للفريق {winner_team + 1})")
        if max(self.scores) >= TARGET:
            self.note(f"الفريق {winner_team + 1} كسب المباراة")
        self.end_round()

    def penalize(self, seat):
        if not self.round:          # guarantees one penalty per violation
            return
        self.scores[self.team(seat)] -= PENALTY
        self.finish(1 - self.team(seat), PENALTY, f"عقوبة على {self.players[seat].name}")

    def start_timer(self, seat, kind, delay):
        p = self.players[seat]
        if not self.round or kind in p.timers:
            return

        async def expire():
            await asyncio.sleep(delay)
            p.timers.pop(kind, None)
            if kind == "bg":
                self.penalize(seat)
            else:                   # lost network is not proof of cheating
                self.note(f"{p.name} لم يعد، اتلغت الجولة")
                self.end_round()
            await self.send_all()

        p.timers[kind] = asyncio.create_task(expire())

    def handle(self, seat, m):
        p, kind, r = self.players[seat], m.get("type"), self.round
        if kind == "sit" and not r:
            new = m.get("seat")
            if new not in range(self.size) or new in self.players:
                raise Illegal("المقعد غير متاح")
            self.players[new] = self.players.pop(seat)
            p.ready = False
        elif kind == "ready" and not r:
            p.ready = not p.ready
        elif kind == "start" and not r:
            if seat != min(self.players) or len(self.players) != self.size \
                    or not all(q.ready and q.ws for q in self.players.values()):
                raise Illegal("المضيف يبدأ بعد اكتمال العدد وجاهزية الكل")
            if max(self.scores) >= TARGET:
                self.scores, self.starter = [0, 0], None
            self.round = Round(sorted(self.players), self.starter)
            self.note("بدأت الجولة")
        elif kind == "app_backgrounded" and r and "bg" not in p.timers:
            p.exits += 1
            self.note(f"{p.name} خرج من التطبيق ({p.exits})")
            if p.exits >= MAX_EXITS:
                self.penalize(seat)
            else:
                self.start_timer(seat, "bg", BG_GRACE)
        elif kind == "app_resumed" and "bg" in p.timers:
            p.cancel("bg")
            self.note(f"{p.name} رجع، تحذير")
        elif kind in ("play", "draw", "pass") and r:
            if self.paused():
                raise Illegal("الجولة متوقفة مؤقتًا")
            if kind == "draw":
                r.draw(seat)
            elif kind == "pass":
                r.pass_turn(seat)
                if r.blocked():
                    totals = [sum(r.pips(s) for s in r.seats if s % 2 == t) for t in (0, 1)]
                    if totals[0] == totals[1]:
                        self.note("قفلة بالتعادل")
                        self.end_round()
                    else:
                        w = totals.index(min(totals))
                        self.starter = min((s for s in r.seats if s % 2 == w), key=r.pips)
                        self.finish(w, totals[1 - w], "قفلة")
            else:
                winner = r.play(seat, m.get("tile"), m.get("side"))
                if winner is not None:
                    self.starter = winner
                    pts = sum(r.pips(s) for s in r.seats if s % 2 != winner % 2)
                    self.finish(winner % 2, pts, f"{p.name} خلّص ورقه")


@app.get("/")
def index():
    return FileResponse(Path(__file__).parent.parent / "web" / "index.html")


@app.websocket("/ws")
async def socket(ws: WebSocket):
    await ws.accept()
    room = me = None
    try:
        m = await ws.receive_json()
        if m.get("type") == "create":
            code = secrets.token_hex(3).upper()
            room = rooms[code] = Room(code, 4 if m.get("size") == 4 else 2)
        else:
            room = rooms.get(str(m.get("code", "")).upper())
        if room and m.get("type") == "reconnect":
            me = next((p for p in room.players.values()
                       if secrets.compare_digest(p.token.encode(), str(m.get("token")).encode())), None)
            if me:
                me.ws = ws
                me.cancel("net")
                room.note(f"{me.name} اتصل من جديد")
        elif room:
            seat = next((s for s in range(room.size) if s not in room.players), None)
            if seat is not None and not room.round:
                me = room.players[seat] = Player(str(m.get("name", "")), ws)
                room.note(f"{me.name} دخل الغرفة")
        if not me:
            await ws.send_json({"type": "error", "text": "الغرفة غير متاحة", "fatal": True})
            return await ws.close()
        await room.send_all()
        stamps = []
        while True:
            raw = await asyncio.wait_for(ws.receive_text(), timeout=12)
            now = time.monotonic()
            stamps = [t for t in stamps if now - t < 5] + [now]
            if len(stamps) > 30 or len(raw) > 1000:
                break
            seat = next(s for s, p in room.players.items() if p is me)
            try:
                m = json.loads(raw)
                if m.get("type") == "heartbeat":
                    continue
                if m.get("type") == "chat":
                    await room.send_all({"type": "chat", "name": me.name, "text": str(m.get("text"))[:200]})
                    continue
                room.handle(seat, m)
                await room.send_all()
            except Illegal as e:
                await ws.send_json({"type": "error", "text": str(e)})
            except (ValueError, TypeError, AttributeError):
                await ws.send_json({"type": "error", "text": "رسالة غير صالحة"})
    except (WebSocketDisconnect, asyncio.TimeoutError, RuntimeError, ValueError, KeyError):
        pass
    finally:
        if me and me.ws is ws:
            me.ws = None
            seat = next(s for s, p in room.players.items() if p is me)
            if room.round:
                room.note(f"{me.name} انقطع")
                room.start_timer(seat, "net", NET_GRACE)
            else:
                del room.players[seat]
            if not any(p.ws for p in room.players.values()):
                for p in room.players.values():
                    p.cancel()
                rooms.pop(room.code, None)
            else:
                await room.send_all()
        try:
            await ws.close()
        except Exception:
            pass
