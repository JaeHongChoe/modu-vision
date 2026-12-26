"""The words between the PLC and the gateway: what they mean, and how a block of them is written and read.

Command, written by the PLC only:
  0 part number, 1 heartbeat, 2 session, 3 occurrence, 4 phase, 5 begin mark, 6 complete mark,
  7 received result, 8 program number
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

What the PLC took is known only from phase 3 with the same part number, session and occurrence (`receipt`).
In one marked change the PLC writes phase 3 and the received result, from the kept variable that decided
the ejection: 1 pass, 2 reject, 3 recheck. A PLC that gives a part up decides recheck and writes phase 3 with
3 as well. It holds these words, the part number included, until the gateway has stored them and
answers "waiting" with this session and occurrence. Occurrences start at 1, and "waiting" carries occurrence 0
whenever nothing of the PLC's present occurrence is stored (gateway up again, heartbeat lost, part given up):
"waiting" with the PLC's own occurrence therefore always means stored, and nothing else does. What the gateway may conclude:
  phase 3 with 1       the PLC took a pass, whatever the status words say by then
  phase 3 with 2 or 3  it took none
  everything else      unknown, never "not delivered": phase 0, received result 0 or above 3, another part number,
                       session, occurrence or program number, a restart, a lost connection. A change
                       without its marks is no word of the PLC at all, not even phase 0.

The program number tells which PLC program decides; 0 is not registered. A line has two: production, and test, shown only
while the test switch is on and the production infeed is cut off. Both are raised with every change of the program. When
the number changes with a part in progress, the PLC ends that part as a recheck (phase 3 with 3, still under
the old number) and starts a new session with the new number after "stored".

Limits of this release: sessions start again at 1 after 65535, and a PLC that loses its retained memory uses
earlier numbers again. A part of an earlier use of the same three numbers cannot be told from the present one.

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
    received: int
    program: int

    @property
    def key(self):
        """One trigger: the part number belongs to it, session and occurrence tell it from any other."""
        return self.seq, self.session, self.occurrence

    @property
    def raised(self):
        return self.phase in (REQUESTED, READY_TAKEN)

    def receipt(self, part):
        """The received result the PLC reports for ``part`` (``key`` and ``program``), or None: nothing is known."""
        if self.phase == RESULT_TAKEN and self.key == part.key and self.program == part.program:
            return self.received
        return None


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
                self.unmarked = known is not None and second[5:7] == known[5:7] and (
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
