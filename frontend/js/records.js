import { api, esc, fmtDelta, formatSelect, getFormat, getLadder, ladderToggle, playerLink, renderNav, showError } from "./common.js";

renderNav("records.html");
const content = document.getElementById("content");
let ladder = getLadder();
let format = getFormat();

const ICONS = {
  tournamentGain: "📈", tournamentLoss: "📉", matchGain: "🚀", matchLoss: "💥", upset: "😱", giantSlayer: "🗡️",
  peak: "🏔️", winStreak: "🔥", lossStreak: "🥶", mostActive: "🗓️", consistent: "🎯", rivalry: "⚔️",
};

function value(r) {
  if (r.unit === "elo" && r.id !== "peak") return fmtDelta(r.value);
  if (r.unit === "elo") return Math.round(r.value);
  if (r.unit === "gap") return `+${Math.round(r.value)} <span class="unit">Elo gap</span>`;
  if (r.unit === "spread") return `±${r.value.toFixed(1)}`;
  return `${r.value} <span class="unit">${esc(r.unit)}</span>`;
}

// the holder first; a second player is the opponent or rival
function who(r) {
  const [a, b] = r.players.map((p) => playerLink(p.playerId, p.displayName, ladder, format));
  if (!b) return a;
  return r.id === "rivalry" ? `${a} vs ${b}` : a;
}

function card(r) {
  const t = r.tournament
    ? `<a href="tournaments.html?id=${encodeURIComponent(r.tournament.tournamentId)}">${esc(r.tournament.name)}</a> · ${esc(r.tournament.date)}`
    : "";
  return `<div class="tile record">
    <div class="label"><span aria-hidden="true">${ICONS[r.id] || "🏅"}</span> ${esc(r.title)}</div>
    <div class="value">${value(r)}</div>
    <div class="holder">${who(r)}</div>
    ${r.detail ? `<div class="sub">${esc(r.detail)}</div>` : ""}
    ${t ? `<div class="sub">${t}</div>` : ""}</div>`;
}

async function load() {
  content.innerHTML = '<p class="muted">Loading…</p>';
  try {
    const data = await api("/records", { query: { ladder, format } });
    content.innerHTML = data.records.length
      ? `<div class="tiles records">${data.records.map(card).join("")}</div>`
      : `<div class="msg">No records yet: nobody has ${data.minMatches} rated matches ${format ? "in this format " : ""}on this ladder.</div>`;
  } catch (err) {
    showError(content, err);
  }
}

ladderToggle(document.getElementById("ladder"), (l) => { ladder = l; load(); });
formatSelect(document.getElementById("format"), (f) => { format = f; load(); });
load();
