"""Runs the PLC programs the product ships (the manual's sample and commission.st), statement by statement.

Not a PLC: just the Structured Text those two programs use, translated to Python and executed once per scan.
The tests therefore check the text a supplier gets, not a copy of it. How a real PLC times its scans, its
communication and its retained memory is not simulated.
"""
import re


class Timer:
    """TON"""

    def __init__(self, plc):
        self.plc, self.Q, self.since = plc, False, None

    def __call__(self, IN, PT=0.0):
        if not IN:
            self.Q, self.since = False, None
            return
        self.since = self.plc.now if self.since is None else self.since
        self.Q = self.plc.now - self.since >= PT


class Program:
    TOKENS = re.compile(
        r"\s*(?:(CASE)\s+(\w+)\s+OF|(END_CASE|END_IF|END_FOR)\s*;|(ELSIF|IF)\s+(.*?)\s+THEN\b|(ELSE)\b|(\d+)\s*:(?!=)"
        r"|FOR\s+(\w+)\s*:=\s*(\w+)\s+TO\s+(\w+)\s+DO\b|(\w+(?:\[[^\]]+\])?)\s*:=\s*(.*?);|(\w+)\((.*?)\)\s*;)", re.S)
    WORDS = dict(AND="and", OR="or", NOT="not", TRUE="True", FALSE="False", MOD="%", BOOL_TO_UINT="int")

    def __init__(self, source):
        source = re.sub(r"\(\*.*?\*\)", "", source, flags=re.S)
        source = re.sub(r"16#([0-9A-F]+)", lambda m: str(int(m[1], 16)), source)
        source = re.sub(r"T#(\d+)ms", lambda m: str(int(m[1]) / 1000), source, flags=re.I)
        source = re.sub(r"T#(\d+)s", r"\1.0", source, flags=re.I)
        self.now, self.vars = 0.0, {}
        for block in re.findall(r"^VAR\b(?: RETAIN)?(.*?)^END_VAR", source, re.S | re.M):
            for names, kind in re.findall(r"([\w\s,]+?)\s*:\s*([^;]+);", block):
                for name in names.replace(",", " ").split():
                    size = re.match(r"ARRAY\[0\.\.(\d+)\]", kind)
                    start = re.search(r":=\s*(\d+)", kind)
                    self.vars[name] = ([0] * (int(size[1]) + 1) if size else Timer(self) if kind == "TON"
                                       else False if kind == "BOOL" else int(start[1]) if start else 0)
        body = re.sub(r"^VAR\b.*?^END_VAR", "", source, flags=re.S | re.M)
        self.code = compile("\n".join(self._translate(body)), "plc program", "exec")

    def _expression(self, text):
        text = re.sub(r"(?<![:<>=!])=(?!=)", "==", text.replace("<>", "!="))
        return re.sub(rf"\b({'|'.join(self.WORDS)})\b", lambda m: self.WORDS[m[1]], text).strip().replace("\n", " ")

    def _translate(self, source):
        indent, at, first = 0, 0, True
        while source[at:].strip():
            m = self.TOKENS.match(source, at)
            assert m, f"not understood: {source[at:at + 60]!r}"
            at = m.end()
            pad = "    " * indent
            if m[1]:
                first = True
                yield f"{pad}_case = {m[2]}"
            elif m[3]:
                indent -= 1
            elif m[4]:
                yield (pad if m[4] == "IF" else pad[4:]) + ("if " if m[4] == "IF" else "elif ") + self._expression(m[5]) + ":"
                indent += m[4] == "IF"
            elif m[6]:
                yield pad[4:] + "else:"
            elif m[7]:
                yield (pad if first else pad[4:]) + f"{'if' if first else 'elif'} _case == {m[7]}:"
                indent += first
                first = False
            elif m[8]:
                yield f"{pad}for {m[8]} in range({m[9]}, {m[10]} + 1):"
                indent += 1
            elif m[11]:
                yield f"{pad}{m[11]} = {self._expression(m[12])}"
            else:
                arguments = (a.partition(":=") for a in m[14].split(","))
                yield f"{pad}{m[13]}({', '.join(f'{k.strip()}={self._expression(v)}' for k, _, v in arguments)})"

    def run(self, now):
        self.now = now
        exec(self.code, {}, self.vars)
        return self.vars
