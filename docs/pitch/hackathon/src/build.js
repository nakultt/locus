const pptxgen = require("pptxgenjs");
const { C, F } = require("./theme");
const L = require("./lib");

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE";
pres.author = "Nakul";
pres.company = "Locus";
pres.title = "Locus — two modes, one pipeline";

// Counted from the repository. See ../README.md for how each one is measured.
const N = require("./numbers.json");

const S = () => pres.addSlide();

// ===========================================================================
// 1 · TITLE
// ===========================================================================
let s = S();
s.background = { color: C.dark };

L.eyebrow(s, "HACKATHON SUBMISSION", 0.75, 1.42, 6.5, C.kraft);
s.addText("Locus", {
  x: 0.7, y: 1.82, w: 7.2, h: 1.35,
  fontFace: F.display, fontSize: 74, bold: true, color: C.inkOnDk,
  margin: 0, valign: "middle",
});
s.addText("An AI teammate that takes a software ticket from assigned to tested and done.", {
  x: 0.75, y: 3.3, w: 6.6, h: 0.95,
  fontFace: F.body, fontSize: 24, color: C.kraft,
  margin: 0, lineSpacingMultiple: 1.22,
});
s.addText("Two modes. One pipeline. Code analysis runs on local models by default.", {
  x: 0.75, y: 4.5, w: 6.6, h: 0.36,
  fontFace: F.body, fontSize: 14, italic: true, color: C.mutedDk, margin: 0,
});

// headline proof strip
const proof = [["9", "steps automated\nper work item"], [N.tests, "automated\ntests"],
                ["8", "tools\nconnected"], ["3", "coding agents\nsupported"]];
proof.forEach(([v, k], i) => {
  L.stat(s, 0.78 + i * 1.72, 5.35, 1.6, v, k, { dark: true, size: 30, color: C.coral });
});

// two-lane mark
s.addShape(pres.ShapeType.ellipse, {
  x: 8.55, y: 2.05, w: 1.45, h: 1.45,
  fill: { color: C.dark2 }, line: { color: C.mutedDk, width: 1.25 },
});
s.addText("You write\nthe code", {
  x: 8.55, y: 2.05, w: 1.45, h: 1.45, fontFace: F.body, fontSize: 14, bold: true,
  color: C.inkOnDk, align: "center", valign: "middle", margin: 0,
});
L.chip(s, pres, 8.55, 4.05, 1.45, "AI writes\nthe code", C.coral, C.dark, 12);
s.addShape(pres.ShapeType.line, { x: 10.0, y: 2.78, w: 1.05, h: 0.92, line: { color: C.mutedDk, width: 1.25 } });
s.addShape(pres.ShapeType.line, { x: 10.0, y: 3.7, w: 1.05, h: 1.05, flipV: true, line: { color: C.coral, width: 1.25 } });
s.addText("Reviewed\nTested\nClosed", {
  x: 11.05, y: 2.7, w: 1.9, h: 2.0, shape: pres.ShapeType.roundRect,
  fill: { color: C.dark2 }, line: { color: C.kraft, width: 1 }, rectRadius: 0.1,
  fontFace: F.body, fontSize: 17, bold: true, color: C.inkOnDk,
  align: "center", valign: "middle", charSpacing: 1.4, margin: 0,
});
s.addNotes("Locus takes a ticket from the moment it is assigned to the moment testing signs it off. Two modes: you write the code, or the agent does. Everything behind that is the same pipeline. By default, the models that analyse your code run on your own hardware.");

// ===========================================================================
// 2 · THE IDEA IN ONE PICTURE
// ===========================================================================
s = S();
s.background = { color: C.cream };
L.title(s, "One AI teammate for the whole ticket, not only the code.");
L.sub(s, "A ticket is done when a tester says it works. Locus carries it all the way there.", { size: 17 });

