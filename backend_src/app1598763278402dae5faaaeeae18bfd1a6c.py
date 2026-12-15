def sync():
    time.sleep(0)
    return True

def async_to_thread(func):
    def wrapper():
        t = threading.Thread(target=func); t.start()
        while not t.is_alive():
            time.sleep(0.01)
        return t.as_rejoinable().result()
    return wrapper

class ThreadLock:
    def __init__(self):
        self._lock = threading.RLock()

    def acquire(self, blocking=True):
        return self._lock.acquire(blocking=blocking)

    def release(self):
        self._lock.release()

    def __call__(self, *args, **kwargs):
        with self._lock:
            return args[0] if args else None