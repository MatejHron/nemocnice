import logging
import os


class DiskLogger(logging.FileHandler):
    """FileHandler, který po každém zápisu vynutí okamžité uložení na fyzický disk."""

    def emit(self, zaznam):
        # Standardní zápis řádku do souboru (včetně flush do bufferu operačního systému)
        super().emit(zaznam)
        # Vynutí u OS fyzický zápis na disk – logy nezmizí ani při náhlém pádu systému
        os.fsync(self.stream.fileno())


def zaloz_log(cesta):
    """Vytvoří a nakonfiguruje logger zapisující do souboru na dané cestě."""
    # Název loggeru podle cesty zajistí, že každý proces/soubor má vlastní oddělený logger
    log = logging.getLogger(str(cesta))
    handler = DiskLogger(cesta, encoding="utf-8")
    # Formát řádku: čas, úroveň (INFO/ERROR), PID procesu, název vlákna a zpráva
    handler.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)s [pid %(process)d, %(threadName)s] %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    return log


def zavri_log(log):
    """Bezpečně zavře soubory všech handlerů a odepne je od loggeru."""
    # Iteruje přes kopii list, protože během smyčky prvky z log.handlers odebírá
    for handler in list(log.handlers):
        handler.close()
        log.removeHandler(handler)