const path = ["Ticket\nassigned", "Code\nwritten", "Code\nreviewed", "Change\nmerged", "Tested by\na person", "Ticket\nclosed"];
path.forEach((p, i) => {
  const x = 0.75 + i * 2.02;
  s.addText(p, {
    x, y: 2.55, w: 1.72, h: 1.05, shape: pres.ShapeType.roundRect, rectRadius: 0.1,
    fill: { color: C.card }, line: { color: C.n2, width: 1 },
    fontFace: F.body, fontSize: 16, bold: true, color: C.ink, align: "center", valign: "middle", margin: 0,
  });
  if (i < 5) s.addShape(pres.ShapeType.line, {
    x: x + 1.74, y: 3.075, w: 0.26, h: 0, line: { color: C.n3, width: 1.5, endArrowType: "triangle" },
  });
});
s.addText("AI coding and review tools: from ticket to reviewed code", {
  x: 0.75, y: 3.9, w: 5.76, h: 0.56, shape: pres.ShapeType.roundRect, rectRadius: 0.08,
  fill: { color: C.n1 }, fontFace: F.body, fontSize: 14, color: C.ink, align: "center", valign: "middle", margin: 0,
});
s.addText("Locus: from assigned to tested and closed", {
  x: 0.75, y: 4.62, w: 11.82, h: 0.68, shape: pres.ShapeType.roundRect, rectRadius: 0.08,
  fill: { color: C.coral }, fontFace: F.body, fontSize: 20, bold: true, color: C.dark, align: "center", valign: "middle", margin: 0,
});
s.addText("People keep the two decisions that matter: approving the change, and confirming it works.", {
  x: 0.75, y: 5.75, w: 11.8, h: 0.5, fontFace: F.display, fontSize: 20, bold: true, color: C.cloth, margin: 0,
});
s.addNotes("The whole idea on one slide. AI tools now help up to the reviewed pull request. The ticket is not finished there: it still has to be merged, tested by a person and closed. Locus carries it the whole way, and people keep the two decisions that matter.");

// ===========================================================================
// 3 · WHY NOW
// ===========================================================================
s = S();
s.background = { color: C.cream };
L.title(s, "The more code AI writes, the longer it waits for review.");
L.sub(s, "Median minutes until the first human review, by share of code written by AI.");

s.addChart(
  pres.ChartType.bar,
  [{
    name: "Minutes to first human review",
    labels: ["20–40% AI code", "40–60%", "60–80%", "80% or more"],
    values: [31.2, 66.6, 72.6, 97.8],
  }],
  L.chartBase({
    x: 0.75, y: 2.32, w: 7.75, h: 3.55,
    barDir: "col",
    chartColors: [C.coral],
    dataLabelPosition: "outEnd",
    dataLabelColor: C.ink,
    dataLabelFormatCode: "0",
    catAxisLabelFontSize: 12,
    valAxisMinVal: 0, valAxisMaxVal: 120, valAxisMajorUnit: 30,
    barGapWidthPct: 60,
  })
);

const waits = [
  ["1 in 5", "workdays lost to friction,\nby developers' own estimate"],
  ["86.5 h", "a year per developer spent\nwaiting for reviews (self-reported)"],
];
waits.forEach(([v, k], i) => {
  const y = 2.32 + i * 1.84;
  L.card(s, pres, 8.85, y, 3.75, 1.7);
  L.stat(s, 9.15, y + 0.16, 3.25, v, k, { size: 30 });
});
s.addText("Source: Atlassian AI SDLC Index, DX platform data, August–October 2026. Review times from 441 companies, time lost from 475.", {
  x: 0.78, y: 5.95, w: 11.8, h: 0.28, fontFace: F.body, fontSize: 10.5,
  italic: true, color: C.muted, margin: 0,
});
L.takeaway(s, "Writing code is no longer the slow part. Everything around it is.", 6.35);
s.addNotes("This is why now. Atlassian's AI SDLC Index, using data from August to October 2026, shows the median wait for a first human review rising from about 31 minutes where 20 to 40 percent of code is written by AI, to about 98 minutes where it is 80 percent or more. Developers estimate they lose one workday in five to friction. This is a correlation, not proof of cause.");

