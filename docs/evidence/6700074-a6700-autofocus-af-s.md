# E6700074 - ILCE-6700 simulator: single-shot autofocus (AF-S) locks on the test scene

**Date:** 2026-12-30 · **Type:** CP lens, focus detection and exposure statistics models; co-sim runs.

**AF-S selected through the menu brings the lens to the scene's position and shows a steady green dot, in one run.
AF-C is open.** Emulators `a6700-int` at `9898120` (the autofocus commits are in since `6b210df`; local).

Labels: [O] observed in a run, dump or source; [O-neg] negative observation; [I] inferred; [A] assumed; [U] unknown.

## 1 Result

- [O] Run `int-af3-7`: the lens rests at the test scene's focus position, green dot without arcs, an AF-S photo,
  three quick shots and an MF shot on the card (ARW and JPEG each). AF runs need `--set cp:cp-lens-mf=off`.

## 2 Contracts

- [O] The lens reports its focus depth in per-V block `0x42`; without it the CP plans its scan in wrong units
  (`e601d36`). Depth, range (`0x1380` to `0x1980` in the lens's own position units) and the focus curve, about one
  record step wide, are own values [A]. The earlier basis of the range, "263 depth units of the real lens"
  (`4453765`), was withdrawn: the real range is [U].
- [O] The scan of command `0x1F` moves at its commanded speed per sensor frame (`465935b`, `d6dbb5f`); item `0x3C`
  is a signed speed (16 times the scan speed) that drives the move to the peak (`a00114d`); `0x1D` with flags type 3
  is a move by a distance in the depth unit (`6b210df`). [O] The `0x1F` direction bit is honoured (`bab4be3`).
- [O] Focus detection gives one record per sensor frame (every `SVR + 1` camera V) (`05ddfa5`, `f627d35`). The
  result registers are read by field kind: sums the CP adds over the areas read 0, the others follow one focus curve,
  12-bit level registers peak at their limit (`a6f6fb9`); level and count registers follow the contrast at the
  current exposure (`b737825`, `defec11`). Which register feeds which of the CP's series is [O code] for two of them,
  [I] for the rest.
- [O] The OPD job writes the EC result block's eight area sums (`fd9ba7f`, `1632e44`); the block lies at a fixed
  offset from the output area the CP names in `0xF35917DC` (`b09bea5`). Without them the exposure jumped by several
  hundred times at the half press (`int-bv-1` shows it gone).
- **Stand-in [A]:** the rectangles and the gain byte of those sums are read from fixed CP RAM addresses
  (firmware v2.00 only). No register or descriptor source is modelled for them.

## 3 Refuted

- [O-neg] The exposure jump after the half press is not caused by the scan result or its speed (`int-af-4`).
- [O-neg] A frame-id or counter gate in the OPD buffer does not stop the exposure level path; the AF state does not
  run that path, so the firmware's key is held from the press (`int-afp-1`).
- [O-neg] One record per frame alone does not give a contrast peak (`int-af-1`): sums too large, the missing focus
  depth and the exposure block all had to be right.

## 4 Open

- AF-C: the scan runs and the CP finds the focus, but the lens stops past it and no move back follows. [O] In AF-S the
  AF state byte (+0x17C) goes to 6, which issues the move; in AF-C it goes to 5, whose function (`0x9B6AF0`) returns
  each time because its arm byte (+0x162) is 0. [O code] The byte is armed when `0x1A5FA25` is not 0, or when word
  +0x238 of the object at `0x15C1B98` is `0x15`; neither happened in `int-af3-4`. [U] what the two mean. That AF-C needs
  phase detection is unproven: no code was seen asking for a phase result, and none of our inputs is shown to be wrong.
- Release lag: solved on 2026-12-30 (emulators `a6700-int` at `550089f`), see section 5.
- The panel is black for about 2 s during the second AF-S scan; the focus frame's colour during AF is unchecked [U];
  manual focus by the ring is untested with the new range.

## 5 Release lag of the first shot

- [O] Before a shot that follows a half press, the CP waits until the aperture the lens reports equals the aperture it
  asked for, and gives up after 120 V (about 2 s). The value is per-V block `0x00` of the lens, bytes +0 and +5; the
  model sent zeros there. It is not a frame number and not block `0x45`, as two earlier readings had it [O-neg].
- [O] Run `int-af8-1` (`550089f`): full press to capture request 125, 464, 99, 102 and 99 ms (before: about 2.06 s for
  the first shot), five ARW and JPEG pairs on the card. [U] why the second press takes 464 ms.
- [O] The eight area rectangles of the exposure sums stand at a fixed offset in the output area that `0xF35917DC` names
  (`f497d5c`), equal to the CP's own table in a run and in the real RAM dump. That replaces the fixed address of
  section 2 for the rectangles; the gain byte is still read from a fixed CP RAM address [A].
- [O] A live shutter past the frame's end takes the frame length from the sync generator (`6272ffb`); [I] the contract.
- Panel frames before 30.8 s of this run were not kept, so the length of the black phase of the first shots is [U].
