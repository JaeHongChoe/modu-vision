"""Read split arrays one inspection bag at a time using the standard library."""

import json
import re

NONSPACE = re.compile(r"\S")


class Stream:
    def __init__(self, file):
        self.file = file
        self.buffer = ""
        self.offset = 0
        self.decoder = json.JSONDecoder()

    def read_more(self):
        chunk = self.file.read(1 << 20)
        self.buffer = self.buffer[self.offset:] + chunk
        self.offset = 0
        return bool(chunk)

    def peek(self):
        while True:
            match = NONSPACE.search(self.buffer, self.offset)
            if match:
                self.offset = match.start()
                return match.group()
            self.offset = len(self.buffer)
            if not self.read_more():
                return ""

    def take(self, token):
        if self.peek() != token:
            raise ValueError("Unexpected manifest structure")
        self.offset += 1

    def value(self):
        self.peek()
        while True:
            try:
                value, end = self.decoder.raw_decode(self.buffer, self.offset)
                if end == len(self.buffer):
                    if self.read_more():
                        continue
                    end = len(self.buffer)
                self.offset = end
                return value
            except json.JSONDecodeError:
                if len(self.buffer) - self.offset >= 64 << 20 or not self.read_more():
                    raise ValueError("Invalid or oversized manifest entry") from None


def bags(path, splits):
    with path.open(encoding="utf-8-sig") as file:
        stream = Stream(file)
        stream.take("{")
        while stream.peek() != "}":
            key = stream.value()
            stream.take(":")
            if key in splits:
                stream.take("[")
                while stream.peek() != "]":
                    yield key, stream.value()
                    if stream.peek() != ",":
                        break
                    stream.take(",")
                stream.take("]")
            else:
                stream.value()
            if stream.peek() != ",":
                break
            stream.take(",")
        stream.take("}")
        if stream.peek():
            raise ValueError("Extra data after manifest")