// ===========================================================================
// 4 · THE PIPELINE
// ===========================================================================
s = S();
s.background = { color: C.cream };
L.title(s, "Locus runs nine steps around every ticket, in three phases.");
L.sub(s, "Driven by webhooks and five background loops, so nothing waits for a person to click.");

const phases = [
  ["BEFORE THE REVIEW", [
    ["Gather context", "ticket · Slack · issues · specs"],
    ["Scan the diff", "Semgrep · Gitleaks · model pass"],
    ["Review the code", "against the requirement"],
  ]],
  ["AROUND THE REVIEW", [
    ["Post the findings", "PR comment, edited in place"],
    ["Track the rounds", "state GitHub does not keep"],
    ["Merge when gated", "approval + green CI + clean"],
  ]],
  ["AFTER THE MERGE", [
    ["Brief the testers", "email or a Slack thread"],
    ["Read the verdict", "closes, or reopens the ticket"],
    ["Record everything", "board card + one living doc"],
  ]],
];
phases.forEach(([name, items], p) => {
  const x = 0.75 + p * 4.07;
  L.card(s, pres, x, 2.32, 3.82, 3.55);
  L.eyebrow(s, name, x + 0.3, 2.6, 3.3);
  items.forEach(([label, detail], i) => {
    const y = 3.04 + i * 0.92;
    L.chip(s, pres, x + 0.3, y, 0.4, String(p * 3 + i + 1), C.coral, C.card, 11);
    s.addText(label, {
      x: x + 0.82, y: y - 0.03, w: 2.75, h: 0.28,
      fontFace: F.body, fontSize: 16, bold: true, color: C.ink, margin: 0,
    });
    s.addText(detail, {
      x: x + 0.82, y: y + 0.25, w: 2.75, h: 0.28,
      fontFace: F.body, fontSize: 13, color: C.muted, margin: 0,
    });
  });
});
L.takeaway(s, "Every message found, sent and received is kept on the ticket's record.", 6.35);
s.addNotes("Nine steps in three phases. Before the review it gathers context and scans. Around the review it posts findings, tracks the round trip GitHub does not record, and merges when the gate passes. After the merge it briefs testing, reads the verdict, and keeps the board and the record honest.");

// ===========================================================================
// 5 · THE PRODUCT
// ===========================================================================
s = S();
s.background = { color: C.cream };
L.title(s, "The working product: every ticket and its stage.");
s.addImage({ path: "board.png", x: 1.52, y: 1.7, w: 10.3, h: 4.85, altText: "Locus task board showing sample tickets and their stages" });
s.addText("Real screenshot of Locus, running with sample tickets.", {
  x: 0.78, y: 6.72, w: 11.8, h: 0.3, fontFace: F.body, fontSize: 12, italic: true, color: C.muted, align: "center", margin: 0,
});
s.addNotes("This is the real product running with sample tickets. Each row is a ticket. Locus works out the stage from the pull request, the review and the testing thread, and puts the tickets that need you at the top.");

// ===========================================================================
// 6 · TESTING AFTER THE MERGE
// ===========================================================================
s = S();
s.background = { color: C.dark };
L.title(s, "Testing is built in: a merged change still has to work for real.", { dark: true });
L.sub(s, "After the merge, your testers check the change wherever they test: staging or production.", { dark: true, size: 17 });

