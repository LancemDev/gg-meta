const $ = (s) => document.querySelector(s);
const api = async (path, opts) => {
  const res = await fetch(path, opts);
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json();
};
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// ---- tabs ----
document.querySelectorAll(".tabs button").forEach((b) =>
  b.addEventListener("click", () => {
    document.querySelectorAll(".tabs button").forEach((x) => x.classList.remove("active"));
    document.querySelectorAll(".tab").forEach((x) => x.classList.remove("active"));
    b.classList.add("active");
    $(`#tab-${b.dataset.tab}`).classList.add("active");
  })
);

function metaHTML(m) {
  const imgs = (m.images || [])
    .map((i) => (i.path || i.url ? `<img class="meta-img" src="${esc(i.url || ("/images/" + String(i.path || "").replace(/^images\//, "")))}" alt="${esc(i.alt || m.title || "meta image")}" onerror="this.style.display='none'"/>` : ""))
    .join("");
  return `<div class="meta">
    <div><strong>${esc(m.title || m.id)}</strong> <span class="badge">${esc(m.type || "meta")}</span>
      <span class="badge ${esc(m.reliability || "")}">${esc(m.reliability || "?")}</span>
      ${m.verified ? `<span class="badge">verified</span>` : `<span class="badge unverified">unverified</span>`}</div>
    <div class="muted">confidence ${m.confidence ?? "?"} · source ${esc(m.source || "?")}</div>
    <div>${esc(m.description || "")}</div>${imgs}</div>`;
}

// ---- scope ----
async function loadScope() {
  try {
    const s = await api("/api/scope");
    $("#scope").textContent = `Featured + covered countries: ${s.featuredCountries.map((c) => c.name).join(", ")} · ${s.note}`;
  } catch { $("#scope").textContent = "scope unavailable"; }
}

// ---- MODE 1: map ----
async function loadMap() {
  const cs = await api("/api/countries?featured=true");
  const wrap = $("#map-countries");
  wrap.innerHTML = "";
  for (const c of cs) {
    const b = document.createElement("button");
    b.textContent = c.name;
    b.onclick = () => showCountry(c.iso);
    wrap.appendChild(b);
  }
}
async function showCountry(iso) {
  const d = await api(`/api/map/country/${iso}`);
  const c = d.country;
  const langs = (d.languages || [])
    .map((l) => `<li><strong>${esc(l.name)}</strong> <span class="muted">${esc(l.family || "")} · ${esc(l.script || "")}</span>
      ${l.distinctiveFeatures?.length ? `<div class="muted">unique: ${esc(l.distinctiveFeatures.join("; "))}</div>` : ""}
      ${l.similarTo?.length ? `<div class="muted">similar: ${esc(l.similarTo.join(", "))}</div>` : ""}
      ${l.contrastsWith?.length ? `<div class="muted">contrasts: ${esc(l.contrastsWith.join(", "))}</div>` : ""}</li>`).join("");
  const regions = (d.regions || []).map((r) => `<button data-rid="${esc(r.id)}">${esc(r.name)}</button>`).join("");
  $("#map-detail").innerHTML = `
    <h3>${esc(c.name)} <span class="muted">(${esc(c.iso)})</span></h3>
    <p class="muted">driving ${esc(c.drivingSide || "?")} · admin "${esc(c.adminRegionTerm || "region")}" · coverage ${esc(c.coverageStatus || "?")} ${c.coverageVerified ? "" : "(unverified)"} · ${c.featured ? "featured" : ""}</p>
    <p>${esc(c.summary || "")}</p>
    <h4>Metas</h4>${(d.metas || []).map(metaHTML).join("") || `<p class="muted">none yet</p>`}
    <h4>Languages</h4><ul>${langs || `<li class="muted">none</li>`}</ul>
    <h4>Zoom in — regions</h4><div class="countries">${regions || `<span class="muted">none</span>`}</div>`;
  $("#map-detail").querySelectorAll("[data-rid]").forEach((btn) => btn.addEventListener("click", () => showRegion(btn.dataset.rid)));
}
async function showRegion(rid) {
  const d = await api(`/api/map/region/${encodeURIComponent(rid)}`);
  const r = d.region;
  $("#map-detail").innerHTML = `
    <h3>${esc(r.name)} <span class="muted">(${esc(r.type || "region")} · ${esc(r.countryIso || "")})</span></h3>
    <p class="muted">${r.lat ?? "?"}, ${r.long ?? "?"} · ${r.verified ? "verified" : "unverified"} · <button id="back">← back to country</button></p>
    <h4>Region metas</h4>${(d.metas || []).map(metaHTML).join("") || `<p class="muted">none</p>`}
    <h4>Unique to this area</h4>${(d.uniqueMetas || []).map(metaHTML).join("") || `<p class="muted">none</p>`}`;
  const bk = $("#back"); if (bk && d.countryIso) bk.onclick = () => showCountry(d.countryIso);
}

