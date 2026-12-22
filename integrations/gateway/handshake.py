"""The words between the PLC and the gateway: what they mean, and how a block of them is written and read.

Command, written by the PLC only:
  0 part number, 1 heartbeat, 2 session, 3 occurrence, 4 phase, 5 begin mark, 6 complete mark
Status, written by the gateway only:
  0 part number, 1 busy, 2 result, 3 heartbeat, 4 error, 5-12 decision ID, 13 session, 14 occurrence,
  15 phase, 16 begin mark, 17 complete mark

Session and occurrence together name one trigger and are never used again: the PLC keeps both over a power
cut, counts the session up at every start and whenever the occurrence starts again at 1. A new occurrence is
the trigger, not the part number. The gateway repeats both in the status, so neither side can take a word
of an earlier trigger, connection or start for the present one.

One trigger goes through these phases, each answered before the next:
  PLC 1 requested -> gateway 1 ready to photograph -> PLC 2 ready taken (it fires the camera)
  -> gateway 2 complete -> PLC 3 result taken -> gateway 0 waiting
PLC phase 0 means that no part is requested, or that the PLC gave the part up.

A block of words may be written, sent and read in pieces. The writer changes the begin mark first and the
complete mark last. A reader uses a block only when both marks are equal and did not change around it.
The heartbeat stands outside this rule: it is one word and moves all the time.
"""
import asyncio
from typing import NamedTuple

from line_platform import COMMAND_WORDS, IDLE_FRAME

NONE, REQUESTED, READY_TAKEN, RESULT_TAKEN = range(4)   # command phase
WAITING, READY, COMPLETE = range(3)                     # status phase
HEARTBEAT, PHASE, BEGIN, END = 3, 15, 16, 17            # positions in the status block


class Command(NamedTuple):
    seq: int
    heartbeat: int
    session: int
    occurrence: int
    phase: int
    begin: int
    complete: int

    @property
    def key(self):
        """One trigger: the part number belongs to it, session and occurrence tell it from any other."""
        return self.seq, self.session, self.occurrence

    @property
    def raised(self):
        return self.phase in (REQUESTED, READY_TAKEN)


class Reader:
    """Whole command blocks from a link whose single reads may be torn."""

    PAUSE = .002

    def __init__(self, read):
        self.read = read
        self.known = None
        self.unmarked = False   # the PLC changed words without changing its marks: it is never served

    async def _block(self):
        words = list(await self.read())
        if len(words) != COMMAND_WORDS or not all(type(x) is int and 0 <= x <= 65535 for x in words):
            raise ValueError("invalid PLC command")
        return Command(*words)

    async def __call__(self, certain=False):
        """The PLC's present command. An unchanged one needs one read, a new one (or ``certain``) three.

        The second of three reads is whole when the complete mark read before it and the begin mark read
        after it are its own: the last writing had ended before it, and no other one had begun after it."""
        while True:
            first = await self._block()
            known = self.known
            if known is not None and not certain and first._replace(heartbeat=known.heartbeat) == known:
                return self._served(first)
            second, third = await self._block(), await self._block()
            if first.complete == second.begin == second.complete == third.begin:
                self.unmarked = known is not None and second[5:] == known[5:] and (
                    second._replace(heartbeat=known.heartbeat) != known)
                if not self.unmarked:
                    self.known = second
                return self._served(second._replace(heartbeat=third.heartbeat))
            await asyncio.sleep(self.PAUSE)

    def _served(self, command):
        return command._replace(phase=NONE) if self.unmarked else command


class Writer:
    """Publishes status blocks: begin mark, words, complete mark, each in a telegram of its own."""

    def __init__(self, write, mark):
        self.write, self.mark = write, mark
        self.shown = IDLE_FRAME.copy()

    async def __call__(self, frame):
        """``frame`` is a whole status block; its marks are set here."""
        words = [*frame[:BEGIN], *self.shown[BEGIN:]]
        if words[:HEARTBEAT] + words[HEARTBEAT + 1:] != self.shown[:HEARTBEAT] + self.shown[HEARTBEAT + 1:] or not words[END]:
            self.mark = self.mark % 65535 + 1
            old = self.shown.copy()
            old[HEARTBEAT], old[BEGIN] = words[HEARTBEAT], self.mark
            await self.write(old)
            words[BEGIN] = self.mark
            await self.write(words.copy())
            words[END] = self.mark
        await self.write(words.copy())
        self.shown = words
