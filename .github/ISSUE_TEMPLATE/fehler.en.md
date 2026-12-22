---
name: Report a bug (English)
about: Something behaves differently from how it is described
title: ''
labels: fehler
assignees: ''
---

<!--
PLEASE READ FIRST: two things are different here than elsewhere.

1. RULE 3. No real project data belongs in this form: no IFC files, no plans, no
   renderings from real commissions, no names of offices, clients or projects, not even in
   paths or file names. And NO absolute path that contains a user name. Replace it with
   <user> before you paste anything. It happens most often in error messages: a traceback
   brings the full script path with it, and the name is in there.

2. A SECURITY VULNERABILITY DOES NOT BELONG HERE. See SECURITY.md.

You may write in English. The interface of Visbox shows German labels; please quote them
as they appear on screen.
-->

## What you expected

<!-- One sentence. -->

## What happened instead

<!-- One sentence, plus the error message or the measured value, word for word. -->

## Measured or suspected?

<!--
This project keeps the two apart, in error messages too. Both are welcome; only mixing
them up is expensive. Please tick one. The boxes are outside these comments because GitHub
does not show the content of a comment to anyone.
-->

- [ ] **Measured**: I ran it, and the number above is in the result as written.
- [ ] **Suspected**: I noticed it, I did not check it by calculation.

## How to reproduce it

<!--
As small as possible. If geometry is needed, use the synthetic one. The repository
contains no IFC file, it is generated:

    python3 tools/make_test_ifc.py build/testbau.ifc

1.
2.
3.
-->

## Environment

| | |
|---|---|
| Visbox version | <!-- `visbox --version`; without the installed package: commit or date --> |
| Operating system and hardware | <!-- e.g. Ubuntu 24.04, 32 GB; macOS 15, M1 Max --> |
| Graphics card | <!-- model and memory, e.g. RTX 4090, 24 GB; or: none --> |
| Python | <!-- python3 --version --> |
| Blender | <!-- blender --version, if involved --> |
| IFC environment (`.venv-ifc`) set up? | <!-- yes / no --> |
| GPU and model weights present? | <!-- yes / no --> |

<!--
The last line matters more than it looks: the tests and the whole QA chain run without a
GPU. A bug that appears ONLY with weights sits in a different corner of the program than
one that also appears without them.
-->

Output of `visbox --version` and `visbox --selbsttest` (the self-test). The self-test names
folders whose path contains your user name; this line (Linux, macOS) replaces it:
`visbox --selbsttest | sed "s#$HOME#~#g; s#/$(id -un)#/<user>#g"`

```
(paste here)
```

**Paths containing a user name and real project data do not belong here:** copy
only the output, not the command line (it shows your user and computer name), and read it
through before you submit it (Rule 3).

## Where it happened

<!-- Tick what applies. It tells us who has to look. -->

- [ ] Geometry side: IFC → glb, Blender, camera, framing
- [ ] Image model stage (needs weights)
- [ ] Measurement and gates: geometry QA, style gate, thresholds
- [ ] Job path: jobs, results, pick-up
- [ ] Library and import (Rule 4)
- [ ] I do not know

## If a measurement is involved

<!--
Three answers are possible here, and they mean different things:

  bestanden        (passed) the gate checked and let it through
  durchgefallen    (failed) the gate checked and blocked it
  None             NOT MEASURED: the gate did not check at all

If you got a `None` where you expected a number, that is often not a bug but the right
answer. Write down what you expected all the same: if the measurement should have taken
place, it is one.
-->

## Anything else

<!-- Whatever fits nowhere. Rather too much than too little, but without real data. -->
