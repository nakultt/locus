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

L.eyebrow(s, "KAIROS 2027  ·  ROUND 1  ·  SOFTWARE, AI & CLOUD", 0.75, 1.42, 6.5, C.kraft);
s.addText("Locus", {
  x: 0.7, y: 1.82, w: 7.2, h: 1.35,
  fontFace: F.display, fontSize: 74, bold: true, color: C.inkOnDk,
  margin: 0, valign: "middle",
});
s.addText("An autonomous AI teammate that takes a ticket from assigned to tested and done.", {
  x: 0.75, y: 3.3, w: 6.6, h: 0.95,
  fontFace: F.body, fontSize: 24, color: C.kraft,
  margin: 0, lineSpacingMultiple: 1.22,
});
s.addText("It works with your senior dev, your testing team and your DevOps checks.", {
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
L.chip(s, pres, 8.55, 4.05, 1.45, "The agent\nwrites it", C.coral, C.dark, 12);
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
// 2 · THE PROBLEM
// ===========================================================================
s = S();
s.background = { color: C.cream };
L.tag(s, "PROBLEM");
L.title(s, "Once code is written, tickets get stuck in three places.");
L.sub(s, "None of them is a coding problem. All of them cost people time on every ticket.", { size: 16 });
[
  ["1", "The requirement is scattered", "Part of it is in the ticket, part in a Slack thread, part in an email. The reviewer sees only the code."],
  ["2", "Nobody tracks the back and forth", "GitHub shows each review on its own. Nothing tells the team that a change is on its third round."],
  ["3", "“Merged” is treated as “done”", "The ticket closes. Then a tester finds it broken, and the report gets lost in chat."],
].forEach(([n, head, body], i) => {
  const x = 0.75 + i * 4.07;
  L.card(s, pres, x, 2.45, 3.82, 2.5);
  L.chip(s, pres, x + 0.3, 2.72, 0.46, n, C.coral, C.card, 15);
  s.addText(head, { x: x + 0.3, y: 3.28, w: 3.35, h: 0.4, fontFace: F.body, fontSize: 17, bold: true, color: C.ink, valign: "middle", margin: 0 });
  s.addText(body, { x: x + 0.3, y: 3.72, w: 3.3, h: 1.1, fontFace: F.body, fontSize: 14, color: C.muted, valign: "top", margin: 0, lineSpacingMultiple: 1.12 });
});
s.addText([
  { text: "Who feels it:  ", options: { bold: true, color: C.coral } },
  { text: "developers, reviewers, testers and team leads in any team that ships through tickets and pull requests.", options: { color: C.ink } },
], { x: 0.75, y: 5.25, w: 11.96, h: 0.62, shape: pres.ShapeType.roundRect, rectRadius: 0.08, fill: { color: C.card }, line: { color: C.rule, width: 0.75 }, fontFace: F.body, fontSize: 16, align: "center", valign: "middle", margin: 0 });
L.takeaway(s, "People end up chasing each other for answers that already exist somewhere.", 6.35);
s.addNotes("The problem in plain words. The requirement is scattered over tools, so the reviewer judges code without knowing what was agreed. The review goes back and forth and nobody can see how many rounds it has taken. And when it merges, the ticket closes before anyone has tested it. Developers, reviewers, testers and team leads all lose time to this.");

// ===========================================================================
// 3 · WHY NOW
// ===========================================================================
s = S();
s.background = { color: C.cream };
L.tag(s, "PROBLEM");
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
// 4 · THE IDEA IN ONE PICTURE
// ===========================================================================
s = S();
s.background = { color: C.cream };
L.tag(s, "SOLUTION & IMPACT");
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
// 5 · THE WHOLE TEAM
// ===========================================================================
s = S();
s.background = { color: C.dark };
L.tag(s, "SOLUTION & IMPACT", true);
L.title(s, "Locus talks to your whole team, not only to your code.", { dark: true });
L.sub(s, "It sends each person the right message, understands the answer and acts on it.", { dark: true, size: 17 });
[
  ["SENIOR DEV", "“Ready for round 2. You asked for: use the customer's time zone. Changed since your review: order page.”",
   "Approves, or asks for changes on GitHub", "Merges it, or sends the agent back to rework it"],
  ["TESTING TEAM", "“Ready to test. Try one order in India, one abroad and one with no date. Reply here if something does not work.”",
   "Replies in plain words on Slack or email", "Closes the ticket, or reopens it and starts the fix"],
  ["DEVOPS", "“Not auto-merged. CI failing: build, unit-tests.”",
   "Their CI checks report pass or fail", "Holds the merge until every check is green"],
].forEach(([who, says, hears, does], i) => {
  const x = 0.75 + i * 4.07;
  L.darkCard(s, pres, x, 2.4, 3.82, 3.75, C.coral);
  L.eyebrow(s, who, x + 0.28, 2.6, 3.3, C.coral);
  s.addText(says, { x: x + 0.24, y: 2.96, w: 3.34, h: 1.32, shape: pres.ShapeType.roundRect, rectRadius: 0.08, fill: { color: C.card },
    fontFace: F.body, fontSize: 13.5, color: C.ink, valign: "middle", margin: [4, 8, 4, 8], lineSpacingMultiple: 1.05 });
  [["They answer", hears, C.kraft], ["Locus acts", does, C.coral]].forEach(([k, v, col], j) => {
    const y = 4.45 + j * 0.82;
    s.addText(k, { x: x + 0.28, y, w: 3.3, h: 0.26, fontFace: F.body, fontSize: 12, bold: true, color: col, margin: 0 });
    s.addText(v, { x: x + 0.28, y: y + 0.25, w: 3.35, h: 0.5, fontFace: F.body, fontSize: 14, color: C.inkOnDk, valign: "top", margin: 0 });
  });
});
L.takeaway(s, "Nobody has to open Locus to work with it. It reaches them in Slack, email and GitHub.", 6.42, { dark: true });
s.addNotes("This is what makes Locus a teammate and not a coding tool. It tells the senior dev what they asked for last time and what changed since. It gives the testers a clear brief and reads their reply in plain words. It reads the CI checks the DevOps team already runs, holds the merge until they are green, and posts the reason in Slack. The messages on the slide are shortened. For DevOps, Locus reads the checks and posts to the team's Slack channel; it does not deploy anything.");

// ===========================================================================
// 6 · THE PIPELINE
// ===========================================================================
s = S();
s.background = { color: C.cream };
L.tag(s, "SOLUTION & IMPACT");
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
// 7 · TESTING AFTER THE MERGE
// ===========================================================================
s = S();
s.background = { color: C.dark };
L.tag(s, "SOLUTION & IMPACT", true);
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
// 8 · VALUE IN REAL LIFE
// ===========================================================================
s = S();
s.background = { color: C.cream };
L.tag(s, "SOLUTION & IMPACT");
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
// 9 · FULLY AUTONOMOUS
// ===========================================================================
s = S();
s.background = { color: C.dark };
L.tag(s, "SOLUTION & IMPACT", true);
L.title(s, "Fully autonomous between two human decisions.", { dark: true });
L.sub(s, "In autonomous mode each step starts the next one. Nobody has to press a button in between.", { dark: true, size: 17 });
const flow = [
  ["Picks up\nthe ticket", 0], ["Writes\nthe code", 0], ["Opens and\nscans the PR", 0], ["Senior dev\napproves", 1],
  ["Merges when\nCI is green", 0], ["Briefs the\ntesters", 0], ["Tester\nconfirms", 1], ["Closes the\nticket", 0],
];
flow.forEach(([t, human], i) => {
  const x = 0.75 + i * 1.5;
  s.addText(t, { x, y: 2.65, w: 1.28, h: 1.1, shape: pres.ShapeType.roundRect, rectRadius: 0.1,
    fill: { color: human ? C.card : C.coral }, fontFace: F.body, fontSize: 13.5, bold: true, color: human ? C.ink : C.dark, align: "center", valign: "middle", margin: 2 });
  if (i < 7) s.addShape(pres.ShapeType.line, { x: x + 1.3, y: 3.2, w: 0.18, h: 0, line: { color: C.mutedDk, width: 1.5, endArrowType: "triangle" } });
});
[[C.coral, "Locus does it", 0.75], [C.card, "A person decides", 2.6]].forEach(([col, t, x]) => {
  s.addShape(pres.ShapeType.roundRect, { x, y: 3.98, w: 0.2, h: 0.2, rectRadius: 0.03, fill: { color: col } });
  s.addText(t, { x: x + 0.28, y: 3.93, w: 1.6, h: 0.3, fontFace: F.body, fontSize: 13, color: C.mutedDk, valign: "middle", margin: 0 });
});
[["Senior dev wants changes?", "The agent reads the comments, reworks the same pull request and asks for another look."],
 ["Tester says it is broken?", "The ticket reopens and the agent starts a fix, with the tester's own words as its goal."],
 ["Agent is stuck?", "After three tries it stops, hands the ticket to a person and says so in Slack."]].forEach(([h, b], i) => {
  const x = 0.75 + i * 4.07;
  L.darkCard(s, pres, x, 4.5, 3.82, 1.55);
  s.addText(h, { x: x + 0.26, y: 4.63, w: 3.35, h: 0.36, fontFace: F.body, fontSize: 16, bold: true, color: C.coral, valign: "middle", margin: 0 });
  s.addText(b, { x: x + 0.26, y: 5.02, w: 3.35, h: 0.9, fontFace: F.body, fontSize: 14, color: C.inkOnDk, valign: "top", margin: 0, lineSpacingMultiple: 1.08 });
});
L.takeaway(s, "Two full runs on live services, from ticket to tester sign-off. Prefer to write it yourself? Switch per ticket.", 6.38, { dark: true });
s.addNotes("In autonomous mode Locus does six of these eight steps itself. Two stay with people on purpose: approving the change and confirming that it works. It also recovers by itself. Requested changes go back to the agent, a failed test reopens the ticket and starts a fix, and after three tries it hands the work to a person. Starting on a new assignment and merging on approval are settings a team turns on. Automatic pick-up of a new ticket was added after the two live runs, so it is covered by tests and not yet by a live run. In assisted mode a person writes the code and everything else is the same.");

// ===========================================================================
// 10 · THE PRODUCT
// ===========================================================================
s = S();
s.background = { color: C.cream };
L.tag(s, "WORKING PROTOTYPE");
L.title(s, "The working product: every ticket and its stage.");
s.addImage({ path: "board.png", x: 1.52, y: 1.7, w: 10.3, h: 4.85, altText: "Locus task board showing sample tickets and their stages" });
s.addText("Real screenshot of Locus, running with sample tickets.", {
  x: 0.78, y: 6.72, w: 11.8, h: 0.3, fontFace: F.body, fontSize: 12, italic: true, color: C.muted, align: "center", margin: 0,
});
s.addNotes("This is the real product running with sample tickets. Each row is a ticket. Locus works out the stage from the pull request, the review and the testing thread, and puts the tickets that need you at the top.");

// ===========================================================================
// 11 · INSIDE A TICKET
// ===========================================================================
s = S();
s.background = { color: C.cream };
L.tag(s, "WORKING PROTOTYPE");
L.title(s, "Open a ticket and its whole story is in one place.");
[["c-messages.png", 0.75, 4.63, 4.6, "From the first Slack request to the tester's brief", "Locus message log for one sample ticket"],
 ["c-findings.png", 5.75, 6.85, 4.6, "Confirmed scanner results, kept apart from the AI's opinion", "Locus analysis of a sample pull request"]].forEach(([path, x, w, h, cap, altText]) => {
  s.addText(cap, { x, y: 1.62, w, h: 0.36, fontFace: F.body, fontSize: 14, bold: true, color: C.coral, valign: "middle", margin: 0, fit: "shrink" });
  s.addImage({ path, x, y: 2.05, w, h, altText });
});
s.addText("Real screenshots of Locus, running with sample tickets.", { x: 0.78, y: 6.82, w: 11.8, h: 0.3, fontFace: F.body, fontSize: 12, italic: true, color: C.muted, align: "center", margin: 0 });
s.addNotes("Opening a ticket shows the whole history: the Slack message that asked for it, each review round and the brief sent to the testers. The analysis keeps two things apart. Confirmed findings come from a scanner rule. Code review findings are an AI opinion and are labelled that way. The tickets and findings on screen are sample data.");

// ===========================================================================
// 12 · CONTROL
// ===========================================================================
s = S();
s.background = { color: C.cream };
L.tag(s, "WORKING PROTOTYPE");
L.title(s, "You choose who writes the code, and which AI reads it.");
[["c-agent.png", 0.75, 5.95, 4.41, "Write it yourself, or hand it to the agent", "Locus coding agent settings"],
 ["c-bedrock.png", 6.95, 5.65, 3.59, "Local model by default, Amazon Bedrock if you prefer", "Locus model settings with Amazon Bedrock selected"]].forEach(([path, x, w, h, cap, altText]) => {
  s.addText(cap, { x, y: 1.72, w, h: 0.36, fontFace: F.body, fontSize: 15, bold: true, color: C.coral, valign: "middle", margin: 0 });
  s.addImage({ path, x, y: 2.2, w, h, altText });
});
s.addText("Real screenshots of the Locus settings.", { x: 0.78, y: 6.82, w: 11.8, h: 0.3, fontFace: F.body, fontSize: 12, italic: true, color: C.muted, align: "center", margin: 0 });
s.addNotes("On the left, the team decides who writes the code and when the agent may start. Starting on every new assignment is off by default. On the right, the model that reads the code is a setting. It is local by default. Amazon Bedrock in the Mumbai region is selected here. Bedrock support is built, and its first live run with a key is next.");

// ===========================================================================
// 13 · LIVE RUNS
// ===========================================================================
s = S();
s.background = { color: C.dark };
L.tag(s, "WORKING PROTOTYPE", true);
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
L.eyebrow(s, "CHECK IT YOURSELF", 7.9, 2.56, 4.4, C.coral);
[[N.tests, "automated tests, all passing"], [String(N.endpoints), "API endpoints behind a real interface"], ["22", "database tables holding real state"]].forEach(([v, k], i) => {
  const y = 2.94 + i * 0.56;
  s.addText(v, { x: 7.9, y, w: 1.25, h: 0.5, fontFace: F.display, fontSize: 24, bold: true, color: C.coral, valign: "middle", margin: 0 });
  s.addText(k, { x: 9.2, y, w: 3.2, h: 0.5, fontFace: F.body, fontSize: 14, color: C.inkOnDk, valign: "middle", margin: 0 });
});
s.addText("github.com/nakultt/locus", { x: 7.9, y: 4.72, w: 4.4, h: 0.34, fontFace: F.body, fontSize: 15, bold: true, color: C.kraft, valign: "middle", margin: 0, hyperlink: { url: "https://github.com/nakultt/locus" } });
s.addText([{ text: "Still to prove: ", options: { bold: true, color: C.inkOnDk } }, { text: "Jira and Linear are built but have not been run live yet.", options: { color: C.mutedDk } }],
  { x: 7.9, y: 5.1, w: 4.4, h: 0.6, fontFace: F.body, fontSize: 13, valign: "top", margin: 0, lineSpacingMultiple: 1.1 });

L.takeaway(s, "A person still approved the change, and a person still signed it off.", 6.42, { dark: true });
s.addNotes("This is the evidence slide. Two full runs in autonomous mode against real services: a ticket assigned, code written by the agent, a round of requested changes it reworked itself, a merge after approval, and a tester's sign-off that closed the ticket. The code is public, and the test suite runs with one command. Jira and Linear are built but not yet run live.");

// ===========================================================================
// 14 · WHAT IS DIFFERENT
// ===========================================================================
s = S();
s.background = { color: C.cream };
L.tag(s, "INNOVATION");
L.title(s, "Coding agents write code. Locus runs the team around them.");
L.sub(s, "It is not another coding agent. Claude Code and Codex are the coders it puts to work.", { size: 17 });
const cols = ["Locus", "Claude Code", "Codex", "Antigravity", "Copilot", "Devin"];
const ND = "Not described";
const rows = [
  ["Turns a task into code", "Yes", "Yes", "Yes", "Yes", "Yes", "Yes"],
  ["Briefs your testing team after the merge", "Yes", ND, ND, ND, ND, ND],
  ["Closes or reopens the ticket on the tester's reply", "Yes", ND, ND, ND, ND, ND],
  ["Starts the fix when a tester says it is broken", "Yes", ND, ND, ND, ND, ND],
];
const gx = 5.1, gw = 1.25;
s.addShape(pres.ShapeType.roundRect, { x: gx, y: 2.32, w: gw, h: 2.78, rectRadius: 0.08, fill: { color: C.coral } });
cols.forEach((c, i) => s.addText(c, { x: gx + i * gw, y: 2.38, w: gw, h: 0.42, fontFace: F.body, fontSize: 13.5, bold: true, color: i ? C.ink : C.dark, align: "center", valign: "middle", margin: 0 }));
rows.forEach(([label, ...vals], k) => {
  const y = 2.84 + k * 0.55;
  s.addShape(pres.ShapeType.line, { x: 0.75, y, w: 11.85, h: 0, line: { color: C.n1, width: 0.75 } });
  s.addText(label, { x: 0.75, y, w: 4.3, h: 0.55, fontFace: F.body, fontSize: 14, color: C.ink, valign: "middle", margin: 0 });
  vals.forEach((v, i) => s.addText(v, { x: gx + i * gw, y, w: gw, h: 0.55, fontFace: F.body, fontSize: i === 0 ? 15 : v === ND ? 11.5 : 14, bold: i === 0 || v === "Yes", color: i === 0 ? C.dark : v === ND ? C.n3 : C.ink, align: "center", valign: "middle", margin: 0 }));
});
s.addText("From each product's public documentation, read 31 December 2026 and 1 January 2027. “Not described” means we did not find it there.", { x: 0.75, y: 5.13, w: 11.85, h: 0.26, fontFace: F.body, fontSize: 10.5, italic: true, color: C.muted, margin: 0 });
s.addText("Locus:  senior dev  ·  testing team  ·  DevOps checks  ·  tickets  ·  the full record", { x: 0.75, y: 5.5, w: 11.85, h: 0.42, shape: pres.ShapeType.roundRect, rectRadius: 0.06, fill: { color: C.coral }, fontFace: F.body, fontSize: 15, bold: true, color: C.dark, align: "center", valign: "middle", margin: 0 });
["Claude Code", "Codex", "OpenCode"].forEach((t, i) => s.addText(t, { x: 0.75 + i * 3.99, y: 5.98, w: 3.87, h: 0.36, shape: pres.ShapeType.roundRect, rectRadius: 0.06, fill: { color: C.n1 }, fontFace: F.body, fontSize: 13.5, color: C.ink, align: "center", valign: "middle", margin: 0 }));
L.takeaway(s, "A better coding agent makes Locus better. It does not replace it.", 6.5);
s.addNotes("The question judges will ask is why not just use Claude Code, Codex or Antigravity. Those tools write code, and some of them also review pull requests and work from Slack. We do not compete with that: Locus runs Claude Code, Codex or OpenCode as its coder. What we did not find in their documentation is the part after the merge: briefing the human testers, reading the reply, and closing or reopening the ticket because of it. The table comes from public documentation read on 31 December 2026 and 1 January 2027.");

// ===========================================================================
// 15 · ARCHITECTURE
// ===========================================================================
s = S();
s.background = { color: C.cream };
L.tag(s, "TECHNICAL IMPLEMENTATION");
L.title(s, "Events in, rules and models at work, every step recorded.");
L.sub(s, "Fixed rules decide what may happen. The analysis models read and advise; they cannot act on their own.");
[
  ["1", "USER & EVENT INGRESS", ["Next.js web app", `FastAPI, ${N.endpoints} endpoints`, "GitHub and Slack webhooks", "Gmail replies"]],
  ["2", "COMPUTE & INTELLIGENCE", ["Five background loops", "Jobs restart after a crash", "Semgrep and Gitleaks scans", "Local models or Amazon Bedrock", "OpenCode, Claude Code or Codex"]],
  ["3", "STATE, SECURITY & PROOF", ["PostgreSQL, 22 tables", "Encrypted credentials", "Data separated per account", "Every message kept on record"]],
].forEach(([n, head, items], i) => {
  const x = 0.75 + i * 4.07;
  L.card(s, pres, x, 2.32, 3.72, 2.3);
  L.chip(s, pres, x + 0.25, 2.5, 0.38, n, C.coral, C.card, 13);
  L.eyebrow(s, head, x + 0.76, 2.56, 2.9);
  s.addText(items.map((t, k) => ({ text: t, options: { bullet: { code: "25CF" }, breakLine: k < items.length - 1 } })),
    { x: x + 0.3, y: 3.04, w: 3.3, h: 1.42, fontFace: F.body, fontSize: 14.5, color: C.ink, margin: 0, paraSpaceAfter: 2, valign: "top" });
  if (i < 2) s.addShape(pres.ShapeType.line, { x: x + 3.76, y: 3.47, w: 0.27, h: 0, line: { color: C.n3, width: 1.5, endArrowType: "triangle" } });
});
s.addText([{ text: "Connected:  ", options: { bold: true, color: C.ink } }, { text: "GitHub · Jira · Linear · Slack · Gmail · Google Calendar · Google Docs · Notion", options: { color: C.muted } }],
  { x: 0.75, y: 4.76, w: 11.86, h: 0.34, fontFace: F.body, fontSize: 14, valign: "middle", margin: 0 });
s.addShape(pres.ShapeType.roundRect, { x: 0.75, y: 5.22, w: 11.86, h: 1.02, rectRadius: 0.08, fill: { color: C.dark } });
s.addText("On AWS", { x: 1.05, y: 5.22, w: 1.5, h: 1.02, fontFace: F.display, fontSize: 20, bold: true, color: C.coral, valign: "middle", margin: 0 });
s.addText([
  { text: "Built:  ", options: { bold: true, color: C.inkOnDk } },
  { text: "Amazon Bedrock is a model provider you can pick in settings. Its first live run is next.", options: { color: C.inkOnDk, breakLine: true } },
  { text: "Planned:  ", options: { bold: true, color: C.kraft } },
  { text: "ECS for the backend, RDS for PostgreSQL, CloudWatch for logs.", options: { color: C.mutedDk } },
], { x: 2.6, y: 5.22, w: 9.8, h: 1.02, fontFace: F.body, fontSize: 15, valign: "middle", margin: 0, lineSpacingMultiple: 1.15 });
L.takeaway(s, "By default, code analysis stays on your own machine. Bedrock is a choice you make.", 6.48);
s.addNotes("The three stages follow the KAIROS reference architecture. Events come in from the web app and from webhooks. The backend runs deterministic scans, models and five background loops. Jobs are saved in the database, so one that was running when the server died is picked up again. State lives in PostgreSQL, credentials are encrypted, and every message is recorded. Amazon Bedrock support is built and covered by automated tests, and has not yet been run with a live key. Hosting on ECS, RDS and CloudWatch is planned, not built.");

// ===========================================================================
// 16 · TRADE-OFFS
// ===========================================================================
s = S();
s.background = { color: C.cream };
L.tag(s, "TECHNICAL IMPLEMENTATION");
L.title(s, "Four hard choices, and what each one costs us.");
[["What we chose", 1.05, 3.5], ["Why", 4.75, 3.9], ["What it costs", 8.9, 3.5]].forEach(([t, x, w], i) =>
  s.addText(t, { x, y: 1.8, w, h: 0.4, fontFace: F.body, fontSize: 15, bold: true, color: i ? C.muted : C.coral, margin: 0 }));
[
  ["AI review never blocks a merge", "In our live runs, all five of its top-priority warnings were false alarms.", "A real warning can be ignored. The approver has the last word."],
  ["Approved changes are rechecked every minute", "GitHub sends no event when it finishes working out if a change can merge.", "A merge can land about a minute late."],
  ["Code analysis runs locally by default", "Private code and chats stay on the team's own machine.", "Slower than a hosted model, and it needs a GPU."],
  ["A scan that failed says so", "“No issues found” after a crash looks like a clean result.", "More noise in the comment while a tool is down."],
].forEach(([a, b, c], i) => {
  const y = 2.3 + i * 0.98;
  L.card(s, pres, 0.75, y, 11.86, 0.86, { flat: true });
  s.addText(a, { x: 1.05, y, w: 3.45, h: 0.86, fontFace: F.body, fontSize: 15, bold: true, color: C.ink, valign: "middle", margin: 0 });
  s.addText(b, { x: 4.75, y, w: 3.9, h: 0.86, fontFace: F.body, fontSize: 14, color: C.ink, valign: "middle", margin: 0 });
  s.addText(c, { x: 8.9, y, w: 3.5, h: 0.86, fontFace: F.body, fontSize: 14, color: C.muted, valign: "middle", margin: 0 });
});
L.takeaway(s, "Each one came from something that failed quietly, or would have.", 6.45);
s.addNotes("These are the trade-offs we would defend at a checkpoint. The review model raised five top-priority warnings on correct code in our live runs, so its findings advise and never block. GitHub sends no event when mergeability resolves, so we poll every sixty seconds. Local models are slower but private. And a scanner that crashed must never look like a scanner that found nothing.");

// ===========================================================================
// 17 · SAFETY RAILS
// ===========================================================================
s = S();
s.background = { color: C.cream };
L.tag(s, "TECHNICAL IMPLEMENTATION");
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
// 18 · CLOSING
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
    { text: "Run Amazon Bedrock live, then host the backend on AWS", options: { bullet: { code: "25CF" }, breakLine: true } },
    { text: "Read shared calendars, not only the primary one", options: { bullet: { code: "25CF" } } },
  ],
  { x: 9.22, y: 2.72, w: 3.05, h: 3.1, fontFace: F.body, fontSize: 13,
    color: C.mutedDk, margin: 0, paraSpaceAfter: 10, lineSpacingMultiple: 1.2 }
);
s.addNotes("A ticket goes in and a signed-off change comes out. You pick per ticket whether you write the code or Locus does. Thank you.");

pres.writeFile({ fileName: "Locus-pitch-deck.pptx" }).then(() => console.log("wrote Locus-pitch-deck.pptx"));
