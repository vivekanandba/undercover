import { Link, NavLink, Route, Routes } from "react-router";
import { ClaimPage } from "./pages/ClaimPage";
import { InstructionsPage } from "./pages/InstructionsPage";
import { QueuePage } from "./pages/QueuePage";
import { paths } from "./routes";

export function App() {
  return (
    <>
      <header className="header">
        <Link to={paths.queue} className="brand">
          UnderCover <span className="tagline">claims pilot</span>
        </Link>
        <nav className="nav" aria-label="Main">
          <NavLink to={paths.queue} end>
            Queue
          </NavLink>
          <NavLink to={paths.instructions}>Instructions</NavLink>
        </nav>
      </header>
      <main className="page">
        <Routes>
          <Route path={paths.queue} element={<QueuePage />} />
          <Route path={paths.claim} element={<ClaimPage />} />
          <Route path={paths.instructions} element={<InstructionsPage />} />
          <Route path="*" element={<p className="message">Page not found</p>} />
        </Routes>
      </main>
    </>
  );
}
