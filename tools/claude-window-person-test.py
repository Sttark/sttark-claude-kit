#!/usr/bin/env python3
"""What the person does while claude-window works, windows with no record, and a Chrome that does not run: the second half
of claude-window-front-test.py, which has the checks. Each half has a screen of its own on GitHub, so they run at the
same time. On a person's Mac it skips."""
import os, runpy

runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'claude-window-front-test.py'), init_globals={'PERSON': True}, run_name='__main__')
