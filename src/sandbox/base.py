from abc import ABC, abstractmethod

class Sandbox(ABC):
    @abstractmethod
    def run(self, argv, stdin_data, read_dirs=(), write_dirs=(), cwd=None):
        """Lancia argv confinato. Ritorna (stdout, stderr, exit_code)."""