---
name: Wish or suggestion (English)
about: Something should be added or changed
title: ''
labels: wunsch
assignees: ''
---

<!--
PLEASE READ FIRST, otherwise the suggestion costs you more time than it brings:

* Visbox is a student thesis (Vertiefungsarbeit), due at the end of February 2027. What is on
  the plan has priority (docs/PLAN_BIS_FEBRUAR_2027.md, German). A good suggestion can stay
  open without anything being wrong with it. From 1 February 2027 no new feature is added.
* The first target device is a home PC with a graphics card. A laptop (MacBook M1 Max)
  comes after that. Say on which device you need the wish.
* Rule 3: no real project data, no names of offices, clients or projects, no absolute
  paths containing a user name.

You may write in English.
-->

## Which problem does it solve?

<!--
The problem, not the solution. A suggestion that names only the solution cannot be weighed
against another one, and that is exactly what has to happen here.
-->

## What does it look like once it is there?

<!-- A sequence of two or three steps. What does the user do, what happens? -->

## How would you MEASURE that it really works?

<!--
The most important question in this form, and the most common reason why a suggestion gets
stuck here.

This project depends on every statement having a measured value behind it. "Looks better" is
not a measurement. "In 12 of 12 cases the value falls below the threshold where it was above
it before" is one.

If you cannot measure it, write that down. A named gap is better than one that looks like
completeness, and sometimes that is the very core of the task.
-->

## And the counter-check?

<!--
How would you notice that the measurement shows nothing at all?

On 18.09.2026 this project lost its geometry check for exactly that reason: the images
passed the threshold, but they also passed it against the depth map of a completely
different building. A check that also lets the wrong answer through has not confirmed the
right one.
-->

## Does it touch one of the four rules?

<!--
The rules are in CLAUDE.md and in CONTRIBUTING.md (German). Please check for yourself and
tick. The boxes are outside this comment because GitHub does not show the content of a
comment to anyone.
-->

- [ ] **Rule 1**: A new dependency? Then please give name, version and LICENCE here, and
      where you looked it up (primary source, not a secondary one). Only MIT, BSD,
      Apache-2.0 or MPL-2.0. No GPL, no AGPL, not even as an option. Model weights count
      too: non-commercial is excluded, and a LoRA inherits the licence of its base model.
- [ ] **Rule 2**: Does it need Blender in the same process (`import bpy`)? Then it is not
      possible this way. As a subprocess it is.
- [ ] **Rule 3**: Does it need real project data in the repository? Then it is not possible
      this way.
- [ ] **Rule 4**: Can it only be reached through the interface? Then the way in from Python
      is missing. What can only be reached by a click does not exist.
- [ ] None of them.

## What it should explicitly NOT be

<!--
The boundary. It keeps a suggestion from turning, while being built, into something other
than what was agreed.
-->

## Does it already half exist?

<!--
If you looked: where, and why it is not enough. If not: that is fine too, then say so here.
-->
