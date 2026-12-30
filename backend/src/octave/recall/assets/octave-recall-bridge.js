#!/usr/bin/env node
// octave-recall-bridge — the recall MCP server for PAIRED DEVICE homes.
//
// Device pi homes cannot spawn Octave's Python recall server (that
// interpreter lives on the server), so pi talks instead to this ~100-line
// stdio MCP shim. It forwards the three recall tools to the Octave
// backend (POST /api/devices/recall) with the device token; memory and
// embeddings stay server-side. Shipped inside the home bundle by
// PiRuntime.device_bundle; mcp.json points at:
//   command: node, args: ["octave-recall-bridge.js"]
//   env: OCTAVE_SERVER_URL, OCTAVE_DEVICE_TOKEN
//
// Protocol: newline-delimited JSON-RPC 2.0 over stdio (MCP stdio).

const SERVER = process.env.OCTAVE_SERVER_URL;
const TOKEN = process.env.OCTAVE_DEVICE_TOKEN;
if (!SERVER || !TOKEN) {
  console.error("octave-recall-bridge: OCTAVE_SERVER_URL and OCTAVE_DEVICE_TOKEN are required");
  process.exit(1);
}

// Pairing happens over whatever scheme the browser used (often plain http),
// and the public host then 308-redirects to https — but undici strips the
// Authorization header when following that redirect → 401 "unknown device
// token". Upgrade PUBLIC hosts straight to https; leave LAN/localhost on
// whatever they were given (no TLS there).
function apiBase() {
  let s = SERVER.replace(/\/+$/, "");
  if (/^http:\/\//i.test(s)) {
    const host = new URL(s).hostname;
    const isPrivate = /^(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|[0-9a-f:]+%)/i.test(host)
      || host.endsWith(".local") || host.endsWith(".lan");
    if (!isPrivate) s = s.replace(/^http:/i, "https:");
  }
  return s;
}

const TOOLS = [
  {
    name: "recall_memory",
    description:
      "Semantic search over the user's memory vault. Returns the closest memories with distances.",
    inputSchema: {
      type: "object",
      properties: {
        query: { type: "string", description: "what you are looking for, as a sentence" },
        kind: { type: "string", description: "optional filter (note, preference, skill, prompt, session_summary, transcript_chunk)" },
        limit: { type: "number", description: "max results (default 5)" },
      },
      required: ["query"],
    },
  },
  {
    name: "remember",
    description:
      "Store a durable memory (object locations, purchases, people, routines). Re-statements should upsert under the SAME name.",
    inputSchema: {
      type: "object",
      properties: {
        name: { type: "string" },
        content: { type: "string" },
        kind: { type: "string", description: "note (default), preference, skill, prompt" },
      },
      required: ["name", "content"],
    },
  },
  {
    name: "list_memories",
    description: "List recent memories (newest first), optionally filtered by kind.",
    inputSchema: {
      type: "object",
      properties: {
        kind: { type: "string" },
        limit: { type: "number" },
      },
    },
  },
  {
    name: "list_agents",
    description:
      "List the agent definitions available in this household (named personas pickable per session). Use before create_agent to avoid duplicating an existing name.",
    inputSchema: { type: "object", properties: {} },
  },
  {
    name: "list_model_tags",
    description:
      "List the model capability tags defined in Settings. create_agent requires at least one of these to exist; this is how you discover valid tag names.",
    inputSchema: { type: "object", properties: {} },
  },
  {
    name: "create_agent",
    description:
      "Create a new agent definition (owner-only): a named persona the user can pick per session, bound to model capability tags with an optional custom prompt.",
    inputSchema: {
      type: "object",
      properties: {
        name: { type: "string", description: "human-readable agent name, 1-64 chars" },
        model_tags: {
          type: "array",
          items: { type: "string" },
          description: "capability tags that already exist in Settings (see list_model_tags); at least one",
        },
        prompt: { type: "string", description: "optional system-prompt text for this agent" },
      },
      required: ["name", "model_tags"],
    },
  },
  {
    name: "update_agent",
    description:
      "Update one existing agent definition (owner-only). agent_id from list_agents; prompt replaces the system prompt (empty string clears it); model_tags is a FULL replacement of the tag set — every name must already exist (see list_model_tags). The agent keeps its id and name; changes apply from the next session.",
    inputSchema: {
      type: "object",
      properties: {
        agent_id: { type: "string", description: "id shown by list_agents" },
        prompt: { type: "string", description: "replacement system-prompt text; \"\" clears it" },
        model_tags: {
          type: "array",
          items: { type: "string" },
          description: "FULL new tag set (not a merge); omit to keep current tags",
        },
      },
      required: ["agent_id"],
    },
  },
  {
    name: "delete_agent",
    description:
      "Delete an agent definition (owner-only, two-step). First call returns a warning and the impact summary; call again with confirmed=true to delete. Sessions it served are kept (agent reference is cleared).",
    inputSchema: {
      type: "object",
      properties: {
        agent_id: { type: "string", description: "id shown by list_agents" },
        confirmed: { type: "boolean", description: "must be true on the second call" },
      },
      required: ["agent_id"],
    },
  },
  {
    name: "list_agent_results",
    description:
      "List completed agent results (session summaries), newest first. Each result: title, summary, the agent that ran it, and when it completed. Use agent_name to request one agent's results; omit to see everything. This is how you request results from other agents.",
    inputSchema: {
      type: "object",
      properties: {
        agent_name: { type: "string", description: "optional: only that agent's results" },
        limit: { type: "number", description: "max results (default 10, capped at 25)" },
      },
    },
  },
  {
    name: "get_agent_result",
    description:
      "Fetch one agent result in full by session id (from list_agent_results): title, full summary text, agent, model, timestamp. If the session has no recorded result yet you get a sentence saying so.",
    inputSchema: {
      type: "object",
      properties: {
        session_id: { type: "string", description: "session id from list_agent_results" },
      },
      required: ["session_id"],
    },
  },
  {
    name: "send_agent_message",
    description:
      "Send a direct note to another agent (agent-to-agent messaging). Durable, not live: the recipient sees it at their next session start (auto-injected) or mid-session via read_agent_inbox. For anything the user must see now, say it in your reply instead.",
    inputSchema: {
      type: "object",
      properties: {
        to_name: { type: "string", description: "the named agent to address (name from list_agents, or its id)" },
        message: { type: "string", description: "one self-contained handoff note (max 4000 chars): context, what you did/found, what you need back" },
        from_name: { type: "string", description: "optional: your own agent name, so the recipient knows who wrote it; omit when speaking as the default assistant" },
      },
      required: ["to_name", "message"],
    },
  },
  {
    name: "read_agent_inbox",
    description:
      "Read a named agent's inbox (messages addressed to them), newest first. Each line: sender, UTC time, the note, delivered/pending state. Use mid-session to check for notes other agents left for you.",
    inputSchema: {
      type: "object",
      properties: {
        agent_name: { type: "string", description: "the agent whose inbox to read (name from list_agents)" },
        limit: { type: "number", description: "max messages (default 15, capped at 50)" },
      },
      required: ["agent_name"],
    },
  },
  {
    name: "find_sessions",
    description:
      "Find the user's chat sessions by title, recorded summary, or recent transcript. Each hit shows session id, agent, host, liveness, and a matching snippet. Send into one with send_to_session; if nothing fits, use start_session.",
    inputSchema: {
      type: "object",
      properties: {
        query: { type: "string", description: "a few distinctive words (topic, name, decision)" },
        limit: { type: "number", description: "max results (default 5, capped at 20)" },
      },
      required: ["query"],
    },
  },
  {
    name: "send_to_session",
    description:
      "Push a message into one of the user's chat sessions. Live steer if the session is running; respawn-with-message if it was idle or crashed. Self-attribute the text (e.g. start with 'From Planner:') so the human sees who sent it.",
    inputSchema: {
      type: "object",
      properties: {
        session_id: { type: "string", description: "session id from find_sessions or start_session (not invented)" },
        message: { type: "string", description: "the full text to deliver" },
      },
      required: ["session_id", "message"],
    },
  },
  {
    name: "start_session",
    description:
      "Create a NEW chat page and open the conversation in it. Use when find_sessions found nothing fitting. message is the first turn — a self-contained brief (who you are, what you need). Returns the session id and a page link for the user.",
    inputSchema: {
      type: "object",
      properties: {
        message: { type: "string", description: "the first turn of the new conversation" },
        title: { type: "string", description: "optional page title" },
        agent_name: { type: "string", description: "which agent to assign (name from list_agents); omit for unassigned" },
        host: { type: "string", description: "pi runner name; omit for this server" },
      },
      required: ["message"],
    },
  },
];

