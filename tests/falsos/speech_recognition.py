class Recognizer: pass
class Microphone:
    def __enter__(self): raise OSError("sin micrófono")
    def __exit__(self, *a): pass
class WaitTimeoutError(Exception): pass
class UnknownValueError(Exception): pass
class RequestError(Exception): pass
