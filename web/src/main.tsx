import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Link, Route, Routes } from "react-router-dom";
import BookPage from "./pages/BookPage";
import HomePage from "./pages/HomePage";
import ManagePage from "./pages/ManagePage";
import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <header className="top">
        <Link to="/" className="brand"><span className="mark">+</span> CareSlot</Link>
        <span className="muted small">Book a clinic appointment in under a minute</span>
      </header>
      <main className="wrap">
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/book/:providerId" element={<BookPage />} />
          <Route path="/manage/:token" element={<ManagePage />} />
        </Routes>
      </main>
    </BrowserRouter>
  </StrictMode>,
);
