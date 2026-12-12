# Plugins and external tools

The shared `PluginManager` is used by all 11 agents. It supports:

- MCP over local stdio processes and remote Streamable HTTP endpoints;
- REST tools described in the plugin registry;
- agent allow-lists, enable/disable, explicit connect/check/disconnect;
- API Key and OAuth 2.0 authorization;
- encrypted-at-rest credentials, pending confirmations, and a redacted call log.

Plugins are not started or contacted at application startup. Add a plugin in the
Plugins page, assign it to the intended agents, provide credentials if needed,
then explicitly connect it. MCP command fields launch a local process with
`shell=False`; configure only MCP servers you trust. REST and MCP HTTP URLs are
contacted only when an administrator explicitly connects/tests them or an
authorized agent calls a selected tool.

## Required server settings

Set both values in the server environment before using the management UI:

- `PLUGIN_ADMIN_TOKEN`: protects plugin creation, assignment, credentials,
  connection controls, deletion, and call-log access. It must contain at least
  32 characters and is a deployment-level shared secret, not a user account.
- `PLUGIN_SECRET_KEY`: a Fernet key used to encrypt API keys and OAuth tokens in
  `database/plugins.sqlite3`.

Generate them locally (do not share or commit the output):

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Keep the values in the server's ignored `.env` file or a deployment secret
store. Losing or changing `PLUGIN_SECRET_KEY` makes previously stored plugin
credentials unreadable. The API never returns credential values. The UI keeps
the admin token only in the current page and sends it in the
`X-Plugin-Admin-Token` header.

Plugin chat actions require a normal authenticated account session. The server
derives the account identity from `Authorization: Bearer <token>`; browser-
supplied user IDs are not accepted for plugin confirmations.

## Register and authorize

For MCP stdio, provide the executable and argument array. API keys are encrypted
in the registry and exposed to the child only under the configured environment
variable name. For MCP Streamable HTTP, provide its endpoint. For REST, provide
a base URL and a JSON array of tools with `name`, `method`, relative `path`,
`description`, `input_schema`, `keywords`, and `read_only`.

API Key values are saved separately from plugin configuration. OAuth uses the
authorization-code flow with PKCE; store the OAuth client secret first, then
choose **Authorize OAuth**. Access and refresh tokens are encrypted and never
sent back to the browser. OAuth provider endpoints must use HTTPS outside local
development.

## Tool access and confirmations

Only enabled, connected plugins assigned to the selected agent are considered.
The Coordinator filters tools using request text and configured keywords. Add
MCP keyword mappings such as `{"search_weather":["погод"]}` or `keywords` to
REST tool definitions so language-specific requests match accurately. Only
selected tool names and schemas are passed to the agent.

Read-only tools may run when the agent requests them through the internal
`<PLUGIN_CALL>...</PLUGIN_CALL>` protocol. Any tool not explicitly marked
read-only is staged as a pending action and cannot execute until the user
confirms it in the chat. The pending confirmation is one-use, expires after ten
minutes, and is bound to the requesting user.

Call history contains a hashed user reference and redacted/truncated
input/output. It is not a substitute for provider-side audit records.
