"""The editor link (D18), with no transport bound to a UI: ``protocol`` (the JSON-RPC
dispatcher), ``discovery`` (where a running link listens), ``client`` (a standard-library
client), ``focus`` (what the editor has selected) and ``mcp`` (the stdio MCP server for Claude
Code). A host supplies the listening transport (qt-graphkit-app's ``rpc.server``, on Qt)."""
