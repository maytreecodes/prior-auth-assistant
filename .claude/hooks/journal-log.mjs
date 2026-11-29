// Appends an evidence line to docs/journal/activity.jsonl for every
// prompt Maitri sends and every file Claude creates or edits.
// Wired up in .claude/settings.json. Never blocks Claude: always exits 0.
import { appendFileSync, mkdirSync } from "node:fs";
import { join } from "node:path";

let raw = "";
process.stdin.on("data", (chunk) => (raw += chunk));
process.stdin.on("end", () => {
  try {
    const input = JSON.parse(raw || "{}");
    const projectDir = process.env.CLAUDE_PROJECT_DIR || input.cwd || process.cwd();
    const entry = {
      ts: new Date().toISOString(),
      session: input.session_id,
      event: input.hook_event_name,
    };

    if (input.hook_event_name === "UserPromptSubmit") {
      entry.actor = "human";
      entry.prompt = input.prompt;
    } else {
      entry.actor = input.agent_type ? `claude:${input.agent_type}` : "claude";
      entry.tool = input.tool_name;
      entry.file = input.tool_input?.file_path;
    }

    const dir = join(projectDir, "docs", "journal");
    mkdirSync(dir, { recursive: true });
    appendFileSync(join(dir, "activity.jsonl"), JSON.stringify(entry) + "\n");
  } catch {
    // Logging must never break the session.
  }
  process.exit(0);
});