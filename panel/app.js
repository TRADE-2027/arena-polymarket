// Panel de la arena: lee estado.json y lo dibuja. Solo lectura.
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const usd = (n) => (n == null ? "—" : n.toLocaleString("es-MX", { style: "currency", currency: "USD", maximumFractionDigits: 2 }));
const FAM = { favorito: "Favorito", sorpresa: "Sorpresa", impulso: "Impulso", reversion: "Reversión",
  cierre_cercano: "Cierre cercano", volumen: "Volumen", aleatorio: "Aleatorio" };
const COLOR_TXT = { verde: "Habilidad (verde)", amarillo: "Dudoso (amarillo)", rojo: "Parece suerte (rojo)", gris: "Aún no hay datos suficientes" };

function hace(iso) {
  const min = Math.round((Date.now() - new Date(iso)) / 60000);
  if (min < 60) return `hace ${min} min`;
  if (min < 48 * 60) return `hace ${Math.round(min / 60)} h`;
  return `hace ${Math.round(min / 1440)} días`;
}

function fecha(t) {
  return new Date(t * 1000).toLocaleString("es-MX", { day: "2-digit", month: "short", year: "2-digit", hour: "2-digit", minute: "2-digit" });
}

function spark(curva, id) {
  if (!curva || curva.length < 2) return '<div class="sub">Sin curva todavía</div>';
  const W = 600, Hh = 64, pad = 4;
  const vs = curva.map((p) => p[1]);
  const lo = Math.min(150, ...vs), hi = Math.max(500, ...vs);
  const x = (i) => pad + (i / (curva.length - 1)) * (W - 2 * pad);
  const y = (v) => Hh - pad - ((v - lo) / (hi - lo || 1)) * (Hh - 2 * pad);
  const d = curva.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p[1]).toFixed(1)}`).join("");
  return `<svg class="spark" viewBox="0 0 ${W} ${Hh}" preserveAspectRatio="none" data-id="${id}" role="img" aria-label="Curva de capital">
    <line x1="0" x2="${W}" y1="${y(500)}" y2="${y(500)}" stroke="#444" stroke-dasharray="4 4" vector-effect="non-scaling-stroke"/>
    <line x1="0" x2="${W}" y1="${y(150)}" y2="${y(150)}" stroke="#dc3c3d66" vector-effect="non-scaling-stroke"/>
    <path d="${d}" fill="none" stroke="var(--serie)" stroke-width="2" vector-effect="non-scaling-stroke" stroke-linejoin="round"/>
  </svg>`;
}

function barra(s) {
  if (!s) return "";
  const gris = s.color === "gris";
  const pos = Math.max(0, Math.min(100, s.percentil * 100));
  return `<div class="barra ${gris ? "gris" : ""}" title="Percentil ${pos.toFixed(0)}"><div class="marca" style="left:${pos}%"></div></div>
  <div class="barra-ext"><span>← Suerte</span><span>Habilidad →</span></div>
  <div class="lectura"><span class="c-${s.color}">${COLOR_TXT[s.color]}</span> · le ganó a <b>${s.le_gano_a} de ${s.de}</b> bots al azar
   · ${s.n_cerradas} apuestas cerradas · sin sus 3 mejores: ${s.sigue_ganando_sin_top3 ? "sigue ganando ✔" : "ya no gana ✘"} (${usd(s.pnl_sin_top3)})
   ${s.pnl_costo_doble != null ? ` · con costos dobles: ${usd(s.pnl_costo_doble)} ${s.pnl_costo_doble > 0 ? "✔" : "✘"} · ganó ${s.tramos_ganados} de 3 tramos del examen` : ""}</div>`;
}

function botHTML(b, i) {
  const chips = [
    b.vivo ? `<span class="chip">${esc(b.nivel_vida)}</span>` : `<span class="chip muerto">muerto</span>`,
    b.aprobado ? `<span class="chip ok">aprobó historial</span>` : "",
    b.graduado ? `<span class="chip ok">GRADUADO</span>` : "",
    b.etiqueta ? `<span class="chip">${esc(b.etiqueta)}</span>` : "",
  ].join("");
  const ab = (b.abiertas || []).length;
  return `<div class="bot">
    <div class="fila1"><div><span class="sub">#${i + 1}</span> <span class="nombre">${esc(b.id)}</span>
      <span class="fam">${FAM[b.familia] || esc(b.familia)} · gen ${b.generacion}</span>${chips}</div>
      <div class="valor">${usd(b.valor)}</div></div>
    ${spark(b.curva, b.id)}
    ${barra(b.suerte)}
    <details><summary>Reglas y últimas apuestas${ab ? ` · ${ab} abiertas` : ""}</summary>
      <div class="sub">Reglas: ${esc(Object.entries(b.params || {}).map(([k, v]) => `${k}=${v}`).join(", "))}</div>
      ${tablaApuestas(b.ultimas_cerradas || [], "Últimas cerradas")}
      ${tablaAbiertas(b.abiertas || [])}
    </details>
  </div>`;
}

function tablaApuestas(filas, titulo) {
  if (!filas.length) return "";
  return `<div class="scroll"><table><caption class="sub" style="text-align:left">${titulo}</caption>
   <tr><th>Mercado</th><th>Lado</th><th>Entrada</th><th>Salida</th><th>Ganancia</th><th>Motivo</th></tr>
   ${filas.map((f) => `<tr><td>${esc(f.mercado)}</td><td>${f.lado}</td><td class="num">${f.entrada}</td><td class="num">${f.salida}</td><td class="num">${usd(f.pnl)}</td><td>${esc(f.motivo)}</td></tr>`).join("")}
  </table></div>`;
}

function tablaAbiertas(filas) {
  if (!filas.length) return "";
  return `<div class="scroll"><table><caption class="sub" style="text-align:left">Abiertas</caption>
   <tr><th>Mercado</th><th>Lado</th><th>Entrada</th><th>Monto</th><th>Desde</th></tr>
   ${filas.map((f) => `<tr><td>${esc(f.mercado)}</td><td>${f.lado}</td><td class="num">${f.entrada}</td><td class="num">${usd(f.monto)}</td><td>${esc(f.abre)}</td></tr>`).join("")}
  </table></div>`;
}

function arbolHTML(arbol) {
  if (!arbol || !arbol.length) return "";
  const hijos = {};
  const ids = new Set(arbol.map((a) => a.id));
  // raíz = sin padres, o cuyos padres quedaron en una fase anterior
  arbol.forEach((a) => {
    const p = a.padres && a.padres.length && ids.has(a.padres[0]) ? a.padres[0] : "_raiz";
    (hijos[p] = hijos[p] || []).push(a);
  });
  const rama = (lista) => `<ul>${lista.map((a) => `<li><span class="${a.estado === "muerto" ? "x" : ""}">${esc(a.id)}</span>
     <span class="sub">${FAM[a.familia] || a.familia} · gen ${a.generacion}${a.padres && a.padres.length > 1 ? " · cruce" : ""}</span>
     ${hijos[a.id] ? rama(hijos[a.id]) : ""}</li>`).join("")}</ul>`;
  return rama(hijos._raiz || []);
}

function render(e) {
  $("#sub").textContent = `Fase: ${e.fase === "en_vivo" ? "EN VIVO" : "HISTORIAL"} · actualizado ${hace(e.actualizado)} (${new Date(e.actualizado).toLocaleString("es-MX")})`;
  const vivos = e.bots.filter((b) => b.vivo);
  const mejor = vivos[0];
  const grad = e.graduacion || {};
  let html = `<section><div class="kpis">
     <div class="kpi"><div class="n">${vivos.length}</div><div class="l">bots vivos</div></div>
     <div class="kpi"><div class="n">${(e.cementerio || []).length}</div><div class="l">en el cementerio</div></div>
     <div class="kpi"><div class="n">${mejor ? usd(mejor.valor) : "—"}</div><div class="l">mejor capital (${mejor ? esc(mejor.id) : "—"})</div></div>
     <div class="kpi"><div class="n">${(e.aprobados || []).length}</div><div class="l">aprobaron el examen del historial</div></div>
     <div class="kpi"><div class="n">${grad.fecha || "2027-01-02"}</div><div class="l">día de graduación</div></div>
   </div>
   ${e.periodo ? `<p class="sub">Periodo: ${e.periodo.desde} → examen desde ${e.periodo.corte_examen} → ${e.periodo.hasta} · ${e.n_mercados} mercados · ${e.generaciones} generaciones</p>` : ""}
   ${e.inicio_vivo ? `<p class="sub">En vivo desde ${esc(e.inicio_vivo)}.</p>` : ""}
   <ul class="avisos">${(e.aviso_sesgos || []).map((a) => `<li>⚠ ${esc(a)}</li>`).join("")}</ul></section>`;

  if (grad.resultado) {
    html += `<section><h2>Graduación ${esc(grad.fecha)}</h2><div class="scroll"><table><tr><th>Bot</th><th>Resultado</th><th>Motivo</th></tr>
      ${grad.resultado.map((r) => `<tr><td>${esc(r.id)}</td><td>${esc(r.resultado)}</td><td>${esc(r.motivo)}</td></tr>`).join("")}</table></div></section>`;
  }

  const sen = e.senales || [];
  html += `<section><h2>Señales</h2>${sen.length ? `<p class="sub">Lo que hicieron los bots en vivo. Solo los <b>graduados</b> cuentan para dinero real, y tú decides.</p>
    <div class="scroll"><table><tr><th>Hora (UTC)</th><th>Bot</th><th>Acción</th><th>Mercado</th><th>Lado</th><th>Precio</th><th>Monto (de 500)</th></tr>
    ${sen.slice(-40).reverse().map((s) => `<tr><td>${esc(s.hora)}</td><td>${esc(s.bot)}${s.graduado ? " 🎓" : ""}</td><td class="${s.accion === "COMPRAR" ? "comprar" : "vender"}">${s.accion}</td>
      <td>${s.url ? `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.mercado)}</a>` : esc(s.mercado)}</td><td>${s.lado}</td><td class="num">${s.precio ?? ""}</td><td class="num">${usd(s.monto)}</td></tr>`).join("")}
    </table></div>` : `<p class="sub">Todavía no hay señales. Aparecen cuando arranque la fase en vivo.</p>`}</section>`;

  html += `<section><h2>Ranking</h2>${e.bots.map(botHTML).join("")}</section>`;

  html += `<section><h2>Cementerio</h2>${(e.cementerio || []).length ? `<div class="scroll"><table><tr><th>Bot</th><th>Familia</th><th>Gen</th><th>Valor final</th><th>Causa</th><th>Fase</th></tr>
    ${e.cementerio.slice().reverse().map((c) => `<tr><td>${esc(c.id)}</td><td>${FAM[c.familia] || esc(c.familia)}</td><td>${c.generacion}</td><td class="num">${usd(c.valor_final)}</td><td>${esc(c.causa)}</td><td>${esc(c.fase || "")}</td></tr>`).join("")}
    </table></div>` : `<p class="sub">Nadie ha muerto todavía.</p>`}</section>`;

  html += `<section class="arbol"><h2>Árbol genealógico</h2>${arbolHTML(e.arbol)}</section>`;
  const hist = ARCHIVO === "historial.json";
  html += `<section><h2>Bitácora</h2><p><a href="${hist ? "bitacora_historial.xlsx" : "bitacora.xlsx"}" download>Descargar bitácora en Excel</a> — todas las apuestas cerradas.</p>
    <p>${hist ? '<a href="./">← Volver a la fase en vivo</a>' : '<a href="?f=historial">Ver el entrenamiento con historial →</a>'}</p></section>`;
  $("#app").innerHTML = html;
  activarTooltips(e);
}

function activarTooltips(e) {
  const tip = $("#tip");
  const porId = Object.fromEntries(e.bots.map((b) => [b.id, b.curva]));
  document.querySelectorAll("svg.spark").forEach((svg) => {
    svg.addEventListener("pointermove", (ev) => {
      const c = porId[svg.dataset.id];
      const r = svg.getBoundingClientRect();
      const i = Math.round(((ev.clientX - r.left) / r.width) * (c.length - 1));
      const p = c[Math.max(0, Math.min(c.length - 1, i))];
      tip.style.display = "block";
      tip.style.left = ev.clientX + 12 + "px";
      tip.style.top = ev.clientY - 30 + "px";
      tip.textContent = `${fecha(p[0])}: ${usd(p[1])}`;
    });
    svg.addEventListener("pointerleave", () => (tip.style.display = "none"));
  });
}

const ARCHIVO = new URLSearchParams(location.search).get("f") === "historial" ? "historial.json" : "estado.json";
fetch(ARCHIVO, { cache: "no-store" })
  .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
  .then(render)
  .catch(() => {
    $("#sub").textContent = "Sin datos todavía";
    $("#app").innerHTML = '<div class="vacio">Sin datos todavía. El panel se llena cuando corre la simulación.</div>';
  });
