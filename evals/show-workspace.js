// promptfoo test transform: appends the files an agent left in its workspace
// to its reply, so each llm-rubric grader sees what the agent wrote.
const fs = require('node:fs');
const path = require('node:path');

const SKIPPED = new Set(['.git', '.claude', '.agents', 'node_modules']);
const FILE_LIMIT = 20000;
const TOTAL_LIMIT = 60000;

function listFiles(dir, base = dir) {
  return fs
    .readdirSync(dir, { withFileTypes: true })
    .flatMap((entry) => {
      if (SKIPPED.has(entry.name)) return [];
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) return listFiles(full, base);
      return entry.isFile() ? [path.relative(base, full)] : [];
    })
    .sort();
}

module.exports = (output, context) => {
  const dir = context?.metadata?.workingDir;
  if (!dir || !fs.existsSync(dir)) return output;

  let shown = '';
  for (const name of listFiles(dir)) {
    const text = fs.readFileSync(path.join(dir, name), 'utf8').slice(0, FILE_LIMIT);
    shown += `\n\n### ${name}\n\n${text}`;
    if (shown.length > TOTAL_LIMIT) break;
  }
  return shown ? `${output}\n\n## Files in the working directory${shown}` : output;
};
