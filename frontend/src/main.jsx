import React from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import "@fontsource/barlow/400.css";
import "@fontsource/barlow/500.css";
import "@fontsource/barlow/600.css";
import "@fontsource/barlow-semi-condensed/600.css";
import "./styles.css";
import App from "./App";
import { SimProvider, ToastProvider } from "./sim";

createRoot(document.getElementById("root")).render(
  <BrowserRouter>
    <ToastProvider>
      <SimProvider>
        <App />
      </SimProvider>
    </ToastProvider>
  </BrowserRouter>
);
