#!/bin/bash
# Opens Claude's own sign-in page. Jarvis never sees the password or the sign-in.
# Runs without your Claude Code settings, because those point at another service.
clear; echo "Signing in to Claude for Jarvis. Follow the page that opens in your browser."; echo
env -i HOME="$HOME" USER="$USER" TERM="$TERM" LANG="$LANG" PATH=/opt/homebrew/bin:/usr/bin:/bin /opt/homebrew/bin/claude --setting-sources "" auth login --claudeai && echo && echo "Done. You can close this window. Jarvis will switch to Claude by itself."
