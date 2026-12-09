class _Music:
    def get_busy(self): return False
    def __getattr__(self, n): return lambda *a, **k: None
class mixer:
    music = _Music()
    @staticmethod
    def init(): pass
    @staticmethod
    def quit(): pass
