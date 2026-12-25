TestOS 0.2.0-alpha.2 · Windows x64 developer preview

- The desktop Settings page now checks for signed Alpha updates. Background downloads are off by default. You decide when to restart.
- Use one project connection for approved checks, failure evidence and separately approved retests in Codex, WorkBuddy or OpenClaw.
- The installed MCP command follows your active version. After upgrading from alpha.1, run TestOS-Connect.cmd once and replace only the testos entry in your assistant.

Save your work, finish tests and recovery, disconnect assistants and exit TestOS before running Setup. Keep alpha.1 installed for rollback. Portable users should extract the ZIP to a separate folder and update the client path. Do not overwrite your older folder.

This experimental package is not Authenticode-signed. Verify the SHA-256 checksums. The in-app updater checks a separate release signature and installer hash. External clients, clean Windows and customer workflows still need independent trials.
