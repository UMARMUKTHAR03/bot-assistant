# Implementation plan

1. Preserve the existing Git checkout, compare the uploaded sources, back up SQLite and inspect the reference timeline.
2. Keep the working Python and SQLite core. Add separate hosted accounts and per-user workspaces. Check migration and isolation on copies.
3. Implement the shared composer, Chat, Work, temporary chats, Dot, browser, calls, Space, coding, plugins and settings. Exercise each integration independently before combining the UI.
4. Test real model and browser workflows, compare layouts, fix regressions and package launchers.
5. Publish the verified revision after the GitHub connector grants write access. Select persistent hosting after the workspace and budget are confirmed. Recheck account and data persistence across a restart on the actual host.
