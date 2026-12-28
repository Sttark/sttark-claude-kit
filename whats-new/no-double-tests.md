# No double tests

**Icon:** checkmark.seal

**Kind:** Better

Code that passed its tests in a pull request goes live without a second run of them.

- After a merge, the checks compare the code on main with the code that the pull request tested.
- When main changed in between, the code is different, and the tests run again.
- To start, do nothing: a session gives each new check workflow this rule from its first version.

![A pull request runs the tests and they pass. After the merge main has the same code, so the tests do not run again, and the build and the release start at once.](no-double-tests.svg)
