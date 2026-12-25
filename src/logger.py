import logging
import os


class DiskLogger(logging.FileHandler):
    def emit(self, zaznam):
        super().emit(zaznam)
        os.fsync(self.stream.fileno())


def zaloz_log(cesta):
    log = logging.getLogger(str(cesta))
    handler = DiskLogger(cesta, encoding="utf-8")
    handler.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)s [pid %(process)d, %(threadName)s] %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    return log


def zavri_log(log):
    for handler in list(log.handlers):
        handler.close()
        log.removeHandler(handler)