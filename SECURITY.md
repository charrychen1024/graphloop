# Security

GraphLoop runs AI agents that can execute shell commands and modify files. Treat it as untrusted automation:

- run it in an isolated worktree, container, or throwaway sandbox;
- do not give it production credentials or a primary checkout;
- review `orca/graphloop/team.json`, the role prompts, and the target project's permissions before starting;
- keep model/provider credentials in the agent's own configuration, never in this repository.

If you find a security issue, do not open a public issue with credentials, tokens, private paths, or exploit details. Contact the repository owner through GitHub and use a private security advisory if available.
