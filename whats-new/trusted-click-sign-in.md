# Sessions on the Linux server sign in with saved passwords

**Icon:** key.fill

**Kind:** New

On the Linux server, a session now signs in with a password that Chrome saved, and never reads it.

- The new command `claude-window click` gives a real click, so Chrome gives the saved password to the page.
- The session clicks the password field, then the sign-in button: `claude-window click 'input[type=password]'`.
- On a Mac, the session signs in with your password manager, because only the Linux server has this command.

![A sign-in form with a saved password. Click 1 goes on the password field, click 2 on Sign in, and the session is signed in.](trusted-click-sign-in.svg)
