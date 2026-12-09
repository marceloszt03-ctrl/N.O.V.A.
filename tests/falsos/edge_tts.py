class Communicate:
    def __init__(self, *a, **k): pass
    async def save(self, f): open(f, "wb").close()