// ---- MODE 2: filter ----
$("#filter-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  const p = new URLSearchParams();
  for (const [k, v] of f.entries()) if (v !== "") p.set(k, v);
  const rows = await api(`/api/filter?${p.toString()}`);
  $("#filter-results").innerHTML = `<p class="muted">${rows.length} result(s)</p>` + (rows.map(metaHTML).join("") || `<p class="muted">none</p>`);
});

// ---- MODE 3: quiz ----
async function loadCountryList() {
  const cs = await api("/api/countries?featured=true");
  $("#country-list").innerHTML = cs.map((c) => `<option value="${esc(c.name)}">${esc(c.iso)}</option>`).join("");
  // aliases as extra options
  const extra = cs.flatMap((c) => (c.aliases || []).map((a) => `<option value="${esc(a)}">${esc(c.name)}</option>`)).join("");
  $("#country-list").innerHTML += extra;
}
async function loadQuiz() {
  const q = await api("/api/quiz?limit=5");
  $("#quiz-note").textContent = q.note || "";
  $("#quiz-question").innerHTML = q.questions.length
    ? q.questions.map((x) => `<div>${x.image ? `<img class="meta-img" src="${esc(x.image.url || ("/images/" + String(x.image.path || "").replace(/^images\//, "")))}" onerror="this.style.display='none'"/>` : ""}${(x.metas || []).map(metaHTML).join("")}</div>`).join("")
    : `<p class="muted">No quiz items yet — add still images + metas (Image nodes). Autocomplete + answer checking are ready.</p>`;
}
$("#quiz-answer").addEventListener("input", async (e) => {
  const v = e.target.value.trim();
  if (!v) { $("#quiz-autocomplete").innerHTML = ""; return; }
  try {
    const sug = await api(`/api/autocomplete?q=${encodeURIComponent(v)}&kinds=country`);
    $("#quiz-autocomplete").innerHTML = `<div class="muted">suggestions: ${sug.map((s) => esc(s.label)).join(", ") || "—"}</div>`;
  } catch {}
});
$("#quiz-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const answer = $("#quiz-answer").value.trim();
  const expected = $("#country-list").querySelector("option") ? null : null; // truth from question when images exist
  const res = await api("/api/quiz/check", {
    method: "POST", headers: { "content-type": "application/json" },
    body: JSON.stringify({ answer, expected, country_iso: null }),
  });
  $("#quiz-result").innerHTML = `<div><strong>${res.correct ? "✓ correct" : "✗ not matching"}</strong> (${esc(res.reason)})</div>
    <div class="muted">suggestions: ${(res.suggestions || []).map((s) => esc(s.label)).join(", ") || "—"}</div>`;
});

// ---- MODE 4: chatbot ----
$("#chat-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const query = $("#chat-query").value.trim();
  const r = await api("/api/chat", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ query, limit: 10 }) });
  const answers = (r.answers || []).map((a, i) => `<div class="meta"><strong>${i + 1}. ${esc(a.label)}</strong>
      <span class="muted">conf ${a.confidence} · score ${a.score}</span>
      <div class="muted">why: ${esc((a.why || []).join("; "))}</div>
      ${(a.images || []).slice(0, 3).map((im) => `<img class="meta-img" src="${esc(im.url || ("/images/" + String(im.path || "").replace(/^images\//, "")))}" onerror="this.style.display='none'"/>`).join("")}</div>`).join("");
  $("#chat-result").innerHTML = `
    <p class="muted">total ${r.total} · notCovered ${esc((r.notCovered || []).join("; ") || "—")} · ${esc(r.scope?.note || "")}</p>
    ${answers || `<p class="muted">no matching metas in scope</p>`}
    <p class="muted small">${esc(r.llmNote || "")}</p>`;
});

// init
loadScope();
loadMap();
loadCountryList();
loadQuiz();
