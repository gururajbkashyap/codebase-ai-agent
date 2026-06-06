import os
from typing import Optional


def read_file(path: str) -> str:
    with open(path, "r") as f:
        return f.read()


def write_file(path: str, content: str) -> None:
    with open(path, "w") as f:
        f.write(content)


class FileProcessor:
    def __init__(self, base_dir: str):
        self.base_dir = base_dir

    def process(self, filename: str) -> Optional[str]:
        full_path = os.path.join(self.base_dir, filename)
        try:
            return read_file(full_path)
        except FileNotFoundError:
            return None

    def save(self, filename: str, content: str) -> None:
        write_file(os.path.join(self.base_dir, filename), content)
