from enum import IntEnum


class ExitCode(IntEnum):
    OK = 0
    ERROR = 1
    LOCKED_NOW = 45
    ALREADY_LOCKED = 46
