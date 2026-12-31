import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { registerSW } from "virtual:pwa-register";
import { App } from "./App";
import "../estilos.css";
import "./tens.css";

const raiz = document.getElementById("raiz");
if (!raiz) throw new Error("Falta el elemento #raiz");

createRoot(raiz).render(
  <StrictMode>
    <App />
  </StrictMode>
);

// Service worker propio de Kaptus TENS (alcance /tens/): instalable y utilizable sin señal.
// En desarrollo el plugin no registra nada.
registerSW({ immediate: true });
