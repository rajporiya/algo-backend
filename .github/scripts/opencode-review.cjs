const fs = require("node:fs");

const MAX_FINDINGS = 20;
const SEVERITIES = new Set(["critical", "high", "medium", "low"]);

function requiredText(value, name, maxLength) {
  if (typeof value !== "string" || !value.trim()) {
    throw new Error(`OpenCode returned an invalid ${name}`);
  }
  return value.trim().slice(0, maxLength);
}

function readResponse(filename) {
  const messages = new Map();
  const lines = fs.readFileSync(filename, "utf8").split(/\r?\n/);

  for (const line of lines) {
    if (!line.trim()) continue;
    let event;
    try {
      event = JSON.parse(line);
    } catch {
      continue;
    }
    if (event.type !== "text" || typeof event.part?.text !== "string") continue;
    const messageID = event.part.messageID || "default";
    messages.set(messageID, (messages.get(messageID) || "") + event.part.text);
  }

  const response = [...messages.values()].at(-1)?.trim();
  if (!response) throw new Error("OpenCode returned no review text");
  return response;
}

function parseReport(response) {
  const withoutFence = response
    .replace(/^```(?:json)?\s*/i, "")
    .replace(/\s*```$/, "")
    .trim();
  const candidates = [withoutFence];
  const firstBrace = withoutFence.indexOf("{");
  const lastBrace = withoutFence.lastIndexOf("}");
  if (firstBrace >= 0 && lastBrace > firstBrace) {
    candidates.push(withoutFence.slice(firstBrace, lastBrace + 1));
  }

  let report;
  for (const candidate of candidates) {
    try {
      report = JSON.parse(candidate);
      break;
    } catch {
      // Try the next representation.
    }
  }
  if (!report || typeof report !== "object" || !Array.isArray(report.findings)) {
    throw new Error("OpenCode did not return the requested JSON review");
  }

  const findings = report.findings.slice(0, MAX_FINDINGS).map((finding, index) => {
    if (!finding || typeof finding !== "object") {
      throw new Error(`OpenCode returned invalid finding ${index + 1}`);
    }
    const line = Number(finding.line);
    if (!Number.isInteger(line) || line < 1) {
      throw new Error(`OpenCode returned an invalid line for finding ${index + 1}`);
    }
    const requestedSeverity = String(finding.severity || "medium").toLowerCase();
    return {
      severity: SEVERITIES.has(requestedSeverity) ? requestedSeverity : "medium",
      title: requiredText(finding.title, `title for finding ${index + 1}`, 200),
      path: requiredText(finding.path, `path for finding ${index + 1}`, 500)
        .replace(/\\/g, "/")
        .replace(/^\.\//, ""),
      line,
      body: requiredText(finding.body, `body for finding ${index + 1}`, 12000),
    };
  });

  return {
    summary: typeof report.summary === "string" ? report.summary.trim().slice(0, 5000) : "",
    findings,
    totalFindings: report.findings.length,
  };
}

function rightSideLines(patch) {
  const lines = new Set();
  let newLine = 0;

  for (const row of String(patch || "").split("\n")) {
    const hunk = row.match(/^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
    if (hunk) {
      newLine = Number(hunk[1]);
      continue;
    }
    if (!newLine || row.startsWith("\\")) continue;
    if (row.startsWith("+") && !row.startsWith("+++")) {
      lines.add(newLine);
      newLine += 1;
    } else if (row.startsWith(" ")) {
      lines.add(newLine);
      newLine += 1;
    }
  }

  return lines;
}

function findingBody(finding) {
  const severity = finding.severity[0].toUpperCase() + finding.severity.slice(1);
  return `**${severity} — ${finding.title}**\n\n${finding.body}`;
}

module.exports = async function publishReview({ github, context, core }) {
  const report = parseReport(readResponse(process.env.REVIEW_OUTPUT));
  const pullRequest = context.payload.pull_request;
  const owner = context.repo.owner;
  const repo = context.repo.repo;
  const comments = [];
  const generalFindings = [];

  if (report.findings.length > 0) {
    const files = await github.paginate(github.rest.pulls.listFiles, {
      owner,
      repo,
      pull_number: pullRequest.number,
      per_page: 100,
    });

    for (const finding of report.findings) {
      const file = files.find((candidate) => candidate.filename === finding.path);
      if (file && rightSideLines(file.patch).has(finding.line)) {
        comments.push({
          path: finding.path,
          line: finding.line,
          side: "RIGHT",
          body: findingBody(finding),
        });
      } else {
        generalFindings.push(`${findingBody(finding)}\n\nLocation: ${finding.path}:${finding.line}`);
      }
    }
  }

  let body = report.summary ||
    (report.totalFindings === 0
      ? "OpenCode found no actionable issues."
      : `OpenCode found ${report.totalFindings} actionable issue(s).`);
  if (generalFindings.length > 0) {
    body += `\n\n### Additional findings\n\n${generalFindings.join("\n\n---\n\n")}`;
  }
  if (report.totalFindings > report.findings.length) {
    body += `\n\n${report.totalFindings - report.findings.length} additional finding(s) were omitted.`;
  }

  await github.rest.pulls.createReview({
    owner,
    repo,
    pull_number: pullRequest.number,
    commit_id: pullRequest.head.sha,
    event: "COMMENT",
    body: body.slice(0, 60000),
    comments,
  });

  if (report.totalFindings > 0) {
    core.setFailed(
      `OpenCode found ${report.totalFindings} actionable issue(s). See the pull request review comments.`,
    );
    return;
  }
  core.info("OpenCode found no actionable issues");
};
