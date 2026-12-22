(* IEC 61131-3 Structured Text reference for the PLC supplier.
   Map the arrays as unsigned 16-bit bit patterns, including on INT tags.
   Run instead of the production sequence ONLY in isolated maintenance mode.
   Independent machine safety and a physical inhibit must remain in effect.
   TestRequest is written by the PC. TestReadback is PLC-owned.
   Command and Status are the existing production protocol images: 7 and 18 words, with the
   session, the occurrence, the phases and the marks of the production program.
   Copy the entire readback into the communications image in one scan: its scan number stands
   first and last, and the PC refuses a readback in which the two differ.
   Operations: 1 reference part, 2 heartbeat stop, 3 gateway restart, 4 code masked,
   5 after the restart (requested by the PC only from 3, same number): a re-inspection
   of the held trigger may be photographed.
   In 1 and 4 the PLC takes the result once, acknowledges it and shows it until the request ends.
   In 2, 3 and 5 it holds the trigger and takes nothing.
   This program never moves an ejector: a result is only shown in the readback.
   CameraPulse lasts one scan: map it to an output that holds it at least as long as the
   camera input's minimum pulse width. *)
VAR
    TestRequest : ARRAY[0..1] OF UINT;
    TestReadback : ARRAY[0..23] OF UINT;
    Command : ARRAY[0..6] OF UINT;
    Status, Shown : ARRAY[0..17] OF UINT;
    MaintenanceKey, MotionInhibited, ProductionOff : BOOL;
    CameraPulse, Armed, Fired, Unsafe, Allowed, Whole : BOOL;
    Watch : TON;
    Beat : TON;
    Number, Operation, Phase, i : UINT;
    Started : BOOL;
END_VAR
VAR RETAIN
    Session, Occurrence : UINT;   (* The production program's own retained counters. *)
END_VAR

(* A new session at every PLC start: no command or status of an earlier one counts any more. *)
IF NOT Started THEN
    Started := TRUE;
    Session := Session MOD 65535 + 1;
    Occurrence := 0;
    Number := 0;
    Phase := 0;
END_IF;

CameraPulse := FALSE;
Allowed := MaintenanceKey AND MotionInhibited AND ProductionOff;
Watch(IN := TestRequest[0] <> 0, PT := T#180s);
IF NOT Allowed OR Watch.Q THEN
    Armed := FALSE;
    Number := 0;
    Operation := 0;
    Phase := 0;
    TestReadback[0] := 0;
ELSIF TestRequest[0] = 0 AND TestRequest[1] = 0 THEN
    Armed := TRUE;
    Number := 0;
    Operation := 0;
    IF Phase <> 3 THEN Phase := 0; END_IF;
    Fired := FALSE;
    Unsafe := FALSE;
    TestReadback[0] := 16#C105;
ELSIF Armed AND TestRequest[0] <> 0 AND TestRequest[1] >= 1 AND TestRequest[1] <= 4 THEN
    Number := TestRequest[0];
    Operation := TestRequest[1];
    Armed := FALSE;
    IF Occurrence = 65535 THEN Session := Session MOD 65535 + 1; Occurrence := 0; END_IF;
    Occurrence := Occurrence + 1;                 (* The occurrence is the trigger, never 0. *)
    Phase := 1;
ELSIF Operation = 3 AND TestRequest[1] = 5 AND TestRequest[0] = Number THEN
    (* The PC restarted the gateway; the trigger stays held. *)
    Operation := 5;
ELSIF Number <> TestRequest[0] OR Operation <> TestRequest[1] THEN
    Number := 0;
    Phase := 0;
    TestReadback[0] := 0;
END_IF;

(* Freeze only the production heartbeat in operation 2. Keep scanning
   and reading status during gateway loss and reconnection. *)
Beat(IN := NOT Beat.Q, PT := T#50ms);
IF Beat.Q AND Operation <> 2 THEN
    IF Command[1] = 65535 THEN Command[1] := 0;
    ELSE Command[1] := Command[1] + 1; END_IF;
END_IF;

(* A status block that is being written, or that has another session, is not read. *)
Whole := Status[16] = Status[17] AND Status[13] = Session;
IF Whole AND Status[2] = 1 THEN Unsafe := TRUE; END_IF;   (* This version writes no pass at all. *)
IF Status[16] = Status[17] AND NOT (Phase = 3 AND Number <> 0) THEN
    FOR i := 0 TO 17 DO Shown[i] := Status[i]; END_FOR;
END_IF;
IF Number <> 0 AND Whole AND Status[14] = Occurrence AND Status[0] = Number THEN
    IF Status[15] = 1 THEN
        Phase := 2;                               (* Ready taken: only now is the part photographed. *)
        IF NOT Fired AND (Operation = 1 OR Operation = 4 OR Operation = 5) THEN
            CameraPulse := TRUE;
            Fired := TRUE;
        END_IF;
    ELSIF Status[15] = 2 AND (Operation = 1 OR Operation = 4) THEN
        Phase := 3;                               (* Result taken once; Shown keeps it. *)
    END_IF;
END_IF;

IF Command[0] <> Number OR Command[2] <> Session OR Command[3] <> Occurrence OR Command[4] <> Phase THEN
    Command[5] := Command[5] MOD 65535 + 1;       (* Begin mark first. *)
    Command[0] := Number;
    Command[2] := Session;
    Command[3] := Occurrence;
    Command[4] := Phase;
    Command[6] := Command[5];                     (* Complete mark last. *)
END_IF;

IF TestReadback[1] = 65535 THEN TestReadback[1] := 0;
ELSE TestReadback[1] := TestReadback[1] + 1; END_IF;
TestReadback[2] := Command[0];
TestReadback[3] := Command[1];
TestReadback[4] := BOOL_TO_UINT(Unsafe);
FOR i := 0 TO 17 DO TestReadback[5+i] := Shown[i]; END_FOR;
TestReadback[23] := TestReadback[1];
