/* Btechnics VIGI: dashboardkaart (live raster, opnames met kalender, zoombare tijdlijn, speler, download).
 * Enkel voor beheerders (backend weigert ook: alle opnamecommando's en adressen zijn admin-only).
 *
 * Afspelen (v0.3, metingen 30/10/2026): de recorder levert een opname altijd op normale snelheid en kent max 4
 * afspeelsessies. Daarom: meteen kijken via een stream (HA) en tegelijk het stuk als mp4 binnenhalen (3 delen
 * tegelijk). Zodra het bestand klaar is, schakelt de speler over: spoelen, 0,5x tot 16x, beeld per beeld, download.
 */
const VIGI_VERSION = "0.12.3";

// eigen iconen uit de Btechnics stijlgids 2026 (app-iconen en bedieningsiconen): 24 bij 24, kleur van de tekst ernaast
const ICOON = {
  "kruis": "M6.63 4.37L12 9.74L17.37 4.37Q17.93 3.8 18.5 3.8Q19.07 3.8 19.63 4.37Q20.76 5.5 19.63 6.63L14.26 12L19.63 17.37Q20.76 18.5 19.63 19.63Q18.5 20.76 17.37 19.63L12 14.26L6.63 19.63Q5.5 20.76 4.37 19.63Q3.8 19.07 3.8 18.5Q3.8 17.93 4.37 17.37L9.74 12L4.37 6.63Q3.24 5.5 4.37 4.37Q5.5 3.24 6.63 4.37Z",
  "punt-links": "M14.27 19.93L7.47 13.13Q6.34 12 7.47 10.87L14.27 4.07Q15.4 2.94 16.53 4.07Q17.1 4.63 17.1 5.2Q17.1 5.77 16.53 6.33L10.86 12L16.53 17.67Q17.66 18.8 16.53 19.93Q15.97 20.5 15.4 20.5Q14.83 20.5 14.27 19.93Z",
  "punt-rechts": "M9.73 4.07L16.53 10.87Q17.66 12 16.53 13.13L9.73 19.93Q8.6 21.06 7.47 19.93Q6.9 19.37 6.9 18.8Q6.9 18.23 7.47 17.67L13.14 12L7.47 6.33Q6.34 5.2 7.47 4.07Q8.03 3.5 8.6 3.5Q9.17 3.5 9.73 4.07Z",
  "downloaden": "M4 14.4L7.5 14.4L9.85 17.69Q10.1 18.06 10.47 18.31Q12.62 19.85 14.15 17.69L16.5 14.4L20 14.4C21.05 14.4 21.9 15.25 21.9 16.3L21.9 19C21.9 20.66 20.56 22 18.9 22L5.1 22C3.44 22 2.1 20.66 2.1 19L2.1 16.3C2.1 15.25 2.95 14.4 4 14.4ZM13.4 3.4L13.4 8.28L16.93 8.28Q17.88 8.28 17.88 9.23Q17.88 9.53 17.7 9.78L12.77 16.71Q12.22 17.48 11.45 16.93Q11.32 16.84 11.23 16.71L6.3 9.78Q5.75 9.01 6.52 8.46Q6.76 8.28 7.07 8.28L10.6 8.28L10.6 3.4Q10.6 2 12 2Q13.4 2 13.4 3.4Z",
  "handleiding": "M7.05 2L17.9 2C18.85 2 19.62 2.77 19.62 3.71L19.62 17.81L7.43 17.81C6.85 17.81 6.38 18.28 6.38 18.86C6.38 19.44 6.85 19.9 7.43 19.9L19.62 19.9L19.62 20.76C19.62 21.45 19.06 22 18.38 22L7.05 22C5.57 22 4.38 20.81 4.38 19.33L4.38 4.67C4.38 3.19 5.57 2 7.05 2ZM13.33 9.24Q13.33 8.1 12.19 8.1Q11.05 8.1 11.05 9.24L11.05 13.71Q11.05 14.86 12.19 14.86Q13.33 14.86 13.33 13.71ZM10.86 5.81C10.86 6.55 11.45 7.14 12.19 7.14C12.93 7.14 13.52 6.55 13.52 5.81C13.52 5.07 12.93 4.48 12.19 4.48C11.45 4.48 10.86 5.07 10.86 5.81Z",
  "prullenbak": "M4.95 8.57L19.05 8.57Q19.24 8.57 19.24 8.76Q19.24 8.77 19.24 8.78L18.38 19.54Q18.19 22.01 15.71 22L8.29 22Q5.81 22.01 5.62 19.54L4.76 8.78Q4.75 8.68 4.8 8.63Q4.84 8.58 4.94 8.57Q4.94 8.57 4.95 8.57ZM10.19 2L13.81 2C14.76 2 15.52 2.77 15.52 3.71L15.52 4.29L19.38 4.29C20.14 4.29 20.76 4.9 20.76 5.67C20.76 6.43 20.14 7.05 19.38 7.05L4.62 7.05C3.86 7.05 3.24 6.43 3.24 5.67C3.24 4.9 3.86 4.29 4.62 4.29L8.48 4.29L8.48 3.71C8.48 2.77 9.24 2 10.19 2ZM10.76 12.19Q10.76 11.24 9.81 11.24Q8.86 11.24 8.86 12.19L8.86 17.9Q8.86 18.86 9.81 18.86Q10.76 18.86 10.76 17.9ZM15.14 12.19Q15.14 11.24 14.19 11.24Q13.24 11.24 13.24 12.19L13.24 17.9Q13.24 18.86 14.19 18.86Q15.14 18.86 15.14 17.9Z",
  "kopieren": "M11 8L19 8C20.66 8 22 9.34 22 11L22 19C22 20.66 20.66 22 19 22L11 22C9.34 22 8 20.66 8 19L8 11C8 9.34 9.34 8 11 8ZM5 2L13 2C14.66 2 16 3.34 16 5L16 6.2L10.8 6.2C8.26 6.2 6.2 8.26 6.2 10.8L6.2 16L5 16C3.34 16 2 14.66 2 13L2 5C2 3.34 3.34 2 5 2Z",
  "tonen": "M12 4.75C16.77 4.75 20.11 7.9 21.73 10.95C22.09 11.6 22.09 12.4 21.73 13.05C20.11 16.1 16.77 19.25 12 19.25C7.23 19.25 3.89 16.1 2.27 13.05C1.91 12.4 1.91 11.6 2.27 10.95C3.89 7.9 7.23 4.75 12 4.75ZM7.52 12C7.52 14.48 9.52 16.48 12 16.48C14.48 16.48 16.48 14.48 16.48 12C16.48 9.52 14.48 7.52 12 7.52C9.52 7.52 7.52 9.52 7.52 12ZM9.61 12C9.61 10.68 10.68 9.61 12 9.61C13.32 9.61 14.39 10.68 14.39 12C14.39 13.32 13.32 14.39 12 14.39C10.68 14.39 9.61 13.32 9.61 12Z",
  "bericht": "M12.03 2C16.2 2.02 19.93 4.62 21.37 8.54C22.82 12.45 21.68 16.86 18.51 19.58C15.35 22.3 10.83 22.77 7.17 20.76L3.27 21.9C2.95 21.98 2.61 21.88 2.38 21.65C2.15 21.42 2.05 21.08 2.12 20.76L3.27 16.86C1.54 13.76 1.59 9.98 3.39 6.92C5.2 3.86 8.48 1.99 12.03 2ZM15.08 12C15.08 12.79 15.72 13.43 16.51 13.43C17.29 13.43 17.93 12.79 17.93 12C17.93 11.21 17.29 10.57 16.51 10.57C15.72 10.57 15.08 11.21 15.08 12ZM6.12 12C6.12 12.79 6.76 13.43 7.55 13.43C8.34 13.43 8.98 12.79 8.98 12C8.98 11.21 8.34 10.57 7.55 10.57C6.76 10.57 6.12 11.21 6.12 12ZM10.6 12C10.6 12.79 11.24 13.43 12.03 13.43C12.82 13.43 13.46 12.79 13.46 12C13.46 11.21 12.82 10.57 12.03 10.57C11.24 10.57 10.6 11.21 10.6 12Z",
  "gebruikers": "M2 19.21L2 17.91C2 15.15 4.24 12.91 7 12.91L10.34 12.91C13.11 12.91 15.35 15.15 15.35 17.91L15.35 19.21C15.35 19.88 14.81 20.41 14.14 20.41L3.2 20.41C2.54 20.41 2 19.88 2 19.21ZM4.87 7.53C4.87 5.43 6.57 3.73 8.67 3.73C10.77 3.73 12.47 5.43 12.47 7.53C12.47 9.63 10.77 11.33 8.67 11.33C6.57 11.33 4.87 9.63 4.87 7.53ZM16.76 18.22L16.76 17.91Q16.76 15.25 14.88 13.37Q13.99 12.48 12.92 12.01C13.46 11.77 14.05 11.64 14.68 11.64L17.61 11.64C20.03 11.64 22 13.6 22 16.03L22 17.17C22 17.75 21.53 18.22 20.94 18.22ZM13.65 9.14Q13.89 8.38 13.89 7.53Q13.89 6.22 13.33 5.14C13.92 4.2 14.96 3.59 16.14 3.59C17.99 3.59 19.48 5.08 19.48 6.92C19.48 8.76 17.99 10.25 16.14 10.25C15.15 10.25 14.26 9.82 13.65 9.14Z",
  "pen": "M13.33 5.92L18.08 10.67Q18.22 10.82 18.08 10.96L8.65 20.39Q8.61 20.43 8.56 20.44L3.31 21.95Q2.73 22.12 2.31 21.69Q1.88 21.27 2.05 20.69L3.56 15.44Q3.57 15.39 3.61 15.35L13.04 5.92Q13.18 5.78 13.33 5.92ZM19.3 2.54L21.46 4.7C22.18 5.41 22.18 6.57 21.46 7.29L20.6 8.15C19.88 8.87 18.72 8.87 18.01 8.15L15.85 5.99C15.13 5.28 15.13 4.12 15.85 3.4L16.71 2.54C17.43 1.82 18.59 1.82 19.3 2.54Z",
  "plus": "M13.6 4L13.6 10.4L20 10.4Q21.6 10.4 21.6 12Q21.6 13.6 20 13.6L13.6 13.6L13.6 20Q13.6 21.6 12 21.6Q10.4 21.6 10.4 20L10.4 13.6L4 13.6Q2.4 13.6 2.4 12Q2.4 10.4 4 10.4L10.4 10.4L10.4 4Q10.4 2.4 12 2.4Q13.6 2.4 13.6 4Z",
  "vinkje": "M5.13 11.32L9.26 15.45L18.83 5.16Q19.92 3.99 21.09 5.08Q21.68 5.62 21.7 6.19Q21.72 6.75 21.17 7.34L10.47 18.84Q10.45 18.86 10.43 18.88Q9.3 20.01 8.17 18.88L2.87 13.58Q2.3 13.02 2.3 12.45Q2.3 11.88 2.87 11.32Q4 10.19 5.13 11.32Z",
  "koppeling": "M3.43 13.65L6.44 10.65C6.86 10.23 7.33 9.9 7.84 9.67Q7.83 9.78 7.83 9.9Q7.83 10.42 7.91 10.91L9.2 12.21C8.93 12.31 8.68 12.46 8.47 12.68L5.46 15.68C4.67 16.47 4.67 17.75 5.46 18.54C6.25 19.33 7.53 19.33 8.32 18.54L11.32 15.53C12.11 14.74 12.11 13.47 11.32 12.68L10.65 13.35C8.74 11.44 8.74 8.35 10.65 6.44L13.65 3.43C15.56 1.52 18.66 1.52 20.57 3.43C22.48 5.34 22.48 8.44 20.57 10.35L17.56 13.35C17.14 13.77 16.67 14.1 16.16 14.33Q16.17 14.22 16.17 14.1Q16.17 13.58 16.09 13.09L14.8 11.79C15.07 11.69 15.32 11.54 15.53 11.32L18.54 8.32C19.33 7.53 19.33 6.25 18.54 5.46C17.75 4.67 16.47 4.67 15.68 5.46L12.68 8.47C11.89 9.26 11.89 10.53 12.68 11.32L13.35 10.65C15.26 12.56 15.26 15.65 13.35 17.56L10.35 20.57C8.44 22.48 5.34 22.48 3.43 20.57C1.52 18.66 1.52 15.56 3.43 13.65Z",
  "blokkeren": "M2 12C2 6.48 6.48 2 12 2C17.52 2 22 6.48 22 12C22 17.52 17.52 22 12 22C6.48 22 2 17.52 2 12ZM17.94 15.89C18.67 14.77 19.1 13.44 19.1 12C19.1 8.08 15.92 4.9 12 4.9C10.56 4.9 9.23 5.33 8.11 6.06L17.94 15.89ZM4.9 12C4.9 15.92 8.08 19.1 12 19.1C13.44 19.1 14.77 18.67 15.89 17.94L6.06 8.11C5.33 9.23 4.9 10.56 4.9 12Z",
  "punt-omlaag": "M19.93 9.73L13.13 16.53Q12 17.66 10.87 16.53L4.07 9.73Q2.94 8.6 4.07 7.47Q4.63 6.9 5.2 6.9Q5.77 6.9 6.33 7.47L12 13.14L17.67 7.47Q18.8 6.34 19.93 7.47Q20.5 8.03 20.5 8.6Q20.5 9.17 19.93 9.73Z",
  "vernieuwen": "M12.14 6.39Q9.66 6.38 7.82 8.06Q5.99 9.73 5.76 12.2Q5.53 14.67 7.03 16.65Q8.53 18.63 10.97 19.08Q13.41 19.53 15.52 18.22Q17.63 16.9 18.29 14.51Q18.48 13.84 18.91 13.59Q19.35 13.35 20.02 13.54Q21.37 13.92 20.99 15.26Q20.03 18.7 17 20.59Q13.97 22.48 10.46 21.84Q6.95 21.19 4.8 18.34Q2.64 15.5 2.97 11.94Q3.3 8.39 5.94 5.99Q8.57 3.58 12.14 3.59L12.14 2.99C12.14 2.29 12.84 1.79 13.54 2.09L19.14 4.89C19.94 5.29 19.94 6.39 19.14 6.79L13.54 9.59C12.84 9.89 12.14 9.39 12.14 8.69L12.14 6.39Z",
  "afspelen": "M6.6 6.3c0-1.2 1.3-1.9 2.3-1.3l10 6.4c1 .6 1 2 0 2.6l-10 6.4c-1 .6-2.3-.1-2.3-1.3z",
  "pauze": "M7.1 4h1.4a1.6 1.6 0 0 1 1.6 1.6v12.8a1.6 1.6 0 0 1-1.6 1.6h-1.4a1.6 1.6 0 0 1-1.6-1.6v-12.8a1.6 1.6 0 0 1 1.6-1.6zM15.5 4h1.4a1.6 1.6 0 0 1 1.6 1.6v12.8a1.6 1.6 0 0 1-1.6 1.6h-1.4a1.6 1.6 0 0 1-1.6-1.6v-12.8a1.6 1.6 0 0 1 1.6-1.6z",
  "volgende": "M4 6.2c0-1.1 1.2-1.8 2.2-1.2l9 5.8c.9.6.9 1.9 0 2.5l-9 5.8C5.2 19.7 4 19 4 17.9zM17.9 4.6h0.8a1.5 1.5 0 0 1 1.5 1.5v11.8a1.5 1.5 0 0 1-1.5 1.5h-0.8a1.5 1.5 0 0 1-1.5-1.5v-11.8a1.5 1.5 0 0 1 1.5-1.5z",
  "vorige": "M20 6.2c0-1.1-1.2-1.8-2.2-1.2l-9 5.8c-.9.6-.9 1.9 0 2.5l9 5.8c1 .6 2.2-.1 2.2-1.2zM5.3 4.6h0.8a1.5 1.5 0 0 1 1.5 1.5v11.8a1.5 1.5 0 0 1-1.5 1.5h-0.8a1.5 1.5 0 0 1-1.5-1.5v-11.8a1.5 1.5 0 0 1 1.5-1.5z",
};
const ic = (n) => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path fill-rule="evenodd" d="${ICOON[n]}"/></svg>`;
// Raleway zit in de koppeling zelf, zo klopt het lettertype ook in een Home Assistant zonder het Btechnics-thema
const letters = () => {
  if (!window.FontFace || !document.fonts || [...document.fonts].some((f) => /^"?Btechnics Raleway"?$/.test(f.family))) return;
  for (const w of [400, 600, 700, 800]) document.fonts.add(new FontFace("Btechnics Raleway", `url(/btechnics_vigi_static/fonts/raleway-${w}.woff2) format("woff2")`, { weight: String(w), display: "swap" }));
};

// Soort beeld uit de kop van een mp4 (avcC of hvcC), zoals MediaSource het wil horen. null = kop nog niet volledig.
const mins = (s) => { const n = Math.max(1, Math.round(s / 60)); return n < 2 ? "1 minuut" : n + " minuten"; };
function mp4Codec(u) {
  const zoek = (n) => { const c = [...n].map((x) => x.charCodeAt(0)); for (let i = 0; i < u.length - 20; i++) if (u[i] === c[0] && u[i + 1] === c[1] && u[i + 2] === c[2] && u[i + 3] === c[3]) return i + 4; return -1; };
  if (zoek("moof") < 0) return null;
  const hex = (x) => x.toString(16).toUpperCase(), a = zoek("avcC"), h = zoek("hvcC");
  if (a > 0) return `video/mp4; codecs="avc1.${[1, 2, 3].map((k) => hex(u[a + k]).padStart(2, "0")).join("")}"`;
  if (h < 0) return null;
  let om = 0, fl = ((u[h + 2] << 24) | (u[h + 3] << 16) | (u[h + 4] << 8) | u[h + 5]) >>> 0;
  for (let i = 0; i < 32; i++) { om = ((om << 1) | (fl & 1)) >>> 0; fl >>>= 1; }
  const beperk = [...u.slice(h + 6, h + 12)]; while (beperk.length && !beperk[beperk.length - 1]) beperk.pop();
  return `video/mp4; codecs="hvc1.${["", "A", "B", "C"][u[h + 1] >> 6]}${u[h + 1] & 31}.${hex(om)}.${u[h + 1] & 32 ? "H" : "L"}${u[h + 12]}${beperk.map((x) => "." + hex(x)).join("")}"`;
}

// Oude video's echt loslaten: een verwijderde <video> met src blijft anders het bestand verder binnenhalen
// en neemt bandbreedte van het volgende venster (test 30/10/2026: volgend bestand pas na 90 s geladen).
function dropMedia(box) {
  box.querySelectorAll("ha-hls-player,video").forEach((x) => {
    if (x.tagName === "VIDEO") { try { x.pause(); x.removeAttribute("src"); x.load(); } catch (e) { /* niets */ } }
    x.remove();
  });
}
const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pad = (n) => String(n).padStart(2, "0");
const SPEEDS = [0.5, 1, 2, 4, 8, 16];
const MAAND = ["januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september", "oktober", "november", "december"];
const DAG = ["ma", "di", "wo", "do", "vr", "za", "zo"];

function tzParts(ms, tz) {
  const f = new Intl.DateTimeFormat("en-GB", { timeZone: tz, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" });
  const o = {};
  for (const p of f.formatToParts(new Date(ms))) o[p.type] = p.value;
  return { y: +o.year, mo: +o.month, d: +o.day, h: +o.hour, mi: +o.minute, s: +o.second };
}
// lokale tijd (in tijdzone tz) naar epoch-seconden, ook rond zomer/wintertijd
function localToEpoch(y, m, d, h, mi, tz) {
  const want = Date.UTC(y, m - 1, d, h, mi, 0);
  let t = want;
  for (let i = 0; i < 3; i++) {
    const p = tzParts(t, tz);
    t -= Date.UTC(p.y, p.mo - 1, p.d, p.h, p.mi, p.s) - want;
  }
  return Math.round(t / 1000);
}
const dayStart = (day, tz) => localToEpoch(+day.slice(0, 4), +day.slice(4, 6), +day.slice(6, 8), 0, 0, tz);
function addDays(day, n) {
  const t = new Date(Date.UTC(+day.slice(0, 4), +day.slice(4, 6) - 1, +day.slice(6, 8) + n));
  return `${t.getUTCFullYear()}${pad(t.getUTCMonth() + 1)}${pad(t.getUTCDate())}`;
}
function todayStr(tz) { const p = tzParts(Date.now(), tz); return `${p.y}${pad(p.mo)}${pad(p.d)}`; }
// niemand kan verder terug dan 30 dagen; de server weigert het ook (Matthias 23/12/2026)
function oldestStr(tz) { const p = tzParts(Date.now() - 30 * 86400000 + 900000, tz); return `${p.y}${pad(p.mo)}${pad(p.d)}`; }
function hms(sec, tz) { const p = tzParts(sec * 1000, tz); return `${pad(p.h)}u${pad(p.mi)}m${pad(p.s)}`; }
function hm(sec, tz) { const p = tzParts(sec * 1000, tz); return `${pad(p.h)}u${pad(p.mi)}`; }
function dayLabel(day, long) {
  const t = new Date(Date.UTC(+day.slice(0, 4), +day.slice(4, 6) - 1, +day.slice(6, 8), 12));
  return t.toLocaleDateString("nl-BE", { weekday: long ? "long" : "short", day: "numeric", month: long ? "long" : "short", timeZone: "UTC" });
}
function dur(s) {
  s = Math.max(0, Math.round(s));
  if (s >= 3600) return `${Math.floor(s / 3600)}u${pad(Math.floor((s % 3600) / 60))}`;
  if (s >= 60) return `${Math.floor(s / 60)} min${s % 60 ? " " + (s % 60) + " s" : ""}`;
  return `${s} s`;
}

class BtechnicsVigiCard extends HTMLElement {
  setConfig(config) { this._config = config || {}; }
  getCardSize() { return 12; }
  static getStubConfig() { return {}; }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    this.toggleAttribute("donker", !!(hass.themes && hass.themes.darkMode));
    if (first) this._init();
    else if (this._tab === "live") this._updateLive();
  }

  connectedCallback() { if (this._hass && this._ready) this._startTimers(); else if (this._hass && this._initAborted) { this._initAborted = false; this._init(); } }
  disconnectedCallback() { this._stopTimers(); this._stopAll(); }

  get _tz() { return (this._hass && this._hass.config && this._hass.config.time_zone) || Intl.DateTimeFormat().resolvedOptions().timeZone; }
  // superadmin (HA-beheerder) of de rol Admin (rollen uit Btechnics IOT, in te stellen in de Work-app); de recorder-koppeling meldt het in channels
  get _admin() { return this._roleAdmin != null ? this._roleAdmin : !!(this._hass && this._hass.user && this._hass.user.is_admin); }

  async _init() {
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    letters();
    this._stopTimers();
    // links en codes blijven in dit tabblad staan als HA de pagina opnieuw opbouwt: de server kent ze niet meer
    if (!this._dosKeys) {
      let k = {};
      try { k = JSON.parse(sessionStorage.getItem("btechnics_vigi_dos")) || {}; } catch (e) { /* geen opslag */ }
      this._dosKeys = k.keys || {};
      if (k.id && !this._tab) { this._tab = "dos"; this._dosId = k.id; }
      // vaste link naar een dossier (?dossier=nummer), bijvoorbeeld uit de planning; daarna uit het adres, zodat herladen gewoon werkt
      const u = new URL(location.href), nr = u.searchParams.get("dossier");
      if (/^[A-Za-z0-9_-]{1,40}$/.test(nr || "")) {
        this._tab = "dos"; this._dosId = this._dosLink = nr;
        u.searchParams.delete("dossier");
        history.replaceState(history.state, "", u);
      }
    }
    this._tab = this._tab || "live";
    const today = todayStr(this._tz);
    this._sel = this._sel || { channel: null, day: today, hour: null };
    this._cal = this._cal || { y: +today.slice(0, 4), m: +today.slice(4, 6) };
    this._days = this._days || {};
    this._speed = this._speed || 1;
    this._auto = this._auto !== false;
    this._shell();
    // Na een herstart van HA bleef de kaart op "Laden…" staan: de aanvraag ging verloren tijdens het opnieuw verbinden
    // of de koppeling was nog niet geladen (test 30/10/2026). Daarom met tijdslimiet en opnieuw proberen.
    const run = (this._initRun = (this._initRun || 0) + 1);
    for (let i = 0; ; i++) {
      try {
        const r = await Promise.race([this._hass.callWS({ type: "btechnics_vigi/channels" }),
          new Promise((_, no) => setTimeout(() => no(new Error("geen antwoord")), 8000))]);
        this._channels = r.channels || [];
        this._entry = r.entry_id;
        this._roleAdmin = !!r.admin;
        this._err = null;
        break;
      } catch (e) {
        if (run !== this._initRun) return;
        if (!this.isConnected) { this._initRun++; this._initAborted = true; return; }   // connectedCallback start opnieuw
        if (i >= 20) { this._err = "Recorder niet bereikbaar: " + (e.message || e.code || e); this._channels = []; break; }
        const b = this.shadowRoot.querySelector(".empty");
        if (b) b.textContent = "Laden… (Home Assistant start nog of de recorder antwoordt niet)";
        await new Promise((r) => setTimeout(r, 3000));
      }
    }
    if (this._sel.channel == null && this._channels.length) this._sel.channel = this._channels[0].channel;
    this._ready = true;
    this._shell();
    if (this.isConnected) this._startTimers();   // audit: geen timer als de kaart intussen weg is
  }

  _startTimers() {
    this._stopTimers();
    this._snapT = setInterval(() => this._refreshSnaps(), 4000);
    // vandaag: nieuwe meldingen elke 30 s bijwerken op de tijdlijn
    this._evT = setInterval(async () => {
      if (this._tab !== "rec" || !this._admin || this._sel.day !== todayStr(this._tz) || document.hidden) return;
      await this._loadEvents();
      this._drawDay();
    }, 30000);
    // dossiers: voortgang en nieuwe aanduidingen, niet terwijl er iets ingevuld of bevestigd wordt
    this._dosT = setInterval(() => {
      if (this._tab !== "dos" || this._dosNew || document.hidden || !this._admin) return;
      const b = this.shadowRoot.getElementById("body"), a = this.shadowRoot.activeElement;
      // op een gsm verliest een veld de focus als het toetsenbord sluit: wat er getypt is, mag niet verdwijnen
      if (this._dosList || b.querySelector("details[open]") || (a && b.contains(a) && a.tagName !== "BODY")) return;
      if ([...b.querySelectorAll("input, textarea, select")].some((x) => x.name !== "intro" && (x.tagName === "SELECT" ? x.selectedIndex > 0 : x.value !== x.defaultValue))) return;
      this._loadDos(true);
    }, 10000);
    this._tickT = setInterval(() => this._tick(), 500);
  }
  _stopTimers() { clearInterval(this._snapT); clearInterval(this._tickT); clearInterval(this._evT); clearInterval(this._dosT); this._snapT = this._tickT = this._evT = null; }

  _shell() {
    const r = this.shadowRoot;
    const tabs = [["live", "Live"]].concat(this._admin ? [["rec", "Opnames"], ["dos", "Dossiers"]] : []);
    r.innerHTML = `<style>${CSS}</style><ha-card>
      <div class="top"><nav class="tabs" aria-label="Weergave">${tabs.map(([k, l]) => `<button class="tab ${this._tab === k ? "on" : ""}" data-tab="${k}"${this._tab === k ? ` aria-current="page"` : ""}>${l}</button>`).join("")}</nav>
      <span class="topr"><button class="helpb ${this._help ? "on" : ""}" id="helpb" aria-label="Handleiding" title="Handleiding">${ic("handleiding")}<span>Handleiding</span></button><span class="ver">Btechnics VIGI ${VIGI_VERSION}</span></span></div>
      ${this._help ? `<div class="help">${HELP(this._admin)}</div>` : ""}
      ${this._err ? `<div class="err">${esc(this._err)}</div>` : ""}
      ${this._dosLink && this._ready && !this._admin && !this._err ? `<div class="err">Dossiers openen kan enkel met de rol Admin. Vraag die rol aan je beheerder.</div>` : ""}
      <div id="body" class="b-${this._tab}">${this._ready ? "" : `<div class="empty">Laden…</div>`}</div></ha-card>`;
    r.getElementById("helpb").addEventListener("click", () => {
      this._help = !this._help;
      const h = r.querySelector(".help");
      if (h) { h.remove(); r.getElementById("helpb").classList.remove("on"); return; }
      r.querySelector(".top").insertAdjacentHTML("afterend", `<div class="help">${HELP(this._admin)}</div>`);
      r.getElementById("helpb").classList.add("on");
    });
    r.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => {
      if (this._tab === b.dataset.tab) return;
      this._tab = b.dataset.tab;
      this._names = false;
      this._stopAll();
      this._shell();
      this._reloadNames();
    }));
    if (!this._ready) return;
    if (this._tab === "rec" && this._admin) this._renderRec(); else if (this._tab === "dos" && this._admin) this._renderDos(); else this._renderLive();
  }

  _chName(ch) { const c = (this._channels || []).find((x) => x.channel === ch); return c ? c.name : `Kanaal ${ch}`; }

  // namen die op een ander toestel gewijzigd zijn overnemen bij het wisselen van tabblad
  async _reloadNames() {
    try {
      const r = await this._hass.callWS({ type: "btechnics_vigi/channels" });
      const key = (l) => (l || []).map((c) => c.channel + c.name).join("|");
      if (key(r.channels) === key(this._channels) || this._dosNew || this._names) return;
      this._channels = r.channels;
      if (this._tab === "live" && this._liveCh != null) return;
      this._shell();
    } catch (e) { /* volgende keer */ }
  }

  /* ---- namen van de camera's (vraag Matthias 23/12/2026) ---- */
  _renderNames(body) {
    body.innerHTML = `<form class="dform nform" novalidate><h3>Namen van de camera's</h3>
      <div class="sub">Deze namen komen overal terug: hier, bij de opnames, in de dossiers, bij de kijkers en in de sensoren.</div>
      ${this._channels.map((c) => `<div class="nrow tile" data-ch="${c.channel}"><div class="img"><img alt=""><span class="off"></span></div>
        <label>Kanaal ${c.channel}, ${esc(c.model || "")}<input name="n${c.channel}" maxlength="40" value="${esc(c.name === c.model ? "" : c.name)}" placeholder="Bijvoorbeeld: café toog"></label></div>`).join("")}
      <div class="err" id="nerr" role="alert" hidden></div>
      <div class="drow"><button class="prim" type="submit">Namen bewaren</button><button class="nav" type="button" id="nweg">Annuleren</button></div></form>`;
    const f = body.querySelector("form");
    body.querySelector("#nweg").addEventListener("click", () => { this._names = false; this._renderLive(); });
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      const b = f.querySelector(".prim"), err = body.querySelector("#nerr"), names = {};
      for (const c of this._channels) names[c.channel] = f[`n${c.channel}`].value;
      b.disabled = true; err.hidden = true;
      try {
        this._channels = (await this._hass.callWS({ type: "btechnics_vigi/names/set", names })).channels;
        this._names = false;
        this._renderLive();
      } catch (x) { err.textContent = "Bewaren mislukt: " + (x.message || x.code); err.hidden = false; b.disabled = false; }
    });
    setTimeout(() => this._refreshSnaps(true), 50);
  }

  /* ================= Live ================= */
  _renderLive() {
    const body = this.shadowRoot.getElementById("body");
    const chs = this._channels || [];
    if (!this._admin) { body.innerHTML = `<div class="empty">De camerabeelden zijn enkel voor de rollen Superadmin en Admin.</div>`; return; }
    if (!chs.length) { body.innerHTML = `<div class="empty">Geen camera's gevonden.</div>`; return; }
    if (this._names) return this._renderNames(body);
    body.innerHTML = `<div class="grid">${chs.map((c) => `
      <button class="tile ${c.online ? "" : "unavail"}" data-ch="${c.channel}">
        <div class="img"><img alt=""><span class="off">${c.online ? "Laden…" : "Niet bereikbaar"}</span></div>
        <div class="cap"><i class="sti ${c.online ? "" : "fout"}"></i><b>${esc(c.name)}</b><span class="sub">Kanaal ${c.channel}</span></div>
      </button>`).join("")}</div>
      <div class="hint">Beelden vernieuwen om de 4 seconden zolang ze zichtbaar zijn. Klik op een camera voor live beeld.</div>
      <button class="nav" id="nknop">${ic("pen")}Camera's een naam geven</button>
      <div class="modal" id="modal" hidden><div class="mbox"><div class="mhead"><b id="mtitle"></b><button class="nav" id="mclose">${ic("kruis")}Sluiten</button></div><div class="vbox" id="mlive"></div></div></div>`;
    body.querySelectorAll(".tile").forEach((t) => t.addEventListener("click", () => this._openLive(+t.dataset.ch)));
    body.querySelector("#nknop").addEventListener("click", () => { this._names = true; this._renderLive(); });
    body.querySelector("#mclose").addEventListener("click", () => this._closeLive());
    body.querySelector("#modal").addEventListener("click", (ev) => { if (ev.target.id === "modal") this._closeLive(); });
    // enkel zichtbare beelden vernieuwen (audit: belasting Pi en recorder)
    this._io && this._io.disconnect();
    this._visible = new Set();
    this._io = new IntersectionObserver((ents) => {
      for (const e of ents) { const ch = +e.target.dataset.ch; if (e.isIntersecting) this._visible.add(ch); else this._visible.delete(ch); }
    });
    body.querySelectorAll(".tile").forEach((t) => this._io.observe(t));
    setTimeout(() => this._refreshSnaps(true), 50);
  }

  _updateLive() { /* status komt uit channels; elke minuut opnieuw bij hertekenen */ }

  async _refreshSnaps(all) {
    if (this._tab !== "live" || !this.shadowRoot || document.hidden || this._liveCh != null || !this._entry) return;
    for (const t of this.shadowRoot.querySelectorAll(".tile")) {
      const ch = +t.dataset.ch;
      if (t.classList.contains("unavail") || t._busy || (!all && !(this._visible && this._visible.has(ch)))) continue;
      t._busy = true;
      this._hass.fetchWithAuth(`/api/btechnics_vigi/snapshot/${this._entry}/${ch}`).then(async (r) => {
        if (!r.ok) throw new Error(r.status);
        const url = URL.createObjectURL(await r.blob());
        const img = t.querySelector("img");
        if (img._url) URL.revokeObjectURL(img._url);
        img._url = url;
        img.src = url;
        t.querySelector(".off").textContent = "";
      }).catch(() => { t.querySelector(".off").textContent = "Geen beeld"; }).finally(() => { t._busy = false; });
    }
  }

  async _openLive(ch) {
    this._liveCh = ch;
    const m = this.shadowRoot.getElementById("modal"), hier = () => this._liveCh === ch && !m.hidden;
    this.shadowRoot.getElementById("mtitle").textContent = this._chName(ch) + " live";
    const host = this.shadowRoot.getElementById("mlive");
    // meteen het laatste stilstaande beeld uit het raster, daarover de status
    const tegel = this.shadowRoot.querySelector(`.tile[data-ch="${ch}"] img`);
    host.innerHTML = `<div class="status">Live beeld starten…</div>`;
    if (tegel && tegel.src) { const p = document.createElement("img"); p.className = "poster"; p.alt = ""; p.src = tegel.src; host.prepend(p); }
    m.hidden = false;
    // De snelle stroom werkt overal. WebRTC heeft minder vertraging maar lukt vaak enkel op het eigen netwerk: dat
    // probeert op de achtergrond en neemt over als het lukt (24/12/2026: van buitenaf wachtte het beeld er 8 s op).
    let rtc = false;
    const rtcP = this._webrtc(ch, host, hier).then((ok) => { rtc = ok; return ok; });
    const snel = await this._fast(`/api/btechnics_vigi/stroom/${this._entry}/${ch}`, () => hier() && !rtc,
      (v) => { host.innerHTML = ""; host.appendChild(v); }, true);
    if (snel || !hier() || await rtcP || !hier()) return;
    try {
      const { url } = await this._hass.callWS({ type: "btechnics_vigi/live", channel: ch });
      const ok = await this._waitHls(url, hier,
        (s) => { const st = host.querySelector(".status"); if (st) st.textContent = `Live beeld starten via HLS… ${s} s (tot 15 s)`; });
      if (!hier()) return;
      if (!ok) throw new Error("de camera antwoordt niet");
      host.innerHTML = "";
      host.appendChild(this._hlsPlayer(url));
    } catch (e) {
      host.innerHTML = `<div class="status err">Live beeld mislukt: ${esc(e.message || e.code)}</div>`;
    }
  }

  // Doorlopende mp4 via fetch in een MediaSource: beeld zodra het eerste stukje binnen is. "hier" zegt of het beeld nog
  // gewenst is; zo niet, dan stopt het ophalen en geeft de server de plaats op de recorder vrij. true = het speelt.
  async _fast(pad, hier, toon, live) {
    const MS = window.ManagedMediaSource || window.MediaSource;
    if (!MS) return false;
    const ac = new AbortController(), ms = new MS(), v = document.createElement("video");
    v.muted = true; v.autoplay = true; v.playsInline = true; v.controls = !!live; v.disableRemotePlayback = true; v.disablePictureInPicture = true;
    v.setAttribute("controlslist", "nodownload noplaybackrate"); v.addEventListener("contextmenu", (e) => e.preventDefault());
    const url = URL.createObjectURL(ms); v.src = url;
    let sb = null, wacht = [], begonnen = false, klaar = false, dicht = false;
    const stop = () => { if (dicht) return; dicht = true; clearInterval(tik); ac.abort(); URL.revokeObjectURL(url); };
    const tik = setInterval(() => { if (!hier()) return stop();
      const b = v.buffered; if (!begonnen || !b.length) return;
      const eind = b.end(b.length - 1);
      if (live && eind - v.currentTime > 4) v.currentTime = eind - 1;            // achterop geraakt
      if (!live) for (let i = 0; i < b.length; i++) if (b.start(i) > v.currentTime && v.readyState < 3) { v.currentTime = b.start(i) + .05; break; }   // over een gat in de opname
      if (live && document.visibilityState === "visible" && v.paused) v.play().catch(() => {});
    }, 500);
    const duw = () => { if (dicht || !sb || sb.updating || ms.readyState !== "open") return;
      try {
        const b = v.buffered;
        if (live && b.length && v.currentTime - b.start(0) > 40) return sb.remove(b.start(0), v.currentTime - 20);
        if (wacht.length) { const n = wacht.reduce((x, y) => x + y.length, 0), u = new Uint8Array(n); let o = 0; for (const w of wacht) { u.set(w, o); o += w.length; } wacht = []; sb.appendBuffer(u); }
        else if (klaar) ms.endOfStream();
      } catch (e) { stop(); } };
    const speelt = new Promise((res) => {
      v.addEventListener("loadeddata", () => { if (!hier() || dicht) return res(false); begonnen = true; toon(v); v.play().catch(() => {}); res(true); }, { once: true });
      v.addEventListener("error", () => { stop(); res(false); });
      setTimeout(() => { if (!begonnen) { stop(); res(false); } }, 15000);
      ac.signal.addEventListener("abort", () => res(false));
    });
    (async () => {
      try {
        const [r] = await Promise.all([this._hass.fetchWithAuth(pad, { signal: ac.signal }),
          new Promise((res) => ms.addEventListener("sourceopen", res, { once: true }))]);
        if (!r.ok || !r.body) return stop();
        const lees = r.body.getReader(); let kop = new Uint8Array(0);
        for (;;) {
          const { done, value } = await lees.read();
          if (dicht) return;
          if (done) break;
          if (sb) { wacht.push(value); duw(); continue; }
          const s = new Uint8Array(kop.length + value.length); s.set(kop); s.set(value, kop.length); kop = s;
          const type = mp4Codec(kop);
          if (!type) { if (kop.length > 500000) return stop(); continue; }
          if (!MS.isTypeSupported(type)) return stop();
          sb = ms.addSourceBuffer(type); sb.addEventListener("updateend", duw); wacht = [kop]; kop = null; duw();
        }
        klaar = true; duw();
      } catch (e) { stop(); }
    })();
    return speelt;
  }

  async _webrtc(ch, host, hier) {
    let pc;
    try {
      const { ice_servers } = await this._hass.callWS({ type: "btechnics_vigi/ice" });
      pc = new RTCPeerConnection({ iceServers: ice_servers });
      if (!hier()) { pc.close(); return false; }
      this._pc = pc;
      pc.addTransceiver("video", { direction: "recvonly" });
      const video = document.createElement("video");
      video.muted = true; video.autoplay = true; video.playsInline = true; video.controls = true;
      pc.ontrack = (ev) => { video.srcObject = ev.streams[0] || new MediaStream([ev.track]); video.play().catch(() => {}); };
      await pc.setLocalDescription(await pc.createOffer());
      // zonder trickle: wachten tot de kandidaten verzameld zijn (max 2 s)
      await new Promise((res) => {
        if (pc.iceGatheringState === "complete") return res();
        const t = setTimeout(res, 2000);
        pc.addEventListener("icegatheringstatechange", () => { if (pc.iceGatheringState === "complete") { clearTimeout(t); res(); } });
      });
      if (!hier()) { pc.close(); return false; }
      const { answer } = await this._hass.callWS({ type: "btechnics_vigi/webrtc", channel: ch, offer: pc.localDescription.sdp });
      await pc.setRemoteDescription({ type: "answer", sdp: answer });
      const ok = await new Promise((res) => {
        const t = setTimeout(() => res(false), 8000);
        video.addEventListener("loadeddata", () => { clearTimeout(t); res(true); }, { once: true });
        pc.addEventListener("connectionstatechange", () => { if (pc.connectionState === "failed") { clearTimeout(t); res(false); } });
      });
      if (!ok || !hier()) { pc.close(); if (this._pc === pc) this._pc = null; return false; }
      dropMedia(host); host.innerHTML = ""; host.appendChild(video); video.play().catch(() => {});
      return true;
    } catch (e) {
      if (pc) pc.close();
      if (this._pc === pc) this._pc = null;
      return false;
    }
  }

  _closeLive() {
    this._liveCh = null;
    if (this._pc) { try { this._pc.close(); } catch (e) { /* al dicht */ } this._pc = null; }
    const m = this.shadowRoot && this.shadowRoot.getElementById("modal");
    if (m) { m.hidden = true; this.shadowRoot.getElementById("mlive").innerHTML = ""; }
  }

  // HA geeft de playlist pas als er 2 segmenten zijn (live: vaak meer dan 12 s, vastgesteld 30/10/2026);
  // ha-hls-player geeft bij een 404 meteen op. Daarom eerst wachten tot het adres antwoordt.
  async _waitHls(url, isCurrent, onWait) {
    const abs = this._hass.hassUrl ? this._hass.hassUrl(url) : new URL(url, location.origin).href;
    const t0 = Date.now();
    while (Date.now() - t0 < 45000) {
      if (!isCurrent()) return false;
      onWait && onWait(Math.round((Date.now() - t0) / 1000));
      const tk = setInterval(() => onWait && isCurrent() && onWait(Math.round((Date.now() - t0) / 1000)), 1000);
      const ac = new AbortController();
      const to = setTimeout(() => { ac.abort(); }, 20000);
      try {
        const r = await fetch(abs, { signal: ac.signal, cache: "no-store" });
        if (r.ok) return true;
      } catch (e) { /* opnieuw */ } finally { clearTimeout(to); clearInterval(tk); }
      await new Promise((res) => setTimeout(res, 1000));
    }
    return false;
  }

  _hlsPlayer(url) {
    const p = document.createElement("ha-hls-player");
    p.hass = this._hass;
    // ha-hls-player bouwt adressen met new URL(..., this.url): een relatief adres geeft "Invalid base URL" (30/10/2026)
    p.url = this._hass.hassUrl ? this._hass.hassUrl(url) : new URL(url, location.origin).href;
    p.controls = true; p.muted = true; p.autoPlay = true; p.playsInline = true; p.allowExoPlayer = true;
    return p;
  }

  /* ================= Dossiers: een venster laten bekijken via een persoonlijke link (vraag Matthias 23/12/2026) ================= */
  async _renderDos() {
    const body = this.shadowRoot.getElementById("body");
    body.innerHTML = `<div class="empty">Laden…</div>`;
    await this._loadDos();
  }

  async _loadDos(stil) {
    let zelfde = false;
    try {
      const r = await this._hass.callWS({ type: "btechnics_vigi/share/list" });
      const beeld = JSON.stringify([r.shares, r.wa, r.contacts]);
      zelfde = stil && !this._dosErr && beeld === this._dosBeeld;      // niets nieuws: het scherm met rust laten
      this._dosBeeld = beeld;
      this._dos = r.shares; this._dosBase = r.base; this._wa = r.wa; this._disk = r.disk; this._intro = this._intro || r.intro; this._contacts = r.contacts || []; this._dosErr = null;
    } catch (e) { this._dosErr = e.message || e.code; }
    if (this._tab === "dos" && !zelfde && !this.shadowRoot.querySelector(".zekerv")) this._drawDos();     // een open vraag nooit wegvegen
    this._loadKoppel();
  }

  /* bevestiging in de plaats van de knoppen; ze vervalt niet vanzelf, want een knop die stil terugspringt lijkt gelukt */
  _zeker(knop, vraag, ja, doe) {
    this._zekerWeg();
    const rij = knop.closest(".drow"), v = document.createElement("div");
    v.className = "zekerv"; v.setAttribute("role", "group"); v.setAttribute("aria-label", vraag);
    v.innerHTML = `<b>${esc(vraag)}</b><div class="drow"><button type="button" class="nav weg vol">${esc(ja)}</button><button type="button" class="nav">Annuleren</button></div><div class="err" role="alert"></div>`;
    const [k, nee] = v.querySelectorAll("button"), f = v.querySelector(".err");
    nee.addEventListener("click", () => { this._zekerWeg(); knop.focus(); });
    k.addEventListener("click", async () => {
      k.disabled = nee.disabled = true; k.textContent = "Bezig…"; f.textContent = "";
      try { await doe(); } catch (e) { f.textContent = `Niet gelukt: ${e.message || e.code || "geen antwoord van Home Assistant"}`; }
      if (v.isConnected) { k.disabled = nee.disabled = false; k.textContent = ja; }
    });
    v._rij = rij; rij.hidden = true; rij.after(v); nee.focus({ preventScroll: true }); v.scrollIntoView({ block: "nearest" });
  }
  _zekerWeg() { const v = this.shadowRoot.querySelector(".zekerv"); if (v) { v._rij.hidden = false; v.remove(); } }

  /* ---- aanvragen uit de planning: apart geladen, een trage planning houdt de dossiers niet op ---- */
  async _loadKoppel() {
    try { this._koppel = await this._hass.callWS({ type: "btechnics_vigi/koppeling" }); } catch (e) { return; }
    const el = this.shadowRoot.getElementById("dkoppel");
    if (el) this._drawKoppel(el);
  }

  _drawKoppel(el) {
    const k = this._koppel;
    if (!k || !k.aan) { el.innerHTML = ""; return; }
    const html = (k.fout ? `<div class="st">${esc(k.fout)} ${k.wacht ? "Een stand van een dossier moet nog doorgegeven worden. " : ""}Home Assistant probeert het vanzelf opnieuw. Dossiers werken gewoon verder.</div>` : "")
      + (k.aanvragen.length ? `<h3 class="kop3">Aangevraagd in de planning</h3>
      <div class="dlist">${k.aanvragen.map((a) => `<button class="ditem" data-koppel="${esc(a.koppel)}"><b>${esc(dayLabel(a.dag.replace(/-/g, ""), true))}</b>
        <span class="sub">${esc([a.plek && this._plek(a), a.moment].filter(Boolean).join(", ") || "Plek niet gekend")}</span><span class="akt">${ic("plus")}Dossier maken</span></button>`).join("")}</div>
      <h3 class="kop3">Alle dossiers</h3>` : "");
    if (el._html === html) return;      // niets wijzigen onder de vinger of de cursor
    el._html = html; el.innerHTML = html;
    el.querySelectorAll("[data-koppel]").forEach((b) => b.addEventListener("click", () => { this._dosNew = this._koppel.aanvragen.find((a) => a.koppel === b.dataset.koppel); if (this._dosNew) this._drawDos(); }));
  }
  _plek(a) { const t = a.plek.replace(/-/g, " "); return t[0].toUpperCase() + t.slice(1); }

  _drawDos() {
    const body = this.shadowRoot.getElementById("body");
    if (!body) return;
    if (this._dosErr) { body.innerHTML = `<div class="err">Dossiers laden mislukt: ${esc(this._dosErr)}</div>`; return; }
    const cur = (this._dos || []).find((s) => s.id === this._dosId);
    if (this._dosNew) return this._drawDosNew(body);
    if (this._dosList) return this._drawContacts(body);
    if (cur) return this._drawDosOne(body, cur);
    const weg = this._dosLink && this._dosLink === this._dosId;
    if (weg) this._dosLink = null;
    body.innerHTML = `${weg ? `<div class="err">Dossier ${esc(this._dosId)} bestaat niet meer. Een verslag blijft 90 dagen na het sluiten.</div>` : ""}<div class="dhead"><div class="sub">Laat barverantwoordelijken een tijdsvenster bekijken via een persoonlijke link, zonder download.</div>
      <div class="drow"><button class="nav" id="dlijst">${ic("gebruikers")}Kijkerslijst</button><button class="prim" id="dnew">${ic("plus")}Nieuw dossier</button></div></div>
      <div id="dkoppel"></div>
      <div class="dlist">${(this._dos || []).map((s) => `<button class="ditem" data-id="${esc(s.id)}"><b>${esc(s.title)}</b>
        <span class="sub">${esc(this._dosWin(s))}</span><span class="dst ${this._dosSoort(s)}">${esc(this._dosState(s))}</span>
        <span class="sub">${s.viewers.length} ${s.viewers.length === 1 ? "kijker" : "kijkers"}, ${s.moments.length} ${s.moments.length === 1 ? "aanduiding" : "aanduidingen"}</span></button>`).join("")
        || `<div class="empty">Nog geen dossiers.</div>`}</div>
      ${this._disk ? `<div class="sub" id="ddisk">Schijf: dossiers nemen ${(this._disk.used / 1e6).toFixed(0)} MB in, ${(this._disk.free / 1e9).toFixed(1).replace(".", ",")} GB is vrij. Samen maximaal 12 GB, en er blijft altijd 10 GB vrij. Na stoppen of vervallen worden de beelden gewist.</div>` : ""}
      <details id="dreg"><summary>${ic("punt-omlaag")}Logboek van alle raadplegingen</summary><div class="rlist"></div></details>`;
    this._drawKoppel(body.querySelector("#dkoppel"));
    this._bindReg(body);
    body.querySelector("#dlijst").addEventListener("click", () => { this._dosList = true; this._drawDos(); });
    body.querySelector("#dnew").addEventListener("click", () => { this._dosNew = true; this._drawDos(); });
    body.querySelectorAll(".ditem[data-id]").forEach((b) => b.addEventListener("click", () => { this._dosId = b.dataset.id; this._drawDos(); }));
  }

  // register: laadt pas bij het openklappen
  _bindReg(body, sid) {
    const el = body.querySelector("#dreg");
    if (!el) return;
    el.addEventListener("toggle", async () => {
      const box = el.querySelector(".rlist");
      if (!el.open) return;
      box.innerHTML = `<div class="sub">Laden...</div>`;
      try {
        const r = await this._hass.callWS({ type: "btechnics_vigi/share/register", ...(sid ? { share_id: sid } : {}) });
        box.innerHTML = (r.register.map((x) => `<div class="sub">${esc(this._when(x.ts))} <b>${esc(x.who)}</b>, ${esc(x.what)}${x.n ? ` (${x.n})` : ""}${!sid && x.title ? `, ${esc(x.title)}` : ""}</div>`).join("") || `<div class="sub">Nog niets.</div>`)
          + `<div class="sub">${r.total > r.register.length ? `De laatste ${r.register.length} van ${r.total} regels. ` : ""}Regels blijven een jaar bewaard.</div>`;
      } catch (e) { box.innerHTML = `<div class="err">Logboek laden mislukt: ${esc(e.message || e.code)}</div>`; }
    });
  }

  _dayOf(sec) { const p = tzParts(sec * 1000, this._tz); return `${p.y}${pad(p.mo)}${pad(p.d)}`; }
  _dosTijd(s) { return `${dayLabel(this._dayOf(s.start), true)}, ${hm(s.start, this._tz)} tot ${hm(s.end, this._tz)}`; }
  _dosWin(s) { return `${this._dosTijd(s)}, ${s.channels.map((c) => c.name).join(", ")}`; }
  _when(sec) { return `${dayLabel(this._dayOf(sec))} ${hm(sec, this._tz)}`; }
  _dosState(s) {
    if (!s.open) return s.state === "gestopt" ? "Gestopt" : "Vervallen";
    const p = s.prep;
    if (p.state === "bezig") return `Klaarzetten ${p.total ? Math.round((p.done / p.total) * 100) : 0} %`;
    return p.state === "klaar" ? "Klaar" : "Probleem";
  }

  _dosSoort(s) { return !s.open || s.prep.state === "bezig" ? "" : s.prep.state === "klaar" ? "gelukt" : "fout"; }

  _drawDosNew(body) {
    const a = this._dosNew.koppel ? this._dosNew : null;     // aanvraag uit de planning: de dag ligt vast, de uren kies je zelf
    const d = a ? a.dag.replace(/-/g, "") : this._sel.day, iso = `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6, 8)}`;
    body.innerHTML = `<form class="dform" id="dform">
      <div class="dhead"><h3>Nieuw dossier</h3></div>
      ${a ? `<div class="sub">Aangevraagd in de planning voor ${esc(dayLabel(d, true))}${a.plek ? `, ${esc(this._plek(a))}` : ""}${a.moment ? `, ${esc(a.moment)}` : ""}. Kies zelf de uren. ${a.channels.length ? "De camera's van de vorige keer zijn aangevinkt, kijk ze na." : a.plek ? "Kies de camera's, de volgende keer worden ze bij deze plek voorgesteld." : "Kies ook de camera's."}</div>` : ""}
      <label>Titel, zichtbaar voor de kijkers<input name="title" maxlength="80" required placeholder="Bijvoorbeeld: diefstal aan de toog" value="${a ? `Opzoeking ${esc(+d.slice(6, 8))} ${esc(MAAND[+d.slice(4, 6) - 1])}` : ""}"></label>
      <label>Reden, enkel voor jou en voor het register<textarea name="reason" maxlength="300" minlength="5" required>${a ? "Aanvraag uit de planning" : ""}</textarea></label>
      <div class="dcols"><label>Dag<input type="date" name="day" value="${iso}" min="${oldestStr(this._tz).replace(/(\d{4})(\d\d)(\d\d)/, "$1-$2-$3")}" max="${todayStr(this._tz).replace(/(\d{4})(\d\d)(\d\d)/, "$1-$2-$3")}" required></label>
        <label>Van<input type="time" name="from" value="${a ? "" : "23:00"}" required></label><label>Tot<input type="time" name="to" value="${a ? "" : "03:00"}" required></label>
        <label><span>Vermoedelijk uur <span class="op">(optioneel)</span></span><input type="time" name="hint"></label></div>
      <div class="sub" id="dwin"></div>
      <fieldset><legend>Camera's</legend>${(this._channels || []).map((c) => `<label class="chk"><input type="checkbox" name="ch" value="${c.channel}" ${a && a.channels.includes(c.channel) ? "checked" : ""}> ${esc(c.name)}</label>`).join("")}</fieldset>
      ${this._contacts.length ? `<fieldset><legend>Kijkers uit je lijst</legend>${this._contacts.map((c) => `<label class="chk"><input type="checkbox" name="ct" value="${esc(c.id)}"> ${esc(c.name)}</label>`).join("")}</fieldset>` : ""}
      <label>${this._contacts.length ? "Andere kijkers" : "Kijkers"}, één naam per lijn. Iedereen krijgt een eigen link en code.<textarea name="viewers" rows="${this._contacts.length ? 2 : 4}" ${this._contacts.length ? "" : "required"}></textarea></label>
      <label class="kort">Links blijven geldig<select name="hours"><option value="24">1 dag</option><option value="72" selected>3 dagen</option><option value="168">7 dagen</option></select></label>
      <div class="sub">Enkel voor eigen personeel van Trefpunt (camerawet, art. 9). Stuur geen link naar iemand die mogelijk zelf betrokken is.</div>
      <div class="err" id="dferr" role="alert"></div>
      <div class="drow"><button class="prim" type="submit">Dossier maken</button><button type="button" class="nav" id="dcancel">Annuleren</button></div></form>`;
    const f = body.querySelector("#dform");
    const win = () => {
      const day = f.day.value.replace(/-/g, "");
      if (day.length !== 8 || !f.from.value || !f.to.value) return null;
      const at = (dd, v) => localToEpoch(+dd.slice(0, 4), +dd.slice(4, 6), +dd.slice(6, 8), +v.slice(0, 2), +v.slice(3, 5), this._tz);
      const night = f.to.value <= f.from.value;
      const start = at(day, f.from.value), end = at(night ? addDays(day, 1) : day, f.to.value);
      let hint = null;
      if (f.hint.value) { hint = at(day, f.hint.value); if (hint < start && night) hint = at(addDays(day, 1), f.hint.value); }
      return { start, end, hint };
    };
    const show = () => {
      const w = win(), n = f.querySelectorAll("[name=ch]:checked").length;
      const el = body.querySelector("#dwin");
      if (!w) { el.textContent = ""; return; }
      const uren = ((w.end - w.start) / 3600) * n;
      el.textContent = `Van ${this._when(w.start)} tot ${this._when(w.end)}.` + (n ? ` Klaarzetten duurt naar schatting ${dur(Math.ceil((uren * 3600) / 2.8 / 60) * 60)}, kijken kan al vanaf het eerste stuk.` : "")
        + (w.hint && (w.hint < w.start || w.hint > w.end) ? " Het vermoedelijke uur valt buiten het venster." : "")
        // een shift loopt door tot na middernacht: 01:00 op de dag van de aanvraag is de nacht ervoor
        + (a && f.from.value < "07:00" && f.day.value === a.dag ? ` Dit is de nacht voor de shift van ${dayLabel(d, true)}. Was het na middernacht in die shift, zet de dag dan op ${dayLabel(addDays(d, 1), true)}.` : "");
    };
    f.addEventListener("input", show); show();
    body.querySelector("#dcancel").addEventListener("click", () => { this._dosNew = false; this._drawDos(); });
    f.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const err = body.querySelector("#dferr"), b = f.querySelector(".prim"), w = win();
      const channels = [...f.querySelectorAll("[name=ch]:checked")].map((x) => +x.value);
      if (!channels.length) { err.textContent = "Kies minstens een camera."; return; }
      b.disabled = true; err.textContent = "";
      try {
        const r = await this._hass.callWS({ type: "btechnics_vigi/share/create", title: f.title.value, reason: f.reason.value, channels, ...w,
          hours: +f.hours.value, viewers: f.viewers.value.split("\n"), contacts: [...f.querySelectorAll("[name=ct]:checked")].map((x) => x.value), ...(a ? { koppel: a.koppel } : {}) });
        this._dosNew = false; this._dosId = r.share.id;
        this._gotKeys(r);
        await this._loadDos();
      } catch (e) { err.textContent = e.message || e.code; b.disabled = false; }
    });
  }

  /* ---- vaste kijkerslijst (vraag Matthias 23/12/2026) ---- */
  _drawContacts(body) {
    const nr = (p) => p.startsWith("32") ? `0${p.slice(2, 5)} ${p.slice(5, 7)} ${p.slice(7, 9)} ${p.slice(9)}` : "+" + p;
    const row = (c) => `<form class="drow crow" data-id="${esc(c ? c.id : "")}"><label class="veld">Naam<input name="name" maxlength="60" required value="${esc(c ? c.name : "")}"></label>
      <label class="veld">Gsm-nummer<input name="phone" type="tel" required placeholder="0470 12 34 56" value="${esc(c ? nr(c.phone) : "")}"></label>
      <button class="${c ? "nav" : "prim"}" type="submit">${c ? "Bewaren" : "Kijker toevoegen"}</button>${c ? `<button class="nav weg" type="button" data-weg>Verwijderen</button>` : ""}</form>`;
    body.innerHTML = `<div class="dhead"><button class="nav" id="dback">${ic("punt-links")}Alle dossiers</button></div><h3>Kijkerslijst</h3>
      <div class="sub">Deze mensen kan je bij een dossier aanvinken. Ze krijgen hun link via WhatsApp. Enkel eigen personeel van Trefpunt (camerawet, art. 9).</div>
      <div class="vlist clijst">${this._contacts.map(row).join("") || `<div class="sub">Nog niemand in de lijst.</div>`}</div><h3 class="kop3">Iemand toevoegen</h3>${row(null)}<div class="err" id="cerr" role="alert"></div>`;
    const doe = async (m) => {
      try { this._contacts = (await this._hass.callWS({ type: "btechnics_vigi/contacts", ...m })).contacts; this._drawContacts(body); return true; }
      catch (e) { body.querySelector("#cerr").textContent = e.message || e.code; return false; }
    };
    body.querySelector("#dback").addEventListener("click", () => { this._dosList = false; this._drawDos(); });
    body.querySelectorAll(".crow").forEach((f) => {
      f.addEventListener("submit", (e) => { e.preventDefault(); doe({ action: "set", name: f.name.value, phone: f.phone.value, ...(f.dataset.id ? { contact: f.dataset.id } : {}) }); });
      const w = f.querySelector("[data-weg]");
      if (w) w.addEventListener("click", () => this._zeker(w, `${f.querySelector("[name=name]").defaultValue} uit de lijst verwijderen?`, "Ja, verwijderen", () => doe({ action: "delete", contact: f.dataset.id })));
    });
  }

  // link en code komen maar een keer: de server bewaart enkel een hash
  _gotKeys(r) {
    this._dosBase = r.base;
    const root = (r.base || location.origin).replace(/\/$/, "");
    for (const k of r.keys || []) this._dosKeys[k.viewer] = { link: `${root}/api/btechnics_vigi/kijk#${k.token}`, code: k.code };
    this._keepDos();
  }
  _keepDos() { try { sessionStorage.setItem("btechnics_vigi_dos", JSON.stringify({ id: this._dosId, keys: this._dosKeys })); } catch (e) { /* geen opslag */ } }

  _drawDosOne(body, s) {
    const keys = this._dosKeys || {}, p = s.prep;
    const seen = (v) => Object.entries(v.seen || {}).map(([ch, x]) => `${(s.channels.find((c) => c.channel === +ch) || {}).name || ch}: ${x.n} foto's tussen ${hm(x.from, this._tz)} en ${hm(x.to, this._tz)}`).join(", ");
    const st = (v) => v.revoked ? "toegang gestopt" : v.fails_total >= 15 ? "geblokkeerd na foute codes" : v.accepted ? `bekeken sinds ${this._when(v.accepted)}` : v.opened && v.device ? "aangemeld" : v.sent ? `link verstuurd ${this._when(v.sent)}, nog niet geopend` : "nog niet geopend";
    const wacht = s.open ? s.viewers.filter((v) => v.wa && !v.revoked && !v.sent && !v.device) : [];
    const ms = s.moments.slice().sort((a, b) => a.ts - b.ts);
    // aanduidingen van verschillende kijkers binnen 30 s op dezelfde camera horen samen
    const same = (m) => new Set(ms.filter((x) => x.channel === m.channel && Math.abs(x.ts - m.ts) <= 30).map((x) => x.viewer)).size;
    const extra = this._contacts.filter((c) => !s.viewers.some((v) => v.name === c.name));
    body.innerHTML = `<div class="dhead"><button class="nav" id="dback">${ic("punt-links")}Alle dossiers</button><span class="dst ${this._dosSoort(s)}">${esc(this._dosState(s))}</span></div>
      <div class="dhead"><h2>${esc(s.title)}</h2>${s.open ? `<button class="prim" id="dzien">${ic("tonen")}Bekijken zoals een kijker</button>` : ""}</div><dl class="feiten"><dt>Nummer</dt><dd>${esc(s.id)}${s.gekoppeld ? (s.koppel_weg ? ", niet meer gekoppeld aan de planning" : s.koppel_klaar === false ? ", de planning krijgt het door zodra er beelden zijn" : ", gekoppeld aan de planning") : ""}</dd><dt>Venster</dt><dd>${esc(this._dosTijd(s))}</dd><dt>Camera's</dt><dd>${esc(s.channels.map((c) => c.name).join(", "))}</dd><dt>Reden</dt><dd>${esc(s.reason)}</dd>
        <dt>Links</dt><dd>${s.open ? `Geldig tot ${this._when(s.expires)}` : `Gesloten op ${this._when(s.closed || s.expires)}, de beelden zijn gewist`}</dd>
        ${s.open ? `<dt>Beelden</dt><dd>${p.total ? `${mins(p.done)} van ${mins(p.total)} binnen` : p.state === "bezig" ? "Beelden zoeken" : "Geen"}${p.state === "bezig" && p.total ? `, volledig over ongeveer ${mins((p.total - p.done) / 3)}. Kijken kan al.` : ""}</dd>` : ""}</dl>
      ${s.open && p.error ? `<div class="err">${esc(p.error)} ${p.state !== "bezig" ? `<button class="nav" id="dagain">${ic("vernieuwen")}Opnieuw proberen</button>` : ""}</div>` : ""}
      ${s.open && p.state === "fout" && s.gekoppeld && s.koppel_klaar === false ? `<div class="sub">De planning toont dit dossier niet als klaar. Andere uren of camera's kiezen? Stop dit dossier, dan staat de aanvraag terug bovenaan de lijst.</div>` : ""}
      ${s.open && p.state === "klaar" && (p.zonder || []).length ? `<div class="sub" id="dzonder">Geen beelden van ${esc(s.channels.filter((c) => p.zonder.includes(c.channel)).map((c) => c.name).join(", "))} in dit venster.</div>` : ""}
      ${s.unsure ? `<div class="st">Let op: het zomer- of winteruur wisselde sinds deze opname. Het uur bij de beelden kan een uur verschillen, reken er niet blind op.</div>` : ""}
      <h3 class="kop3">Aangeduide momenten</h3>
      <div class="mlist">${ms.map((m) => `<div class="mom" data-id="${esc(m.id)}"><div class="mimg"><img alt="" hidden>${m.x != null ? `<i style="left:${m.x * 100}%;top:${m.y * 100}%"></i>` : ""}</div>
        <div><b>${hms(m.ts, this._tz)}</b> ${esc((s.channels.find((c) => c.channel === m.channel) || {}).name)}<div class="sub">${esc(m.name)}${same(m) > 1 ? `, door ${same(m)} kijkers aangeduid` : ""}${m.fixed ? ", uur rechtgezet" : ""}</div>
        <div class="note">${esc(m.note)}</div><button class="nav mplay">${ic("afspelen")}Video bekijken</button></div></div>`).join("") || `<div class="sub">Nog niets aangeduid.</div>`}</div>
      <h3 class="kop3">Kijkers</h3>
      ${wacht.length ? (this._wa ? `<form class="paneel" id="dwa"><h3>Link versturen via WhatsApp</h3><div class="sub">Naar ${esc(wacht.map((v) => v.name).join(", "))}. Iedereen krijgt een eigen link. De code komt pas als ze de link openen.</div>
        <label>Bericht<textarea name="intro" rows="2" maxlength="500">${esc(this._intro)}</textarea></label>
        <div class="sub">Daarna volgen de link, tot wanneer hij werkt en de vraag om hem niet door te sturen.</div>
        <div class="drow"><button class="prim" type="submit">${ic("bericht")}Versturen naar ${wacht.length} ${wacht.length === 1 ? "kijker" : "kijkers"}</button></div></form>`
        : `<div class="st">WhatsApp is nu niet beschikbaar in Home Assistant. Kopieer de links en codes hieronder.</div>`) : ""}
      ${s.open && s.viewers.some((v) => keys[v.id]) ? `<div class="st">Kopieer de links en codes nu, na het sluiten van dit tabblad zijn ze weg. Stuur de code apart van de link.</div>` : ""}
      <div class="vlist">${s.viewers.map((v) => `<div class="vw" data-id="${esc(v.id)}"><div class="vtop"><b>${esc(v.name)}</b><span class="sub">${esc(st(v))}</span></div>
        ${seen(v) ? `<div class="sub">${esc(seen(v))}</div>` : ""}
        ${keys[v.id] && s.open && !v.revoked ? `<div class="keys"><code>${esc(keys[v.id].link)}</code><div class="drow"><button class="nav" data-copy="link">${ic("kopieren")}<span>Link kopiëren</span></button><button class="nav" data-copy="code">${ic("kopieren")}<span>Code ${esc(keys[v.id].code)} kopiëren</span></button></div></div>` : ""}
        <div class="drow">${s.open ? `${v.wa && this._wa && (v.sent || v.device || v.revoked) ? `<button class="nav" data-act="send">${ic("bericht")}Nieuwe link via WhatsApp</button>` : ""}<button class="nav" data-act="renew">${ic("koppeling")}Nieuwe link${v.wa ? " om te kopiëren" : ""}</button>${v.revoked ? "" : `<button class="nav weg" data-act="revoke">${ic("blokkeren")}Toegang stoppen</button>`}` : ""}</div>
        ${v.log.length ? `<details><summary>${ic("punt-omlaag")}Logboek van ${esc(v.name)}</summary>${v.log.slice(-40).reverse().map((l) => `<div class="sub">${esc(this._when(l[0]))} ${esc(l[1])}</div>`).join("")}</details>` : ""}</div>`).join("")}</div>
      ${s.open ? `<form class="drow" id="dadd">${extra.length ? `<label class="veld">Extra kijker uit je lijst<select name="contact"><option value="">Kies een naam</option>${extra.map((c) => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join("")}</select></label>` : ""}<label class="veld">${extra.length ? "Of typ een naam" : "Naam van een extra kijker"}<input name="name" maxlength="60"></label><button class="nav" type="submit">${ic("plus")}Kijker toevoegen</button></form>` : ""}
      <details id="dreg"><summary>${ic("punt-omlaag")}Logboek van dit dossier</summary><div class="rlist"></div></details>
      <div class="err" id="doerr" role="alert"></div>
      <div class="drow dend">${s.open ? `<button class="nav weg" data-s="close">${ic("blokkeren")}Dossier stoppen</button>` : `<button class="nav weg" data-s="delete">${ic("prullenbak")}Verslag verwijderen</button>`}</div>`;
    const $ = (q) => body.querySelector(q);
    // een fout blijft staan tot de volgende actie, ook als de pagina intussen vernieuwt
    const mis = (t) => { this._dosMis = t ? { id: s.id, t } : null; const er = this.shadowRoot.getElementById("doerr"); if (er) er.textContent = t || ""; };
    if (this._dosMis && this._dosMis.id === s.id) mis(this._dosMis.t); else this._dosMis = null;
    const act = async (action, extra) => {
      mis("");
      try {
        const r = await this._hass.callWS({ type: "btechnics_vigi/share/action", share_id: s.id, action, ...extra });
        this._zekerWeg();
        this._gotKeys(r);
        if (!r.share) this._dosId = null;
        await this._loadDos();
      } catch (e) {
        if (this.shadowRoot.querySelector(".zekerv")) throw e;       // de fout hoort bij de open vraag
        mis(e.message || e.code);
      }
    };
    $("#dback").addEventListener("click", () => { this._dosId = null; this._keepDos(); this._loadDos(); });
    this._bindReg(body, s.id);
    if ($("#dzien")) $("#dzien").addEventListener("click", async () => {
      const w = window.open("", "_blank");       // in de klik zelf, anders houdt de browser het venster tegen
      try {
        const r = await this._hass.callWS({ type: "btechnics_vigi/share/action", share_id: s.id, action: "preview" });
        const url = `${location.origin}/api/btechnics_vigi/kijk#${r.keys[0].token}`;
        if (w) { w.opener = null; w.location.replace(url); } else location.assign(url);
      } catch (e) { if (w) w.close(); mis(e.message || e.code); }
    });
    if ($("#dagain")) $("#dagain").addEventListener("click", () => act("restart"));
    if ($("#dadd")) $("#dadd").addEventListener("submit", (e) => { e.preventDefault(); const t = e.target, c = t.contact && t.contact.value; act("add", c ? { contact: c } : { name: t.name.value }); });
    if ($("#dwa")) {
      $("#dwa").intro.addEventListener("input", (e) => { this._intro = e.target.value; });
      $("#dwa").addEventListener("submit", async (e) => {
        e.preventDefault();
        const b = e.target.querySelector(".prim"), fout = [];
        b.disabled = true;
        for (const [i, v] of wacht.entries()) {
          b.textContent = `Versturen, ${i + 1} van ${wacht.length}…`;
          try { await this._hass.callWS({ type: "btechnics_vigi/share/action", share_id: s.id, action: "send", viewer: v.id, intro: this._intro }); } catch (x) { fout.push(x.message || x.code); }
          delete this._dosKeys[v.id];        // de gekopieerde link is vervangen door de verstuurde
        }
        this._keepDos();
        this._dosMis = fout.length ? { id: s.id, t: fout.join(" ") } : null;
        await this._loadDos();
      });
    }
    // wat niet ongedaan gemaakt kan worden, vraagt een bevestiging die blijft staan tot je kiest
    const VRAAG = {
      close: ["Dossier stoppen? Niemand kan daarna nog kijken en de beelden worden gewist.", "Ja, dossier stoppen"],
      delete: ["Verslag verwijderen? De aanduidingen en het logboek van dit dossier zijn dan weg.", "Ja, verwijderen"],
      revoke: ["kan daarna niet meer kijken met deze link.", "Ja, toegang stoppen"],
      renew: ["krijgt een nieuwe link. De vorige link werkt dan niet meer.", "Ja, nieuwe link maken"],
      send: ["krijgt een nieuwe link via WhatsApp. De vorige link werkt dan niet meer.", "Ja, versturen"] };
    body.querySelectorAll("[data-s],[data-act]").forEach((b) => b.addEventListener("click", () => {
      const vw = b.closest(".vw"), actie = b.dataset.s || b.dataset.act, [t, ja] = VRAAG[actie], id = vw && vw.dataset.id;
      this._zeker(b, vw ? `${s.viewers.find((v) => v.id === id).name} ${t}` : t, ja, () => {
        if (actie === "send") delete this._dosKeys[id];
        return act(actie, vw ? { viewer: id, ...(actie === "send" ? { intro: this._intro } : {}) } : undefined);
      });
    }));
    body.querySelectorAll("[data-copy]").forEach((b) => b.addEventListener("click", async () => {
      const txt = keys[b.closest(".vw").dataset.id][b.dataset.copy], w = b.querySelector("span"), t = w.textContent;
      try { await navigator.clipboard.writeText(txt); w.textContent = "Gekopieerd"; } catch (e) { w.textContent = "Kopiëren lukt niet, selecteer de tekst"; }
      setTimeout(() => { w.textContent = t; }, 2000);
    }));
    body.querySelectorAll(".mom").forEach((el) => {
      const m = ms.find((x) => x.id === el.dataset.id);
      el.querySelector(".mplay").addEventListener("click", () => this._momPlay(m));
      if (s.open) this._momImg(el, s, m);
    });
  }

  // een keer ophalen per aanduiding: elke vraag telt in het register als een bekeken foto
  async _momImg(el, s, m) {
    try {
      const k = `${s.id}/${m.channel}/${m.ts}`, fotos = this._momFotos = this._momFotos || new Map();
      if (!fotos.has(k)) {
        const r = await this._hass.fetchWithAuth(`/api/btechnics_vigi/dossier/${k}`);
        if (!r.ok) return;
        fotos.set(k, await r.blob());
        if (fotos.size > 60) fotos.delete(fotos.keys().next().value);
      }
      const img = el.querySelector("img"), url = URL.createObjectURL(fotos.get(k));
      img.onload = () => URL.revokeObjectURL(url);
      img.src = url; img.hidden = false;
    } catch (e) { /* zonder foto */ }
  }

  // naar de gewone opnames, 10 s voor het aangeduide moment: daar kan je spoelen en het fragment bewaren als bewijs
  async _momPlay(m) {
    const day = this._dayOf(m.ts);
    this._sel = { channel: m.channel, day, hour: null };
    this._cal = { y: +day.slice(0, 4), m: +day.slice(4, 6) };
    this._tab = "rec";
    this._shell();
    for (let i = 0; i < 150 && this._segDay !== `${m.channel}/${day}`; i++) await new Promise((r) => setTimeout(r, 200));
    if (this._tab === "rec" && this._sel.channel === m.channel && this._sel.day === day) this._playAt(m.ts - 10);
  }

  /* ================= Opnames ================= */
  _renderRec() {
    const body = this.shadowRoot.getElementById("body");
    const chs = this._channels || [];
    body.innerHTML = `
      <div class="rec">
        <aside class="side">
          <fieldset class="cams"><legend>Camera</legend>${chs.map((c) => `<label><input type="radio" name="cam" value="${c.channel}" ${c.channel === this._sel.channel ? "checked" : ""}>${esc(c.name)}</label>`).join("")}</fieldset>
          <label class="veld camk">Camera<select id="camk">${chs.map((c) => `<option value="${c.channel}" ${c.channel === this._sel.channel ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select></label>
          <div class="cal" id="cal"></div>
          <div class="sub" id="range"></div>
        </aside>
        <section class="main">
          <div class="dayhead"><b id="dtitle"></b><span class="sub" id="dinfo"></span></div>
          <div class="hours" id="hours"></div>
          <div class="tlhead"><span id="tltitle" class="sub"></span><span class="tlnav" id="tlnav"></span></div>
          <div class="tlwrap"><div class="evbar" id="evbar"></div><div class="tlbar" id="tlbar"><div class="tip" id="tip" hidden></div></div><div class="ticks" id="ticks"></div></div>
          <div class="legend" id="legend"><span><i class="lrec"></i> opname</span><span><i class="ev k-beweging"></i> beweging</span><span><i class="ev k-persoon"></i> persoon</span><span><i class="ev k-voertuig"></i> voertuig</span><span><i class="ev k-andere"></i> andere melding</span><span class="sub" id="evinfo"></span></div>
          <div class="pieces" id="pieces"></div>
          <div class="evlist" id="evlist"></div>
          <div class="player" id="player" hidden>
            <div class="phead"><b id="pclock"></b><span class="sub" id="pname"></span><button class="nav" id="close">${ic("kruis")}Speler sluiten</button></div>
            <div class="vbox" id="vbox"><div class="status" id="pstatus"></div><div class="prog" id="prog" hidden><i></i></div></div>
            <div class="ctrl">
              <button id="prev" class="ic" title="Vorig stuk" aria-label="Vorig stuk">${ic("vorige")}</button><button id="b10" title="10 seconden terug">− 10 s</button>
              <button id="pp" class="ic" title="Afspelen of pauze (spatie)" aria-label="Afspelen of pauze">${ic("afspelen")}</button><button id="f10" title="10 seconden verder">+ 10 s</button>
              <button id="next" class="ic" title="Volgend stuk" aria-label="Volgend stuk">${ic("volgende")}</button>
              <span class="speeds">${SPEEDS.map((s) => `<button class="sp ${s === this._speed ? "on" : ""}" data-s="${s}">${String(s).replace(".", ",")}x</button>`).join("")}</span>
              <button id="fb" title="Eén beeld terug, op pauze">${ic("punt-links")}Beeld</button><button id="ff" title="Eén beeld verder, op pauze">Beeld${ic("punt-rechts")}</button>
              <span class="grow"></span>
              <label class="auto"><input type="checkbox" id="auto" ${this._auto ? "checked" : ""}> Automatisch verder</label>
              <button id="dl" class="dl" disabled title="Download als mp4 (komt in het logboek)">${ic("downloaden")}<span>Downloaden</span></button>
            </div>
            <div class="sub" id="pnote"></div>
          </div>
        </section>
      </div>`;
    // camera kiezen: keuzerondjes op een computer, een keuzelijst op een gsm (de CSS toont er een van de twee)
    body.querySelectorAll("[name=cam], #camk").forEach((el) => el.addEventListener("change", () => {
      this._sel.channel = +el.value; this._stopAll(); this._renderRec();
      body.querySelector(el.id ? "#camk" : "[name=cam]:checked").focus({ preventScroll: true });   // met de pijltjes verder kiezen
    }));
    const tl = body.querySelector("#tlbar");
    tl.addEventListener("click", (ev) => this._clickTimeline(ev));
    tl.addEventListener("mousemove", (ev) => this._hoverTimeline(ev));
    tl.addEventListener("mouseleave", () => { this.shadowRoot.getElementById("tip").hidden = true; });
    const $ = (id) => body.querySelector("#" + id);
    $("prev").addEventListener("click", () => this._jumpSeg(-1));
    $("next").addEventListener("click", () => this._jumpSeg(1));
    $("b10").addEventListener("click", () => this._seekBy(-10));
    $("f10").addEventListener("click", () => this._seekBy(10));
    $("pp").addEventListener("click", () => this._togglePlay());
    $("fb").addEventListener("click", () => this._frame(-1));
    $("ff").addEventListener("click", () => this._frame(1));
    $("close").addEventListener("click", () => this._stopAll(true));
    $("dl").addEventListener("click", () => this._download());
    $("auto").addEventListener("change", (e) => { this._auto = e.target.checked; });
    body.querySelectorAll(".sp").forEach((b) => b.addEventListener("click", () => this._setSpeed(+b.dataset.s)));
    if (!this._keys) {
      this._keys = (ev) => {
        const path = ev.composedPath ? ev.composedPath() : [];
        if (this._tab !== "rec" || !this._cur || !path.includes(this) || /^(INPUT|TEXTAREA|SELECT)$/.test(path[0].tagName)) return;
        if (ev.key === " ") { ev.preventDefault(); this._togglePlay(); }
        else if (ev.key === "ArrowLeft") this._seekBy(-10);
        else if (ev.key === "ArrowRight") this._seekBy(10);
        else if (ev.key === ",") this._frame(-1);
        else if (ev.key === ".") this._frame(1);
      };
      this.addEventListener("keydown", this._keys);
      this.tabIndex = 0;
    }
    this._drawCalendar();
    this._loadDays();
    this._loadDay();
  }

  /* ---- kalender met puntjes (vraag Matthias 30/10/2026) ---- */
  _drawCalendar() {
    const el = this.shadowRoot.getElementById("cal");
    if (!el) return;
    const { y, m } = this._cal;
    const days = this._days[this._sel.channel] || null;
    const today = todayStr(this._tz), oldest = oldestStr(this._tz);
    const first = new Date(Date.UTC(y, m - 1, 1));
    const lead = (first.getUTCDay() + 6) % 7;
    const n = new Date(Date.UTC(y, m, 0)).getUTCDate();
    let cells = "";
    for (let i = 0; i < lead; i++) cells += `<span></span>`;
    for (let d = 1; d <= n; d++) {
      const key = `${y}${pad(m)}${pad(d)}`;
      const has = days && days.has(key);
      const fut = key > today || key < oldest;
      cells += `<button class="cd ${has ? "has" : ""} ${key === this._sel.day ? "sel" : ""} ${key === today ? "today" : ""}" data-d="${key}" ${fut ? "disabled" : ""}>${d}${has ? "<i></i>" : ""}</button>`;
    }
    const canPrev = `${y}${pad(m)}` > oldest.slice(0, 6);
    const canNext = `${y}${pad(m)}` < today.slice(0, 6);
    el.innerHTML = `<div class="calhead"><button class="nav ic" id="cprev" title="Vorige maand" aria-label="Vorige maand" ${canPrev ? "" : "disabled"}>${ic("punt-links")}</button><b>${MAAND[m - 1]} ${y}</b>
      <button class="nav ic" id="cnext" title="Volgende maand" aria-label="Volgende maand" ${canNext ? "" : "disabled"}>${ic("punt-rechts")}</button></div>
      <div class="calgrid">${DAG.map((d) => `<span class="dn">${d}</span>`).join("")}${cells}</div>
      <div class="calfoot"><span><i class="lg"></i> opnames</span><button class="link" id="ctoday">Vandaag</button></div>`;
    el.querySelectorAll(".cd").forEach((b) => b.addEventListener("click", () => {
      this._sel.day = b.dataset.d; this._sel.hour = null; this._stopAll(); this._drawCalendar(); this._loadDay();
    }));
    el.querySelector("#cprev").addEventListener("click", () => this._shiftMonth(-1));
    el.querySelector("#cnext").addEventListener("click", () => this._shiftMonth(1));
    el.querySelector("#ctoday").addEventListener("click", () => {
      const t = todayStr(this._tz);
      this._sel.day = t; this._sel.hour = null; this._cal = { y: +t.slice(0, 4), m: +t.slice(4, 6) };
      this._stopAll(); this._drawCalendar(); this._loadDays(); this._loadDay();
    });
  }

  _shiftMonth(n) {
    let { y, m } = this._cal;
    m += n; if (m < 1) { m = 12; y--; } if (m > 12) { m = 1; y++; }
    this._cal = { y, m };
    this._drawCalendar();
    this._loadDays();
  }

  async _loadDays() {
    const ch = this._sel.channel;
    if (ch == null) return;
    const { y, m } = this._cal;
    const key = `${ch}:${y}${pad(m)}`;
    this._daysDone = this._daysDone || new Set();
    if (this._daysDone.has(key)) { this._drawRange(); return; }
    const req = (this._daysReq = (this._daysReq || 0) + 1);
    // deze maand en 2 maanden ervoor in een aanvraag (de server geeft hoogstens 30 dagen)
    let sy = y, sm = m - 2; if (sm < 1) { sm += 12; sy--; }
    try {
      const r = await this._hass.callWS({ type: "btechnics_vigi/record/days", channel: ch, start: `${sy}${pad(sm)}`, end: `${y}${pad(m)}` });
      if (req !== this._daysReq || ch !== this._sel.channel) return;   // audit: antwoord van een vorig kanaal negeren
      const set = this._days[ch] || (this._days[ch] = new Set());
      r.days.forEach((d) => set.add(d));
      for (let i = 0; i < 3; i++) { let mm = m - i, yy = y; if (mm < 1) { mm += 12; yy--; } this._daysDone.add(`${ch}:${yy}${pad(mm)}`); }
      this._drawCalendar();
      this._drawRange();
    } catch (e) {
      const el = this.shadowRoot.getElementById("range");
      if (el) el.textContent = "Dagen met opnames ophalen mislukt: " + (e.message || e.code);
    }
  }

  _drawRange() {
    const el = this.shadowRoot.getElementById("range");
    const s = [...(this._days[this._sel.channel] || [])].sort();
    if (!el) return;
    el.textContent = s.length ? `Opnames van ${dayLabel(s[0])} tot ${dayLabel(s[s.length - 1])}` : "Nog geen dagen met opnames gevonden.";
  }

  /* ---- dag: uren en tijdlijn ---- */
  async _loadDay() {
    const ch = this._sel.channel, day = this._sel.day;
    const req = (this._segReq = (this._segReq || 0) + 1);
    this._segs = []; this._segDay = null;
    this._drawDay("Opnames zoeken…");
    if (ch == null) return;
    try {
      const r = await this._hass.callWS({ type: "btechnics_vigi/record/search", channel: ch, day });
      if (req !== this._segReq) return;
      this._segs = r.segments || [];
      await this._loadEvents();
      if (req !== this._segReq) return;
      this._segDay = `${ch}/${day}`;
      this._drawDay();
    } catch (e) {
      if (req === this._segReq) this._drawDay("Zoeken mislukt: " + (e.message || e.code));
    }
  }

  // meldingen van de recorder voor deze dag (markeringen op de tijdlijn); bestaan pas sinds de meldingen aanstaan
  async _loadEvents() {
    const ch = this._sel.channel, day = this._sel.day;
    try {
      const r = await this._hass.callWS({ type: "btechnics_vigi/events", channel: ch, day });
      if (ch !== this._sel.channel || day !== this._sel.day) return;
      this._evs = r.events || [];
      this._evOn = r.enabled;
    } catch (e) { this._evs = []; }
  }

  _range() {
    const d0 = dayStart(this._sel.day, this._tz), d1 = dayStart(addDays(this._sel.day, 1), this._tz);
    if (this._sel.hour == null) return [d0, d1];
    const a = d0 + this._hourOffsets()[this._sel.hour];
    return [a, Math.min(a + 3600, d1)];
  }
  // begin van elk uur ten opzichte van middernacht, ook op een dag van 23 of 25 uur (audit: zomer/wintertijd)
  _hourOffsets() {
    const d0 = dayStart(this._sel.day, this._tz), d1 = dayStart(addDays(this._sel.day, 1), this._tz);
    const out = [];
    for (let t = d0; t < d1; t += 3600) out.push(t - d0);
    return out;
  }

  _drawDay(msg) {
    const $ = (id) => this.shadowRoot.getElementById(id);
    if (!$("dtitle")) return;
    const segs = this._segs || [];
    $("dtitle").textContent = `${this._chName(this._sel.channel)}, ${dayLabel(this._sel.day, true)}`;
    const tot = segs.reduce((a, s) => a + (s.end - s.start), 0);
    $("dinfo").textContent = msg || (segs.length ? `${segs.length} ${segs.length === 1 ? "stuk" : "stukken"}, samen ${dur(tot)} opgenomen` : "Geen opnames op deze dag.");
    // uren: hoeveel van elk uur is opgenomen
    const d0 = dayStart(this._sel.day, this._tz);
    const offs = this._hourOffsets();
    const hp = (t) => tzParts(t * 1000, this._tz).h;
    $("hours").innerHTML = offs.map((o, i) => {
      const a = d0 + o, b = a + 3600;
      let rec = 0;
      for (const s of segs) rec += Math.max(0, Math.min(s.end, b) - Math.max(s.start, a));
      const f = Math.min(1, rec / 3600);
      const ne = (this._evs || []).filter((e) => e[0] >= a && e[0] < b).length;
      return `<button class="hr ${this._sel.hour === i ? "sel" : ""} ${rec ? "has" : ""}" data-i="${i}" title="${pad(hp(a))}u: ${rec ? dur(rec) + " opgenomen" : "geen opnames"}${ne ? `, ${ne} ${ne === 1 ? "melding" : "meldingen"}` : ""}"><span style="--f:${rec ? Math.max(0.12, f) : 0}"></span><em>${pad(hp(a))}</em>${ne ? "<b></b>" : ""}</button>`;
    }).join("");
    this.shadowRoot.querySelectorAll(".hr").forEach((b) => b.addEventListener("click", () => {
      const i = +b.dataset.i; this._sel.hour = this._sel.hour === i ? null : i; this._drawDay();
    }));
    this._drawTimeline();
  }

  _drawTimeline() {
    const $ = (id) => this.shadowRoot.getElementById(id);
    const bar = $("tlbar");
    if (!bar) return;
    const [a, b] = this._range(), L = b - a;
    const zoom = this._sel.hour != null;
    $("tltitle").textContent = zoom ? `Uur ${hm(a, this._tz)} tot ${hm(b, this._tz)}` : "Hele dag (klik op een uur hierboven om in te zoomen)";
    $("tlnav").innerHTML = zoom ? `<button class="nav ic" id="hprev" title="Vorig uur" aria-label="Vorig uur">${ic("punt-links")}</button><button class="nav" id="hall">Hele dag</button><button class="nav ic" id="hnext" title="Volgend uur" aria-label="Volgend uur">${ic("punt-rechts")}</button>` : "";
    if (zoom) {
      const n = this._hourOffsets().length;
      $("hprev").addEventListener("click", () => { if (this._sel.hour > 0) { this._sel.hour--; this._drawDay(); } });
      $("hnext").addEventListener("click", () => { if (this._sel.hour < n - 1) { this._sel.hour++; this._drawDay(); } });
      $("hall").addEventListener("click", () => { this._sel.hour = null; this._drawDay(); });
    }
    const segs = (this._segs || []).filter((s) => s.end > a && s.start < b);
    const minW = zoom ? 0.6 : 0.25;
    const tip = $("tip");
    bar.innerHTML = segs.map((s) => {
      const l = ((Math.max(s.start, a) - a) / L) * 100, w = ((Math.min(s.end, b) - Math.max(s.start, a)) / L) * 100;
      return `<i style="left:${l}%;width:${Math.max(minW, w)}%"></i>`;
    }).join("") + `<u id="now"></u><em id="pos" hidden></em>`;
    bar.appendChild(tip);
    // tijdsaanduiding onder de balk, correct rond zomer/wintertijd
    const ticks = [];
    if (zoom) { for (let mi = 0; mi <= 60; mi += 10) ticks.push([a + mi * 60, mi === 60 ? hm(b, this._tz) : hm(a + mi * 60, this._tz)]); }
    else { const offs = this._hourOffsets(); offs.forEach((o, i) => { if (i % 3 === 0) ticks.push([a + o, `${pad(tzParts((a + o) * 1000, this._tz).h)}u`]); }); ticks.push([b, "24u"]); }
    $("ticks").classList.toggle("uur", zoom);
    $("ticks").innerHTML = ticks.map(([t, l]) => `<span style="left:${((t - a) / L) * 100}%">${l}</span>`).join("");
    // meldingen als markeringen boven de balk; per pixelbreedte samengenomen (een drukke dag blijft leesbaar)
    const evs = (this._evs || []).filter((e) => e[0] >= a && e[0] < b);
    const rank = { persoon: 3, voertuig: 2, beweging: 1 };
    const buckets = new Map();
    for (const e of evs) {
      const k = Math.floor(((e[0] - a) / L) * (zoom ? 400 : 300));
      const old = buckets.get(k);
      if (!old || (rank[e[1]] || 0) > (rank[old[1]] || 0)) buckets.set(k, e);
    }
    const cls = (k) => (rank[k] ? k : "andere");
    $("evbar").innerHTML = [...buckets.values()].map((e) => `<i class="ev k-${cls(e[1])}" style="left:${((e[0] - a) / L) * 100}%"></i>`).join("");
    $("evinfo").textContent = this._evOn === false ? "Meldingen staan uit (instellingen van de koppeling)."
      : `${evs.length} ${evs.length === 1 ? "melding" : "meldingen"}${zoom ? " in dit uur" : " op deze dag"}`;
    // in een uur: de meldingen als lijst, klik = afspelen vanaf 5 s ervoor
    const el = $("evlist");
    el.innerHTML = zoom && evs.length ? `<div class="sub">Meldingen</div>` + evs.slice(0, 120).map((e) =>
      `<button class="evb" data-t="${Math.floor(e[0]) - 5}"><i class="ev k-${cls(e[1])}"></i>${hms(Math.floor(e[0]), this._tz)} <span class="sub">${esc(e[2])}</span></button>`).join("")
      + (evs.length > 120 ? `<span class="sub">en nog ${evs.length - 120}</span>` : "") : "";
    el.querySelectorAll(".evb").forEach((p) => p.addEventListener("click", () => this._playAt(+p.dataset.t)));
    // in een uur: de stukken als lijst (overzichtelijk, enkel dat uur)
    const list = $("pieces");
    list.innerHTML = zoom
      ? (segs.length ? segs.map((s, i) => `<button class="pc" data-t="${Math.max(s.start, a)}">${ic("afspelen")}${hms(Math.max(s.start, a), this._tz)} <span class="sub">${dur(Math.min(s.end, b) - Math.max(s.start, a))}</span></button>`).join("") : `<span class="sub">Geen opnames in dit uur.</span>`)
      : "";
    list.querySelectorAll(".pc").forEach((p) => p.addEventListener("click", () => this._play(+p.dataset.t)));
    this._tick();
  }

  _timeAt(ev) {
    const bar = this.shadowRoot.getElementById("tlbar"), r = bar.getBoundingClientRect();
    const [a, b] = this._range();
    return Math.floor(a + Math.min(1, Math.max(0, (ev.clientX - r.left) / r.width)) * (b - a));
  }

  _hoverTimeline(ev) {
    const tip = this.shadowRoot.getElementById("tip"), bar = this.shadowRoot.getElementById("tlbar");
    const t = this._timeAt(ev);
    const seg = (this._segs || []).find((s) => t >= s.start && t < s.end);
    const [ra, rb] = this._range(), near = (rb - ra) / 150;
    const hit = (this._evs || []).find((e) => Math.abs(e[0] - t) <= near);
    tip.textContent = hms(t, this._tz) + (seg ? "" : " (geen opname)") + (hit ? `, ${hit[2]} om ${hms(Math.floor(hit[0]), this._tz)}` : "");
    tip.style.left = `${Math.min(bar.clientWidth - 90, Math.max(0, ev.clientX - bar.getBoundingClientRect().left - 45))}px`;
    tip.hidden = false;
  }

  async _clickTimeline(ev, again) {
    let t = this._timeAt(ev);
    const segs = this._segs || [];
    if (!segs.find((s) => t >= s.start && t < s.end)) {
      const n = segs.find((s) => s.start > t);
      if (!n) {
        // vandaag na het laatste gekende stuk: eerst opnieuw zoeken, intussen kan er meer opgenomen zijn
        if (!again && this._sel.day === todayStr(this._tz)) { await this._refreshSegs(); return this._clickTimeline(ev, true); }
        this.shadowRoot.getElementById("dinfo").textContent = "Na dit tijdstip is er niets opgenomen op deze dag.";
        return;
      }
      t = n.start;
    }
    this._play(t);
  }

  // afspelen vanaf een melding: een melding van net kan nog na het laatste gekende stuk vallen (test 30/10/2026)
  async _playAt(t) {
    const later = () => !this._segAt(t) && !(this._segs || []).some((x) => x.start > t);
    if (later() && this._sel.day === todayStr(this._tz)) await this._refreshSegs();
    if (later()) {
      this.shadowRoot.getElementById("dinfo").textContent = "Deze melding staat nog niet in de opnames van de recorder. Probeer over een minuut opnieuw.";
      return;
    }
    this._play(t);
  }

  /* ---- speler ---- */
  _segAt(t) { return (this._segs || []).find((s) => t >= s.start && t < s.end); }

  async _play(t, endHint, cont) {
    t = Math.floor(t);
    const segs = this._segs || [];
    const seg = this._segAt(t) || segs.find((s) => s.start > t);
    if (!seg) return;
    if (t < seg.start) t = seg.start;
    // eerste venster kort (1 min, binnen na ca. 20 s), dan 2 min en daarna 5 min vooraf binnenhalen (zie _nextWindow).
    // Gemeten 24/12/2026: binnenhalen loopt ca. 2,8x sneller dan echte tijd, zo is het volgende venster telkens op tijd.
    const end = endHint || Math.min(seg.end, t + 60);
    // cont (automatisch verder): geen stream starten. Die nam een plaats van de recorder in (max 4), vertraagde het
    // binnenhalen en bleef hangen (test 30/10/2026). Het laatste beeld blijft staan tot het volgende venster binnen is.
    if (cont) { const old = this._cur && this._cur.video; if (old) old.pause(); this._req = (this._req || 0) + 1; this._stopStream(); }
    else this._stopAll(false);
    const req = (this._req = (this._req || 0) + 1);
    this._cur = { req, channel: this._sel.channel, start: t, end, seg, mode: "stream", clip: null, startedAt: Date.now(), cont: !!cont };
    const $ = (id) => this.shadowRoot.getElementById(id);
    $("player").hidden = false;
    $("pname").textContent = `${this._chName(this._sel.channel)}, ${dayLabel(this._sel.day)}, venster ${hms(t, this._tz)} tot ${hms(end, this._tz)}`;
    this._setStatus(cont ? null : "Verbinden met de recorder…", cont ? "Volgend stuk binnenhalen…" : null);
    this._setControls();
    $("player").scrollIntoView({ block: "nearest", behavior: "smooth" });
    // 1) meteen kijken (stream)  2) tegelijk binnenhalen (bestand)
    const parts = (seg.parts || [[seg.start, seg.end]]).filter((p) => p[1] > t && p[0] < end);
    const clipP = this._hass.callWS({ type: "btechnics_vigi/clip/start", channel: this._sel.channel, start: t, end, parts }).catch((e) => ({ state: "error", error: e.message || e.code }));
    const vb = $("vbox"), kijkt = () => req === this._req && this._cur && this._cur.mode === "stream";
    // de speler neemt de snelle stroom, HLS is de terugval voor browsers zonder MediaSource
    const streamP = cont ? null : this._fast(`/api/btechnics_vigi/stroom/${this._entry}/${this._sel.channel}?start=${t}&end=${end}`, kijkt, (v) => {
      dropMedia(vb); vb.insertBefore(v, vb.firstChild); this._cur.streamVideo = v; this._cur.streamStart = Date.now(); this._setStatus(null);
    }).then((ok) => ok || !kijkt() ? {} : this._hass.callWS({ type: "btechnics_vigi/replay", channel: this._cur.channel, start: t, end }).catch((e) => ({ error: e.message || e.code })));
    // review: een stream die niet meer nodig is meteen stoppen (anders bleef tot 60 s een recorderplaats bezet)
    const dropStream = () => { if (streamP) streamP.then((st) => { if (st && st.url) this._hass.callWS({ type: "btechnics_vigi/replay/stop", url: st.url }).catch(() => {}); }); };
    const clip = await clipP;
    if (req !== this._req) { dropStream(); return; }
    this._cur.clip = clip;
    // de server kort het einde in (max 15 min, niet later dan nu min 5 s): verder rekenen met dat einde (review)
    if (clip.end && clip.end < this._cur.end) this._cur.end = clip.end;
    if (clip.state === "ready") { dropStream(); this._toFile(clip, t); return; }
    if (cont) { this._pollClip(req); return; }
    this._pollClip(req);
    const st = await streamP;
    if (req !== this._req || !this._cur) { dropStream(); return; }
    if (st.url && this._cur.mode === "stream") {
      this._cur.streamUrl = st.url;
      const ok = await this._waitHls(st.url, () => req === this._req && this._cur && this._cur.mode === "stream",
        (s) => this._setStatus(`Verbinden met de recorder… ${s} s`));
      if (!ok || req !== this._req || this._cur.mode !== "stream") return;
      dropMedia(vb);
      vb.insertBefore(this._hlsPlayer(st.url), vb.firstChild);
      this._cur.streamStart = Date.now();
      this._setStatus(null);
    }
  }

  async _pollClip(req) {
    while (req === this._req && this._cur && this._cur.clip && this._cur.clip.clip_id && ["fetching", "joining"].includes(this._cur.clip.state)) {
      const c = this._cur.clip;
      const pct = Math.round((c.progress || 0) * 100);
      const cont = this._cur.cont;
      this._setStatus(this._cur.streamStart || cont ? null : "Verbinden met de recorder…",
        c.state === "joining" ? "Samenvoegen…" : cont ? `Volgend stuk binnenhalen ${pct} %, het speelt daarna vanzelf verder`
          : `Binnenhalen ${pct} %, spoelen, versnellen en downloaden zodra het binnen is`, c.progress);
      this._dlButton();
      await new Promise((r) => setTimeout(r, 1000));
      if (req !== this._req) return;
      try { this._cur.clip = await this._hass.callWS({ type: "btechnics_vigi/clip/status", clip_id: c.clip_id }); }
      catch (e) { this._cur.clip = { state: "error", error: e.message || e.code }; }
    }
    if (req !== this._req || !this._cur) return;
    const c = this._cur.clip;
    if (c && c.state === "ready") {
      // verder op de plaats waar de stream nu is
      const sv = this._cur.streamVideo, gezien = sv ? sv.currentTime : this._cur.streamStart ? (Date.now() - this._cur.streamStart) / 1000 : 0;
      const at = Math.min(this._cur.end - 1, this._cur.start + gezien);
      const want = this._cur.wantDl;
      this._cur.wantDl = false;
      await this._toFile(c, at);
      if (want && req === this._req) this._download();
    } else {
      this._dlButton();
      this._setStatus(null, `Binnenhalen mislukt: ${esc((c && c.error) || "onbekend")}. Kijken kan wel, spoelen en downloaden niet.`);
    }
  }

  async _toFile(clip, clock) {
    const req = this._req;
    let signed;
    // korte geldigheid (review: met een adres van 4 uur kon het bestand buiten het logboek om gekopieerd worden);
    // verloopt het tijdens het kijken, dan vraagt de error-handler hieronder een nieuw adres
    try { signed = (await this._hass.callWS({ type: "auth/sign_path", path: `/api/btechnics_vigi/clip/${clip.clip_id}`, expires: 1800 })).path; }
    catch (e) { this._setStatus(null, "Afspelen mislukt: " + (e.message || e.code)); return; }
    if (req !== this._req) return;
    this._stopStream();
    const vb = this.shadowRoot.getElementById("vbox");
    dropMedia(vb);
    const v = document.createElement("video");
    v.controls = true; v.muted = true; v.playsInline = true; v.preload = "auto";
    // geen eigen downloadknop van de browser: downloaden enkel via de knop Download (komt in het logboek)
    v.setAttribute("controlslist", "nodownload noplaybackrate"); v.disablePictureInPicture = true;
    v.addEventListener("contextmenu", (e) => e.preventDefault());
    v.src = signed;
    vb.insertBefore(v, vb.firstChild);
    Object.assign(this._cur, { mode: "file", clip, video: v });
    v.addEventListener("loadedmetadata", () => {
      v._ok = true;
      v.currentTime = Math.max(0, this._clockToMedia(clock));
      v.defaultPlaybackRate = this._speed;
      v.playbackRate = this._speed;
      v.play().catch(() => {});
    }, { once: true });
    // enkel de speler die nu speelt: een oude video meldt bij het loslaten (load) opnieuw 1x
    v.addEventListener("ratechange", () => { if (this._cur && this._cur.video === v && v.readyState > 0 && Math.abs(v.playbackRate - this._speed) > 0.01) { this._speed = v.playbackRate; this._markSpeed(); } });
    v.addEventListener("ended", () => { if (this._cur && this._cur.video === v) this._onEnded(); });
    v.addEventListener("error", () => {
      if (!this._cur || this._cur.video !== v) return;
      const code = v.error ? v.error.code : 0;
      // al eens geladen: adres verlopen of verbinding weg, opnieuw ondertekenen en verder op dezelfde plaats
      if (v._ok && (!this._resign || Date.now() - this._resign > 20000)) {
        this._resign = Date.now();
        this._toFile(this._cur.clip, this._clockNow());
        return;
      }
      this._setStatus(null, code === 4 ? "Deze browser kan het bestand niet afspelen (H.265). Probeer Chrome, Safari of de HA-app, of download het."
        : `Afspelen mislukt (fout ${code}). Kies het tijdstip opnieuw op de tijdlijn.`);
    });
    this._setStatus(null, "Binnen: spoelen met de balk, snelheid kiezen, beeld per beeld bij pauze.");
    this._setControls();
    this._prefetchNext();
  }

  _clockToMedia(clock) {
    const map = (this._cur && this._cur.clip && this._cur.clip.map) || [];
    let off = 0;
    for (const p of map) {
      if (clock < p.clock) return off;
      if (clock < p.clock + p.len) return off + (clock - p.clock);
      off += p.len;
    }
    return off;
  }
  _mediaToClock(m) {
    const map = (this._cur && this._cur.clip && this._cur.clip.map) || [];
    let off = 0;
    for (const p of map) {
      if (m < off + p.len) return p.clock + (m - off);
      off += p.len;
    }
    const last = map[map.length - 1];
    return last ? last.clock + last.len : this._cur.start;
  }
  _clockNow() {
    const c = this._cur;
    if (!c) return null;
    if (c.mode === "file" && c.video) return this._mediaToClock(c.video.currentTime);
    if (c.streamVideo) return Math.min(c.end, c.start + c.streamVideo.currentTime);
    if (c.streamStart) return Math.min(c.end, c.start + (Date.now() - c.streamStart) / 1000);
    return c.start;
  }

  _tick() {
    if (!this.shadowRoot) return;
    const now = this.shadowRoot.getElementById("now");
    if (now) {
      const [a, b] = this._range(), t = Date.now() / 1000;
      now.hidden = !(t > a && t < b);
      if (!now.hidden) now.style.left = `${((t - a) / (b - a)) * 100}%`;
    }
    const pos = this.shadowRoot.getElementById("pos");
    const clock = this._clockNow();
    if (pos) {
      const [a, b] = this._range();
      pos.hidden = clock == null || clock < a || clock > b;
      if (!pos.hidden) pos.style.left = `${((clock - a) / (b - a)) * 100}%`;
    }
    // de knop toont wat hij doet: afspelen of pauze
    const pp = this.shadowRoot.getElementById("pp"), pv = this._cur && this._cur.video, loopt = pv && !pv.paused ? "pauze" : "afspelen";
    if (pp && pp._t !== loopt) { pp._t = loopt; pp.innerHTML = ic(loopt); }
    const pc = this.shadowRoot.getElementById("pclock");
    if (pc && clock != null) pc.textContent = hms(Math.floor(clock), this._tz);
  }

  _setStatus(big, small, progress) {
    const $ = (id) => this.shadowRoot && this.shadowRoot.getElementById(id);
    if (!$("pstatus")) return;
    $("pstatus").textContent = big || "";
    $("pstatus").hidden = !big;
    if (small != null) $("pnote").textContent = small;
    const pr = $("prog");
    pr.hidden = progress == null;
    if (progress != null) pr.firstChild.style.width = `${Math.round(progress * 100)}%`;
  }

  _setControls() {
    const file = this._cur && this._cur.mode === "file";
    const $ = (id) => this.shadowRoot.getElementById(id);
    ["b10", "f10", "pp", "fb", "ff"].forEach((id) => { if ($(id)) $(id).disabled = !file; });
    this._dlButton();
    this.shadowRoot.querySelectorAll(".sp").forEach((b) => { b.disabled = !file; });
    this._markSpeed();
  }
  _markSpeed() { this.shadowRoot.querySelectorAll(".sp").forEach((b) => b.classList.toggle("on", +b.dataset.s === this._speed)); }

  _setSpeed(s) {
    this._speed = s;
    const v = this._cur && this._cur.video;
    if (v) v.playbackRate = s;
    this._markSpeed();
    if (s >= 4 && this._cur && this._cur.mode === "file") this._prefetchNext();
  }
  _togglePlay() { const v = this._cur && this._cur.video; if (v) { if (v.paused) v.play().catch(() => {}); else v.pause(); } }
  _seekBy(d) {
    const v = this._cur && this._cur.video;
    if (!v) return;
    const target = v.currentTime + d;
    if (target >= (v.duration || 0) - 0.1 && d > 0) { this._onEnded(); return; }
    v.currentTime = Math.max(0, target);
  }
  _frame(n) {
    const v = this._cur && this._cur.video;
    if (!v) return;
    v.pause();
    v.currentTime = Math.max(0, v.currentTime + n / 20);   // ca. 1 beeld (20 tot 25 bps)
  }

  _jumpSeg(dir) {
    const clock = this._clockNow();
    const segs = this._segs || [];
    if (clock == null) return;
    if (dir > 0) {
      const n = segs.find((s) => s.start > clock + 1);
      if (n) this._play(n.start);
    } else {
      // meer dan 5 s in een stuk: terug naar het begin ervan; anders het vorige stuk
      const cur = this._segAt(clock);
      if (cur && clock - cur.start > 5) { this._play(cur.start); return; }
      const before = cur ? cur.start : clock;
      const prev = [...segs].reverse().find((s) => s.start < before - 1);
      if (prev) this._play(prev.start);
    }
  }

  async _onEnded() {
    if (!this._cur || !this._auto) return;
    // audit: venster stopte na 1 uur of sloeg de rest van een lang stuk over: verder met het volgende venster
    let w = this._nextWindow();
    // vandaag: de lijst van stukken is van bij het openen. Eerst opnieuw zoeken, er kan intussen meer opgenomen zijn
    // (test 30/10/2026: "Einde" terwijl de camera verder opnam).
    if (!w && this._sel.day === todayStr(this._tz)) {
      const req = this._req, at = this._cur.end;
      this._setStatus(null, "Nieuwe opnames zoeken…");
      await this._refreshSegs();
      if (req !== this._req || !this._cur) return;
      const seg = this._segAt(at - 1);
      if (seg) this._cur.seg = seg;
      w = this._nextWindow();
      if (w && w.end - w.start < 3) w = null;   // opname loopt nog maar is nog niet beschikbaar
    }
    if (!w && this._sel.day < todayStr(this._tz)) {
      // na middernacht verder met de volgende dag met opnames (vraag Matthias 30/10/2026)
      if (await this._nextDay()) return;
    }
    if (w) this._play(w.start, w.end, true);
    else this._setStatus(null, this._sel.day === todayStr(this._tz) ? "Einde van de opnames tot nu." : "Einde van de opnames op deze dag.");
  }

  // laatste venster van de dag: de eerste 5 min van de volgende dag met opnames alvast zoeken en binnenhalen
  async _prefetchNextDay() {
    const ch = this._sel.channel, today = todayStr(this._tz), known = this._days[ch];
    let day = this._sel.day;
    for (let i = 0; i < 14; i++) {
      day = addDays(day, 1);
      if (day > today) return;
      if (known && known.size && !known.has(day) && day !== today) continue;
      try {
        const r = await this._hass.callWS({ type: "btechnics_vigi/record/search", channel: ch, day });
        const segs = r.segments || [];
        if (!segs.length) continue;
        this._nextDayCache = { ch, day, segs };
        const f = segs[0], end = Math.min(f.end, f.start + 300);
        if (end < Date.now() / 1000 - 5) {
          const parts = (f.parts || [[f.start, f.end]]).filter((p) => p[1] > f.start && p[0] < end);
          this._hass.callWS({ type: "btechnics_vigi/clip/start", channel: ch, start: f.start, end, parts, prefetch: true }).catch(() => {});
        }
      } catch (e) { /* bij het einde gewoon zoeken */ }
      return;
    }
  }

  async _nextDay() {
    const req = this._req, ch = this._sel.channel, today = todayStr(this._tz);
    const known = this._days[ch];
    let day = this._sel.day;
    for (let i = 0; i < 14; i++) {
      day = addDays(day, 1);
      if (day > today) return false;
      if (known && known.size && !known.has(day) && day !== today) continue;   // geen opnames die dag
      this._setStatus(null, `Volgende dag: ${dayLabel(day)}, opnames zoeken…`);
      this._sel.day = day; this._sel.hour = null;
      const y = +day.slice(0, 4), m = +day.slice(4, 6);
      if (!this._cal || this._cal.y !== y || this._cal.m !== m) { this._cal = { y, m }; this._loadDays(); }
      this._drawCalendar();
      const cache = this._nextDayCache;
      if (cache && cache.ch === ch && cache.day === day) { this._segReq = (this._segReq || 0) + 1; this._segs = cache.segs; this._drawDay(); }
      else await this._loadDay();
      if (req !== this._req || ch !== this._sel.channel || day !== this._sel.day) return true;   // intussen iets anders gekozen
      const first = (this._segs || [])[0];
      if (first) { this._play(first.start, Math.min(first.end, first.start + 300), true); return true; }
    }
    return false;
  }

  // stukken opnieuw ophalen zonder de tijdlijn leeg te maken
  async _refreshSegs() {
    const ch = this._sel.channel, day = this._sel.day;
    try {
      const r = await this._hass.callWS({ type: "btechnics_vigi/record/search", channel: ch, day });
      if (ch !== this._sel.channel || day !== this._sel.day) return;
      this._segs = r.segments || [];
      await this._loadEvents();
      this._drawDay();
    } catch (e) { /* oude lijst blijft */ }
  }

  _nextWindow(from) {
    const c = from || this._cur;
    if (!c) return null;
    if (c.end < c.seg.end - 1) return { seg: c.seg, start: c.end, end: Math.min(c.seg.end, c.end + (c.end - c.start <= 60 ? 120 : 300)) };
    const n = (this._segs || []).find((s) => s.start >= c.seg.end);
    return n ? { seg: n, start: n.start, end: Math.min(n.end, n.start + 180) } : null;
  }

  _prefetchNext() {
    // het volgende venster alvast binnenhalen (zelfde grenzen als _play, dan hergebruikt de server het).
    // Vanaf 4x ook het venster daarna: de server haalt alles in volgorde binnen met max 3 replays (clips.py).
    let w = this._nextWindow();
    if (!w && this._auto) { this._prefetchNextDay(); return; }
    for (let i = 0; w && i < (this._speed >= 4 ? 2 : 1); i++, w = this._nextWindow(w)) {
      if (w.end > Date.now() / 1000 - 5) break;   // nog niet opgenomen: niet vooraf ophalen (review)
      const parts = (w.seg.parts || [[w.seg.start, w.seg.end]]).filter((p) => p[1] > w.start && p[0] < w.end);
      this._hass.callWS({ type: "btechnics_vigi/clip/start", channel: this._sel.channel, start: w.start, end: w.end, parts, prefetch: true }).catch(() => {});
    }
  }

  // Download kan ook tijdens het binnenhalen aangevraagd worden: dan start het vanzelf zodra het stuk binnen is
  // (vraag Matthias 30/10/2026, "waarom kan ik niet downloaden" bij 59 %)
  _dlButton() {
    const b = this.shadowRoot.getElementById("dl");
    if (!b) return;
    const cur = this._cur, c = cur && cur.clip;
    const fetching = !!(c && c.clip_id && ["fetching", "joining"].includes(c.state));
    b.disabled = !(cur && (cur.mode === "file" || fetching)) || !!(cur && cur.wantDl && fetching);
    b.querySelector("span").textContent = fetching ? (cur.wantDl ? `Start bij 100 % (${Math.round((c.progress || 0) * 100)} %)` : `Downloaden (${Math.round((c.progress || 0) * 100)} %)`) : "Downloaden";
  }

  async _download() {
    const cur = this._cur, c = cur && cur.clip;
    if (c && c.clip_id && ["fetching", "joining"].includes(c.state)) {
      cur.wantDl = true; this._dlButton();
      this._setStatus(null, "De download start vanzelf zodra het stuk volledig binnen is. Laat deze pagina open.");
      return;
    }
    if (!c || c.state !== "ready") return;
    try {
      const { path } = await this._hass.callWS({ type: "auth/sign_path", path: `/api/btechnics_vigi/clip/${c.clip_id}?download=1`, expires: 600 });
      const a = document.createElement("a");
      a.href = path; a.download = ""; a.rel = "noopener";
      this.shadowRoot.appendChild(a); a.click(); a.remove();
      this._setStatus(null, `Download gestart (${(c.size / 1048576).toFixed(1)} MB). Elke download komt in het logboek van Home Assistant.`);
    } catch (e) { this._setStatus(null, "Download mislukt: " + (e.message || e.code)); }
  }

  _stopStream() {
    if (this._cur && this._cur.streamUrl) {
      this._hass.callWS({ type: "btechnics_vigi/replay/stop", url: this._cur.streamUrl }).catch(() => {});
      this._cur.streamUrl = null;
    }
    if (this._cur) this._cur.streamVideo = null;
  }

  _stopAll(hide) {
    this._req = (this._req || 0) + 1;
    this._stopStream();
    this._closeLive();
    const sr = this.shadowRoot;
    const vb = sr && sr.getElementById("vbox");
    if (vb) dropMedia(vb);
    if (hide !== false) {
      // speler dicht of andere camera/dag: binnenhalen stoppen, zodat de recorder vrij is (review 30/10/2026)
      if (this._cur && this._hass) this._hass.callWS({ type: "btechnics_vigi/clip/cancel" }).catch(() => {});
      this._cur = null;
      const p = sr && sr.getElementById("player");
      if (p && hide) p.hidden = true;
      this._tick();
    }
  }
}

// handleiding in de kaart (Nederlands, kort)
const HELP = (admin) => `
<h4>Live</h4>
<ul><li>De beelden vernieuwen om de 4 seconden. Klik op een camera voor live video (meestal binnen 2 tot 4 seconden).</li>
<li>Live gebruikt de lage kwaliteit van de camera (substream), zonder geluid.</li>${admin ? "<li>Met Camera's een naam geven kies je zelf hoe elke camera heet. Die naam komt overal terug.</li>" : ""}</ul>
${admin ? `<h4>Opnames terugkijken</h4>
<ul><li>Kies een camera en daarna een dag in de kalender. Een oranje puntje betekent dat er opnames zijn.</li>
<li>De 24 vakjes tonen per uur hoeveel er opgenomen is. Klik op een uur om in te zoomen; het puntje rechtsboven betekent meldingen in dat uur.</li>
<li>Klik op de tijdlijn om af te spelen vanaf dat tijdstip. Je ziet meteen beeld; na ongeveer een minuut is het stuk binnen en kan je spoelen, versnellen en downloaden.</li>
<li>Automatisch verder speelt vanzelf het volgende stuk, ook na middernacht met de volgende dag.</li></ul>
<h4>Bediening</h4>
<ul><li>Snelheid 0,5x tot 16x. Van buitenaf (via internet) kan 16x even haperen; 8x of lager loopt vlot.</li>
<li><kbd>spatie</kbd> pauze, <kbd>←</kbd> <kbd>→</kbd> 10 s terug of verder, beeld per beeld met de knoppen bij pauze.</li>
<li>Downloaden geeft het stuk als mp4-bestand (H.265). Klik je tijdens het binnenhalen, dan start de download vanzelf zodra het stuk binnen is. Elke download en elke keer bekijken komt in het logboek van Home Assistant.</li></ul>
<h4>Meldingen</h4>
<ul><li>De recorder stuurt beweging, persoon en voertuig door. Ze staan als bolletjes boven de tijdlijn: <i class="ev k-beweging"></i> beweging, <i class="ev k-persoon"></i> persoon, <i class="ev k-voertuig"></i> voertuig, <i class="ev k-andere"></i> andere.</li>
<li>In een uur staan de meldingen ook als lijst: klik erop om af te spelen vanaf 5 s ervoor.</li>
<li>Per camera zijn er sensoren (beweging, persoon, voertuig) voor automatisaties, en het event <code>btechnics_vigi_event</code>.</li>
<li>Markeringen bestaan pas vanaf het moment dat de meldingen aanstaan en blijven 14 dagen bewaard.</li></ul>
<h4>Dossiers</h4>
<ul><li>Laat barverantwoordelijken een tijdsvenster bekijken zonder account. Je kiest camera's, venster en kijkers; iedereen krijgt een eigen link en code.</li>
<li>Vroeg iemand in de planning een cameradossier, dan staat die aanvraag bovenaan. De dag is ingevuld, jij kiest de uren en de kijkers. De planning krijgt enkel het nummer en de stand, nooit beelden of namen.</li>
<li>In de Kijkerslijst bewaar je namen en gsm-nummers. Vink ze aan bij een dossier en verstuur de links via WhatsApp. De code vragen ze zelf op bij het openen.</li>
<li>Ze zien doorlopende video met hun naam erover en duiden het moment aan. Kijken kan meteen nadat je het dossier maakt, overal in het venster. Versneld kijken kan zodra dat stuk binnen is. Er is geen downloadknop; een schermopname valt niet te beletten.</li>
<li>Met Bekijken zoals een kijker open je dezelfde pagina zelf, zonder link of code.</li>
<li>Video bekijken bij een aanduiding brengt je naar de opname zelf. Daar bewaar je het fragment met Downloaden.</li>
<li>Bij stoppen of vervallen worden de beelden gewist. Het verslag blijft 90 dagen.</li></ul>
<h4>Privacy</h4>
<ul><li>Opnames zijn enkel zichtbaar voor de rollen Superadmin en Admin. Beelden zijn persoonsgegevens: bekijk en deel ze enkel met een geldige reden (camerawet).</li></ul>` : `<p>Opnames terugkijken kan enkel voor beheerders.</p>`}`;

const CSS = `
/* kleuren, maten en vormen uit de Btechnics stijlgids 2026; donker volgt het thema van Home Assistant */
:host { display:block; outline:none; --oranje:#ED6928; --oranje-druk:#DB5B1C; --op-oranje:#16130F; --goud:#F59E32; --oranje-tekst:#B84E17;
  --bg:#F6F3EE; --kaart:#FFFFFF; --vlak:#EFE9E1; --lijn:#E4DDD2; --inkt:#16130F; --grijs:#5D564E; --keuze:#04212B; --op-keuze:#FFFFFF;
  --fout:#B3132E; --fout-zacht:#FBE9EB; --op-fout:#FFFFFF; --gelukt:#1B6B47; --gelukt-zacht:#E5F2EA; --waarschuwing:#9A5D06; --waarschuwing-zacht:#FDF1DD; --info:#04212B; --info-zacht:#E3EBED; --kh:40px; --kt:15px; }
:host([donker]) { --oranje-tekst:#FFB48A; --bg:#04212B; --kaart:#0B303D; --vlak:#082833; --lijn:#31515C; --inkt:#F6F3EE; --grijs:#C9D6DA; --keuze:#C9D6DA; --op-keuze:#04212B;
  --fout:#FF9C9C; --fout-zacht:#4A2A35; --op-fout:#04212B; --gelukt:#7FD3A6; --gelukt-zacht:#1B474C; --waarschuwing:#F59E32; --waarschuwing-zacht:#3F3422; --info:#C9D6DA; --info-zacht:#264753; color-scheme:dark; }
* { box-sizing:border-box; }
ha-card { padding:16px 20px 20px; background:var(--kaart); color:var(--inkt); font:16px/1.5 "Btechnics Raleway", Raleway, system-ui, sans-serif; font-variant-numeric:lining-nums tabular-nums; border-radius:24px; }
[hidden] { display:none !important; }
svg.i { width:20px; height:20px; flex:none; fill:currentColor; display:block; }
button { font:inherit; font-variant-numeric:inherit; color:var(--inkt); }
button:focus-visible, input:focus-visible, select:focus-visible, textarea:focus-visible, summary:focus-visible { outline:3px solid var(--inkt); outline-offset:2px; }
.top { display:flex; align-items:center; justify-content:space-between; gap:8px; margin-bottom:20px; padding-bottom:16px; border-bottom:1px solid var(--lijn); flex-wrap:wrap; }
/* menu: een balk met de weergaven, het actieve item is een pil in de keuzekleur; een camera kiezen ziet er bewust anders uit */
.tabs { display:flex; gap:4px; padding:4px; background:var(--vlak); border-radius:999px; }
.tab { border:none; background:none; min-height:var(--kh); padding:0 16px; border-radius:999px; cursor:pointer; font-size:var(--kt); font-weight:600; color:var(--grijs); }
.tab.on, .sp.on, .helpb.on { background:var(--keuze) !important; border-color:var(--keuze) !important; color:var(--op-keuze) !important; font-weight:700; }
.topr { display:flex; align-items:center; gap:12px; }
.nav, .helpb, .link, .ctrl button, .pc, .evb, .prim { display:inline-flex; align-items:center; justify-content:center; gap:8px; min-height:var(--kh); padding:0 18px; border:2px solid var(--inkt); border-radius:999px; background:transparent; font-size:var(--kt); line-height:1.2; font-weight:700; cursor:pointer; text-align:center; }
.nav.ic, .ctrl button.ic { width:var(--kh); min-width:var(--kh); padding:0; }
.prim { background:var(--oranje); border-color:transparent; color:var(--op-oranje); }
.weg { border-color:var(--fout); color:var(--fout); } .weg.vol { background:var(--fout); color:var(--op-fout); }
.drow[hidden] { display:none; } .zekerv { display:grid; gap:12px; border:2px solid var(--fout); border-radius:14px; padding:16px; max-width:680px; font-size:16px; line-height:1.4; } .zekerv .err:empty { display:none; }
@media (hover:hover) {
  .tab:hover { background:var(--kaart); color:var(--inkt); } .cams label:hover { background:var(--vlak); }
  .nav:hover, .helpb:hover, .ctrl button:hover, .pc:hover, .evb:hover { background:var(--inkt); color:var(--kaart); } .pc:hover .sub, .evb:hover .sub { color:inherit; }
  .prim:hover, .ctrl .dl:hover { background:var(--oranje-druk); color:var(--op-oranje); } .weg:hover { background:var(--fout); color:var(--op-fout); }
}
.nav:disabled, .prim:disabled, .ctrl button:disabled { background:var(--vlak); border-color:transparent; color:var(--grijs); cursor:not-allowed; }
.link { border-color:transparent; padding:0 8px; color:var(--oranje-tekst); text-decoration:underline; text-underline-offset:4px; text-decoration-thickness:2px; }
.help { margin:0 0 16px; padding:16px 20px; border:1px solid var(--lijn); border-radius:14px; background:var(--vlak); font-size:15px; line-height:1.5; }
.help h4 { margin:16px 0 4px; font-size:16px; } .help h4:first-child { margin-top:0; }
.help ul { margin:0; padding-left:20px; } .help kbd { border:1px solid var(--grijs); border-radius:6px; padding:0 6px; font:inherit; font-size:13px; font-weight:700; } .help code { font-size:13px; overflow-wrap:anywhere; }
.evbar { position:relative; height:14px; margin-bottom:2px; }
/* meldingen: soort is te zien aan kleur en vorm */
.ev { position:absolute; top:2px; width:10px; height:10px; margin-left:-5px; border-radius:50%; display:inline-block; flex:none; }
.legend .ev, .evb .ev, .help .ev { position:static; margin:0 6px 0 0; vertical-align:-1px; } .evb .ev { margin:0; }
.k-beweging { background:var(--goud); } .k-persoon { background:var(--oranje); border-radius:2px; transform:rotate(45deg) scale(.9); } .k-voertuig { background:var(--keuze); border-radius:2px; } .k-andere { background:none; border:2.5px solid var(--grijs); }
.legend { display:flex; flex-wrap:wrap; gap:4px 16px; align-items:center; font-size:14px; color:var(--grijs); margin:4px 0 8px; }
.legend .lrec { display:inline-block; width:18px; height:10px; background:var(--keuze); border-radius:3px; margin-right:6px; }
.evlist { display:flex; flex-wrap:wrap; gap:8px; margin-top:8px; } .evlist > .sub { width:100%; }
.pc, .evb { padding:0 14px; border-width:1.5px; border-color:var(--grijs); font-weight:600; }
.ver, .sub, .hint { color:var(--grijs); font-size:14px; line-height:1.5; }
.err, .st { display:flex; gap:8px; align-items:flex-start; flex-wrap:wrap; margin:8px 0; font-size:14px; line-height:1.45; font-weight:600; color:var(--fout); } .err:empty { display:none; }
.err::before, .st::before, .dst::before, .sti { content:""; flex:none; width:20px; height:20px; background:currentColor; -webkit-mask:var(--icoon) center/contain no-repeat; mask:var(--icoon) center/contain no-repeat; }
.err { --icoon:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cmask id='m'%3E%3Ccircle cx='12' cy='12' r='10' fill='%23fff'/%3E%3Cpath d='M8.6 8.6l6.8 6.8M15.4 8.6l-6.8 6.8' stroke='%23000' stroke-width='2.8' stroke-linecap='round'/%3E%3C/mask%3E%3Crect width='24' height='24' mask='url(%23m)'/%3E%3C/svg%3E"); flex-wrap:nowrap; } .st { --icoon:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cmask id='m'%3E%3Cpath fill='%23fff' d='M10.3 3.4c.8-1.3 2.6-1.3 3.4 0l8.5 14.7c.8 1.3-.2 2.9-1.7 2.9H3.5c-1.5 0-2.5-1.6-1.7-2.9z'/%3E%3Crect x='10.8' y='8.4' width='2.4' height='6.4' rx='1.2'/%3E%3Ccircle cx='12' cy='17.6' r='1.4'/%3E%3C/mask%3E%3Crect width='24' height='24' mask='url(%23m)'/%3E%3C/svg%3E"); color:var(--waarschuwing); }
.empty { padding:24px 0; color:var(--grijs); }
.grid { display:grid; grid-template-columns:repeat(auto-fill, minmax(min(100%, 300px), 1fr)); gap:16px; }
.tile { border:1px solid var(--lijn); border-radius:14px; overflow:hidden; cursor:pointer; background:var(--kaart); padding:0; text-align:left; }
@media (hover:hover) { button.tile:hover, .ditem:hover { background:var(--vlak); border-color:var(--grijs); } }
.tile .img { position:relative; aspect-ratio:16/9; background:#000; }
.tile img { width:100%; height:100%; object-fit:cover; display:block; }
.tile .off { position:absolute; inset:0; display:flex; align-items:center; justify-content:center; color:#F6F3EE; font-size:14px; font-weight:600; pointer-events:none; }
.tile.unavail img { opacity:.25; }
.cap { display:flex; align-items:center; gap:8px; padding:12px 16px; font-size:16px; line-height:1.35; }
.cap .sub { margin-left:auto; white-space:nowrap; }
.sti { --icoon:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cmask id='m'%3E%3Ccircle cx='12' cy='12' r='10' fill='%23fff'/%3E%3Cpath d='M7.5 12.4l3.1 3.1 5.9-6.6' fill='none' stroke='%23000' stroke-width='2.8' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/mask%3E%3Crect width='24' height='24' mask='url(%23m)'/%3E%3C/svg%3E"); color:var(--gelukt); } .sti.fout { --icoon:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cmask id='m'%3E%3Ccircle cx='12' cy='12' r='10' fill='%23fff'/%3E%3Cpath d='M8.6 8.6l6.8 6.8M15.4 8.6l-6.8 6.8' stroke='%23000' stroke-width='2.8' stroke-linecap='round'/%3E%3C/mask%3E%3Crect width='24' height='24' mask='url(%23m)'/%3E%3C/svg%3E"); color:var(--fout); }
.hint { margin:12px 0; }
.modal { position:fixed; inset:0; background:rgba(4,33,43,.8); z-index:10; display:flex; align-items:center; justify-content:center; padding:16px; }
.mbox { background:var(--kaart); border-radius:24px; width:min(1100px, 100%, calc((100dvh - 110px) * 16 / 9)); max-height:100%; overflow:auto; }
.mhead { display:flex; justify-content:space-between; align-items:center; gap:12px; padding:10px 10px 10px 20px; font-size:20px; }
.vbox { position:relative; background:#000; aspect-ratio:16/9; border-radius:14px; overflow:hidden; } .mbox .vbox { border-radius:0; }
.vbox > video, .vbox > ha-hls-player { width:100%; height:100%; display:block; object-fit:contain; }
.status { position:absolute; inset:0; display:flex; align-items:center; justify-content:center; color:#F6F3EE; font-weight:600; text-align:center; padding:16px; margin:0; pointer-events:none; }
.poster { width:100%; height:100%; display:block; object-fit:contain; opacity:.75; } .poster + .status { inset:auto 0 0; background:rgba(4,33,43,.86); padding:8px; }
.status.err { color:#FF9C9C; }
.prog { position:absolute; left:0; right:0; bottom:0; height:6px; background:rgba(255,255,255,.25); }
.prog i { display:block; height:100%; width:0; background:var(--oranje); transition:width .8s; }
.rec { display:grid; grid-template-columns:300px minmax(0,1fr); gap:20px; }
.side { display:flex; flex-direction:column; gap:12px; min-width:0; }
.main { min-width:0; display:flex; flex-direction:column; gap:8px; }
.cams { margin:0; min-width:0; border:1px solid var(--lijn); border-radius:14px; padding:12px 8px 8px; } .cams legend { float:left; width:100%; padding:0 8px 4px; }
.cams label { clear:both; display:flex; align-items:center; gap:12px; min-height:44px; padding:4px 8px; border-radius:8px; cursor:pointer; overflow-wrap:anywhere; } .cams label:has(:checked) { font-weight:700; }
.side .camk { display:none; }
.cal { border:1px solid var(--lijn); border-radius:14px; padding:12px; }
.calhead { display:flex; align-items:center; justify-content:space-between; margin-bottom:8px; }
.calhead b { text-transform:capitalize; }
.calgrid { display:grid; grid-template-columns:repeat(7, minmax(0, 1fr)); gap:2px; text-align:center; }
.dn { font-size:13px; font-weight:700; color:var(--grijs); padding:4px 0; }
.cd { position:relative; border:none; background:none; border-radius:999px; height:40px; padding:0 0 4px; cursor:pointer; color:var(--grijs); font-size:15px; }
@media (hover:hover) { .cd:not(:disabled, .sel):hover { background:var(--vlak); } }
.cd.has { color:var(--inkt); font-weight:700; }
.cd i { position:absolute; left:50%; bottom:5px; width:6px; height:6px; margin-left:-3px; border-radius:50%; background:var(--oranje); }
.cd.today { outline:2px solid var(--grijs); outline-offset:-2px; }
.cd.sel { background:var(--keuze); color:var(--op-keuze); font-weight:700; }
.cd:disabled { opacity:.4; cursor:default; } .cd:focus-visible { outline:3px solid var(--inkt); }
.calfoot { display:flex; justify-content:space-between; align-items:center; margin-top:8px; font-size:14px; color:var(--grijs); }
.lg { display:inline-block; width:8px; height:8px; border-radius:50%; background:var(--oranje); margin-right:4px; }
.dayhead { display:flex; gap:4px 12px; align-items:baseline; flex-wrap:wrap; } .dayhead b { font-size:20px; line-height:1.25; }
.hours { display:grid; grid-template-columns:repeat(24, minmax(0,1fr)); gap:3px; }
.hr { position:relative; border:1.5px solid var(--lijn); background:var(--vlak); border-radius:8px; height:44px; padding:0; cursor:pointer; overflow:hidden; }
.hr span { position:absolute; left:0; right:0; bottom:0; height:calc(var(--f) * 14px + 3px); background:var(--keuze); } .hr:not(.has) span { display:none; }
.hr em { position:absolute; left:0; right:0; top:4px; font-style:normal; font-size:13px; font-weight:600; line-height:1.2; }
.hr b { position:absolute; top:4px; right:3px; width:6px; height:6px; border-radius:50%; background:var(--oranje); }
.hr.sel { border-color:var(--inkt); outline:1.5px solid var(--inkt); }
.tlhead { display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap; margin-top:8px; }
.tlnav { display:flex; gap:8px; }
.tlwrap { position:relative; }
.tlbar { position:relative; height:48px; background:var(--vlak); border-radius:10px; cursor:crosshair; border:1px solid var(--lijn); }
.tlbar i { position:absolute; top:7px; bottom:7px; background:var(--keuze); border-radius:3px; }
.tlbar u { position:absolute; top:0; bottom:0; width:2px; background:var(--grijs); text-decoration:none; }
.tlbar em { position:absolute; top:-4px; bottom:-4px; width:6px; margin-left:-3px; background:var(--oranje); border:1px solid var(--kaart); border-radius:3px; }
.tip { position:absolute; top:-34px; background:var(--keuze); color:var(--op-keuze); font-size:14px; font-weight:700; padding:4px 8px; border-radius:999px; white-space:nowrap; pointer-events:none; width:96px; text-align:center; z-index:2; }
.ticks { position:relative; height:22px; font-size:13px; font-weight:600; color:var(--grijs); }
.ticks span { position:absolute; transform:translateX(-50%); top:2px; white-space:nowrap; }
.ticks span:first-child { transform:none; } .ticks span:last-child { transform:translateX(-100%); }
.pieces { display:flex; flex-wrap:wrap; gap:8px; }
.player { border:1px solid var(--lijn); border-radius:24px; padding:16px; margin-top:8px; }
.phead { display:flex; gap:4px 12px; align-items:center; flex-wrap:wrap; margin-bottom:12px; } .phead .nav { margin-left:auto; }
.phead b { font-size:28px; line-height:1.12; font-weight:800; }
.ctrl { display:flex; gap:8px; flex-wrap:wrap; align-items:center; margin:12px 0 8px; }
.ctrl .grow { flex:1; }
.speeds { display:flex; gap:2px; border:2px solid var(--lijn); border-radius:999px; padding:2px; } .ctrl .sp { border-color:transparent; padding:0 10px; min-width:44px; min-height:calc(var(--kh) - 4px); }
.ctrl .dl:not(:disabled) { background:var(--oranje); border-color:transparent; color:var(--op-oranje); }
.auto { display:flex; gap:8px; align-items:center; font-size:15px; min-height:44px; cursor:pointer; }
input[type=checkbox], input[type=radio] { appearance:none; flex:none; margin:0; width:24px; height:24px; border:2px solid var(--grijs); background:var(--kaart); border-radius:7px; display:grid; place-items:center; cursor:pointer; }
input[type=checkbox]:checked { background:var(--keuze); border-color:var(--keuze); }
input[type=checkbox]:checked::after { content:""; width:6px; height:11px; border:solid var(--op-keuze); border-width:0 3px 3px 0; border-radius:1px; transform:translateY(-1px) rotate(45deg); }
input[type=radio] { border-radius:50%; } input[type=radio]:checked { border:7px solid var(--keuze); }
h3 { margin:0; font-size:20px; line-height:1.25; font-weight:700; letter-spacing:-.01em; } h4 { margin:24px 0 8px; font-size:17px; line-height:1.3; }
.dhead, .drow, .vtop { display:flex; gap:8px 12px; align-items:center; flex-wrap:wrap; } .dhead { justify-content:space-between; margin-bottom:12px; } .dhead > .sub { flex:1 1 260px; }
#dreg { margin-top:16px; } summary { display:inline-flex; align-items:center; gap:8px; min-height:44px; cursor:pointer; padding:0 8px 0 0; font-size:16px; font-weight:700; border-radius:8px; list-style:none; text-decoration:underline; text-underline-offset:4px; } summary::-webkit-details-marker { display:none; } details[open] > summary svg.i { transform:rotate(180deg); }
/* dossiers: leesbare breedte, grotere tekst en knoppen op volle grootte */
.b-dos { max-width:1040px; --kh:48px; --kt:16px; } .b-dos .sub { font-size:16px; } .b-dos .dhead { margin-bottom:16px; }
h2 { margin:0; font-size:28px; line-height:1.12; font-weight:800; letter-spacing:-.025em; } .kop3 { margin:32px 0 12px; }
.feiten { display:grid; grid-template-columns:max-content minmax(0, 1fr); gap:8px 20px; margin:0 0 16px; padding:16px 20px; background:var(--vlak); border-radius:14px; } .feiten dt { font-weight:700; } .feiten dd { margin:0; overflow-wrap:anywhere; } .rlist { display:grid; gap:6px; overflow-wrap:anywhere; }
.dlist, .vlist, .mlist { display:grid; gap:12px; } .mlist { grid-template-columns:repeat(auto-fill, minmax(min(100%, 360px), 1fr)); }
.ditem { display:grid; grid-template-columns:minmax(0,1fr) auto; gap:4px 12px; text-align:left; background:none; border:1px solid var(--lijn); border-radius:14px; padding:14px 16px; cursor:pointer; } .ditem b { font-size:17px; }
.ditem .sub:first-of-type { grid-column:1; } .ditem .dst { grid-column:2; grid-row:1; align-self:start; justify-self:end; } .ditem .sub:last-of-type { text-align:right; } .ditem .akt { grid-column:2; grid-row:1 / span 2; align-self:center; display:flex; align-items:center; gap:6px; font-weight:700; font-size:15px; }
.dst { --icoon:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cmask id='m'%3E%3Ccircle cx='12' cy='12' r='10' fill='%23fff'/%3E%3Cpath d='M12 11.6v5' stroke='%23000' stroke-width='2.8' stroke-linecap='round'/%3E%3Ccircle cx='12' cy='7.3' r='1.7'/%3E%3C/mask%3E%3Crect width='24' height='24' mask='url(%23m)'/%3E%3C/svg%3E"); display:inline-flex; align-items:center; gap:6px; border-radius:999px; padding:4px 12px 4px 6px; font-size:14px; line-height:1.4; font-weight:700; white-space:nowrap; background:var(--info-zacht); color:var(--info); }
.dst.gelukt { --icoon:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cmask id='m'%3E%3Ccircle cx='12' cy='12' r='10' fill='%23fff'/%3E%3Cpath d='M7.5 12.4l3.1 3.1 5.9-6.6' fill='none' stroke='%23000' stroke-width='2.8' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/mask%3E%3Crect width='24' height='24' mask='url(%23m)'/%3E%3C/svg%3E"); background:var(--gelukt-zacht); color:var(--gelukt); } .dst.fout { --icoon:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cmask id='m'%3E%3Ccircle cx='12' cy='12' r='10' fill='%23fff'/%3E%3Cpath d='M8.6 8.6l6.8 6.8M15.4 8.6l-6.8 6.8' stroke='%23000' stroke-width='2.8' stroke-linecap='round'/%3E%3C/mask%3E%3Crect width='24' height='24' mask='url(%23m)'/%3E%3C/svg%3E"); background:var(--fout-zacht); color:var(--fout); }
.dform { display:grid; gap:20px; max-width:680px; } .dform > .dhead { margin:0; } .dform label, .paneel label, .veld { display:grid; gap:6px; font-size:16px; line-height:1.4; font-weight:700; align-content:start; } label span.op { font-weight:400; color:var(--grijs); }
.dform .chk { display:flex; align-items:center; gap:12px; min-height:44px; font-weight:400; cursor:pointer; }
.dform fieldset { border:0; padding:0; display:flex; flex-wrap:wrap; gap:0 24px; margin:0; min-width:0; } legend { padding:0; font-size:16px; font-weight:700; }
.dform .kort { max-width:240px; } .dcols { display:grid; grid-template-columns:repeat(auto-fit, minmax(140px, 1fr)); gap:16px; align-items:end; }
input:not([type=checkbox], [type=radio]), textarea, select { font:inherit; font-size:16px; font-weight:400; font-variant-numeric:inherit; color:var(--inkt); background:var(--kaart); border:1.5px solid var(--grijs); border-radius:14px; padding:10px 16px; min-height:48px; width:100%; min-width:0; }
textarea { min-height:104px; resize:vertical; display:block; } ::placeholder { color:var(--grijs); opacity:1; }
select { appearance:none; padding-right:44px; background-image:linear-gradient(45deg,transparent 50%,var(--grijs) 50%),linear-gradient(-45deg,transparent 50%,var(--grijs) 50%); background-size:8px 8px; background-position:right 23px center,right 16px center; background-repeat:no-repeat; }
.paneel { display:grid; gap:12px; border:1px solid var(--lijn); border-radius:24px; padding:20px; margin-bottom:16px; max-width:680px; }
.crow { align-items:end; padding:12px 0; border-top:1px solid var(--lijn); } .crow .veld { flex:1 1 200px; max-width:320px; } .crow button { min-height:48px; } .clijst { gap:0; margin-top:12px; } .kop3 + .crow { border:0; padding:0; }
.nrow { display:grid; grid-template-columns:160px minmax(0, 1fr); gap:16px; align-items:center; cursor:default; padding-right:16px; } .nrow label { padding:10px 0; }
#dadd { margin-top:16px; align-items:end; } #dadd .veld { flex:1 1 220px; max-width:340px; } #dadd button { min-height:48px; }
.vw, .mom { border:1px solid var(--lijn); border-radius:14px; padding:16px 20px; display:grid; gap:12px; } .mom { grid-template-columns:160px minmax(0,1fr); gap:16px; align-items:start; }
.mimg { position:relative; aspect-ratio:16/9; background:#000; border-radius:8px; overflow:hidden; } .mimg img { width:100%; height:100%; object-fit:cover; display:block; }
.mimg i { position:absolute; width:20px; height:20px; margin:-10px 0 0 -10px; border:3px solid var(--oranje); border-radius:50%; outline:1px solid #000; }
.note { overflow-wrap:anywhere; margin:4px 0 8px; } .keys { display:grid; gap:8px; background:var(--vlak); border-radius:14px; padding:12px 14px; } .keys code { overflow-wrap:anywhere; font-size:14px; user-select:all; }
.dend { margin-top:24px; padding-top:20px; border-top:1px solid var(--lijn); } .vtop b { font-size:17px; }
@media (max-width:760px), (pointer:coarse) { :host { --kh:48px; --kt:16px; } .hr { height:48px; } .cd { height:44px; } }
@media (max-width:760px) {
  ha-card { padding:16px 12px; border-radius:14px; }
  .rec { grid-template-columns:minmax(0, 1fr); }
  .cams { display:none; } .side .camk { display:grid; }
  .feiten { grid-template-columns:minmax(0, 1fr); gap:0; padding:12px 16px; } .feiten dd { margin-bottom:8px; }
  .top { flex-wrap:nowrap; } .tabs { flex:1; min-width:0; } .tab { flex:1 1 auto; padding:0 8px; } .ver, .helpb span { display:none; } .helpb { flex:none; width:48px; padding:0; }
  .ditem { grid-template-columns:minmax(0, 1fr); } .ditem .sub:last-of-type { text-align:left; } .ditem .dst { grid-column:1; grid-row:auto; justify-self:start; order:1; } .ditem .akt { grid-column:1; grid-row:auto; } .ticks.uur span:nth-child(even) { display:none; }
  .hours { grid-template-columns:repeat(8, minmax(0,1fr)); }
  .ctrl { justify-content:center; } .ctrl .grow { display:none; } .player { padding:12px; border-radius:14px; } .ctrl .sp { padding:0; min-width:44px; }
  .paneel { padding:16px; } .mom { grid-template-columns:minmax(0, 1fr); } .nrow { grid-template-columns:110px minmax(0, 1fr); gap:12px; }
  .modal { padding:0; } .mbox { border-radius:14px; }
}
`;

// Registreren. Bij het laden van de pagina bleef de kaart soms onbekend terwijl het script wel liep
// ("Configuratiefout", vastgesteld 30/10/2026; zelfde gedrag als in Btechnics VTO door de scoped registry van HA).
// Daarom later opnieuw proberen tot de naam bekend is.
// Een oude kopie van de pagina (service worker) laadt soms eerst een oudere versie van dit script; een custom
// element kan niet opnieuw gedefinieerd worden. Dan de methodes van deze versie op de geregistreerde klasse
// zetten en de kaarten opnieuw opbouwen (zelfde oplossing als Btechnics VTO, 26/09/2026).
const vigiNewer = (a, b) => {
  const v = (x) => String(x || "0").split(".").map(Number);
  const [x, y] = [v(a), v(b)];
  const i = x.findIndex((n, k) => n !== (y[k] || 0));
  return i >= 0 && x[i] > (y[i] || 0);
};
const vigiCards = () => {
  const out = [];
  const walk = (root) => {
    for (const el of root.querySelectorAll("*")) {
      if (el.tagName === "BTECHNICS-VIGI-CARD") out.push(el);
      if (el.shadowRoot) walk(el.shadowRoot);
    }
  };
  walk(document);
  return out;
};
// Met de scoped registry van HA hoort de kaart op de pagina niet altijd bij de klasse die customElements.get
// teruggeeft (vastgesteld 30/10/2026: kaart bleef 0.2.2, registry had 0.2.3). Daarom ook de klassen van de
// kaarten die echt op de pagina staan bijwerken.
const vigiUpgrade = (Cls) => {
  const cards = vigiCards();
  const classes = new Set([Cls, ...cards.map((c) => c.constructor)].filter((c) => c && c !== HTMLElement));
  let changed = false;
  for (const C of classes) {
    if (!vigiNewer(VIGI_VERSION, C.__vigiVer)) continue;
    for (const k of Object.getOwnPropertyNames(BtechnicsVigiCard.prototype)) {
      if (k === "constructor") continue;
      Object.defineProperty(C.prototype, k, Object.getOwnPropertyDescriptor(BtechnicsVigiCard.prototype, k));
    }
    C.__vigiVer = VIGI_VERSION;
    changed = true;
  }
  if (!changed) return;
  for (const el of cards) {
    if (!el._hass) continue;
    clearInterval(el._timer); el._timer = null;
    try { (el._stopAll || el._stopPlayer || (() => {})).call(el); el._init(); } catch (e) { /* volgende kaart */ }
  }
};
const vigiDefine = () => {
  const cur = customElements.get("btechnics-vigi-card");
  vigiUpgrade(cur);
  if (cur) return true;
  try {
    const R = class extends BtechnicsVigiCard {};
    R.__vigiVer = VIGI_VERSION;
    customElements.define("btechnics-vigi-card", R);
  } catch (e) { /* later opnieuw */ }
  return !!customElements.get("btechnics-vigi-card");
};
vigiDefine();
// De kaart verschijnt soms pas na 15 s of meer (trage start van de Pi, vastgesteld 30/10/2026): twee minuten
// lang elke 2 s nakijken, en bij elke paginawissel binnen HA.
let vigiTries = 0;
// stoppen zodra er kaarten zijn en ze allemaal deze versie hebben (audit: niet 60 keer de hele pagina doorlopen)
const vigiTick = setInterval(() => {
  vigiDefine();
  const cards = vigiCards();
  if (++vigiTries >= 60 || (cards.length && cards.every((c) => c.constructor.__vigiVer === VIGI_VERSION))) clearInterval(vigiTick);
}, 2000);
window.addEventListener("load", vigiDefine);
window.addEventListener("location-changed", () => setTimeout(vigiDefine, 500));
window.customCards = window.customCards || [];
if (!window.customCards.find((c) => c.type === "btechnics-vigi-card"))
  window.customCards.push({ type: "btechnics-vigi-card", name: "Btechnics VIGI", description: "Live raster en opnames van de VIGI recorder" });