const loop = [
  ["1", "Locus briefs the testers", "What changed, what the reviewer asked for and what to check. Sent by email or Slack."],
  ["2", "A tester tries the change", "A real person checks it where the team tests, then replies in plain words."],
  ["3", "Locus reads the reply", "It works out whether the tester said it works, it is broken or it is unclear."],
];
loop.forEach(([n, head, body], i) => {
  const x = 0.75 + i * 4.07;
  L.darkCard(s, pres, x, 2.5, 3.82, 1.95);
  L.chip(s, pres, x + 0.25, 2.72, 0.44, n, C.coral, C.dark, 14);
  s.addText(head, { x: x + 0.82, y: 2.72, w: 2.9, h: 0.44, fontFace: F.body, fontSize: 16, bold: true, color: C.inkOnDk, valign: "middle", margin: 0 });
  s.addText(body, { x: x + 0.25, y: 3.3, w: 3.35, h: 1.05, fontFace: F.body, fontSize: 14, color: C.mutedDk, valign: "top", margin: 0, lineSpacingMultiple: 1.1 });
});
[["“It works”", "The ticket closes with a tester's sign-off on record.", C.kraft],
 ["“It is broken”", "The ticket reopens. In autonomous mode, the agent starts the fix.", C.coral]].forEach(([head, body, col], i) => {
  const x = 0.75 + i * 6.09;
  L.darkCard(s, pres, x, 4.75, 5.87, 1.2, col);
  s.addText(head, { x: x + 0.3, y: 4.85, w: 5.3, h: 0.45, fontFace: F.display, fontSize: 20, bold: true, color: col, valign: "middle", margin: 0 });
  s.addText(body, { x: x + 0.3, y: 5.3, w: 5.3, h: 0.5, fontFace: F.body, fontSize: 14, color: C.inkOnDk, valign: "middle", margin: 0 });
});
L.takeaway(s, "Bugs found after release go straight back to the ticket, not into a lost chat message.", 6.35, { dark: true });
s.addNotes("Merged is not the same as done. After the merge Locus writes a brief for the testers, sends it by email or Slack, and reads the reply. If it works, the ticket closes. If it is broken, the ticket reopens and, in autonomous mode, the agent starts the fix. Locus does not run the test itself: a person does, in staging or in production, wherever the team tests.");

// ===========================================================================
// 7 · VALUE IN REAL LIFE
// ===========================================================================
s = S();
s.background = { color: C.cream };
L.title(s, "In real life, it takes the chasing out of everyone's day.");
s.addText("Today", { x: 3.35, y: 1.8, w: 4.3, h: 0.4, fontFace: F.body, fontSize: 16, bold: true, color: C.muted, margin: 0 });
s.addText("With Locus", { x: 8.0, y: 1.8, w: 4.5, h: 0.4, fontFace: F.body, fontSize: 16, bold: true, color: C.coral, margin: 0 });
[
  ["Developer", "Hunts for the requirement in Slack, Jira and email", "Gets the whole story on the pull request"],
  ["Reviewer", "Reviews without knowing what the team agreed", "Sees the ticket and the discussion beside the code"],
  ["Tester", "Hears “please test this” with no detail", "Gets a clear brief of what changed and what to check"],
  ["Team lead", "Asks around to find out where a ticket is", "Sees every ticket's stage and who it is waiting for"],
].forEach(([who, today, after], i) => {
  const y = 2.3 + i * 0.98;
  L.card(s, pres, 0.75, y, 11.85, 0.86, { flat: true });
  s.addText(who, { x: 1.05, y, w: 2.1, h: 0.86, fontFace: F.display, fontSize: 19, bold: true, color: C.ink, valign: "middle", margin: 0 });
  s.addText(today, { x: 3.35, y, w: 4.3, h: 0.86, fontFace: F.body, fontSize: 15, color: C.muted, valign: "middle", margin: 0 });
  s.addText(after, { x: 8.0, y, w: 4.45, h: 0.86, fontFace: F.body, fontSize: 15, bold: true, color: C.ink, valign: "middle", margin: 0 });
});
L.takeaway(s, "Any team that builds software with tickets, reviews and testers can use it.", 6.45);
s.addNotes("Four people touch every ticket, and each of them loses time chasing the others. Locus gives each one what they need at the moment they need it. We have not measured time saved with a real team yet; that is the next step.");

// ===========================================================================
// 8 · TWO MODES  (hero)
// ===========================================================================
s = S();
s.background = { color: C.dark };
L.title(s, "Two modes. They differ in exactly one place.", { dark: true, size: 33 });
L.sub(s, "Who writes the code. Everything behind that is identical.", { dark: true });

