class MatchClock:
    def __init__(self, minutes):
        self.delay = minutes * 60
        self.reset()

    def reset(self):
        self.started = None
        self.next_escape = 0
        self.attempts = 0
        self.submitted = False
        self.confirmed = False

    def decide(self, stage, now):
        if stage in ("home", "mode", "queue", "accept", "again"):
            self.reset()
            return None
        if self.started is None and stage in ("board", "settings"):
            self.started = now
        if stage == "leave":
            # A result first seen when attaching has no recoverable match start.
            if self.started is None or now - self.started >= self.delay:
                return None  # let the ordinary result handler click Leave
            return "hold"
        if self.started is None or now - self.started < self.delay:
            return None
        if stage == "confirm" and not self.confirmed:
            # Past surrender time: confirm whoever pressed surrender (the bot or the user).
            return "confirm"
        if self.submitted:
            if stage == "confirm" and not self.confirmed:
                return "confirm"
            return "hold"
        if stage == "board":
            if self.attempts < 3 and now >= self.next_escape:
                return "escape"
            return "hold"
        if stage == "settings":
            return "surrender"
        return "hold"

    def sent(self, action, now):
        if action == "escape":
            self.attempts += 1
            self.next_escape = now + 5
        elif action == "surrender":
            self.submitted = True
        elif action == "confirm":
            self.confirmed = True
