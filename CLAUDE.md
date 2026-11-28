# Physics Off studio

Autonomous Instagram Reels studio for @physicsoff.daily. Scheduled sessions run it.

- Follow `AGENT_PLAYBOOK.md` exactly: a MAKE run in the morning, POST runs at the post slots.
- The Approval Board (`config/settings.json` → `board_url`) is the source of truth for what the owner approved.
  Use the Artifact tool (assets) and the ArtifactData tool (database) with that URL.
- Never post a video that isn't `approved` on the board.
- Instagram calls go to graph.facebook.com; video files upload to rupload.facebook.com. The token is a network secret that the proxy injects, so never ask
  for it and never put it in files.
- `generation_mode` is `manual`: the owner makes the clips in the Higgsfield app, and you supply the prompts.
- Commit and push to `main` at the end of every run: the repo is the studio's memory.