L.darkCard(s, pres, 0.75, 2.32, 5.85, 3.35, C.ruleDk);
L.eyebrow(s, "ASSISTED", 1.15, 2.66, 4.5, C.mutedDk);
s.addText("You write the code.", {
  x: 1.12, y: 3.04, w: 5.1, h: 0.5, fontFace: F.display, fontSize: 27,
  bold: true, color: C.inkOnDk, margin: 0, valign: "middle",
});
s.addText("Locus runs the other nine steps around you: context, scans, review chasing, testing, the board and the record.", {
  x: 1.15, y: 3.68, w: 5.1, h: 1.2, fontFace: F.body, fontSize: 16,
  color: C.mutedDk, margin: 0, lineSpacingMultiple: 1.28,
});
s.addText("Good for risky or sensitive work", {
  x: 1.15, y: 5.05, w: 5.1, h: 0.32, fontFace: F.body, fontSize: 14,
  bold: true, color: C.kraft, margin: 0,
});

L.darkCard(s, pres, 6.9, 2.32, 5.68, 3.35, C.coral);
L.eyebrow(s, "AUTONOMOUS", 7.3, 2.66, 4.5, C.coral);
s.addText("Locus writes the code.", {
  x: 7.27, y: 3.04, w: 5.0, h: 0.5, fontFace: F.display, fontSize: 27,
  bold: true, color: C.inkOnDk, margin: 0, valign: "middle",
});
s.addText("You assign it the ticket. It reads the requirement, makes the change, opens the pull request, and the same nine steps run behind it.", {
  x: 7.3, y: 3.68, w: 5.0, h: 1.2, fontFace: F.body, fontSize: 16,
  color: C.mutedDk, margin: 0, lineSpacingMultiple: 1.28,
});
s.addText("Good for small, well-described tickets", {
  x: 7.3, y: 5.05, w: 5.0, h: 0.32, fontFace: F.body, fontSize: 14,
  bold: true, color: C.coral, margin: 0,
});

s.addText("You choose per ticket. Either way, a person reviews it and a tester signs it off.", {
  x: 0.78, y: 5.98, w: 11.9, h: 0.45, fontFace: F.display, fontSize: 18,
  bold: true, color: C.kraft, margin: 0,
});
s.addNotes("Assisted: you write the code, Locus does the rest. Autonomous: you hand it the ticket and it opens the pull request. The review and the QA sign-off are unchanged in both. The author is the only difference.");

// ===========================================================================
// 9 · LIVE RUNS
// ===========================================================================
s = S();
s.background = { color: C.dark };
L.title(s, "Locus has taken a ticket from assigned to signed off, twice, on live services.", { dark: true });
L.sub(s, "Two full runs in autonomous mode against real GitHub, Slack, Gmail and Google Docs.", { dark: true });

const run = [
  ["Ticket assigned", "a GitHub issue", ""],
  ["Agent wrote the code", "in its own git worktree, away from the developer's files", ""],
  ["Pull request opened", "and analysed", ""],
  ["Reviewer asked for changes", "the agent reworked the pull request itself", ""],
  ["Approved and merged", "auto-merge, after a person approved", ""],
  ["Tester signed off", "the ticket closed on the tester's reply", ""],
];
run.forEach(([head, detail, ms], i) => {
  const y = 2.34 + i * 0.67;
  L.chip(s, pres, 0.78, y + 0.06, 0.42, String(i + 1), C.coral, C.dark, 12);
  s.addText(head, {
    x: 1.38, y, w: 3.55, h: 0.32, fontFace: F.body, fontSize: 15, bold: true,
    color: C.inkOnDk, margin: 0, valign: "middle",
  });
  s.addText(detail, {
    x: 1.38, y: y + 0.29, w: 5.6, h: 0.3, fontFace: F.body, fontSize: 13,
    color: C.mutedDk, margin: 0, valign: "middle",
  });
  if (ms) {
    s.addText(ms, {
      x: 5.05, y, w: 0.9, h: 0.32, fontFace: F.display, fontSize: 13, bold: true,
      color: C.kraft, margin: 0, valign: "middle",
    });
  }
});

