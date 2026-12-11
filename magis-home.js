"use strict";
// Consulta Magis en vivo (lo llama server.py): una raiz del Inicio o una busqueda
// por nombre. Devuelve una sola linea JSON por stdout; los logs del cliente
// del creador quedan en la bitacora interna.
const magis = require("./magis-lib/magis");

const mode = process.argv[2] || "movies"; // "search" o codigo de raiz
const arg2 = process.argv[3] || "1"; // pagina (home) o texto (search)
const arg3 = process.argv[4] || "1"; // pagina (search)
const logs = [];
const origLog = console.log;
console.log = function () {
  logs.push(Array.prototype.join.call(arguments, " "));
};

function fail(message) {
  console.log = origLog;
  origLog(
    JSON.stringify({
      ok: false,
      error: message,
      detail: logs.slice(-4).join(" | "),
    })
  );
  process.exit(0);
}

function done(err, data, rootLabel, page) {
  if (err || !data || !data.items || !data.items.length) {
    return fail("Magis no respondio desde esta red (semillas/region).");
  }
  const items = data.items.map((it) => ({
    id: it.id || "",
    magis: it.id ? "portal-" + it.id : "",
    titulo: it.title || "",
    tipo: it.kind === "serie" ? "serie" : "pelicula",
    anio: it.year && it.year !== "—" ? it.year : "",
    sinopsis: it.synopsis || "",
    poster: it.poster || "",
    fondo: it.backdrop || it.landscape || "",
    generos: it.genres || [],
    director: it.director || "",
    actores: it.actors || "",
    puntuacion: it.score || "",
    duracion: it.duration || "",
    fila: it.row || "",
    raiz: rootLabel,
  }));
  console.log = origLog;
  origLog(
    JSON.stringify({
      ok: true,
      root: rootLabel,
      page: page,
      cached: !!data.cached,
      items: items,
    })
  );
}

const timer = setTimeout(() => fail("Magis tardo demasiado en responder."), 170000);

if (mode === "search") {
  const query = String(arg2 || "").trim();
  const page = parseInt(arg3, 10) || 1;
  if (!query) {
    clearTimeout(timer);
    return fail("Escribi un titulo para buscar.");
  }
  magis.search(query, page, (err, data) => {
    clearTimeout(timer);
    if (!err && data && (!data.items || !data.items.length)) {
      console.log = origLog;
      origLog(JSON.stringify({ ok: true, root: "busqueda", page: page, items: [], cached: !!data.cached }));
      return;
    }
    done(err, data, "busqueda", page);
  });
} else {
  const page = parseInt(arg2, 10) || 1;
  magis.home(mode, page, (err, data) => {
    clearTimeout(timer);
    done(err, data, mode, page);
  });
}
