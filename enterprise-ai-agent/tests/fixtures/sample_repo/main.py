from utils import FileProcessor, read_file


API_KEY = "hardcoded_secret_key_12345"  # noqa: intentional for test


def run(directory: str) -> None:
    processor = FileProcessor(directory)
    result = processor.process("input.txt")
    if result:
        processor.save("output.txt", result)


def parse_config(path: str) -> dict:
    content = read_file(path)
    config = {}
    for line in content.splitlines():
        if "=" in line:
            key, _, value = line.partition("=")
            config[key.strip()] = value.strip()
    return config


def unused_function() -> str:
    return "this function is never called"


class App:
    def __init__(self, config_path: str):
        self.config = parse_config(config_path)

    def start(self) -> None:
        run(self.config.get("directory", "."))

    def stop(self) -> None:
        pass