L.darkCard(s, pres, 7.55, 2.28, 5.03, 3.62, C.coral);
L.eyebrow(s, "WHAT THE LIVE RUNS CHANGED", 7.9, 2.56, 4.4, C.coral);
s.addText(
  [
    { text: "Merged is not done", options: { bold: true, color: C.inkOnDk, breakLine: true } },
    { text: "With QA sign-off turned on, the ticket stays open after the merge until a tester confirms.\n", options: { color: C.mutedDk, breakLine: true } },
    { text: "AI review advises, people decide", options: { bold: true, color: C.coral, breakLine: true } },
    { text: "All five top-priority review findings were false alarms on correct code. So review findings never block a merge.\n", options: { color: C.mutedDk, breakLine: true } },
    { text: "Still to prove", options: { bold: true, color: C.inkOnDk, breakLine: true } },
    { text: "Jira and Linear have not been run live yet.", options: { color: C.mutedDk } },
  ],
  { x: 7.92, y: 3.02, w: 4.35, h: 2.7, fontFace: F.body, fontSize: 13,
    margin: 0, lineSpacingMultiple: 1.18 }
);

L.takeaway(s, "A person still approved the change, and a person still signed it off.", 6.42, { dark: true });
s.addNotes("This is the evidence slide. Two full runs in autonomous mode against real services: a ticket assigned, code written by the agent, a round of requested changes it reworked itself, a merge after approval, and a tester's sign-off that closed the ticket. The runs also showed that the AI reviewer raises false alarms, so its findings are advice and never block a merge. Jira and Linear are built but not yet run live.");

// ===========================================================================
// 10 · WHAT IS DIFFERENT
// ===========================================================================
s = S();
s.background = { color: C.cream };
L.title(s, "Locus stays with the ticket until a tester signs it off.");
L.sub(s, "Turning a ticket into a pull request is now common. Following it through human testing is not.");

const cols = ["Locus", "GitHub Copilot", "CodeRabbit", "Devin"];
const ND = "Not described";
const rows = [
  ["Turns a ticket into a pull request", "Yes", "Yes", "Yes (beta)", "Yes"],
  ["Reviews the change against the ticket", "Yes", ND, "Yes", ND],
  ["Uses Slack discussion as context", "Yes", "Yes", "Separate agent", "Yes"],
  ["Briefs human testers after the merge", "Yes", ND, ND, ND],
  ["Closes or reopens on the tester's reply", "Yes", ND, ND, ND],
  ["Can review code on a local model", "Yes, by default", ND, ND, "Air-gapped only"],
];
const gx = 5.2, gw = 1.85;
cols.forEach((c, i) => {
  s.addText(c, {
    x: gx + i * gw, y: 2.2, w: gw, h: 0.4,
    fontFace: F.body, fontSize: 13, bold: true,
    color: i === 0 ? C.coral : C.ink, align: "center", valign: "middle", margin: 0,
  });
});
rows.forEach(([label, ...vals], r) => {
  const y = 2.68 + r * 0.56;
  if (r % 2 === 0) {
    s.addShape(pres.ShapeType.rect, { x: 0.75, y, w: 11.85, h: 0.56, fill: { color: C.card }, line: { color: C.card, width: 0 } });
  }
  s.addText(label, {
    x: 0.95, y, w: 4.2, h: 0.56, fontFace: F.body, fontSize: 13, color: C.ink,
    valign: "middle", margin: 0,
  });
  vals.forEach((v, i) => {
    const none = v === ND;
    s.addText(v, {
      x: gx + i * gw, y, w: gw, h: 0.56, fontFace: F.body, fontSize: 12.5,
      bold: i === 0, color: i === 0 ? C.coral : none ? C.n3 : C.ink,
      align: "center", valign: "middle", margin: 0,
    });
  });
});
s.addText("Based on each product's public documentation, read on 31 December 2026. “Not described” means the pages we read do not mention it.", {
  x: 0.95, y: 6.1, w: 11.6, h: 0.3, fontFace: F.body, fontSize: 10.5,
  italic: true, color: C.muted, margin: 0,
});
L.takeaway(s, "Any coding agent can write the change. Locus carries it to done.", 6.48);
s.addNotes("Writing the code from a ticket is no longer rare: Copilot, CodeRabbit and Devin all describe it. What their documentation does not describe is the part after the merge: briefing the human testers, reading their reply, and closing or reopening the ticket because of it. That is where Locus is different. This table comes from public documentation read on 31 December 2026.");

