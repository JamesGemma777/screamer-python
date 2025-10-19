import random
import threading
import time
import logging


class RandomScheduler:
    """
    Проверяет вероятность 1/N раз в секунду и вызывает callback при срабатывании.
    Используется в GUI для фонового срабатывания скримера.
    """

    def __init__(self, chance_seconds, callback):
        """
        :param chance_seconds: вероятность 1/N раз в секунду
        :param callback: функция, вызываемая при срабатывании
        """
        self.chance_seconds = max(1, int(chance_seconds))
        self.callback = callback
        self._running = False
        self._thread = None
        logging.info(f"Scheduler initialized with chance 1/{self.chance_seconds}")

    def _loop(self):
        """Основной цикл проверки вероятности"""
        while self._running:
            time.sleep(1)
            roll = random.randint(1, self.chance_seconds)
            if roll == 1:
                logging.info("🎯 Сработало событие скримера!")
                try:
                    self.callback()
                except Exception as e:
                    logging.error(f"Ошибка при вызове callback: {e}")

    def start(self):
        """Запускает фонового планировщика"""
        if not self._running:
            logging.info("Scheduler started")
            self._running = True
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()

    def stop(self):
        """Останавливает планировщик"""
        if self._running:
            logging.info("Scheduler stopped")
            self._running = False
            if self._thread:
                self._thread.join(timeout=1)

    def is_running(self):
        """Возвращает True, если таймер активен"""
        return self._running
