/*
  WHAT THIS FILE DOES:
  The very first JavaScript that runs. It finds <div id="root"> in index.html
  and tells React to draw the <App /> component inside it.
*/
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import App from "./App.jsx";

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <App />
  </StrictMode>
);
