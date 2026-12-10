# Fast checks on a pull request

**Icon:** timer

**Kind:** New

Sessions keep the checks on a pull request under about 3 minutes, and fix slow or unstable checks.

- The jobs run at the same time, and browser tests run in the Playwright image, with no apt install.
- A session makes an unstable test wait for its real condition, and does not hide it with a retry.
- To start, do nothing: in each Sttark web app, a session uses the Kit's shared workflow, `app-tests.yml`.

![The unit tests, the checks and four browser test shards run at the same time, and the one required check, checks, ends before 3 minutes. No apt install in CI, and no retry that hides an unstable test.](fast-pull-request-checks.svg)
