"""Pure domino rules. No networking here."""
import secrets


class Illegal(Exception):
    pass


class Round:
    def __init__(self, seats: list[int], starter: int | None = None):
        tiles = [(a, b) for a in range(7) for b in range(a, 7)]
        secrets.SystemRandom().shuffle(tiles)
        self.seats = seats
        self.hands = {s: [tiles.pop() for _ in range(7)] for s in seats}
        self.boneyard = tiles          # empty in 2v2
        self.board: list[tuple] = []
        self.turn = starter if starter is not None else max(
            seats, key=lambda s: max((a for a, b in self.hands[s] if a == b), default=-1))
        self.passes = 0

    def sides(self, tile):
        if not self.board:
            return ["right"]
        ends = {"left": self.board[0][0], "right": self.board[-1][1]}
        return [side for side, v in ends.items() if v in tile]

    def can_play(self, seat):
        return any(self.sides(t) for t in self.hands[seat])

    def _check_turn(self, seat):
        if seat != self.turn:
            raise Illegal("مش دورك")

    def _next(self):
        self.turn = self.seats[(self.seats.index(self.turn) + 1) % len(self.seats)]

    def play(self, seat, tile, side):
        self._check_turn(seat)
        tile = tuple(sorted(tile))
        if tile not in self.hands[seat] or side not in self.sides(tile):
            raise Illegal("حركة غير صالحة")
        a, b = tile
        if not self.board:
            self.board.append((a, b))
        elif side == "left":
            end = self.board[0][0]
            self.board.insert(0, (a, b) if b == end else (b, a))
        else:
            end = self.board[-1][1]
            self.board.append((a, b) if a == end else (b, a))
        self.hands[seat].remove(tile)
        self.passes = 0
        if not self.hands[seat]:
            return seat
        self._next()

    def draw(self, seat):
        self._check_turn(seat)
        if self.can_play(seat) or not self.boneyard:
            raise Illegal("السحب غير مسموح")
        self.hands[seat].append(self.boneyard.pop())

    def pass_turn(self, seat):
        self._check_turn(seat)
        if self.can_play(seat) or self.boneyard:
            raise Illegal("لازم تلعب أو تسحب")
        self.passes += 1
        self._next()

    def blocked(self):
        return self.passes >= len(self.seats)

    def pips(self, seat):
        return sum(map(sum, self.hands[seat]))
