#!/bin/zsh
# Removes Sttark Claude Kit and everything it set up: the hooks in Claude Code's settings, the Chrome
# approver, the server for Claude app sessions if it was turned on from the app, and the orchestrator skills
# and agents it put in ~/.claude. Leaves the logs.
# Kit on your phone first, while the app is here: unlink this Mac (when the server answers in 10 seconds) and drop its key
for A in /Applications/SttarkClaudeKit.app ~/Applications/SttarkClaudeKit.app; do
  [[ -x $A/Contents/MacOS/SttarkClaudeKit ]] && { "$A/Contents/MacOS/SttarkClaudeKit" --phone-unlink; break; }
done
security delete-generic-password -s com.sttark.sttark-claude-kit.phone >/dev/null 2>&1
H="$HOME/Library/Application Support/SttarkClaudeKit/hooks/install-hooks.py"
[[ -f $H ]] && /usr/bin/python3 "$H" --remove
for label in com.sttark.chrome-approver com.sttark.claude-rc com.sttark.claude-profile-sync com.sttark.claude-stable com.sttark.claude-file-links; do
  launchctl bootout gui/$(id -u)/$label 2>/dev/null
  rm -f ~/Library/LaunchAgents/$label.plist
done
pkill -x SttarkClaudeKit 2>/dev/null || true
rm -rf ~/.local/share/claude/stable ~/.local/bin/claude-window ~/.local/bin/claude-link ~/.local/bin/claude-limit-wait ~/.local/bin/claude-limit-mode ~/.local/bin/claude-notify ~/.local/bin/claude-wait ~/.local/bin/claude-daylog ~/.local/bin/claude-open ~/.local/bin/claude-show
rm -rf ~/Applications/SttarkClaudeKit.app /Applications/SttarkClaudeKit.app "$HOME/Library/Application Support/SttarkClaudeKit"
echo "Removed. Sessions keep whatever effort they have now."
