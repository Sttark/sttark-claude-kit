---
name: sttark-drawings-and-cad
description: Sttark rules for drawings, CAD models (Onshape), site plans and maps, work from photos, build guides and design rounds. Load before you draw a diagram, plan or layout, change or review a CAD model, place or measure items from photos or a map, write a build guide for a first unit, brief or review a design or layout agent, or hand off an idea that you drew.
---
<!-- sttark-claude-kit-skill: Sttark Claude Kit installs this file and replaces it at each update. Change it in Sttark/sttark-claude-kit, Resources/skills. -->

# Drawings, CAD, photos and build guides

## Corrections

- When the person corrects a fact while you draw, change the drawing first, then the text. Check every drawing for the same mistake before you say it is done.
- Sttark rolls stand on their outside edge, with the axis horizontal: in a top view a roll is a narrow rectangle, not a circle.

## CAD changes

- Before you call a CAD change done, or advise to accept or pay for CAD work, render close-ups of each changed area from two or more directions (hidden and sectioned areas too). Look at each image yourself.
- Check function: chains on sprockets, shafts in bores, bearings against their shoulders, cap flanges on the plate face, nothing through a wall. A match to a source file is not proof.
- Position from the support out: the frame (holes, bores, housings, brackets), then the shaft in it, then the parts on the shaft, then the chains. Never position a part to a part that floats.
- When the person gives an example, find and fix that exact one first and show it. Then fix the other cases of the same kind.
- Give each CAD agent a visual review step, and look at its images yourself before you pass on its result.

## Photos and maps

- Every task with photos starts with the camera: find where each photo was taken and which way it faces, from known landmarks (columns, corners, doors, the ceiling grid, known part sizes). Write it down for each photo. Left and right mean nothing before that.
- Then place or measure items, from two or more photos when you can. Prove each placement: draw the plan back on each photo and look at those overlays yourself. Brief agents to do the same.
- When a drawing joins a model with a map or satellite image, the real image is the truth for shape and place. Place each building by a measured part, not by a corner of an approximate outline. Overlay the drawing on the image at the same scale and check it before you publish.
- Site maps stay north-up.

## Handoffs

- When a task, message, mail or page carries an idea that you drew, attach the drawing.
- When the idea moves or changes over time (signals, sequences, before and after, a process), attach an animated GIF. One way on a Mac: SVG frames, each rendered with `qlmanage -t -s <size>` (a square canvas, or it crops), joined with ffmpeg `palettegen` and `paletteuse`.
- A build or assembly guide has a picture for each step where seeing it helps (orientation, fixtures, connections, motion), not for ordering or booking steps. Show a fixture or jig in a drawing, not only in a word.
- Asana attachments: click "Add attachment", set the file on `input.HiddenFileInput`, then check it with `GET /api/1.0/attachments?parent=<task gid>`.

## First prototypes

- A build guide for a first unit lists only the steps to build it and make it run, plus safety items (such as safety cables). No pass marks, measurement steps, test tools or jigs, unless the person asks or a problem shows. Use the fewest parts.

## Design and layout asks

- A request for a layout or design idea gets a small brief: one rough recommendation, at most two screenshots (desktop, and phone when it matters), about 10 minutes of work. No matrix of states, themes or widths, no new shared parts, and no review loop.
- Before the brief, decide yourself what must stay the same. Maps stay north-up and unchanged, the same on every page.
- In design rounds, start a new review agent for each round. Give it the brief, the round's files and the checklist, not your conclusions. Do not resume the reviewer of an earlier round.
