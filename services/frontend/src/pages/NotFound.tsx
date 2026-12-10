import { Link } from "react-router-dom";

export function NotFound() {
  return (
    <section className="not-found">
      <span className="state-puck" aria-hidden="true" />
      <p className="eyebrow">404 · Offside</p>
      <h1>This page went wide of the net</h1>
      <p className="muted">The address may be mistyped, or the page has moved.</p>
      <Link className="btn-primary" to="/">Back to the front page</Link>
    </section>
  );
}
