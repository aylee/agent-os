# Tooling Setup

Agent-OS needs only a filesystem and a file-capable agent. Everything in this
guide is optional convenience.

## Runtime model

Canonical policy and state are runtime-neutral:

- AGENTS.md and docs/ define the contract,
- .agents/skills/ contains canonical project skill sources,
- .claude/skills/ contains generated Claude Code projections,
- docs/generic-agent-guide.md is the fallback for other agents.

Claude Code and Codex are first-class adapters over the same files. Runtime
UX differs, but neither runtime owns the workspace.

## Claude Code

Follow Anthropic's current official installation instructions, then open the
Agent-OS root with claude. Claude-specific metadata belongs in generated
adapters; shared policy stays neutral.

## Codex

Follow OpenAI's current official installation instructions, then open the
Agent-OS root with codex. Codex reads AGENTS.md and project skills from the
canonical Agent Skills surface.

## Other agents

Open the Agent-OS root and instruct the agent to read AGENTS.md and
docs/generic-agent-guide.md. Do not claim full runtime parity until its state
read/write and safety behavior has been tested.

## Optional Brewfile

The root Brewfile contains command-line tools that can improve terminal use
on macOS. Install it only after reviewing its contents:

~~~bash
brew bundle --file=Brewfile
~~~

The optional tools include fast search, Markdown rendering, JSON processing,
GitHub workflow support, file navigation, and a terminal emulator. None is a
core Agent-OS dependency.

## Dotfiles

library/dotfiles/ contains optional configuration examples. It is not the
canonical home for skills, state, or policy.

Review and copy individual settings you want. Do not blindly symlink over an
existing global runtime configuration. Public setup must never overwrite
user-global settings or delete skills it does not own.

Machine-specific runtime settings should remain outside the portable
workspace unless the tracked file is explicitly a secret-free example.

## External local state

agent-os.yaml provides a non-secret local-state key. Runtime adapters use it
to resolve an external directory for:

- credentials and integration tokens,
- raw transcripts,
- indexes and caches,
- locks and temporary files,
- verbose runtime logs.

Resolution rules are in docs/state-protocol.md. The path must not resolve
inside the Agent-OS root, and the portable workspace must not depend on a
symlink to it.

## Optional integrations

Notion, Slack, issue trackers, and Google Workspace can supply context or
receive finished artifacts. They are adapters, not owners of Agent-OS current
state.

For any integration:

1. Grant the minimum required access.
2. Store credentials in the runtime's secret mechanism or external local
   state.
3. Keep a secret-free example configuration when useful.
4. Make portable files understandable when the integration is offline.
5. Ask before writing or publishing to an external system.

## Git and GitHub

Git adds local history; GitHub adds collaboration, issues, pull requests, and
releases. Neither is required for core operation.

Agents may inspect Git when it exists. They must not infer permission to
commit, push, rewrite history, or open a pull request from a request to update
Agent-OS state.

## Security checklist

- Keep the portable root free of credentials and private tokens.
- Disable portable raw transcript export by default.
- Review generated runtime permissions.
- Avoid broad global install or deletion behavior.
- Back up local secrets separately and with encryption when they must be
  retained.
- Treat synchronized folders as shared surfaces whose provider and account
  administrators may be able to access stored files.