// ===========================================================================
// 11 · SAFETY RAILS
// ===========================================================================
s = S();
s.background = { color: C.cream };
L.title(s, "Four rails make “autonomous” a promise the system keeps.");
L.sub(s, "Each one exists because of a specific way the feature could fail quietly.");

const rails = [
  ["3", "Attempts, then it stops", "By default it gets three tries on a ticket. Then it hands the work back to a person and says so in Slack."],
  ["0", "Merge rights for the agent", "The agent can only open a pull request. A diff that touches CI workflows, secrets or the credential code is refused."],
  ["1", "Commit from you and it stops", "Push to the branch yourself and autonomous mode ends for that ticket immediately. You took over."],
  ["3", "Open agent PRs at most", "The approver is a real person. A default cap per repository keeps reviews from turning into rubber stamps."],
];
rails.forEach(([n, head, body], i) => {
  const x = 0.75 + (i % 2) * 6.09, y = 2.32 + Math.floor(i / 2) * 2.0;
  L.card(s, pres, x, y, 5.82, 1.85);
  L.chip(s, pres, x + 0.32, y + 0.34, 0.62, n, C.coral, C.card, 20);
  s.addText(head, {
    x: x + 1.12, y: y + 0.34, w: 4.4, h: 0.34, fontFace: F.body, fontSize: 17,
    bold: true, color: C.ink, valign: "middle", margin: 0,
  });
  s.addText(body, {
    x: x + 1.12, y: y + 0.76, w: 4.42, h: 0.9, fontFace: F.body, fontSize: 14,
    color: C.muted, margin: 0, lineSpacingMultiple: 1.22,
  });
});
L.takeaway(s, "The agent works inside limits, and people stay in charge.", 6.5, { w: 11.9 });
s.addNotes("Bounded at three attempts. No merge capability at all. A human commit ends autonomous mode for that ticket. And a cap on concurrent agent PRs, because the real risk is not the absence of a human, it is rubber-stamping.");

// ===========================================================================
// 12 · ARCHITECTURE
// ===========================================================================
s = S();
s.background = { color: C.cream };
L.title(s, "How it works: one pipeline, eight connected tools.");
L.sub(s, "Analysis runs on a local model server by default. A hosted model is an opt-in setting.");

const layers = [
  ["CLIENT", "Next.js · task board · pipeline view · settings", C.n1, C.ink],
  ["API", `FastAPI · ${N.endpoints} endpoints · every request tied to the signed-in user`, C.n2, C.ink],
  ["ORCHESTRATION", "Analysis worker · merge gate · QA inbox · calendar agent · assignment watcher", C.coral, C.card],
  ["MODELS & DATA", "Local models for analysis · OpenCode, Claude Code or Codex to write code · PostgreSQL", C.cloth, C.card],
];
layers.forEach(([name, detail, fill, fg], i) => {
  const y = 2.32 + i * 0.9;
  s.addShape(pres.ShapeType.roundRect, {
    x: 0.75, y, w: 8.6, h: 0.76, fill: { color: fill }, rectRadius: 0.08,
  });
  s.addText(name, { x: 1.05, y, w: 2.2, h: 0.76, fontFace: F.body, fontSize: 11.5,
    bold: true, color: fg, valign: "middle", charSpacing: 1.4, margin: 0 });
  s.addText(detail, { x: 3.15, y, w: 6.05, h: 0.76, fontFace: F.body, fontSize: 13,
    color: fg, valign: "middle", margin: 0 });
  if (i < 3) {
    s.addShape(pres.ShapeType.line, {
      x: 5.05, y: y + 0.76, w: 0, h: 0.16, line: { color: C.n3, width: 1.25, endArrowType: "triangle" },
    });
  }
});