async function callTool(name, args) {
  const res = await fetch(`${apiBase()}/api/devices/recall`, {
    method: "POST",
    headers: {
      "content-type": "application/json",
      Authorization: `Bearer ${TOKEN}`,
    },
    body: JSON.stringify({ tool: name, args }),
  });
  if (!res.ok) {
    const body = await res.text().catch(() => "");
    return `recall bridge error (${res.status}): ${body.slice(0, 300)}`;
  }
  const data = await res.json();
  return data.result ?? "";
}

function respond(id, result) {
  process.stdout.write(JSON.stringify({ jsonrpc: "2.0", id, result }) + "\n");
}

function fail(id, code, message) {
  process.stdout.write(JSON.stringify({ jsonrpc: "2.0", id, error: { code, message } }) + "\n");
}

let buffer = "";
process.stdin.on("data", (chunk) => {
  buffer += chunk.toString("utf8");
  let nl;
  while ((nl = buffer.indexOf("\n")) >= 0) {
    const line = buffer.slice(0, nl).trim();
    buffer = buffer.slice(nl + 1);
    if (!line) continue;
    handle(line).catch((err) => {
      // A dead bridge would hang pi's tool call; answer honestly instead.
      fail(null, -32603, `octave-recall-bridge: ${err.message}`);
    });
  }
});

async function handle(line) {
  let msg;
  try {
    msg = JSON.parse(line);
  } catch {
    return; // not JSON-RPC: ignore
  }
  const { id, method, params = {} } = msg;
  switch (method) {
    case "initialize":
      respond(id, {
        protocolVersion: params.protocolVersion ?? "2024-11-05",
        capabilities: { tools: {} },
        serverInfo: { name: "octave-recall-bridge", version: "0.1.0" },
      });
      return;
    case "notifications/initialized":
    case "notifications/cancelled":
      return; // no-ops
    case "ping":
      respond(id, {});
      return;
    case "tools/list":
      respond(id, { tools: TOOLS });
      return;
    case "tools/call": {
      const tool = TOOLS.find((t) => t.name === params.name);
      if (!tool) return fail(id, -32602, `unknown tool: ${params.name}`);
      const text = await callTool(params.name, params.arguments ?? {});
      respond(id, { content: [{ type: "text", text }] });
      return;
    }
    default:
      if (id !== undefined && id !== null) fail(id, -32601, `method not found: ${method}`);
  }
}
