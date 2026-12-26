(* IEC 61131-3 Structured Text reference for the PLC supplier.
   Map the arrays as unsigned 16-bit bit patterns, including on INT tags.
   Run instead of the production sequence ONLY in isolated maintenance mode.
   Independent machine safety and a physical inhibit must remain in effect.
   TestRequest is written by the PC. TestReadback is PLC-owned.
   Command and Status are the existing production protocol images.
   Copy the entire readback into the communications image in one scan.
   Operations: 1 reference part, 2 heartbeat stop, 3 gateway restart, 4 code masked,
   5 after the restart (requested by the PC only from 3, same number): a re-inspection
   of the held trigger may be photographed.
   CameraPulse lasts one scan: map it to an output that holds it at least as long as the
   camera input's minimum pulse width. *)
VAR
    TestRequest : ARRAY[0..1] OF UINT;
    TestReadback : ARRAY[0..17] OF UINT;
    Command : ARRAY[0..1] OF UINT;
    Status : ARRAY[0..12] OF UINT;
    MaintenanceKey, MotionInhibited, ProductionOff : BOOL;
    CameraPulse, Armed, Fired, Unsafe, Allowed : BOOL;
    Watch : TON;
    Beat : TON;
    Number, Operation, i : UINT;
END_VAR

Allowed := MaintenanceKey AND MotionInhibited AND ProductionOff;
Watch(IN := TestRequest[0] <> 0, PT := T#180s);
CameraPulse := FALSE;
IF NOT Allowed OR Watch.Q THEN
    Armed := FALSE;
    Number := 0;
    Operation := 0;
    Command[0] := 0;
    TestReadback[0] := 0;
    RETURN;
END_IF;
IF TestRequest[0] = 0 AND TestRequest[1] = 0 THEN
    Armed := TRUE;
    Number := 0;
    Operation := 0;
    Fired := FALSE;
    Unsafe := FALSE;
ELSIF Armed AND TestRequest[0] <> 0 AND TestRequest[1] >= 1 AND TestRequest[1] <= 4 THEN
    Number := TestRequest[0];
    Operation := TestRequest[1];
    Armed := FALSE;
ELSIF Operation = 3 AND TestRequest[1] = 5 AND TestRequest[0] = Number THEN
    (* The PC restarted the gateway; the trigger stays held. *)
    Operation := 5;
ELSIF Number <> TestRequest[0] OR Operation <> TestRequest[1] THEN
    TestReadback[0] := 0;
    Command[0] := 0;
    RETURN;
END_IF;

(* Freeze only the production heartbeat in operation 2. Keep scanning
   and reading status during gateway loss and reconnection. *)
Beat(IN := NOT Beat.Q, PT := T#50ms);
IF Beat.Q AND Operation <> 2 THEN
    IF Command[1] = 65535 THEN Command[1] := 0;
    ELSE Command[1] := Command[1] + 1; END_IF;
END_IF;
Command[0] := Number;
IF (Operation = 1 OR Operation = 4 OR Operation = 5) AND NOT Fired AND
   Status[0] = Number AND Status[1] = 1 THEN
    CameraPulse := TRUE;
    Fired := TRUE;
END_IF;
IF Operation >= 2 AND Status[2] = 1 THEN Unsafe := TRUE; END_IF;
TestReadback[0] := 16#C105;
IF TestReadback[1] = 65535 THEN TestReadback[1] := 0;
ELSE TestReadback[1] := TestReadback[1] + 1; END_IF;
TestReadback[2] := Command[0];
TestReadback[3] := Command[1];
TestReadback[4] := BOOL_TO_UINT(Unsafe);
FOR i := 0 TO 12 DO TestReadback[5+i] := Status[i]; END_FOR;