L.card(s, pres, 9.65, 2.32, 2.95, 3.46);
L.eyebrow(s, "CONNECTED", 9.95, 2.6, 2.4);
s.addText(
  ["GitHub", "Jira", "Linear", "Slack", "Gmail", "Calendar", "Google Docs", "Notion"]
    .map((t, i, a) => ({ text: t, options: { bullet: { code: "25CF" }, breakLine: i < a.length - 1 } })),
  { x: 10.0, y: 3.0, w: 2.4, h: 2.65, fontFace: F.body, fontSize: 13, color: C.ink, margin: 0, paraSpaceAfter: 3 }
);

L.takeaway(s, "The coding agent sends a ticket to its own model only when autonomous mode is on for it.", 6.25, { w: 11.9 });
s.addNotes("A Next.js front end over a FastAPI backend with five background loops. The security scan, the code review and the reply classifier use a local model server by default. The coding agent is OpenCode, Claude Code or Codex, and it uses its own hosted model, so that ticket's brief leaves the machine only when autonomous mode is on for it.");

// ===========================================================================
// 13 · CLOSING
// ===========================================================================
s = S();
s.background = { color: C.dark };
L.eyebrow(s, "WHAT WE BUILT", 0.75, 1.55, 6.0, C.kraft);
s.addText("A ticket goes in.\nA signed-off change comes out.", {
  x: 0.7, y: 1.9, w: 8.0, h: 1.7, fontFace: F.display, fontSize: 34, bold: true,
  color: C.inkOnDk, margin: 0, valign: "middle", lineSpacingMultiple: 1.15,
});
s.addText("You choose, per ticket, whether you write the code or Locus does. The review, the testing sign-off and the record are the same either way.", {
  x: 0.75, y: 3.95, w: 7.3, h: 1.2, fontFace: F.body, fontSize: 15, color: C.mutedDk,
  margin: 0, lineSpacingMultiple: 1.3,
});

const close = [[N.tests, "automated\ntests"], ["9", "steps automated\nper ticket"], ["8", "tools\nconnected"], ["2", "full live\nruns"]];
close.forEach(([v, k], i) => {
  L.stat(s, 0.78 + i * 1.85, 5.3, 1.7, v, k, { dark: true, size: 30 });
});
s.addText("github.com/nakultt/locus", {
  x: 0.78, y: 6.85, w: 7.5, h: 0.34, fontFace: F.body, fontSize: 14,
  bold: true, color: C.kraft, margin: 0, hyperlink: { url: "https://github.com/nakultt/locus" },
});

L.darkCard(s, pres, 8.85, 1.95, 3.73, 4.2, C.coral);
L.eyebrow(s, "NEXT", 9.2, 2.28, 3.1, C.coral);
s.addText(
  [
    { text: "Pilot with a real team and measure review waiting time before and after", options: { bullet: { code: "25CF" }, breakLine: true } },
    { text: "Run Jira and Linear live, end to end", options: { bullet: { code: "25CF" }, breakLine: true } },
    { text: "Read shared calendars, not only the primary one", options: { bullet: { code: "25CF" }, breakLine: true } },
    { text: "Answer availability for a whole team, not one account", options: { bullet: { code: "25CF" } } },
  ],
  { x: 9.22, y: 2.72, w: 3.05, h: 3.1, fontFace: F.body, fontSize: 13,
    color: C.mutedDk, margin: 0, paraSpaceAfter: 10, lineSpacingMultiple: 1.2 }
);
s.addNotes("A ticket goes in and a signed-off change comes out. You pick per ticket whether you write the code or Locus does. Thank you.");

pres.writeFile({ fileName: "Locus-pitch-deck.pptx" }).then(() => console.log("wrote Locus-pitch-deck.pptx"));
